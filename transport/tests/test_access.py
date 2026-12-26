"""Who sees what in school transport, asked of the real routes. Two schools in every test."""

import uuid
from datetime import timedelta
from unittest import mock

from accounts.models import Membership, MembershipStatus, Role
from audit.models import Change
from schools.models import School
from schools.tests.tenants import connected_to
from transport import fleet, places
from transport.models import Boarding, Rider
from transport.places import FULL, KEEP, Choice

from . import base

N, TODAY = base.N, base.TODAY


class WhoSeesWhatTests(base.TransportSetUp):
    def setUp(self):
        super().setUp()
        self.ride(self.ada, self.junction)
        self.ride(self.bola, self.ilewo, afternoon=False)
        self.ride(self.chidi, self.market)
        self.ride(self.ngozi, self.their_stop, school=self.grace)

    def office_routes(self):
        return ("", f"riders/?route_id={self.panseke.pk}", f"pupils/?class_id={self.jss2a}")

    def test_the_office_reads_everything_and_the_principal_everything_but_the_money(self):
        for user in (self.bursar, self.admin):
            with self.subTest(user=user.username):
                body = self.body("get", "", user)
                self.assertTrue(body["may_change"])
                self.assertEqual({(r["name"], r["one_way_kobo"], r["both_ways_kobo"]) for r in body["routes"]},
                                 {("Panseke route", 20_000 * N, 30_000 * N), ("Kuto route", 25_000 * N, 40_000 * N)})
        answer = self.ask("get", "", self.principal)
        body = answer.json()
        self.assertFalse(body["may_change"])
        self.assertEqual([(r["one_way_kobo"], r["both_ways_kobo"]) for r in body["routes"]], [(None, None)] * 2)
        self.assertEqual((body["settings"], body["staff"]), (None, []))
        self.assertEqual([r["riders"] for r in body["routes"]], [1, 2])
        for path in self.office_routes()[1:]:
            self.assertNotIn("kobo", self.ask("get", path, self.principal).content.decode())

    def test_the_principal_writes_nothing_and_is_told_why(self):
        for path, payload in self.writes():
            with self.subTest(path=path):
                body = self.body("post", path, self.principal, payload, status=403)
                self.assertEqual(body["detail"], "Routes, buses and riders are changed by the bursar or an administrator.")
        self.assertEqual(self.owes(self.ada), 30_000)
        self.assertEqual(self.owes(self.ngozi, self.grace), 70_000)

    def writes(self):
        rider = self.places_of(self.ada)[0]
        stops = [{"name": "One", "morning_at": "06:00", "afternoon_at": "15:00"}]
        move = self.form(self.ada, self.market, credit={"kind": "keep"}, charge={"kind": "full"}, saw_total_kobo=70_000 * N)
        return (
            ("preview/", {"student_id": self.ada.pk, "day": TODAY.isoformat()}),
            ("riders/", move),
            (f"riders/{rider.pk}/end/", {"day": TODAY.isoformat(), "form_key": str(uuid.uuid4()),
                                          "saw_total_kobo": 30_000 * N, "credit": {"kind": "keep"}}),
            ("buses/", {"name": "Bus 9", "plate_number": "ZZ 9", "seats": 9}),
            (f"buses/{self.bus1.pk}/", {"name": "Bus 9", "plate_number": "ZZ 9", "seats": 9}),
            ("routes/", {"name": "R9", "bus_id": self.bus1.pk, "one_way": "1", "both_ways": "2", "stops": stops}),
            (f"routes/{self.panseke.pk}/", {"name": "R9", "bus_id": self.bus1.pk, "one_way": "1", "both_ways": "2", "stops": stops}),
            ("settings/", {"boarding_check": True, "contact_number": "", "show_driver_to_parents": True}),
        )

    def test_everybody_else_gets_one_flat_404_on_every_office_route(self):
        # Somebody with nothing at this school is stopped before any route, by `accounts.middleware`.
        outsiders = [(user, 404) for user in (self.vice, self.teacher, self.attendant, self.ada_mother, self.ada.user)]
        for user, status in (*outsiders, (self.their_bursar, 403)):
            for path in self.office_routes():
                with self.subTest(user=user.username, path=path):
                    self.assertEqual(self.ask("get", path, user).status_code, status)
            for path, payload in self.writes():
                with self.subTest(user=user.username, path=path):
                    self.assertEqual(self.ask("post", path, user, payload).status_code, status)
        self.assertEqual(self.ask("get", "", None).status_code, 401)
        self.assertEqual(self.ask("get", "", self.bursar, host=base.PORTAL).status_code, 404)
        self.assertEqual((self.owes(self.ada), self.owes(self.ngozi, self.grace)), (30_000, 70_000))

    def test_a_bursar_writes_each_of_them(self):
        """The control for the refusals above: the same bodies, from somebody who may."""
        for path, payload in (self.writes()[1], *self.writes()[3:]):
            with self.subTest(path=path):
                if path == f"buses/{self.bus1.pk}/":
                    payload = {**payload, "name": "Bus 10", "plate_number": "ZZ 10"}
                if path == f"routes/{self.panseke.pk}/":
                    payload = {**payload, "name": "R10", "stops": [
                        {"id": s.pk, "name": s.name, "morning_at": "06:30", "afternoon_at": "15:30"}
                        for s in (self.junction, self.ilewo)
                    ]}
                self.body("post", path, self.bursar, payload)
        self.assertEqual((self.owes(self.ada), self.owes(self.ngozi, self.grace)), (70_000, 70_000))

    def test_another_school_is_never_visible(self):
        ours = self.ask("get", "", self.bursar).content.decode()
        theirs = self.ask("get", "", self.their_bursar, school=self.grace).content.decode()
        self.assertNotIn("Their Gate", ours)
        self.assertNotIn("GRC 100", ours)
        for name in ("Kuto", "Junction", "ABC 123", "08031110001"):
            self.assertNotIn(name, theirs)
        # St Mary's ids, asked of Grace by Grace's own bursar.
        riders = self.body("get", f"riders/?route_id={self.kuto.pk}", self.their_bursar, school=self.grace)
        self.assertEqual(riders["riders"], [])
        self.assertEqual(
            self.ask("get", f"lists/{self.bus2.pk}/morning/", self.their_bursar, school=self.grace).status_code, 404
        )
        found = self.body("get", f"lists/{self.their_bus.pk}/morning/", self.their_bursar, school=self.grace)
        self.assertEqual([r["student"] for s in found["routes"][0]["stops"] for r in s["riders"]], ["Ngozi Ade"])

    def test_the_section_switcher_narrows_who_is_shown_and_never_the_count(self):
        from academics.models import ClassGroup, SectionChoice

        School.objects.filter(pk=self.stmarys.pk).update(sections=["primary", "junior"])
        with connected_to(self.stmarys):
            ClassGroup.objects.filter(pk=self.jss2b).update(section="primary", level=-47)
            SectionChoice.objects.create(user_id=self.bursar.pk, choice="primary")
        body = self.body("get", "", self.bursar)
        self.assertEqual([c["name"] for c in body["classes"]], ["JSS 2B"])
        self.assertEqual({r["name"]: r["riders"] for r in body["routes"]}, {"Kuto route": 1, "Panseke route": 2})
        riders = self.body("get", f"riders/?route_id={self.panseke.pk}", self.bursar)
        self.assertEqual((riders["riders"], riders["elsewhere"]), ([], 2))
        found = self.body("get", f"lists/{self.bus1.pk}/morning/", self.bursar)
        self.assertEqual(found["count"], 2)
        theirs = self.body("get", f"riders/?route_id={self.their_route.pk}", self.their_bursar, school=self.grace)
        self.assertEqual(len(theirs["riders"]), 1)


