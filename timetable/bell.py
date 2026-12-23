"""The bell schedule: a term's five days, each with its own periods and breaks.

Saving replaces the week. A lesson names its period by number, so moving a bell drops
nothing. What does drop a lesson is its period going, or a break landing in the middle
of its double. `change()` refuses with the list of those, having changed nothing, until
it is asked again with the same list confirmed. `docs/timetable.md`, "The bell schedule".
"""

import re
from dataclasses import dataclass
from datetime import time

from .models import BellSlot, Lesson, SlotKind, Weekday
from .services import NotUsable, TimetableError, editing, remove_lessons, runs_on

MOST_SLOTS = 20

_NUMBERED = re.compile(r"^period\s+\d+$", re.I)


@dataclass(frozen=True)
class Slot:
    kind: str
    starts_at: time
    ends_at: time
    label: str = ""


class WouldDrop(TimetableError):
    """The new schedule has no place for some lessons. Nothing was changed."""

    def __init__(self, lessons):
        self.lessons = lessons
        count = len(lessons)
        super().__init__(
            f"This schedule has no place for {count} {'lesson' if count == 1 else 'lessons'} already in the "
            "draft. Nothing has been changed. Save again to drop them."
        )


def _t(text) -> time:
    return time.fromisoformat(text)


def default_day() -> list:
    """Eight periods of 40 minutes, an assembly, and breaks after periods 3 and 6."""
    period, short, long_ = SlotKind.PERIOD.value, SlotKind.SHORT_BREAK.value, SlotKind.LONG_BREAK.value
    return [
        Slot(SlotKind.ASSEMBLY.value, _t("07:40"), _t("08:00"), "Assembly"),
        Slot(period, _t("08:00"), _t("08:40")),
        Slot(period, _t("08:40"), _t("09:20")),
        Slot(period, _t("09:20"), _t("10:00")),
        Slot(short, _t("10:00"), _t("10:20"), "Short break"),
        Slot(period, _t("10:20"), _t("11:00")),
        Slot(period, _t("11:00"), _t("11:40")),
        Slot(period, _t("11:40"), _t("12:20")),
        Slot(long_, _t("12:20"), _t("13:00"), "Long break"),
        Slot(period, _t("13:00"), _t("13:40")),
        Slot(period, _t("13:40"), _t("14:20")),
    ]


def default_week() -> dict:
    return {day.value: default_day() for day in Weekday}


def _rows(term, days) -> list:
    """Unsaved `BellSlot`s for the week, numbered by the clock, or `NotUsable`."""
    if set(days) - set(Weekday.values):
        raise NotUsable("A bell schedule is for Monday to Friday.")
    rows = []
    for weekday in sorted(days):
        day, number, last = Weekday(weekday).label, 0, None
        if len(days[weekday]) > MOST_SLOTS:
            raise NotUsable(f"{day} has more than {MOST_SLOTS} periods and breaks.")
        for slot in sorted(days[weekday], key=lambda s: (s.starts_at, s.ends_at)):
            if slot.kind not in SlotKind.values:
                raise NotUsable("Choose a period, an assembly, a break, lunch or other.")
            if slot.ends_at <= slot.starts_at:
                raise NotUsable(f"On {day}, {slot.starts_at:%H:%M} to {slot.ends_at:%H:%M} ends before it starts.")
            if last is not None and slot.starts_at < last.ends_at:
                raise NotUsable(
                    f"On {day}, {last.starts_at:%H:%M} to {last.ends_at:%H:%M} and "
                    f"{slot.starts_at:%H:%M} to {slot.ends_at:%H:%M} overlap."
                )
            is_period = slot.kind == SlotKind.PERIOD
            number += is_period
            label = " ".join(slot.label.split())[:32]
            # "Period 4" typed or carried from another day is a number, and the number is the clock's.
            if is_period and (not label or _NUMBERED.match(label)):
                label = f"Period {number}"
            rows.append(BellSlot(
                term=term, weekday=weekday, kind=slot.kind, number=number if is_period else None,
                label=label or SlotKind(slot.kind).label, starts_at=slot.starts_at, ends_at=slot.ends_at,
            ))
            last = slot
    if not any(row.number for row in rows):
        raise NotUsable("A bell schedule needs at least one teaching period.")
    return rows


def _without_a_place(term, rows) -> list:
    week = runs_on(rows)
    lost = []
    for lesson in Lesson.objects.filter(term=term):
        numbers, follows = week.get(lesson.weekday, (set(), set()))
        if lesson.first_period not in numbers or (lesson.length == 2 and lesson.first_period not in follows):
            lost.append(lesson)
    return lost


def change(term, days, *, confirmed=()) -> int:
    """Replace the term's week. Returns how many lessons were dropped.

    `days` is `{weekday: [Slot]}`; a weekday left out has no school. `confirmed` is the
    lesson ids the person has been shown and agreed to lose: if what would go now is not
    exactly that, `WouldDrop` says so again and nothing is changed.
    """
    with editing(term):
        rows = _rows(term, days)
        lost = _without_a_place(term, rows)
        if {lesson.pk for lesson in lost} != set(confirmed) and lost:
            raise WouldDrop(lost)
        remove_lessons(term, lost)
        # The lessons' foreign keys onto these rows are checked at commit, so the week
        # can go and come back in one transaction.
        BellSlot.objects.filter(term=term).delete()
        BellSlot.objects.bulk_create(rows)
        return len(lost)


def as_json(slots) -> list:
    """`[{"weekday", "slots": [...]}]` for all five days: what the API sends and a version keeps."""
    days = {day: [] for day in Weekday.values}
    for slot in slots:
        days[slot.weekday].append({
            "kind": slot.kind, "number": slot.number, "label": slot.label,
            "starts_at": f"{slot.starts_at:%H:%M}", "ends_at": f"{slot.ends_at:%H:%M}",
        })
    return [{"weekday": day, "slots": row} for day, row in days.items()]


def default_json() -> list:
    """The default week in the same shape, for a term that has none yet."""
    return as_json(_rows(None, default_week()))


def week_of(term) -> list:
    return as_json(BellSlot.objects.filter(term=term).order_by("weekday", "starts_at"))


__all__ = ["Slot", "WouldDrop", "as_json", "change", "default_day", "default_json", "default_week", "week_of"]
