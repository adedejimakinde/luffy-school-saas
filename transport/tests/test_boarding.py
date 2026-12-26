"""The boarding check: ticks that land once, and what the phone needs to flag a pupil who is
in school and not on the bus. Two schools in every test. The phone's own half is
`tests/js/transport_bus.test.js`."""

import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.utils import timezone

from academics.models import ClassGroup, Term
from attendance.services import take_register
from schools.tests.tenants import connected_to
from sync.models import SyncReceipt
from transport import fleet
from transport.models import Boarding

from . import base

TODAY = base.TODAY


class BoardingSetUp(base.TransportSetUp):
    def setUp(self):
        super().setUp()
        for school, by in ((self.stmarys, self.bursar), (self.grace, self.their_bursar)):
            with connected_to(school):
                fleet.save_settings_as(by, school, boarding_check=True, contact_number="", show_driver_to_parents=False)
        self.ride(self.ada, self.junction)
        self.ride(self.bola, self.ilewo)
        self.ride(self.chidi, self.market)
        self.ride(self.ngozi, self.their_stop, school=self.grace)

    def send(self, ticks, *, user=None, bus=None, direction="afternoon", key=None, school=None, day=TODAY, status=200):
        return self.body("post", f"bus/{(bus or self.bus1).pk}/boarding/", user or self.attendant, {
            "key": str(key or uuid.uuid4()), "day": day.isoformat(), "direction": direction,
            "ticks": [{"student_membership_id": child.pk, **what} for child, what in ticks],
        }, school=school, status=status)

    def rows(self, school=None):
        with connected_to(school or self.stmarys):
            return {(r.student_membership_id, r.direction): (r.boarded_at is not None, r.dropped_at is not None)
                    for r in Boarding.objects.all()}


class TheTicksTests(BoardingSetUp):
    def test_a_run_sent_again_with_its_key_lands_once_and_puts_nothing_back(self):
        key = uuid.uuid4()
        first = self.send([(self.ada, {"boarded": True})], key=key)
        # The office takes the tick off, and then the phone's lost send arrives again.
        self.send([(self.ada, {"boarded": False})], user=self.bursar)
        again = self.send([(self.ada, {"boarded": True})], key=key)
        self.assertEqual(first, again)
        self.assertEqual(self.rows(), {(self.ada.pk, "afternoon"): (False, False)})
        with connected_to(self.stmarys):
            self.assertEqual(SyncReceipt.objects.filter(key=key).count(), 1)
        # The same key at Grace is another school's first send.
        self.send([(self.ngozi, {"boarded": True})], key=key, user=self.their_attendant, bus=self.their_bus, school=self.grace)
        self.assertEqual(self.rows(self.grace), {(self.ngozi.pk, "afternoon"): (True, False)})

    def test_a_key_used_for_a_different_run_is_refused(self):
        key = uuid.uuid4()
        self.send([(self.ada, {"boarded": True})], key=key)
        self.send([(self.bola, {"boarded": True})], key=key, status=422)
        self.assertEqual(self.rows(), {(self.ada.pk, "afternoon"): (True, False)})
        self.assertEqual(self.rows(self.grace), {})

    def test_only_what_was_changed_is_written(self):
        self.send([(self.ada, {"boarded": True}), (self.bola, {"boarded": True})])
        self.send([(self.ada, {"dropped": True})], user=self.bursar)
        self.assertEqual(self.rows(), {(self.ada.pk, "afternoon"): (True, True), (self.bola.pk, "afternoon"): (True, False)})
        self.send([(self.ada, {"boarded": False})])
        self.assertEqual(self.rows()[(self.ada.pk, "afternoon")], (False, False), "off the bus, so not dropped either")
        self.send([(self.bola, {"dropped": True})], direction="morning")
        self.assertEqual(self.rows()[(self.bola.pk, "morning")], (True, True), "dropped, so they were on it")
        self.assertEqual(self.rows(self.grace), {})

    def test_a_pupil_who_is_not_on_this_list_is_named_and_not_written(self):
        answer = self.send([(self.ada, {"boarded": True}), (self.chidi, {"boarded": True}), (self.ngozi, {"boarded": True})])
        self.assertEqual((answer["saved"], answer["not_on_the_list"]), (1, [self.chidi.pk, self.ngozi.pk]))
        self.assertEqual(set(self.rows()), {(self.ada.pk, "afternoon")})
        self.assertEqual(self.rows(self.grace), {})

    def test_the_time_is_when_the_phone_was_tapped_where_that_can_be_believed(self):
        lagos = ZoneInfo("Africa/Lagos")
        now = datetime(2027, 2, 22, 19, 0, tzinfo=lagos)
        tapped = datetime(2027, 2, 22, 15, 42, tzinfo=lagos)
        with self.settings(TIME_ZONE="Africa/Lagos"):
            from unittest import mock

            with mock.patch("transport.boarding.timezone.now", return_value=now):
                for child, at, kept in (
                    (self.ada, tapped, tapped), (self.bola, now + timedelta(hours=3), now),
                ):
                    self.send([(child, {"boarded": True, "at": at.isoformat()})])
                    with connected_to(self.stmarys):
                        self.assertEqual(Boarding.objects.get(student_membership_id=child.pk).boarded_at, kept)
                self.send([(self.ngozi, {"boarded": True, "at": (tapped - timedelta(days=30)).isoformat()})],
                          user=self.their_attendant, bus=self.their_bus, school=self.grace)
                with connected_to(self.grace):
                    self.assertEqual(Boarding.objects.get().boarded_at, now)

    def test_refused_for_the_principal_a_day_to_come_and_a_school_with_the_check_off(self):
        self.send([(self.ada, {"boarded": True})], user=self.principal, status=403)
        self.send([(self.ada, {"boarded": True})], day=TODAY + timedelta(days=1), status=422)
        with connected_to(self.stmarys):
            fleet.save_settings_as(self.bursar, self.stmarys, boarding_check=False, contact_number="", show_driver_to_parents=False)
        said = self.send([(self.ada, {"boarded": True})], status=422)
        self.assertIn("switched off", said["detail"])
        self.assertEqual(self.rows(), {})
        # A refusal leaves no receipt, so the same send is judged again once it is on.
        with connected_to(self.stmarys):
            self.assertFalse(SyncReceipt.objects.exists())
        self.send([(self.ngozi, {"boarded": True})], user=self.their_attendant, bus=self.their_bus, school=self.grace)
        self.assertEqual(len(self.rows(self.grace)), 1)

    def test_off_by_default(self):
        from transport.models import TransportSettings

        for school in (self.stmarys, self.grace):
            with connected_to(school):
                TransportSettings.objects.all().delete()
                row = fleet.settings_here()
            self.assertEqual((row.boarding_check, row.show_driver_to_parents), (False, False))