class TheAttendantTests(base.TransportSetUp):
    def setUp(self):
        super().setUp()
        self.ride(self.ada, self.junction)
        self.ride(self.chidi, self.market)
        self.ride(self.ngozi, self.their_stop, school=self.grace)

    def buses(self, user, school=None):
        return [b["name"] for b in self.body("get", "bus/", user, school=school)["buses"]]

    def test_sees_only_their_own_buss_list_and_boarding(self):
        with connected_to(self.stmarys):
            fleet.save_settings_as(self.bursar, self.stmarys, boarding_check=True, contact_number="", show_driver_to_parents=False)
        self.assertEqual(self.buses(self.attendant), ["Bus 1"])
        self.assertEqual(self.buses(self.other_attendant), ["Bus 2"])
        self.assertEqual(self.buses(self.their_attendant, self.grace), ["Bus 1"])
        ticks = {"key": str(uuid.uuid4()), "day": TODAY.isoformat(), "direction": "morning",
                 "ticks": [{"student_membership_id": self.chidi.pk, "boarded": True}]}
        for method, path, payload in (
            ("get", f"bus/{self.bus2.pk}/", None), ("get", f"lists/{self.bus2.pk}/morning/", None),
            ("post", f"lists/{self.bus2.pk}/morning/print/", {}), ("post", f"bus/{self.bus2.pk}/boarding/", ticks),
        ):
            with self.subTest(path=path):
                self.assertEqual(self.ask(method, path, self.attendant, payload).status_code, 404)
                self.assertEqual(self.ask(method, path.replace(f"/{self.bus2.pk}/", f"/{self.their_bus.pk + 9000}/"),
                                          self.attendant, payload).status_code, 404)
        with connected_to(self.stmarys):
            self.assertFalse(Boarding.objects.exists())
        mine = self.body("get", f"bus/{self.bus1.pk}/", self.attendant)
        self.assertTrue(mine["may_tick"])
        self.assertIn("Ada Obi", str(mine))
        self.assertNotIn("Chidi", str(mine))
        self.assertNotIn("kobo", str(mine))

    def test_stops_seeing_it_when_another_is_named_or_their_login_is_suspended(self):
        theirs = self.their_attendant.membership_id_at(self.grace, Role.TEACHER)
        Membership.objects.filter(pk=theirs).update(status=MembershipStatus.SUSPENDED)
        # A suspended login has nothing at Grace, so the platform stops it first.
        self.assertEqual(self.ask("get", "bus/", self.their_attendant, school=self.grace).status_code, 403)
        self.assertEqual(self.buses(self.attendant), ["Bus 1"])
        with connected_to(self.stmarys):
            fleet.save_bus_as(self.bursar, self.stmarys, self.bus1.pk, name="Bus 1", plate_number="ABC 123 XY", seats=3)
        for path in ("bus/", f"bus/{self.bus1.pk}/", f"lists/{self.bus1.pk}/morning/"):
            self.assertEqual(self.ask("get", path, self.attendant).status_code, 404)

    def test_somebody_with_no_bus_gets_the_404_and_the_principal_reads_without_ticking(self):
        for user, school in ((self.teacher, self.stmarys), (self.ada_mother, self.stmarys), (self.their_teacher, self.grace)):
            self.assertEqual(self.ask("get", "bus/", user, school=school).status_code, 404)
        self.assertEqual(self.buses(self.principal), ["Bus 1", "Bus 2"])
        self.assertFalse(self.body("get", f"bus/{self.bus1.pk}/", self.principal)["may_tick"])

    def test_the_menu_takes_them_to_their_bus_and_nobody_else_there(self):
        def links(user, school):
            self.as_(user)
            page = self.client.get("/transport/bus/", HTTP_HOST=self.host(school)).content.decode()
            return [href for href in ("/transport/", "/transport/bus/") if f'<a href="{href}"' in page]

        self.assertEqual(links(self.attendant, self.stmarys), ["/transport/bus/"])
        self.assertEqual(links(self.their_attendant, self.grace), ["/transport/bus/"])
        self.assertEqual(links(self.teacher, self.stmarys), [])
        self.assertEqual(links(self.vice, self.stmarys), [])
        for user in (self.bursar, self.admin, self.principal):
            self.assertEqual(links(user, self.stmarys), ["/transport/"])


