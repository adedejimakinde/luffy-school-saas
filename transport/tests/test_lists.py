"""The bus list, the seats, and the buses and routes themselves. Two schools in every test."""

import io
from datetime import time, timedelta
from unittest import mock

from accounts.models import Guardianship
from audit.models import Change
from schools.tests.tenants import connected_to
from transport import fleet, lists, printing
from transport.models import Route, Stop
from transport.places import FULL, KEEP, Choice
from transport.refusals import TransportError

from . import base

N, TODAY = base.N, base.TODAY


class ListsSetUp(base.TransportSetUp):
    def on(self, bus, direction, day=TODAY, school=None):
        """`[(stop, [pupils])]` of a bus's list."""
        school = school or self.stmarys
        with connected_to(school):
            found = lists.bus_list(school, bus, direction, day)
        return [(s.name, [r.student for r in s.riders]) for route in found.routes for s in route.stops]


class TheBusListTests(ListsSetUp):
    def test_the_right_pupils_at_each_stop_each_way(self):
        self.ride(self.ada, self.junction)
        self.ride(self.bola, self.junction, afternoon=False)
        self.ride(self.chidi, self.ilewo, morning=False)
        self.ride(self.ngozi, self.their_stop, school=self.grace)

        self.assertEqual(self.on(self.bus1, "morning"), [("Panseke Junction", ["Ada Obi", "Bola Eze"]), ("Oke Ilewo", [])])
        # The afternoon runs the other way, in the order the bus reaches each stop.
        self.assertEqual(self.on(self.bus1, "afternoon"), [("Oke Ilewo", ["Chidi Okoro"]), ("Panseke Junction", ["Ada Obi"])])
        self.assertEqual(self.on(self.bus2, "morning"), [("Kuto Market", []), ("Sapon", [])])
        self.assertEqual(self.on(self.their_bus, "morning", school=self.grace), [("Their Gate", ["Ngozi Ade"])])

    def test_a_bus_with_two_routes_lists_both(self):
        with connected_to(self.stmarys):
            Route.objects.filter(pk=self.kuto.pk).update(bus=self.bus1)
        self.ride(self.ada, self.junction)
        self.ride(self.chidi, self.sapon)
        self.ride(self.ngozi, self.their_stop, school=self.grace)
        names = [n for _stop, riders in self.on(self.bus1, "morning") for n in riders]
        self.assertEqual(names, ["Chidi Okoro", "Ada Obi"])
        self.assertEqual(self.on(self.their_bus, "morning", school=self.grace), [("Their Gate", ["Ngozi Ade"])])

    def test_only_who_rides_that_day(self):
        tomorrow, last_week = TODAY + timedelta(days=1), TODAY - timedelta(days=7)
        self.ride(self.ada, self.junction, day=base.STARTS)
        self.ride(self.bola, self.junction, day=tomorrow)
        self.ride(self.ada, self.market, day=TODAY, credit=Choice(KEEP), charge=Choice(FULL))
        self.ride(self.ngozi, self.their_stop, day=base.STARTS, school=self.grace)
        self.assertEqual(self.on(self.bus1, "morning", last_week)[0][1], ["Ada Obi"])
        self.assertEqual(self.on(self.bus1, "morning")[0][1], [])
        self.assertEqual(self.on(self.bus1, "morning", tomorrow)[0][1], ["Bola Eze"])
        self.assertEqual(self.on(self.bus2, "morning")[0][1], ["Ada Obi"])
        after_term = base.ENDS + timedelta(days=1)
        self.assertEqual([r for _s, r in self.on(self.bus2, "morning", after_term)], [[], []])
        self.assertEqual([r for _s, r in self.on(self.their_bus, "morning", after_term, self.grace)], [[]])

    def test_a_pupil_who_left_the_school_is_not_on_it(self):
        self.ride(self.ada, self.junction)
        self.ride(self.bola, self.junction)
        self.ride(self.ngozi, self.their_stop, school=self.grace)
        self.ada.end()
        self.assertEqual(self.on(self.bus1, "morning")[0][1], ["Bola Eze"])
        self.assertEqual(self.on(self.their_bus, "morning", school=self.grace)[0][1], ["Ngozi Ade"])

    def test_one_guardians_number_each_the_schools_own_first(self):
        self.ride(self.ada, self.junction)
        self.ride(self.bola, self.junction)
        self.ride(self.ngozi, self.their_stop, school=self.grace)
        Guardianship.objects.filter(student=self.bola).update(entered_name="Papa Bola", entered_contact="+2348051112222")
        Guardianship.objects.filter(student=self.ngozi).update(entered_name="Mama Ngozi", entered_contact="+2348099999999")
        with connected_to(self.stmarys):
            found = lists.bus_list(self.stmarys, self.bus1, "morning", TODAY)
        self.assertEqual(
            {(r.student, r.class_name, r.guardian, r.phone) for r in found.lines},
            {("Ada Obi", "JSS 2A", "Mrs Obi", ""), ("Bola Eze", "JSS 2A", "Papa Bola", "+2348051112222")},
        )
        with connected_to(self.grace):
            theirs = lists.bus_list(self.grace, self.their_bus, "morning", TODAY)
        self.assertEqual([(r.guardian, r.phone) for r in theirs.lines], [("Mama Ngozi", "+2348099999999")])


