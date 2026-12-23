"""What came in and what went out. `docs/money-reports.md`, "Income and expenses".

Money actually received and spent, on the day each entry is for. A reversal is an entry
like any other and counts on the day it was made, so a closed term's figures stay as they
were printed. School fees are one line, because a payment names no fee item
(`a_schedule_line_only_produces_charges`).
"""

from dataclasses import dataclass, field
from typing import Optional

from django.db.models import Count, Q, Sum

from fees.models import FeeEntryKind, FeeLedgerEntry, UnmatchedPayment

from . import debtors, periods
from .models import Expense, ExpenseCategory

LABEL = "This report counts money actually received and spent, not fees still owed."


@dataclass
class Column:
    """One period's figures."""

    period: periods.Period
    payments_kobo: int = 0
    payments_reversed_kobo: int = 0
    refunds_kobo: int = 0
    #: `{category id: kobo}`, reversals taken off.
    spent: dict = field(default_factory=dict)
    billed_kobo: int = 0
    owed_kobo: int = 0
    waiting: int = 0
    waiting_kobo: int = 0
    unmatched: int = 0
    unmatched_kobo: int = 0

    @property
    def received_kobo(self) -> int:
        return self.payments_kobo - self.payments_reversed_kobo - self.refunds_kobo

    @property
    def spent_kobo(self) -> int:
        return sum(self.spent.values())

    @property
    def left_kobo(self) -> int:
        """Money in minus money out."""
        return self.received_kobo - self.spent_kobo

    @property
    def has_money(self) -> bool:
        return bool(self.payments_kobo or self.payments_reversed_kobo or self.refunds_kobo or self.spent)


@dataclass
class Report:
    now: Column
    previous: Optional[Column]
    #: The categories with money in either column, in the school's order.
    categories: list


def _of_the_ledger(column):
    entries = (
        FeeLedgerEntry.objects.filter(**column.period.on("effective_on"))
        .annotate(counts_as=debtors.COUNTS_AS)
        .order_by()
    )
    sums = entries.aggregate(
        paid=Sum("amount_kobo", filter=Q(kind=FeeEntryKind.PAYMENT)),
        unpaid=Sum("amount_kobo", filter=Q(kind=FeeEntryKind.REVERSAL, counts_as=FeeEntryKind.PAYMENT)),
        # A refund less a refund reversed: money that went back to families.
        refunded=Sum("amount_kobo", filter=Q(counts_as=FeeEntryKind.REFUND)),
        billed=Sum("amount_kobo", filter=Q(counts_as__in=(FeeEntryKind.CHARGE, FeeEntryKind.DISCOUNT))),
    )
    column.payments_kobo = -(sums["paid"] or 0)
    column.payments_reversed_kobo = sums["unpaid"] or 0
    column.refunds_kobo = sums["refunded"] or 0
    column.billed_kobo = sums["billed"] or 0


def money(period) -> Column:
    """Money in and money out for a period, and what is not counted yet."""
    column = Column(period)
    _of_the_ledger(column)
    column.spent = {
        row["category_id"]: row["kobo"]
        for row in Expense.objects.counted().filter(**period.on("spent_on")).order_by()
        .values("category_id").annotate(kobo=Sum("amount_kobo"))
    }
    waiting = Expense.objects.waiting().filter(**period.on("spent_on")).aggregate(n=Count("id"), kobo=Sum("amount_kobo"))
    column.waiting, column.waiting_kobo = waiting["n"], waiting["kobo"] or 0
    unmatched = UnmatchedPayment.objects.filter(
        placement__isnull=True, **period.on("received_at__date")
    ).aggregate(n=Count("id"), kobo=Sum("amount_kobo"))
    column.unmatched, column.unmatched_kobo = unmatched["n"], unmatched["kobo"] or 0
    return column


def _owed_at_the_end_of(period) -> int:
    """What families owed on the last day of a pair of dates, credit not netted."""
    entries = FeeLedgerEntry.objects.all()
    if period.end is not None:
        entries = entries.filter(effective_on__lte=period.end)
    balances = entries.order_by().values("student_membership_id").annotate(owed=Sum("amount_kobo"))
    return sum(row["owed"] for row in balances if row["owed"] > 0)


def _with_fees(school, column, terms) -> Column:
    """Total billed and total still owed. A term's are the debtor list's own figures."""
    if column.period.term is None:
        column.owed_kobo = _owed_at_the_end_of(column.period)
        return column
    term = column.period.term
    billed = FeeLedgerEntry.objects.filter(term=term).annotate(counts_as=debtors.COUNTS_AS).order_by().aggregate(
        kobo=Sum("amount_kobo", filter=Q(counts_as__in=(FeeEntryKind.CHARGE, FeeEntryKind.DISCOUNT)))
    )
    column.billed_kobo = billed["kobo"] or 0
    column.owed_kobo = debtors.total_owed(term, terms)
    return column


def build(school, period, terms) -> Report:
    now = _with_fees(school, money(period), terms)
    previous = None
    if period.term is not None:
        earlier = periods.before(terms, period.term)
        if earlier:
            column = money(periods.of_term(terms, earlier[-1]))
            if column.has_money:
                previous = _with_fees(school, column, terms)
    shown = set(now.spent) | set(previous.spent if previous else ())
    return Report(now, previous, list(ExpenseCategory.objects.filter(pk__in=shown)))


__all__ = ["Column", "LABEL", "Report", "build", "money"]