class AParentTests(base.TransportSetUp):
    def setUp(self):
        super().setUp()
        self.ride(self.ada, self.junction)
        self.ride(self.bola, self.ilewo, morning=False)
        self.ride(self.ngozi, self.their_stop, school=self.grace)

    def settings(self, school, by, **more):
        with connected_to(school):
            fleet.save_settings_as(by, school, **{
                "boarding_check": False, "contact_number": "", "show_driver_to_parents": False, **more})

    def test_sees_their_own_childs_route_and_nobody_elses(self):
        self.settings(self.stmarys, self.bursar, contact_number="0803 555 0000")
        body = self.body("get", "family/", self.ada_mother)
        self.assertEqual(body, {
            "contact_number": "+2348035550000",
            "children": [{"name": "Ada Obi", "class_name": "JSS 2A", "ride": {
                "route": "Panseke route", "stop": "Panseke Junction", "landmark": "beside the filling station",
                "morning": "6:30 AM", "afternoon": "3:40 PM", "bus": "Bus 1", "starts_on": TODAY.isoformat(),
                "driver_name": "", "driver_phone": "",
            }}],
        })
        ride = self.body("get", "family/", self.bola_father)["children"][0]["ride"]
        self.assertEqual((ride["stop"], ride["morning"], ride["afternoon"]), ("Oke Ilewo", "", "3:20 PM"))
        theirs = self.body("get", "family/", self.their_parent, school=self.grace)
        self.assertEqual([(c["name"], c["ride"]["stop"]) for c in theirs["children"]], [("Ngozi Ade", "Their Gate")])
        self.assertIsNone(self.body("get", "family/", self.chidi_mother)["children"][0]["ride"])

    def test_shown_before_the_first_day_and_in_the_holiday_until_the_next_term(self):
        """The place in the school's current term, though nobody rides that day; never one that ended."""
        with connected_to(self.stmarys):
            [bolas] = Rider.objects.filter(student_membership_id=self.bola.pk)
            places.end_as(self.bursar, self.stmarys, bolas.pk, day=TODAY, credit=Choice(KEEP), form_key=uuid.uuid4())
        for day in (base.STARTS - timedelta(days=3), base.ENDS + timedelta(days=5)):
            with self.subTest(day=day), mock.patch("django.utils.timezone.localdate", return_value=day):
                stops = [
                    self.body("get", "family/", user, school=school)["children"][0]["ride"]
                    for user, school in ((self.ada_mother, self.stmarys), (self.their_parent, self.grace), (self.bola_father, self.stmarys))
                ]
                self.assertEqual([ride and ride["stop"] for ride in stops], ["Panseke Junction", "Their Gate", None])

    def test_never_the_driver_until_the_school_switches_it_on(self):
        for user, school, by, driver in (
            (self.ada_mother, self.stmarys, self.bursar, ("Baba Sule", "+2348031110001")),
            (self.their_parent, self.grace, self.their_bursar, ("Oga Femi", "+2348039990001")),
        ):
            with self.subTest(school=school.name):
                before = self.ask("get", "family/", user, school=school).content.decode()
                for word in (*driver, driver[1][4:], "driver@", "musa"):
                    self.assertNotIn(word, before)
                self.settings(school, by, show_driver_to_parents=True)
                ride = self.body("get", "family/", user, school=school)["children"][0]["ride"]
                self.assertEqual((ride["driver_name"], ride["driver_phone"]), driver)
                self.settings(school, by)
                self.assertNotIn(driver[1], self.ask("get", "family/", user, school=school).content.decode())

    def test_nobody_without_a_child_here_gets_an_answer(self):
        for user, school, status in (
            (self.teacher, self.stmarys, 404), (self.bursar, self.stmarys, 404), (self.ada.user, self.stmarys, 404),
            # Nothing at that school at all: `accounts.middleware` stops them before any route.
            (self.their_parent, self.stmarys, 403), (self.ada_mother, self.grace, 403),
        ):
            with self.subTest(user=user.username, school=school.name):
                self.assertEqual(self.ask("get", "family/", user, school=school).status_code, status)

    def test_their_cards_page_links_here_only_when_a_child_rides(self):
        def linked(user, school):
            self.as_(user)
            answer = self.client.get("/api/results/cards/", HTTP_HOST=self.host(school))
            self.assertEqual(answer.status_code, 200, answer.content)
            return answer.json()["has_transport"]

        self.assertTrue(linked(self.ada_mother, self.stmarys))
        self.assertFalse(linked(self.chidi_mother, self.stmarys))
        self.assertTrue(linked(self.their_parent, self.grace))
        School.objects.filter(pk=self.grace.pk).update(transport_on=False)
        self.assertFalse(linked(self.their_parent, self.grace))
        self.assertTrue(linked(self.ada_mother, self.stmarys))