class ThePrintedListTests(ListsSetUp):
    def print(self, bus, user, school=None, direction="morning"):
        return self.ask("post", f"lists/{bus.pk}/{direction}/print/?day={TODAY}", user, {}, school=school)

    def printed(self, school):
        with connected_to(school):
            return list(Change.objects.filter(kind="transport-bus-list").order_by("pk").values_list("by_id", "item_name", "summary"))

    def test_a4_black_on_white_and_confidential_on_every_page(self):
        import pikepdf

        self.ride(self.ada, self.junction)
        self.ride(self.ngozi, self.their_stop, school=self.grace)
        with connected_to(self.stmarys):
            found = lists.bus_list(self.stmarys, self.bus1, "morning", TODAY)
            page = printing.html_for(found, school=self.stmarys)
        self.assertIn('@top-center { content: "Confidential: for the driver and attendant only"', page)
        for word in ("Ada Obi", "JSS 2A", "Panseke Junction", "beside the filling station", "6:30 AM", "Bus 1", "ABC 123 XY",
                     "Baba Sule", "Monday 22 Feb 2027"):
            self.assertIn(word, page)
        for word in ("Ngozi", "Their Gate"):
            self.assertNotIn(word, page)
        import re

        self.assertEqual(set(re.findall(r"#[0-9a-fA-F]{3,6}\b", page)), {"#000", "#fff"})
        answer = self.print(self.bus1, self.attendant)
        self.assertEqual((answer.status_code, answer["Content-Type"], answer["Cache-Control"]),
                         (200, "application/pdf", "private, no-store"))
        with pikepdf.open(io.BytesIO(answer.content)) as pdf:
            width, height = (float(v) for v in pdf.pages[0].mediabox[2:])
        self.assertEqual((round(width), round(height)), (595, 842))

    def test_each_print_is_in_the_audit_trail_and_looking_is_not(self):
        self.ride(self.ada, self.junction)
        self.ride(self.ngozi, self.their_stop, school=self.grace)
        self.body("get", f"lists/{self.bus1.pk}/morning/", self.principal)
        self.assertEqual(self.printed(self.stmarys), [])
        for user in (self.principal, self.attendant):
            self.assertEqual(self.print(self.bus1, user).status_code, 200)
        self.print(self.their_bus, self.their_attendant, self.grace)
        self.assertEqual(self.printed(self.stmarys), [
            (self.principal.pk, "Bus 1", "Printed the morning list of Bus 1 for 22 Feb 2027."),
            (self.attendant.pk, "Bus 1", "Printed the morning list of Bus 1 for 22 Feb 2027."),
        ])
        self.assertEqual([by for by, _n, _s in self.printed(self.grace)], [self.their_attendant.pk])

    def test_a_list_that_cannot_be_recorded_is_not_sent(self):
        self.client.raise_request_exception = False
        for bus, user, school in ((self.bus1, self.bursar, self.stmarys), (self.their_bus, self.their_bursar, self.grace)):
            with mock.patch("audit.log._write", side_effect=RuntimeError("no room")):
                self.assertEqual(self.print(bus, user, school).status_code, 500)
            self.assertEqual(self.printed(school), [])


