"""The third-term cumulative average: one shared function, for any template.

`docs/oyo-template.md`. Only the Oyo State sheet prints it today; any other sheet
that wants it calls `subject_cumulative()` and `overall_cumulative()` and gets the
same arithmetic.

## The rule

- **Per subject**: the average of the child's term totals out of 100 for the
  session, over the terms that have one. A term with no total (the child was not
  marked whole in the subject that term, or no card went home for it) is left
  out, never counted as nought: the sheet shows "-" for it and says "Average of
  2 terms" (or 1).
- **Overall**: the average of the subject cumulative averages.

A term's total is the one on the card that went home for it (an approved, released
term), and the third term's is the one being released.

## Exact, then shown

Both averages are kept **exact** and only rounded for printing: two places, half up
(`positions.round_percentage()`), and the grade is taken from the exact value, so
74.996 shows 75.00 and grades B2 on the default scale.

"Exact" is twenty decimal places (`EXACT`). An average of three totals can repeat
for ever (74.5 + 75 + 76 over 3 is 75.1666...), so no finite column holds it whole,
and twenty places is more than any decision taken from it can need. Every total is
a multiple of 0.01 and an average is over at most a few dozen terms and subjects, so
the true value is a fraction whose denominator is at most a few hundred thousand: it
is either exactly on a two place boundary (and a multiple of 0.005 is held exactly
here) or at least a millionth away from it. A rounding error of 10^-20 cannot move
it across one, so the grade, the printed figure and the position are the ones the
true value gives.

Everything runs in `positions.CONTEXT`, never the thread's ambient decimal context,
for the reason that module gives.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, localcontext
from typing import Mapping, Optional

from .positions import CONTEXT, round_percentage
from .positions import rank as _rank

#: The places a cumulative average is kept to. See the module docstring.
EXACT = Decimal("1E-20")

#: The terms of a session, in order.
TERMS = ("first", "second", "third")


def _exact(value: Decimal) -> Decimal:
    with localcontext(CONTEXT):
        return value.quantize(EXACT, rounding=ROUND_HALF_UP)


def _mean(values) -> Optional[Decimal]:
    values = [Decimal(v) for v in values]
    if not values:
        return None
    with localcontext(CONTEXT):
        return _exact(sum(values) / Decimal(len(values)))


@dataclass(frozen=True)
class SubjectCumulative:
    """One subject's year: each term's total (None for none) and their average."""

    terms: dict
    average: Optional[Decimal]
    #: How many terms the average is of.
    count: int

    @property
    def shown(self) -> Optional[Decimal]:
        return shown(self.average)

    @property
    def note(self) -> str:
        """"Average of 2 terms" when a term is missing, else ""."""
        if self.average is None or self.count == len(TERMS):
            return ""
        return f"Average of {self.count} term{'' if self.count == 1 else 's'}"


def subject_cumulative(totals: Mapping[str, Optional[Decimal]]) -> SubjectCumulative:
    """`{"first": total or None, "second": ..., "third": ...}` to its cumulative average."""
    terms = {name: (Decimal(totals[name]) if totals.get(name) is not None else None) for name in TERMS}
    present = [value for value in terms.values() if value is not None]
    return SubjectCumulative(terms=terms, average=_mean(present), count=len(present))


def overall_cumulative(subjects) -> Optional[Decimal]:
    """The average of the subjects' cumulative averages, exact. None with none.

    `subjects` is an iterable of `SubjectCumulative` (or exact Decimals).
    """
    values = [s.average if isinstance(s, SubjectCumulative) else s for s in subjects]
    return _mean(v for v in values if v is not None)


def shown(value: Optional[Decimal]) -> Optional[Decimal]:
    """What a cumulative average prints as: two places, half up."""
    return None if value is None else round_percentage(value)


def grade(value: Optional[Decimal], *, bands):
    """The grade band of a cumulative average, from the exact value and never the shown one.

    74.9966... shows as 75.00 and is still a B2 on the default scale. None for none.

    `bands` is the class's own (`rules.of(sheet).bands`) and has no default: a figure on
    a released sheet is never graded by the school's scale of the day.
    """
    from . import grades

    return None if value is None else grades.grade_for(value, bands=bands)


def rank(overall: Mapping[int, Decimal], tie_rule: str) -> dict:
    """Class position on the overall cumulative average, with the class's tie rule.

    `positions.rank()` on the value as printed, the rule every other
    position follows: two children who print the same figure share a place.
    """
    return _rank({student: shown(value) for student, value in overall.items() if value is not None}, tie_rule)


__all__ = [
    "EXACT",
    "SubjectCumulative",
    "TERMS",
    "overall_cumulative",
    "rank",
    "shown",
    "subject_cumulative",
]