class TheSwitchTests(base.TransportSetUp):
    def flip(self, user, on, school=None):
        self.as_(user)
        return self.client.post("/setup/transport/", {"on": "1" if on else "0"}, HTTP_HOST=self.host(school or self.stmarys))

    def test_a_new_school_has_it_off(self):
        self.assertFalse(School._meta.get_field("transport_on").default)

    def test_off_answers_nobody_and_deletes_nothing(self):
        self.ride(self.ada, self.junction)
        self.ride(self.ngozi, self.their_stop, school=self.grace)
        self.assertEqual(self.flip(self.admin, False).status_code, 302)
        for user, paths in (
            (self.bursar, ("", "bus/", f"lists/{self.bus1.pk}/morning/", f"riders/?route_id={self.panseke.pk}")),
            (self.principal, ("", "bus/")), (self.attendant, ("bus/", f"bus/{self.bus1.pk}/")), (self.ada_mother, ("family/",)),
        ):
            for path in paths:
                with self.subTest(user=user.username, path=path):
                    self.assertEqual(self.ask("get", path, user).status_code, 404)
        for user in (self.bursar, self.attendant):
            self.as_(user)
            page = self.client.get("/transport/", HTTP_HOST=base.HOST).content.decode()
            self.assertNotIn('<a href="/transport/', page)
        # Grace never switched it off.
        self.body("get", "", self.their_bursar, school=self.grace)
        self.assertEqual(self.owes(self.ada), 30_000)
        self.flip(self.admin, True)
        self.assertEqual(self.body("get", f"riders/?route_id={self.panseke.pk}", self.bursar)["riders"][0]["student"], "Ada Obi")

    def test_only_an_administrator_switches_it_and_each_switch_is_recorded(self):
        for user in (self.principal, self.bursar, self.teacher, self.ada_mother, self.their_admin):
            with self.subTest(user=user.username):
                self.assertEqual(self.flip(user, False).status_code, 403)
        self.stmarys.refresh_from_db()
        self.assertTrue(self.stmarys.transport_on)
        self.flip(self.admin, False)
        self.flip(self.admin, False)
        with connected_to(self.stmarys):
            rows = list(Change.objects.filter(kind="transport").values_list("action", "by_id"))
        self.assertEqual(rows, [("switched-off", self.admin.pk)])
        with connected_to(self.grace):
            self.assertFalse(Change.objects.filter(kind="transport").exists())
        self.grace.refresh_from_db()
        self.assertTrue(self.grace.transport_on)


