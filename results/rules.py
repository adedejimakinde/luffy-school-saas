"""The bands and the tie rule a class's results are read by.

`docs/grades.md`, "Which rules a class is read by". A school may change its grade
bands and what follows a tie whenever it likes, and results that have been
approved must not move when it does. So there are two answers, and this module is
the one place that chooses between them:

- **the live settings** (`live()`): `GradeBand` and `ReportCardSettings.tie_rule`.
  A class that is not approved yet is read by these.
- **the copy on the sheet** (`ResultSheet.grade_bands`, `ResultSheet.tie_rule`):
  taken by the database when the sheet is approved, and kept from then on
  (migration `0044`). An approved or released class is read by this, for its
  broadsheets, its cards, their PDFs and any card reissued later.

Nothing that shows an approved or released class may ask `grades.scale()`.
"""

from dataclasses import dataclass
from decimal import Decimal

from .models import ReportCardSettings, ResultSheet, SheetState, TieRule

#: The states in which a sheet carries its own copy.
KEEPING_STATES = frozenset({SheetState.APPROVED.value, SheetState.RELEASED.value})


@dataclass(frozen=True)
class Band:
    """One band as a sheet kept it. The three fields of a `GradeBand` a reader uses."""

    minimum: Decimal
    letter: str
    remark: str


@dataclass(frozen=True)
class Rules:
    #: Highest first, as `grades.scale()` returns them.
    bands: tuple
    tie_rule: str


def live() -> Rules:
    """The school's settings as they are now."""
    from . import grades

    return Rules(bands=tuple(grades.scale()), tie_rule=tie_rule())


def tie_rule() -> str:
    """What follows a tie at this school now. Never writes on a read."""
    kept = ReportCardSettings.objects.filter(pk=1).values_list("tie_rule", flat=True).first()
    return kept or TieRule.FOLLOWS_ON.value


def of(sheet) -> Rules:
    """The rules this sheet's results are read by. `None` is a class never opened.

    A sheet read before it was approved, by a caller still holding that object, is
    not a stale answer: every caller here reads its sheet in the same request or
    under its lock.
    """
    if sheet is None or sheet.state not in KEEPING_STATES:
        return live()
    return Rules(
        bands=tuple(
            Band(Decimal(band["minimum"]), band["letter"], band["remark"]) for band in sheet.grade_bands
        ),
        tie_rule=sheet.tie_rule,
    )


def tie_rule_for(class_group, term) -> str:
    """The class's own tie rule, for a caller that has no sheet in hand: the copy an
    approved or released sheet keeps (blank on any other), else the school's setting."""
    kept = (
        ResultSheet.objects.filter(class_group=class_group, term=term)
        .order_by()
        .values_list("tie_rule", flat=True)
        .first()
    )
    return kept or tie_rule()


__all__ = ["Band", "KEEPING_STATES", "Rules", "live", "of", "tie_rule", "tie_rule_for"]
