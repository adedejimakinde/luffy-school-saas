"""The boarding check: who got on and who got off, from the attendant's phone.

`docs/transport.md`, "The boarding check". A tick has two values, so two people cannot leave
a conflict: whatever one of them changed is already so, or becomes so. Only the ticks they
changed are sent, and a send that arrives twice lands once (`sync.receipts`, in the route).
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from django.db import transaction
from django.utils import timezone

from attendance.models import AttendanceMark

from . import access
from .fleet import settings_here
from .lists import bus_list
from .models import Boarding, Bus
from .refusals import NotAllowed, TransportError

SWITCHED_OFF = "The boarding check is switched off at your school. The bursar can switch it on."
MAY_NOT_TICK = "Boarding is ticked by the bus's attendant, the bursar or an administrator."


@dataclass(frozen=True)
class Tick:
    student_membership_id: int
    #: None for the half that was not changed.
    boarded: Optional[bool] = None
    dropped: Optional[bool] = None
    #: When the phone was tapped, which may be hours before it is sent.
    at: Optional[datetime] = None


def ticks_on(day, direction, student_ids) -> dict:
    """`{pupil: Boarding}`."""
    rows = Boarding.objects.filter(day=day, direction=direction, student_membership_id__in=list(student_ids))
    return {row.student_membership_id: row for row in rows}


def registers_on(day, student_ids) -> dict:
    """`{pupil: "present" or "absent"}` from that day's registers. A pupil with none is not in it."""
    return dict(
        AttendanceMark.objects.filter(register__taken_on=day, student_membership_id__in=list(student_ids))
        .values_list("student_membership_id", "status")
    )


def _when(tick, day, now) -> datetime:
    """The phone's own time, where it is believable: that day, and not after now."""
    if tick.at is None or timezone.is_naive(tick.at):
        return now
    return tick.at if tick.at <= now and timezone.localtime(tick.at).date() == day else now


@transaction.atomic
def tick_as(actor, school, bus, direction, day, ticks) -> list:
    """Write these ticks. Returns the ids of pupils who are not on this list, untouched."""
    if not access.may_tick(actor, school, bus):
        raise NotAllowed(MAY_NOT_TICK)
    if not settings_here().boarding_check:
        raise TransportError(SWITCHED_OFF)
    if day > timezone.localdate():
        raise TransportError("That day has not come yet.")
    # One run's ticks, one at a time: two phones on one bus never both add a pupil's row.
    Bus.objects.select_for_update().get(pk=bus.pk)
    stops = bus_list(school, bus, direction, day).stop_of()
    rows = ticks_on(day, direction, [t.student_membership_id for t in ticks])
    now, not_on_it = timezone.now(), []
    for tick in ticks:
        sid = tick.student_membership_id
        if sid not in stops:
            not_on_it.append(sid)
            continue
        row = rows.get(sid)
        if row is None:
            row = rows[sid] = Boarding(student_membership_id=sid, day=day, direction=direction)
        row.bus, row.stop_name = bus, stops[sid]
        when = _when(tick, day, now)
        for half, value in (("boarded", tick.boarded), ("dropped", tick.dropped)):
            if value is None or value == (getattr(row, f"{half}_at") is not None):
                continue
            setattr(row, f"{half}_at", when if value else None)
            setattr(row, f"{half}_by_id", actor.pk if value else None)
        # Nobody gets off a bus they did not get on.
        if tick.boarded is False:
            row.dropped_at = row.dropped_by_id = None
        elif row.dropped_at is not None and row.boarded_at is None:
            row.boarded_at, row.boarded_by_id = row.dropped_at, row.dropped_by_id
        row.save()
    return not_on_it


__all__ = ["MAY_NOT_TICK", "SWITCHED_OFF", "Tick", "registers_on", "tick_as", "ticks_on"]
