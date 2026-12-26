"""What a parent sees: their own children's route, and nobody else's.

The route, the stop, its times, the bus's name and the school's transport number. The
driver's name and number only while the school has switched that on. Never the attendant,
the plate, another pupil, or an amount, which is on the bill.
"""

from django.utils import timezone

from timetable.publish import children_of, current_term

from . import access
from .fleet import settings_here
from .lists import riding_on
from .models import Rider


def children_on_buses(actor, school) -> list:
    """`[(child, class group or None, Rider or None)]`, or [] for anybody with no child here.

    The place is the one they ride today; before term starts, or before their first day, the
    one that is coming.
    """
    if not access.is_on(school):
        return []
    children = children_of(actor, school)
    if not children:
        return []
    term, today = current_term(), timezone.localdate()
    mine = [child.pk for child, _group in children]
    coming = Rider.objects.filter(term=term, ended_on__isnull=True, starts_on__gt=today)
    if today > term.ends_on:
        coming = Rider.objects.none()
    places = {}
    for rows in (coming, riding_on(term, today)):
        for place in rows.filter(student_membership_id__in=mine).select_related("stop__route__bus"):
            places[place.student_membership_id] = place
    return [(child, group, places.get(child.pk)) for child, group in children]


def has_one(actor, school) -> bool:
    """Is there a child on a bus for this parent? Whether their page links here."""
    return any(place is not None for _child, _group, place in children_on_buses(actor, school))


def what_is_shown() -> dict:
    row = settings_here()
    return {"contact_number": row.contact_number, "driver": row.show_driver_to_parents}


__all__ = ["children_on_buses", "has_one", "what_is_shown"]
