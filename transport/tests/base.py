"""Two schools, each with buses, routes, pupils, parents and an attendant: what every
transport test starts from. Imported as a module, never the class.

The people are the file share's (`fileshare.tests.base`): Ada and Bola in JSS 2A, Chidi in
JSS 2B, a parent for each, and Ngozi at Grace. The term here is thirteen weeks, 11 January to
9 April 2027, and today is Monday 22 February: six weeks gone and seven left, which is the
owner's own example of a move (`docs/transport.md`).

St Mary's:  Bus 1 (3 seats, Musa) on Panseke route, 20,000 one way and 30,000 both ways
            Bus 2 (2 seats, Bisi) on Kuto route, 25,000 one way and 40,000 both ways
Grace:      Bus 1 (5 seats, Musa of theirs) on Panseke route, 50,000 and 70,000

The two schools use the same names and different prices, so a query that crossed from one to
the other would show a wrong number, not only an extra row.
"""

import uuid
from datetime import date, time
from unittest import mock

from django.utils import timezone

from academics.models import Term
from accounts.models import Role
from fees.models import FeeLedgerEntry
from fileshare.tests import base as people
from schools.models import School
from schools.tests.tenants import connected_to
from transport import fleet, places
from transport.models import Rider

N = 100
STARTS, ENDS, TODAY = date(2027, 1, 11), date(2027, 4, 9), date(2027, 2, 22)

HOST, THEIR_HOST, PORTAL = people.HOST, people.THEIR_HOST, people.PORTAL


def stop(name, morning, afternoon, landmark="", id=None):
    return fleet.StopIn(name=name, landmark=landmark, morning_at=time.fromisoformat(morning),
                        afternoon_at=time.fromisoformat(afternoon), id=id)


class TransportSetUp(people.FileShareSetUp):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for school in (cls.stmarys, cls.grace):
            School.objects.filter(pk=school.pk).update(transport_on=True)
            school.refresh_from_db()
            with connected_to(school):
                Term.objects.update(starts_on=STARTS, ends_on=ENDS)
        cls.attendant = cls.staff("musa", Role.TEACHER)
        cls.other_attendant = cls.staff("bisi", Role.TEACHER)
        cls.their_attendant = cls.staff("musa", Role.TEACHER, cls.grace)
        cls.their_bursar = cls.staff("bursar", Role.BURSAR, cls.grace)
        cls.their_admin = cls.staff("admin", Role.ADMIN, cls.grace)
        with connected_to(cls.stmarys):
            cls.bus1 = cls._bus(cls.bursar, cls.stmarys, "Bus 1", "abc 123 xy", 3, cls.attendant, "Baba Sule", "08031110001")
            cls.bus2 = cls._bus(cls.bursar, cls.stmarys, "Bus 2", "ABC 456 XY", 2, cls.other_attendant, "Baba Tola", "08031110002")
            cls.panseke = fleet.save_route_as(
                cls.bursar, cls.stmarys, name="Panseke route", bus_id=cls.bus1.pk, one_way_kobo=20_000 * N,
                both_ways_kobo=30_000 * N, stops=[
                    stop("Panseke Junction", "06:30", "15:40", "beside the filling station"),
                    stop("Oke Ilewo", "06:45", "15:20"),
                ])
            cls.kuto = fleet.save_route_as(
                cls.bursar, cls.stmarys, name="Kuto route", bus_id=cls.bus2.pk, one_way_kobo=25_000 * N,
                both_ways_kobo=40_000 * N, stops=[stop("Kuto Market", "06:20", "15:50"), stop("Sapon", "06:50", "15:15")])
            cls.junction, cls.ilewo = cls.panseke.stops.all()
            cls.market, cls.sapon = cls.kuto.stops.all()
        with connected_to(cls.grace):
            cls.their_bus = cls._bus(cls.their_bursar, cls.grace, "Bus 1", "GRC 100 AA", 5, cls.their_attendant, "Oga Femi", "08039990001")
            cls.their_route = fleet.save_route_as(
                cls.their_bursar, cls.grace, name="Panseke route", bus_id=cls.their_bus.pk, one_way_kobo=50_000 * N,
                both_ways_kobo=70_000 * N, stops=[stop("Their Gate", "06:10", "15:55")])
            cls.their_stop = cls.their_route.stops.get()

    @staticmethod
    def _bus(actor, school, name, plate, seats, attendant, driver, phone):
        return fleet.save_bus_as(
            actor, school, name=name, plate_number=plate, seats=seats, driver_name=driver, driver_phone=phone,
            attendant_id=attendant.membership_id_at(school, Role.TEACHER),
        )

    def setUp(self):
        super().setUp()
        clock = mock.patch("django.utils.timezone.localdate", side_effect=self._localdate)
        clock.start()
        self.addCleanup(clock.stop)

    @staticmethod
    def _localdate(value=None, timezone_=None):
        return TODAY if value is None else timezone.localtime(value).date()

    # -- riding ------------------------------------------------------------------------------

    def ride(self, child, stop, *, morning=True, afternoon=True, day=TODAY, school=None, by=None, key=None, **more):
        """Put a child on a route through the service. Returns the `Saved`."""
        school = school or self.stmarys
        with connected_to(school):
            return places.assign_as(
                by or (self.bursar if school == self.stmarys else self.their_bursar), school, child.pk,
                stop_id=stop.pk, morning=morning, afternoon=afternoon, day=day, form_key=key or uuid.uuid4(), **more,
            )

    def lines(self, child, school=None):
        """Every ledger line of a child, `(kind, naira, narration)`, oldest first."""
        with connected_to(school or self.stmarys):
            return [
                (e.kind, e.amount_kobo / N, e.narration)
                for e in FeeLedgerEntry.objects.for_student(child.pk).order_by("pk")
            ]

    def owes(self, child, school=None):
        with connected_to(school or self.stmarys):
            return FeeLedgerEntry.objects.for_student(child.pk).balance() / N

    def places_of(self, child, school=None):
        with connected_to(school or self.stmarys):
            return list(Rider.objects.filter(student_membership_id=child.pk).select_related("stop__route").order_by("pk"))

    # -- asking --------------------------------------------------------------------------------

    def ask(self, method, path, user, payload=None, *, school=None, host=None):
        self.as_(user)
        options = {"HTTP_HOST": host or self.host(school or self.stmarys)}
        if payload is not None:
            options.update(data=payload, content_type="application/json")
        return getattr(self.client, method)(f"/api/transport/{path}", **options)

    def body(self, method, path, user, payload=None, status=200, **where):
        answer = self.ask(method, path, user, payload, **where)
        self.assertEqual(answer.status_code, status, answer.content)
        return answer.json()

    def form(self, child, stop, **more):
        """What the page posts to put a child on a route."""
        return {
            "student_id": child.pk, "stop_id": stop.pk, "morning": True, "afternoon": True, "day": TODAY.isoformat(),
            "form_key": str(uuid.uuid4()), "saw_total_kobo": 0, **more,
        }