class TheSeatsTests(ListsSetUp):
    def warnings(self, user, school=None):
        return {b["name"]: b["load"]["warning"] for b in self.body("get", "", user, school=school)["buses"]}

    def test_more_riders_than_seats_is_a_warning_and_never_a_refusal(self):
        self.ride(self.ada, self.market)
        self.ride(self.bola, self.sapon)
        self.ride(self.ngozi, self.their_stop, school=self.grace)
        self.assertEqual(self.warnings(self.bursar), {"Bus 1": "", "Bus 2": ""})

        ask = {"student_id": self.chidi.pk, "stop_id": self.market.pk, "morning": True, "afternoon": False, "day": TODAY.isoformat()}
        said = "Morning: 3 riders, 2 seats."
        self.assertEqual(self.body("post", "preview/", self.bursar, ask)["seats_warning"], said)
        form = self.form(self.chidi, self.market, afternoon=False, saw_total_kobo=25_000 * N)
        self.assertEqual(self.body("post", "riders/", self.bursar, form)["seats_warning"], said)
        self.assertEqual(self.warnings(self.principal), {"Bus 1": "", "Bus 2": said})
        self.assertEqual(self.warnings(self.their_bursar, self.grace), {"Bus 1": ""})
        self.assertEqual(self.body("get", f"lists/{self.bus2.pk}/morning/", self.other_attendant)["over"], 1)
        self.assertEqual(self.body("get", f"lists/{self.bus2.pk}/afternoon/", self.other_attendant)["over"], 0)

    def test_every_route_of_the_bus_counts_and_a_pupil_who_left_does_not(self):
        with connected_to(self.stmarys):
            Route.objects.filter(pk=self.panseke.pk).update(bus=self.bus2)
        self.ride(self.ada, self.junction)
        self.ride(self.bola, self.market)
        self.ride(self.chidi, self.sapon)
        self.ride(self.ngozi, self.their_stop, school=self.grace)
        self.assertEqual(self.warnings(self.bursar)["Bus 2"], "Morning: 3 riders, 2 seats. Afternoon: 3 riders, 2 seats.")
        self.chidi.end()
        self.assertEqual(self.warnings(self.bursar)["Bus 2"], "")
        self.assertEqual(self.warnings(self.their_bursar, self.grace), {"Bus 1": ""})


