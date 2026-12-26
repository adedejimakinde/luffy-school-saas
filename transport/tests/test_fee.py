"""The transport fee: what putting a pupil on a bus does to their bill. `docs/transport.md`.

Two schools in every test. The controls (break it, watch it go red, put it back) are listed
in the note, "Controls".
"""

import uuid
from datetime import timedelta

from django.db import IntegrityError, connection, transaction

from fees import schedules
from fees.models import FeeLedgerEntry, FeeSchedule, FeeScheduleLine
from fees.services import record_payment, reverse_entry
from money import debtors, income, periods
from schools.tests.tenants import connected_to
from transport import places
from transport.models import Rider, RiderCharge, RiderCredit
from transport.places import AMOUNT, FULL, KEEP, SUGGESTED, Choice
from transport.refusals import NotAllowed, TheTotalMoved, TransportError

from . import base

N, TODAY = base.N, base.TODAY


class PuttingAPupilOnARouteTests(base.TransportSetUp):
    def test_one_way_and_both_ways_each_put_the_routes_own_fee_on_the_bill(self):
        self.ride(self.ada, self.junction)
        self.ride(self.bola, self.junction, afternoon=False)
        self.ride(self.chidi, self.market, morning=False)
        self.ride(self.ngozi, self.their_stop, school=self.grace)

        self.assertEqual(self.lines(self.ada), [("charge", 30_000, "School bus: Panseke route, both ways")])
        self.assertEqual(self.lines(self.bola), [("charge", 20_000, "School bus: Panseke route, morning only")])
        self.assertEqual(self.lines(self.chidi), [("charge", 25_000, "School bus: Kuto route, afternoon only")])
        self.assertEqual(
            self.lines(self.ngozi, self.grace), [("charge", 70_000, "School bus: Panseke route, both ways")]
        )

    def test_the_first_place_is_the_full_fee_whatever_the_day(self):
        self.ride(self.ada, self.junction, day=base.ENDS)
        self.ride(self.ngozi, self.their_stop, day=base.ENDS, school=self.grace)
        self.assertEqual((self.owes(self.ada), self.owes(self.ngozi, self.grace)), (30_000, 70_000))

    def test_the_same_form_sent_twice_is_one_place_and_one_charge(self):
        key = uuid.uuid4()
        first = self.ride(self.ada, self.junction, key=key)
        again = self.ride(self.ada, self.junction, key=key)
        # The key is this school's: the same one at Grace is somebody else's first form.
        theirs = self.ride(self.ngozi, self.their_stop, key=key, school=self.grace)

        self.assertEqual((first.wrote, again.wrote, theirs.wrote), (True, False, True))
        self.assertEqual(again.rider.pk, first.rider.pk)
        self.assertEqual((len(self.lines(self.ada)), len(self.lines(self.ngozi, self.grace))), (1, 1))

    def test_a_form_sent_again_after_the_pupil_moved_on_charges_nothing(self):
        """The key alone answers here: their place is another one now."""
        key = uuid.uuid4()
        self.ride(self.ada, self.junction, key=key)
        self.ride(self.ada, self.market, credit=Choice(KEEP), charge=Choice(FULL))
        self.ride(self.ngozi, self.their_stop, school=self.grace)

        again = self.ride(self.ada, self.junction, key=key)
        self.assertFalse(again.wrote)
        self.assertEqual((self.owes(self.ada), len(self.places_of(self.ada))), (70_000, 2))
        self.assertEqual(self.owes(self.ngozi, self.grace), 70_000)

    def test_the_place_they_already_have_saved_from_a_new_form_charges_nothing(self):
        self.ride(self.ada, self.junction)
        self.ride(self.ngozi, self.their_stop, school=self.grace)
        self.assertFalse(self.ride(self.ada, self.junction).wrote)
        self.assertFalse(self.ride(self.ngozi, self.their_stop, school=self.grace).wrote)
        self.assertEqual((self.owes(self.ada), self.owes(self.ngozi, self.grace)), (30_000, 70_000))

    def test_the_database_holds_one_place_and_one_charge_whatever_the_code_does(self):
        rider = self.ride(self.ada, self.junction).rider
        theirs = self.ride(self.ngozi, self.their_stop, school=self.grace).rider
        for school, place in ((self.stmarys, rider), (self.grace, theirs)):
            with self.subTest(school=school.name), connected_to(school):
                with self.assertRaises(IntegrityError) as refused, transaction.atomic():
                    Rider.objects.create(
                        student_membership_id=place.student_membership_id, term_id=place.term_id, stop_id=place.stop_id,
                        morning=True, afternoon=True, starts_on=TODAY, form_key=uuid.uuid4(),
                    )
                self.assertEqual(
                    refused.exception.__cause__.diag.constraint_name, "one_place_on_a_bus_per_pupil_per_term"
                )

    def test_a_rider_is_still_charged_their_class_bill_and_a_classmate_no_bus_fee(self):
        self.ride(self.ada, self.junction)
        self.ride(self.ngozi, self.their_stop, school=self.grace)
        for school, by, group in ((self.stmarys, self.bursar, self.jss2a), (self.grace, self.their_bursar, self.their_class)):
            with connected_to(school):
                term = places.current_term()
                bill = FeeSchedule.objects.create(term=term, class_group_id=group)
                FeeScheduleLine.objects.create(schedule=bill, description="Tuition", amount_kobo=100_000 * N, position=1)
                schedules.apply_to_class(bill, by=by)
        self.assertEqual((self.owes(self.ada), self.owes(self.bola)), (130_000, 100_000))
        self.assertEqual(self.owes(self.ngozi, self.grace), 170_000)

    def test_a_new_fee_is_the_next_pupils_and_changes_no_bill(self):
        from transport import fleet

        self.ride(self.ada, self.junction)
        self.ride(self.ngozi, self.their_stop, school=self.grace)
        with connected_to(self.stmarys):
            stops = [base.stop(s.name, f"{s.morning_at:%H:%M}", f"{s.afternoon_at:%H:%M}", id=s.pk)
                     for s in self.panseke.stops.all()]
            fleet.save_route_as(self.bursar, self.stmarys, self.panseke.pk, name="Panseke express", bus_id=self.bus1.pk,
                                one_way_kobo=22_000 * N, both_ways_kobo=33_000 * N, stops=stops)
        self.ride(self.bola, self.junction)
        self.assertEqual(self.lines(self.ada), [("charge", 30_000, "School bus: Panseke route, both ways")])
        self.assertEqual(self.lines(self.bola), [("charge", 33_000, "School bus: Panseke express, both ways")])
        self.assertEqual(self.owes(self.ngozi, self.grace), 70_000)

    def test_only_the_bursar_and_the_administrator_may(self):
        for user in (self.principal, self.vice, self.teacher, self.attendant, self.ada_mother, self.their_bursar):
            with self.subTest(user=user.username), self.assertRaises(NotAllowed):
                self.ride(self.ada, self.junction, by=user)
        self.assertEqual(self.lines(self.ada), [])
        self.ride(self.ada, self.junction, by=self.admin)
        self.assertEqual(self.owes(self.ada), 30_000)

    def test_another_schools_pupil_or_stop_is_not_found(self):
        with self.assertRaises(TransportError):
            self.ride(self.ngozi, self.junction)
        self.ride(self.ada, self.junction)
        with connected_to(self.stmarys):
            self.assertEqual(Rider.objects.count(), 1)
        self.assertEqual(self.places_of(self.ngozi, self.grace), [])


