"""Which days a term's money covers. `docs/money-reports.md`, "Income and expenses".

A term runs from its first day to the day before the next term starts, so holiday money
belongs to the term that just ended and every naira lands in exactly one term. Only
`starts_on` decides, never `ends_on` or the announced next date: the boundaries are the
terms the school has set up, so no day can fall between two of them. Until the next
term is set up, the last one runs on.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

from academics.models import Term


def day_words(day: date) -> str:
    return f"{day.day} {day:%b %Y}"


@dataclass(frozen=True)
class Period:
    start: date
    #: Inclusive. None while the term runs on.
    end: Optional[date]
    term: Optional[Term] = None

    @property
    def label(self) -> str:
        return str(self.term) if self.term is not None else self.days

    @property
    def days(self) -> str:
        if self.end is None:
            return f"from {day_words(self.start)}"
        return f"{day_words(self.start)} to {day_words(self.end)}"

    @property
    def covering(self) -> str:
        """For a file's name line and the export record."""
        return f"{self.term} ({self.days})" if self.term is not None else self.days

    def on(self, field) -> dict:
        """Filter arguments for the rows whose `field` falls inside."""
        found = {f"{field}__gte": self.start}
        if self.end is not None:
            found[f"{field}__lte"] = self.end
        return found


def in_order() -> list:
    """The school's terms, oldest first, by the day each starts."""
    return list(Term.objects.order_by("starts_on", "id"))


def current(terms):
    """The term the school is in, else its latest."""
    return next((t for t in terms if t.is_current), terms[-1] if terms else None)


def before(terms, term):
    """The terms earlier than `term`, oldest first."""
    ids = [t.pk for t in terms]
    return terms[: ids.index(term.pk)]


def of_term(terms, term) -> Period:
    ids = [t.pk for t in terms]
    after = terms[ids.index(term.pk) + 1:]
    return Period(term.starts_on, after[0].starts_on - timedelta(days=1) if after else None, term)


__all__ = ["Period", "before", "current", "day_words", "in_order", "of_term"]