class PresentAndNotBoardedTests(BoardingSetUp):
    def register(self, school, group_id, absent=()):
        with connected_to(school):
            take_register(ClassGroup.objects.get(pk=group_id), Term.objects.get(is_current=True), on=TODAY,
                          absent_ids=[c.pk for c in absent], by=self.teacher)

    def test_the_phone_is_told_who_the_register_has_and_who_is_ticked(self):
        before = self.body("get", f"bus/{self.bus1.pk}/", self.attendant)
        self.assertEqual((before["present"], before["absent"]), ([], []), "no register yet is neither")
        self.register(self.stmarys, self.jss2a, absent=[self.bola])
        self.register(self.stmarys, self.jss2b)
        self.register(self.grace, self.their_class)
        self.send([(self.ada, {"boarded": True})])
        body = self.body("get", f"bus/{self.bus1.pk}/", self.attendant)
        self.assertEqual((body["present"], body["absent"]), ([self.ada.pk], [self.bola.pk]))
        self.assertEqual(body["afternoon"]["ticked"], [{"student_membership_id": self.ada.pk, "boarded": True, "dropped": False}])
        self.assertEqual(body["morning"]["ticked"], [])
        self.assertEqual(body["day"], TODAY.isoformat())
        theirs = self.body("get", f"bus/{self.their_bus.pk}/", self.their_attendant, school=self.grace)
        self.assertEqual((theirs["present"], theirs["afternoon"]["ticked"]), ([self.ngozi.pk], []))

    def test_another_days_register_says_nothing_about_today(self):
        with connected_to(self.stmarys):
            take_register(ClassGroup.objects.get(pk=self.jss2a), Term.objects.get(is_current=True),
                          on=TODAY - timedelta(days=3), absent_ids=[], by=self.teacher)
        self.register(self.grace, self.their_class)
        body = self.body("get", f"bus/{self.bus1.pk}/", self.attendant)
        self.assertEqual((body["present"], body["absent"]), ([], []))
        self.assertIsNotNone(timezone.now())
        theirs = self.body("get", f"bus/{self.their_bus.pk}/", self.their_attendant, school=self.grace)
        self.assertEqual(theirs["present"], [self.ngozi.pk])
