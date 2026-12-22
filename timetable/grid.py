"""A week laid out: periods down, days across. The screen and the printed sheet share it.

Days need not have the same bell. Rows line up by period number, and a break sits in the
row after the period it follows, so a Friday that ends early leaves blank cells at the
foot instead of pushing every row out of step. A row's time is the one most of its days
have; a day that differs carries its own.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field

from .models import SlotKind, Weekday


@dataclass
class Cell:
    weekday: int
    #: Does this day have this period, or this break?
    open: bool = False
    label: str = ""
    #: Set only when it is not the row's own time.
    time: str = ""
    lessons: list = field(default_factory=list)


@dataclass
class Row:
    kind: str
    number: int
    label: str
    time: str
    cells: list
    #: A break every day shares: drawn as one cell across the week.
    across: bool = False

    @property
    def is_period(self) -> bool:
        return self.kind == SlotKind.PERIOD


@dataclass
class Week:
    days: list
    rows: list


def _span(slot) -> str:
    return f"{slot['starts_at']} to {slot['ends_at']}"


def build(bell, lessons) -> Week:
    """`bell` is `bell.week_of()`'s shape; `lessons` are `services.View`s."""
    days = [d["weekday"] for d in bell if d["slots"]]
    at = {}
    for day in bell:
        after, seen = 0, 0
        for slot in day["slots"]:
            if slot["number"] is not None:
                after, seen = slot["number"], 0
                at[((after, 0), day["weekday"])] = slot
            else:
                seen += 1
                at[((after, seen), day["weekday"])] = slot
    held = defaultdict(list)
    for lesson in lessons:
        for number in range(lesson.first_period, lesson.last_period + 1):
            held[(number, lesson.weekday)].append(lesson)

    rows = []
    for key in sorted({key for key, _ in at}):
        slots = {day: at[(key, day)] for day in days if (key, day) in at}
        time = Counter(_span(s) for s in slots.values()).most_common(1)[0][0]
        label = Counter(s["label"] for s in slots.values()).most_common(1)[0][0]
        is_period = key[1] == 0
        cells = [
            Cell(
                weekday=day, open=day in slots, label=slots[day]["label"] if day in slots else "",
                time=_span(slots[day]) if day in slots and _span(slots[day]) != time else "",
                lessons=held.get((key[0], day), []) if is_period else [],
            )
            for day in days
        ]
        first = next(iter(slots.values()))
        rows.append(Row(
            kind=first["kind"], number=key[0] if is_period else None, label=label, time=time, cells=cells,
            across=not is_period and all(c.open and not c.time and c.label == label for c in cells),
        ))
    return Week(days=[(day, Weekday(day).label) for day in days], rows=rows)


__all__ = ["Cell", "Row", "Week", "build"]