class ThePagesMoneyTests(base.TransportSetUp):
    """The form's figures through the routes a browser uses."""

    def test_the_form_shows_the_total_saves_it_and_refuses_a_stale_one(self):
        self.ride(self.ada, self.junction, day=base.STARTS)
        self.ride(self.ngozi, self.their_stop, school=self.grace)
        ask = {"student_id": self.ada.pk, "stop_id": self.market.pk, "morning": True, "afternoon": True, "day": TODAY.isoformat()}
        shown = self.body("post", "preview/", self.bursar, ask)
        self.assertEqual(
            (shown["act"], shown["balance_kobo"], shown["credit_suggested_kobo"], shown["charge_suggested_kobo"],
             shown["fee_kobo"], shown["weeks_left"], shown["weeks_total"]),
            ("move", 30_000 * N, 16_154 * N, 21_538 * N, 40_000 * N, 7, 13),
        )
        self.assertEqual(self.owes(self.ada), 30_000)
        total = 30_000 - 16_154 + 21_538
        choices = {"credit": {"kind": "suggested", "reason": "Moved house"}, "charge": {"kind": "suggested"}}
        stale = self.body("post", "riders/", self.bursar, self.form(self.ada, self.market, **choices, saw_total_kobo=1), status=409)
        self.assertIn("Nothing was saved", stale["detail"])
        self.assertEqual(self.owes(self.ada), 30_000)
        no_reason = {**choices, "credit": {"kind": "suggested"}}
        self.body("post", "riders/", self.bursar, self.form(self.ada, self.market, **no_reason, saw_total_kobo=total * N), status=422)
        self.assertEqual(self.owes(self.ada), 30_000)
        form = self.form(self.ada, self.market, **choices, saw_total_kobo=total * N)
        for _ in range(2):
            self.assertEqual(self.body("post", "riders/", self.bursar, form)["balance_kobo"], total * N)
        self.assertEqual(self.owes(self.ada), total)
        self.assertEqual(self.owes(self.ngozi, self.grace), 70_000)

    def test_an_amount_typed_wrong_is_a_sentence_and_nothing_written(self):
        rider = self.ride(self.ada, self.junction).rider
        self.ride(self.ngozi, self.their_stop, school=self.grace)
        for amount in ("abc", "12.345", "-5", "0", ""):
            with self.subTest(amount=amount):
                self.body("post", f"riders/{rider.pk}/end/", self.bursar, {
                    "day": TODAY.isoformat(), "form_key": str(uuid.uuid4()), "saw_total_kobo": 0,
                    "credit": {"kind": "amount", "amount": amount, "reason": "Typed"},
                }, status=422)
        self.assertEqual((self.owes(self.ada), self.owes(self.ngozi, self.grace)), (30_000, 70_000))

    def test_every_change_is_in_the_audit_trail_of_its_own_school(self):
        self.ride(self.ada, self.junction)
        self.ride(self.ada, self.ilewo)
        self.ride(self.ada, self.market, credit=Choice(KEEP), charge=Choice(FULL))
        self.ride(self.ngozi, self.their_stop, school=self.grace)
        with connected_to(self.stmarys):
            rows = list(Change.objects.filter(kind="transport-rider").order_by("pk").values_list("action", "item_name", "summary"))
            self.assertEqual(Rider.objects.count(), 2)
        self.assertEqual(rows, [
            ("assigned", "Ada Obi", "Ada Obi put on Panseke route, Panseke Junction, both ways."),
            ("stop-changed", "Ada Obi", "Ada Obi: stop on Panseke route changed from Panseke Junction to Oke Ilewo."),
            ("moved", "Ada Obi", "Ada Obi moved from Panseke route, Oke Ilewo, both ways to Kuto route, Kuto Market, both ways."),
        ])
        with connected_to(self.grace):
            self.assertEqual([c.item_name for c in Change.objects.filter(kind="transport-rider")], ["Ngozi Ade"])
