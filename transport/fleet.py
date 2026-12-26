"""The school's buses, routes, stops and transport settings, and the switch.

Every change is a row in the audit trail, written in the change's own transaction. Nothing
that has had a rider is deleted: it is taken out of use, and an old list still names it.
"""

from dataclasses import dataclass
from datetime import time
from typing import Optional

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from academics.models import Term
from accounts.identifiers import normalize_phone
from accounts.models import STAFF_ROLES, Membership
from audit import log
from schools.models import School

from . import access, seats
from .models import Bus, Rider, Route, Stop, TransportSettings
from .refusals import NotAllowed, TransportError

MOST_STOPS = 40
MOST_SEATS = 100
#: The most a route may charge for a term: ten million naira, so that a slip of the finger is seen.
MOST_FEE_KOBO = 1_000_000_000

_TAKEN = {
    "one_bus_of_each_name": "Another bus already has that name.",
    "one_bus_of_each_plate": "Another bus already has that plate number.",
    "one_route_of_each_name": "Another route already has that name.",
}


def _writer(actor, school):
    if not access.may_change(actor, school):
        raise NotAllowed(access.MAY_NOT_CHANGE)


def _line(value, what, most, required=True) -> str:
    value = " ".join((value or "").split())
    if required and not value:
        raise TransportError(f"Type {what}.")
    if len(value) > most:
        raise TransportError(f"Keep {what} under {most} characters.")
    return value


def _phone(value) -> str:
    value = " ".join((value or "").split())
    if not value:
        return ""
    try:
        return normalize_phone(value)
    except ValidationError:
        raise TransportError("That is not a phone number we can use. Type it like 0803 123 4567.") from None


def _save(row):
    """Save, or say in words which name is already taken."""
    try:
        with transaction.atomic():
            row.save()
    except IntegrityError as exc:
        name = getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None)
        if name not in _TAKEN:
            raise
        raise TransportError(_TAKEN[name]) from None


def _facts(row, *names) -> dict:
    return {name: getattr(row, name) for name in names}


# -- the switch and the settings -------------------------------------------------------------


@transaction.atomic
def switch_as(actor, school, on: bool) -> bool:
    """Transport on or off for the whole school. The administrator's alone. Deletes nothing."""
    if not access.may_switch(actor, school):
        raise NotAllowed("School transport is switched on and off by an administrator.")
    row = School.objects.select_for_update().get(pk=school.pk)
    if row.transport_on == on:
        return False
    School.objects.filter(pk=school.pk).update(transport_on=on)
    school.transport_on = on
    log.record(actor, school, action="switched-on" if on else "switched-off", kind="transport",
               item_name="School transport", summary=f"School transport switched {'on' if on else 'off'}.",
               before={"on": not on}, after={"on": on})
    return True


def settings_here() -> TransportSettings:
    return TransportSettings.objects.filter(pk=1).first() or TransportSettings(pk=1)


@transaction.atomic
def save_settings_as(actor, school, *, boarding_check, contact_number, show_driver_to_parents) -> TransportSettings:
    _writer(actor, school)
    TransportSettings.objects.get_or_create(pk=1)
    row = TransportSettings.objects.select_for_update().get(pk=1)
    names = ("boarding_check", "contact_number", "show_driver_to_parents")
    before = _facts(row, *names)
    row.boarding_check = boarding_check
    row.contact_number = _phone(contact_number)
    row.show_driver_to_parents = show_driver_to_parents
    after = _facts(row, *names)
    if after != before:
        row.save()
        log.record(actor, school, action="changed", kind="transport-settings", item_name="Transport settings",
                   summary="Transport settings changed.", before=before, after=after)
    return row


# -- buses ---------------------------------------------------------------------------------------


def staff_to_name(school) -> list:
    """`[(membership, name)]`: staff who can sign in here, one line a person."""
    rows = (
        Membership.objects.with_access().filter(school=school, role__in=STAFF_ROLES)
        .select_related("user").order_by("user__full_name", "pk")
    )
    out, seen = [], set()
    for row in rows:
        if row.user_id not in seen:
            seen.add(row.user_id)
            out.append((row.pk, row.name))
    return out


_BUS = ("name", "plate_number", "seats", "driver_name", "driver_phone", "attendant_membership_id", "in_use")