class BusesAndRoutesTests(ListsSetUp):
    def save_route(self, stops, route=None, **more):
        with connected_to(self.stmarys):
            return fleet.save_route_as(self.bursar, self.stmarys, route.pk if route else None, **{
                "name": "Kuto route" if route else "New route", "bus_id": self.bus2.pk, "one_way_kobo": 25_000 * N,
                "both_ways_kobo": 40_000 * N, "stops": stops, **more})

    def test_stops_keep_the_order_given_and_one_with_riders_cannot_go(self):
        self.ride(self.ada, self.market)
        self.ride(self.ngozi, self.their_stop, school=self.grace)
        market = base.stop("Kuto Market", "06:20", "15:50", id=self.market.pk)
        sapon = base.stop("Sapon", "06:50", "15:15", id=self.sapon.pk)
        self.save_route([sapon, base.stop("Isale Igbein", "06:35", "15:30"), market], self.kuto)
        with connected_to(self.stmarys):
            self.assertEqual([s.name for s in self.kuto.stops.filter(in_use=True)], ["Sapon", "Isale Igbein", "Kuto Market"])
        with self.assertRaisesMessage(TransportError, "Pupils still use Kuto Market"):
            self.save_route([sapon], self.kuto)
        with self.assertRaisesMessage(TransportError, "Pupils still ride this route"):
            self.save_route([sapon, market], self.kuto, in_use=False)
        with connected_to(self.stmarys):
            self.assertEqual(self.kuto.stops.filter(in_use=True).count(), 3)
        with connected_to(self.grace):
            self.assertEqual(Stop.objects.count(), 1)

    def test_a_stop_somebody_once_used_is_kept_out_of_use_and_an_unused_one_goes(self):
        self.ride(self.ada, self.market, day=base.STARTS)
        self.ride(self.ada, self.junction, credit=Choice(KEEP), charge=Choice(FULL))
        self.save_route([base.stop("New Gate", "06:40", "15:25")], self.kuto)
        with connected_to(self.stmarys):
            self.assertEqual({(s.name, s.in_use) for s in Stop.objects.filter(route=self.kuto)},
                             {("Kuto Market", False), ("New Gate", True)})
        self.assertEqual(self.on(self.bus2, "morning", base.STARTS), [("Kuto Market", ["Ada Obi"]), ("New Gate", [])])
        self.assertEqual(self.on(self.their_bus, "morning", school=self.grace), [("Their Gate", [])])

    def test_what_is_refused_says_why(self):
        one = [base.stop("One", "06:00", "15:00")]
        for more, said in (
            ({"stops": []}, "at least one stop"), ({"stops": one * 2}, "Two stops are called One"),
            ({"name": "panseke ROUTE"}, "already has that name"), ({"bus_id": 999_999}, "Choose a bus"),
            ({"one_way_kobo": 0}, "above zero"), ({"name": " "}, "Type the route's name"),
            ({"stops": [base.stop("One", "06:00", "15:00", id=self.junction.pk)]}, "not on this route"),
        ):
            with self.subTest(more=more), self.assertRaisesMessage(TransportError, said):
                self.save_route(**{"stops": one, **more})
        # Grace may use the same name: it is another school's.
        with connected_to(self.grace):
            fleet.save_route_as(self.their_bursar, self.grace, name="New route", bus_id=self.their_bus.pk,
                                one_way_kobo=1, both_ways_kobo=1, stops=one)
        with connected_to(self.stmarys):
            self.assertEqual(Route.objects.count(), 2)

    def test_a_bus_takes_a_member_of_staff_here_and_nobody_elses(self):
        def save(school, by, **more):
            with connected_to(school):
                return fleet.save_bus_as(by, school, **{"name": "Bus 7", "plate_number": "K 7", "seats": 7, **more})

        for who in (self.ada.pk, self.their_attendant.membership_id_at(self.grace, "teacher")):
            with self.assertRaisesMessage(TransportError, "member of staff"):
                save(self.stmarys, self.bursar, attendant_id=who)
        for more in ({"seats": 0}, {"seats": 101}, {"plate_number": ""}, {"driver_phone": "call me"}, {"name": "BUS 1"}):
            with self.subTest(more=more), self.assertRaises(TransportError):
                save(self.stmarys, self.bursar, **more)
        self.assertEqual(save(self.grace, self.their_bursar).name, "Bus 7")
        with self.assertRaisesMessage(TransportError, "Routes still use this bus"), connected_to(self.stmarys):
            fleet.save_bus_as(self.bursar, self.stmarys, self.bus1.pk, name="Bus 1", plate_number="ABC 123 XY", seats=3, in_use=False)

    def test_nothing_about_the_driver_but_a_name_and_a_number_is_kept(self):
        from transport.models import Bus

        self.assertEqual({f.name for f in Bus._meta.get_fields() if "driver" in f.name}, {"driver_name", "driver_phone"})
        for school in (self.stmarys, self.grace):
            with connected_to(school):
                trail = " ".join(str((c.before, c.after)) for c in Change.objects.filter(kind="transport-bus"))
                self.assertNotIn("+234803", trail)
                self.assertTrue(trail)

    def test_the_times_are_the_direction_s_own(self):
        with connected_to(self.stmarys):
            self.assertEqual((self.junction.at("morning"), self.junction.at("afternoon")), (time(6, 30), time(15, 40)))
        with connected_to(self.grace):
            self.assertEqual(self.their_stop.at("morning"), time(6, 10))
