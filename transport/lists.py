"""The bus list: who rides one bus, one way, on one day, stop by stop.

The office, the principal, the attendant, the PDF and the boarding check all read this one
function, so no two of them can name different pupils. It is about the whole bus, so the
section somebody is looking at never narrows it.
"""

from dataclasses import dataclass, field
from datetime import date, time

from django.db.models import Q

from academics.models import ClassPlacement, Term
from accounts.models import Membership, Role
from money.debtors import guardians_of

from .models import Bus, Direction, Rider, Route


@dataclass(frozen=True)
class Line:
    student_membership_id: int
    student: str
    class_name: str
    guardian: str
    phone: str


@dataclass
class AtStop:
    name: str
    landmark: str
    at: time
    riders: list = field(default_factory=list)


@dataclass
class OnRoute:
    name: str
    stops: list = field(default_factory=list)


@dataclass
class BusList:
    bus: Bus
    direction: Direction
    day: date
    routes: list = field(default_factory=list)

    @property
    def lines(self) -> list:
        return [line for route in self.routes for stop in route.stops for line in stop.riders]

    @property
    def over(self) -> int:
        return max(0, len(self.lines) - self.bus.seats)

    def stop_of(self) -> dict:
        """`{pupil: stop name}`, for what the boarding check writes down."""
        return {
            line.student_membership_id: stop.name
            for route in self.routes for stop in route.stops for line in stop.riders
        }


def riding_on(term, day):
    """The places that ride on `day`: started, and not ended by it."""
    if term is None or not term.starts_on <= day <= term.ends_on:
        return Rider.objects.none()
    return Rider.objects.filter(term=term, starts_on__lte=day).filter(Q(ended_on__isnull=True) | Q(ended_on__gt=day))


def bus_list(school, bus, direction, day) -> BusList:
    """Every stop of every route this bus serves, in the order it reaches them that way."""
    direction = Direction(direction)
    term = Term.objects.filter(is_current=True).first()
    places = list(
        riding_on(term, day).filter(stop__route__bus=bus, **{direction.value: True}).select_related("stop")
    )
    pupils = {
        m.pk: m
        for m in Membership.objects.live().filter(
            school=school, role=Role.STUDENT, pk__in=[p.student_membership_id for p in places]
        ).select_related("user")
    }
    classes = dict(
        ClassPlacement.objects.filter(term=term, student_membership_id__in=list(pupils))
        .values_list("student_membership_id", "class_group__name")
    )
    guardians = guardians_of(school, list(pupils)) if pupils else {}
    at_stop = {}
    for place in places:
        pupil = pupils.get(place.student_membership_id)
        if pupil is None:
            continue
        guardian, phone = guardians.get(pupil.pk, ("", ""))
        at_stop.setdefault(place.stop_id, []).append(Line(
            student_membership_id=pupil.pk, student=pupil.name, class_name=classes.get(pupil.pk, ""),
            guardian=guardian, phone=phone,
        ))
    found = BusList(bus=bus, direction=direction, day=day)
    for route in Route.objects.filter(bus=bus).prefetch_related("stops"):
        stops = sorted(
            (s for s in route.stops.all() if (route.in_use and s.in_use) or s.pk in at_stop),
            key=lambda s: (s.at(direction), s.position if direction == Direction.MORNING else -s.position),
        )
        if stops:
            found.routes.append(OnRoute(name=route.name, stops=[
                AtStop(name=s.name, landmark=s.landmark, at=s.at(direction),
                       riders=sorted(at_stop.get(s.pk, ()), key=lambda line: line.student.casefold()))
                for s in stops
            ]))
    return found


__all__ = ["AtStop", "BusList", "Line", "OnRoute", "bus_list", "riding_on"]