@transaction.atomic
def save_bus_as(actor, school, bus_id=None, *, name, plate_number, seats, driver_name="", driver_phone="",
                attendant_id=None, in_use=True) -> Bus:
    _writer(actor, school)
    bus = Bus.objects.select_for_update().filter(pk=bus_id).first() if bus_id else Bus()
    if bus is None:
        raise TransportError("That bus is not here.")
    before = _facts(bus, *_BUS) if bus_id else None
    if not isinstance(seats, int) or not 1 <= seats <= MOST_SEATS:
        raise TransportError(f"Seats must be a whole number from 1 to {MOST_SEATS}.")
    if attendant_id is not None and attendant_id != bus.attendant_membership_id:
        if not Membership.objects.with_access().filter(
            pk=attendant_id, school=school, role__in=STAFF_ROLES
        ).exists():
            raise TransportError("The attendant must be a member of staff who can sign in here.")
    if not in_use and bus_id and Route.objects.filter(bus=bus, in_use=True).exists():
        raise TransportError("Routes still use this bus. Give them another bus first.")
    bus.name = _line(name, "the bus's name", 60)
    bus.plate_number = _line(plate_number, "the plate number", 20).upper()
    bus.seats = seats
    bus.driver_name = _line(driver_name, "the driver's name", 120, required=False)
    bus.driver_phone = _phone(driver_phone)
    bus.attendant_membership_id = attendant_id
    bus.in_use = in_use
    after = _facts(bus, *_BUS)
    if after == before:
        return bus
    _save(bus)
    # The driver's own number is the school's to use, not the audit trail's to keep.
    for facts in (before, after):
        if facts is not None:
            facts["driver_phone"] = "set" if facts["driver_phone"] else ""
    log.record(actor, school, action="changed" if bus_id else "added", kind="transport-bus", item=bus,
               summary=f"Bus {bus.name} {'changed' if bus_id else 'added'}.", before=before, after=after)
    return bus


# -- routes and their stops ----------------------------------------------------------------------


@dataclass(frozen=True)
class StopIn:
    name: str
    landmark: str
    morning_at: time
    afternoon_at: time
    id: Optional[int] = None


def _route_facts(route) -> dict:
    return {
        "name": route.name, "bus_id": route.bus_id, "one_way_kobo": route.one_way_kobo,
        "both_ways_kobo": route.both_ways_kobo, "in_use": route.in_use,
        "stops": [
            {"name": s.name, "landmark": s.landmark, "morning_at": f"{s.morning_at:%H:%M}",
             "afternoon_at": f"{s.afternoon_at:%H:%M}"}
            for s in route.stops.filter(in_use=True)
        ],
    }


@transaction.atomic
def save_route_as(actor, school, route_id=None, *, name, bus_id, one_way_kobo, both_ways_kobo, stops,
                  in_use=True) -> Route:
    """Add a route, or change one, with its stops in the order given.

    A new fee is what the next pupil is charged. It changes no charge already on a bill.
    """
    _writer(actor, school)
    route = Route.objects.select_for_update().filter(pk=route_id).first() if route_id else Route()
    if route is None:
        raise TransportError("That route is not here.")
    before = _route_facts(route) if route_id else None
    bus = Bus.objects.filter(pk=bus_id).first()
    if bus is None or not (bus.in_use or not in_use):
        raise TransportError("Choose a bus that is in use.")
    for kobo in (one_way_kobo, both_ways_kobo):
        if not 0 < kobo <= MOST_FEE_KOBO:
            raise TransportError("Each fee must be above zero and not more than \u20a610,000,000.")
    riding = seats.riding(school, Term.objects.filter(is_current=True).first()) if route_id else Rider.objects.none()
    if not in_use and riding.filter(stop__route=route).exists():
        raise TransportError("Pupils still ride this route. Move them or take them off first.")
    route.name = _line(name, "the route's name", 60)
    route.bus, route.one_way_kobo, route.both_ways_kobo, route.in_use = bus, one_way_kobo, both_ways_kobo, in_use
    _save(route)
    _save_stops(route, stops, riding)
    after = _route_facts(route)
    if after != before:
        log.record(actor, school, action="changed" if route_id else "added", kind="transport-route", item=route,
                   summary=f"Route {route.name} {'changed' if route_id else 'added'}.", before=before, after=after)
    return route


def _save_stops(route, wanted, riding):
    if not wanted:
        raise TransportError("A route needs at least one stop.")
    if len(wanted) > MOST_STOPS:
        raise TransportError(f"A route can have up to {MOST_STOPS} stops.")
    here = {stop.pk: stop for stop in route.stops.filter(in_use=True)}
    kept, names = set(), set()
    for position, one in enumerate(wanted, start=1):
        stop = here.get(one.id) if one.id else Stop(route=route)
        if stop is None or (stop.pk and stop.pk in kept):
            raise TransportError("One of these stops is not on this route. Reload the page and try again.")
        stop.name = _line(one.name, "each stop's name", 80)
        if stop.name.lower() in names:
            raise TransportError(f"Two stops are called {stop.name}. Give each its own name.")
        names.add(stop.name.lower())
        stop.landmark = _line(one.landmark, "the landmark", 120, required=False)
        stop.morning_at, stop.afternoon_at, stop.position = one.morning_at, one.afternoon_at, position
        stop.save()
        kept.add(stop.pk)
    for pk, stop in here.items():
        if pk in kept:
            continue
        if riding.filter(stop=stop).exists():
            raise TransportError(f"Pupils still use {stop.name}. Move them to another stop first.")
        if stop.riders.exists():
            stop.in_use = False
            stop.save(update_fields=["in_use"])
        else:
            stop.delete()


__all__ = [
    "MOST_FEE_KOBO", "MOST_SEATS", "MOST_STOPS", "StopIn", "save_bus_as", "save_route_as", "save_settings_as",
    "settings_here", "staff_to_name", "switch_as",
]
