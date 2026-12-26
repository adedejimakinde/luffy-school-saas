"""How many ride each bus, each way, against its seats. A warning and never a refusal.

Counted over every route the bus serves this term, whatever section the reader is looking
at, because the bus is one bus. Pupils who have left the school are not counted.
"""

from dataclasses import dataclass

from accounts.models import Membership, Role

from .models import Direction, Rider


@dataclass(frozen=True)
class Load:
    seats: int
    morning: int = 0
    afternoon: int = 0

    def over(self, direction) -> int:
        """How many riders more than seats, in this direction. 0 when everybody fits."""
        return max(0, getattr(self, direction) - self.seats)

    @property
    def warning(self) -> str:
        """"Morning: 21 riders, 18 seats." for each direction that is over, or ""."""
        return " ".join(
            f"{way.label}: {getattr(self, way.value)} riders, {self.seats} seats."
            for way in Direction if self.over(way.value)
        )


def riding(school, term):
    """The current places of pupils still at the school."""
    if term is None:
        return Rider.objects.none()
    here = Rider.objects.filter(term=term, ended_on__isnull=True)
    live = Membership.objects.live().filter(
        school=school, role=Role.STUDENT, pk__in=list(here.values_list("student_membership_id", flat=True))
    )
    return here.filter(student_membership_id__in=list(live.values_list("pk", flat=True)))


def loads(school, term, buses) -> dict:
    """`{bus id: Load}` for these buses."""
    counts = {bus.pk: {"morning": 0, "afternoon": 0} for bus in buses}
    rows = riding(school, term).filter(stop__route__bus_id__in=list(counts)).values_list(
        "stop__route__bus_id", "morning", "afternoon"
    )
    for bus_id, morning, afternoon in rows:
        counts[bus_id]["morning"] += morning
        counts[bus_id]["afternoon"] += afternoon
    return {bus.pk: Load(seats=bus.seats, **counts[bus.pk]) for bus in buses}


__all__ = ["Load", "loads", "riding"]