class TheMoneyReportsTests(base.TransportSetUp):
    def test_the_debtor_list_and_the_income_page_count_it_like_any_other_fee(self):
        self.ride(self.ada, self.junction)
        self.ride(self.bola, self.junction, afternoon=False)
        self.ride(self.ngozi, self.their_stop, school=self.grace)
        with connected_to(self.stmarys):
            term = places.current_term()
            record_payment(self.ada, term, 12_000 * N, method="cash", effective_on=TODAY, recorded_by=self.bursar)
            found = debtors.build(self.stmarys, term)
            column = income.build(self.stmarys, periods.of_term(periods.in_order(), term), periods.in_order()).now
        self.assertEqual(
            {(r.student, r.billed_kobo // N, r.paid_kobo // N, r.owed_kobo // N) for r in found.rows},
            {("Ada Obi", 30_000, 12_000, 18_000), ("Bola Eze", 20_000, 0, 20_000)},
        )
        self.assertEqual(found.totals["owed_kobo"], 38_000 * N)
        self.assertEqual(found.working.billed_kobo, 50_000 * N)
        self.assertEqual((column.billed_kobo, column.owed_kobo), (50_000 * N, 38_000 * N))
        with connected_to(self.grace):
            theirs = debtors.build(self.grace, places.current_term())
        self.assertEqual([(r.student, r.owed_kobo // N) for r in theirs.rows], [("Ngozi Ade", 70_000)])


class MovingAPupilTests(base.TransportSetUp):
    def setUp(self):
        super().setUp()
        self.first = self.ride(self.ada, self.junction, day=base.STARTS).rider
        self.ride(self.ngozi, self.their_stop, day=base.STARTS, school=self.grace)
        with connected_to(self.stmarys):
            self.old_charge = RiderCharge.objects.get(rider=self.first).entry

    def plan(self, stop=None, day=TODAY):
        with connected_to(self.stmarys):
            return places.preview_as(self.bursar, self.stmarys, self.ada.pk, day=day,
                                     stop_id=stop.pk if stop else None, morning=True, afternoon=True)

    def move(self, credit, charge, **more):
        return self.ride(self.ada, self.market, credit=credit, charge=charge, **more)

    def assert_the_old_charge_is_untouched(self):
        with connected_to(self.stmarys):
            now = FeeLedgerEntry.objects.get(pk=self.old_charge.pk)
            self.assertEqual((now.amount_kobo, now.narration), (30_000 * N, "School bus: Panseke route, both ways"))
            self.assertFalse(FeeLedgerEntry.objects.filter(reverses=now).exists())
        self.assertEqual(self.owes(self.ngozi, self.grace), 70_000)

    def test_the_owners_example_seven_thirteenths_each_way(self):
        plan = self.plan(self.market)
        self.assertEqual((plan.weeks.total, plan.weeks.gone, plan.weeks.left), (13, 6, 7))
        self.assertEqual((plan.credit_suggested_kobo, plan.charge_suggested_kobo), (16_154 * N, 21_538 * N))
        self.assertEqual(plan.total(Choice(SUGGESTED), Choice(SUGGESTED)), (30_000 - 16_154 + 21_538) * N)
        self.assertEqual(self.owes(self.ada), 30_000, "looking wrote to the bill")
        self.assertEqual(len(self.places_of(self.ada)), 1)

        self.move(Choice(SUGGESTED, reason="Moved house"), Choice(SUGGESTED))
        self.assertEqual(self.lines(self.ada), [
            ("charge", 30_000, "School bus: Panseke route, both ways"),
            ("discount", -16_154, "School bus credit, Panseke route: Moved house"),
            ("charge", 21_538, "School bus: Kuto route, both ways, from 22 February 2027"),
        ])
        self.assert_the_old_charge_is_untouched()

    def test_the_fee_in_full_and_the_old_charge_kept(self):
        self.move(Choice(KEEP), Choice(FULL))
        self.assertEqual([(kind, naira) for kind, naira, _ in self.lines(self.ada)], [("charge", 30_000), ("charge", 40_000)])
        self.assert_the_old_charge_is_untouched()
        with connected_to(self.stmarys):
            self.assertFalse(RiderCredit.objects.exists())

    def test_amounts_the_bursar_typed(self):
        self.move(Choice(AMOUNT, 30_000 * N, "Bus broke down"), Choice(AMOUNT, 25_000 * N))
        self.assertEqual(self.owes(self.ada), 25_000)
        self.assert_the_old_charge_is_untouched()

    def test_the_old_place_ends_the_day_the_new_one_starts_and_neither_is_deleted(self):
        self.move(Choice(KEEP), Choice(FULL))
        old, new = self.places_of(self.ada)
        self.assertEqual((old.ended_on, new.starts_on, new.ended_on), (TODAY, TODAY, None))
        self.assertEqual((old.stop.route.name, new.stop.route.name), ("Panseke route", "Kuto route"))

    def test_neither_choice_is_made_for_the_bursar(self):
        for credit, charge in ((None, Choice(FULL)), (Choice(KEEP), None), (None, None)):
            with self.subTest(credit=credit, charge=charge), self.assertRaises(TransportError):
                self.move(credit, charge)
        self.assertEqual((self.owes(self.ada), len(self.places_of(self.ada))), (30_000, 1))
        self.assertEqual(self.owes(self.ngozi, self.grace), 70_000)

    def test_any_credit_needs_a_reason(self):
        for credit in (Choice(SUGGESTED), Choice(SUGGESTED, reason="   "), Choice(AMOUNT, 5_000 * N)):
            with self.subTest(credit=credit), self.assertRaisesMessage(TransportError, "Say why the credit is given"):
                self.move(credit, Choice(FULL))
        self.assertEqual((self.owes(self.ada), len(self.places_of(self.ada))), (30_000, 1))
        self.assertEqual(self.owes(self.ngozi, self.grace), 70_000)

    def test_a_credit_is_never_more_than_the_charge_nor_a_charge_more_than_the_fee(self):
        for credit, charge in (
            (Choice(AMOUNT, 30_001 * N, "Too much"), Choice(FULL)),
            (Choice(KEEP), Choice(AMOUNT, 40_001 * N)),
            (Choice(AMOUNT, 0, "Nothing"), Choice(FULL)),
            (Choice(KEEP), Choice(AMOUNT, -5 * N)),
        ):
            with self.subTest(credit=credit, charge=charge), self.assertRaises(TransportError):
                self.move(credit, charge)
        self.assertEqual(self.owes(self.ada), 30_000)
        self.assertEqual(self.owes(self.ngozi, self.grace), 70_000)

    def test_a_total_that_is_no_longer_the_one_shown_is_refused_and_writes_nothing(self):
        shown = self.plan(self.market).total(Choice(KEEP), Choice(FULL))
        with connected_to(self.stmarys):
            record_payment(self.ada, places.current_term(), 10_000 * N, method="cash", effective_on=TODAY)
        with self.assertRaises(TheTotalMoved):
            self.move(Choice(KEEP), Choice(FULL), saw_total_kobo=shown)
        self.assertEqual((self.owes(self.ada), len(self.places_of(self.ada))), (20_000, 1))
        self.move(Choice(KEEP), Choice(FULL), saw_total_kobo=60_000 * N)
        self.assertEqual(self.owes(self.ada), 60_000)
        self.assertEqual(self.owes(self.ngozi, self.grace), 70_000)

    def test_a_move_sent_twice_is_one_charge_and_one_credit(self):
        key = uuid.uuid4()
        for _ in range(2):
            self.move(Choice(SUGGESTED, reason="Moved house"), Choice(FULL), key=key)
        self.assertEqual(self.owes(self.ada), 30_000 - 16_154 + 40_000)
        self.assertEqual(len(self.lines(self.ada)), 3)
        self.assertEqual(self.owes(self.ngozi, self.grace), 70_000)

    def test_another_stop_on_the_same_route_charges_nothing_and_asks_nothing(self):
        saved = self.ride(self.ada, self.ilewo)
        self.assertTrue(saved.wrote)
        self.assertEqual([p.stop.name for p in self.places_of(self.ada)], ["Oke Ilewo"])
        self.assertEqual((self.owes(self.ada), self.owes(self.ngozi, self.grace)), (30_000, 70_000))

    def test_one_way_to_both_ways_on_the_same_route_is_a_move(self):
        self.ride(self.bola, self.junction, afternoon=False)
        with self.assertRaises(TransportError):
            self.ride(self.bola, self.junction)
        self.ride(self.bola, self.junction, credit=Choice(AMOUNT, 20_000 * N, "Now both ways"), charge=Choice(FULL))
        self.assertEqual(self.owes(self.bola), 30_000)
        self.assertEqual(self.owes(self.ngozi, self.grace), 70_000)

    def test_the_next_suggestion_is_from_the_full_fee_and_never_more_than_was_charged(self):
        self.move(Choice(KEEP), Choice(AMOUNT, 5_000 * N))
        later = self.plan(self.junction, day=TODAY + timedelta(days=14))
        self.assertEqual(later.weeks.left, 5)
        self.assertEqual(later.credit_suggested_kobo, 5_000 * N, "5/13 of the fee is more than the 5,000 charged")
        self.assertEqual(later.charge_suggested_kobo, 11_538 * N)

    def test_a_charge_reversed_in_the_fee_book_leaves_nothing_to_credit(self):
        with connected_to(self.stmarys):
            reverse_entry(self.old_charge, reason="Wrong pupil", recorded_by=self.bursar)
        plan = self.plan(self.market)
        self.assertFalse(plan.asks_credit)
        self.move(None, Choice(FULL))
        self.assertEqual((self.owes(self.ada), self.owes(self.ngozi, self.grace)), (40_000, 70_000))


class TakingAPupilOffTests(base.TransportSetUp):
    def setUp(self):
        super().setUp()
        self.rider = self.ride(self.ada, self.junction, day=base.STARTS).rider
        self.theirs = self.ride(self.ngozi, self.their_stop, day=base.STARTS, school=self.grace).rider

    def take_off(self, credit, *, key=None, day=TODAY, rider=None, by=None, **more):
        with connected_to(self.stmarys):
            return places.end_as(by or self.bursar, self.stmarys, (rider or self.rider).pk, day=day,
                                 form_key=key or uuid.uuid4(), credit=credit, **more)

    def test_the_charge_stays_and_the_credit_is_beside_it(self):
        self.take_off(Choice(SUGGESTED, reason="Parent will drive"))
        self.assertEqual(self.lines(self.ada), [
            ("charge", 30_000, "School bus: Panseke route, both ways"),
            ("discount", -16_154, "School bus credit, Panseke route: Parent will drive"),
        ])
        self.assertEqual(self.owes(self.ngozi, self.grace), 70_000)

    def test_kept_is_the_bill_as_it_was(self):
        self.take_off(Choice(KEEP))
        self.assertEqual(self.lines(self.ada), [("charge", 30_000, "School bus: Panseke route, both ways")])
        self.assertEqual([p.ended_on for p in self.places_of(self.ada)], [TODAY])
        self.assertEqual([p.ended_on for p in self.places_of(self.ngozi, self.grace)], [None])

    def test_no_choice_or_a_credit_with_no_reason_changes_nothing(self):
        for credit in (None, Choice(SUGGESTED), Choice(AMOUNT, 100 * N, " ")):
            with self.subTest(credit=credit), self.assertRaises(TransportError):
                self.take_off(credit)
        self.assertEqual([p.ended_on for p in self.places_of(self.ada)], [None])
        self.assertEqual((self.owes(self.ada), self.owes(self.ngozi, self.grace)), (30_000, 70_000))

    def test_sent_twice_is_one_credit(self):
        key = uuid.uuid4()
        self.assertTrue(self.take_off(Choice(AMOUNT, 1_000 * N, "Sorry"), key=key).wrote)
        self.assertFalse(self.take_off(Choice(AMOUNT, 1_000 * N, "Sorry"), key=key).wrote)
        with self.assertRaises(TransportError):
            self.take_off(Choice(AMOUNT, 1_000 * N, "Sorry"))
        self.assertEqual((self.owes(self.ada), self.owes(self.ngozi, self.grace)), (29_000, 70_000))

    def test_put_back_the_same_term_is_asked_what_to_charge(self):
        self.take_off(Choice(KEEP))
        with self.assertRaises(TransportError):
            self.ride(self.ada, self.junction)
        self.ride(self.ada, self.junction, charge=Choice(SUGGESTED))
        self.assertEqual(self.owes(self.ada), 30_000 + 16_154)
        self.assertEqual(self.owes(self.ngozi, self.grace), 70_000)

    def test_a_pupil_who_has_left_the_school_can_still_be_taken_off_with_a_credit(self):
        self.ada.end()
        self.take_off(Choice(SUGGESTED, reason="Left the school"))
        self.assertEqual((self.owes(self.ada), self.owes(self.ngozi, self.grace)), (30_000 - 16_154, 70_000))

    def test_the_days_make_sense(self):
        for day in (base.STARTS - timedelta(days=1), base.ENDS + timedelta(days=1)):
            with self.subTest(day=day), self.assertRaises(TransportError):
                self.take_off(Choice(KEEP), day=day)
        self.assertEqual([p.ended_on for p in self.places_of(self.ada)], [None])
        self.assertEqual([p.ended_on for p in self.places_of(self.ngozi, self.grace)], [None])

    def test_grace_cannot_take_off_a_st_marys_pupil(self):
        with self.assertRaises(NotAllowed):
            self.take_off(Choice(KEEP), by=self.their_bursar)
        self.assertEqual([p.ended_on for p in self.places_of(self.ada)], [None])
        self.assertEqual([p.ended_on for p in self.places_of(self.ngozi, self.grace)], [None])


class NothingIsDeletedTests(base.TransportSetUp):
    def test_the_database_refuses_to_delete_a_place_or_rewrite_a_charge(self):
        self.ride(self.ada, self.junction, day=base.STARTS)
        self.ride(self.ada, self.market, credit=Choice(AMOUNT, 100 * N, "Moved"), charge=Choice(FULL))
        self.ride(self.ngozi, self.their_stop, school=self.grace, day=base.STARTS)
        with connected_to(self.grace):
            places.end_as(self.their_bursar, self.grace, Rider.objects.get().pk, day=TODAY, form_key=uuid.uuid4(),
                          credit=Choice(AMOUNT, 100 * N, "Moved"))
        for school in (self.stmarys, self.grace):
            for statement in (
                "DELETE FROM transport_rider", "DELETE FROM transport_ridercharge", "DELETE FROM transport_ridercredit",
                "UPDATE transport_ridercharge SET full_kobo = 1", "UPDATE transport_ridercredit SET rider_id = rider_id",
            ):
                with self.subTest(school=school.name, statement=statement), connected_to(school):
                    with self.assertRaisesMessage(IntegrityError, "is a record"), transaction.atomic():
                        with connection.cursor() as cursor:
                            cursor.execute(statement)


class TheWeeksTests(base.TransportSetUp):
    def test_whole_weeks_gone_and_the_share_to_the_nearest_naira(self):
        for school in (self.stmarys, self.grace):
            with connected_to(school):
                term = places.current_term()
            for day, gone in (
                (base.STARTS, 0), (base.STARTS + timedelta(days=6), 0), (base.STARTS + timedelta(days=7), 1),
                (TODAY, 6), (base.ENDS, 12), (base.STARTS - timedelta(days=9), 0), (base.ENDS + timedelta(days=30), 13),
            ):
                with self.subTest(school=school.name, day=day):
                    weeks = places.weeks_of(term, day)
                    self.assertEqual((weeks.total, weeks.gone), (13, gone))
        self.assertEqual(places.Weeks(13, 6).share(30_000 * N), 16_154 * N)
        self.assertEqual(places.Weeks(13, 6).share(40_000 * N), 21_538 * N)
        self.assertEqual(places.Weeks(4, 2).share(1 * N), 1 * N, "half a naira goes up")
        self.assertEqual(places.Weeks(13, 13).share(30_000 * N), 0)
