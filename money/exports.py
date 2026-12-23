"""The money reports as files, and the record that each was taken.

CSV is UTF-8 with a byte-order mark, so Excel opens names and the word naira intact.
Amounts are plain naira with two decimals and no commas, so a spreadsheet adds them. Every
file comes from the same functions its screen does, and its last lines are the same
totals. The record (`MoneyExport`) is written in the transaction that makes the file: a
file that cannot be recorded is not sent.
"""

import csv
import io
from datetime import date, datetime

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from django.utils.text import slugify

from accounts.models import User
from audit.log import name_of
from fees.authority import receipt_number
from fees.models import FeeEntryKind, FeeLedgerEntry

from . import debtors, income
from .amounts import plain
from .models import Expense, ExportKind, MoneyExport

#: A spreadsheet reads a cell that starts with one of these as a formula.
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


class Money(int):
    """A cell that is an amount in kobo, written as plain naira."""


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, Money):
        return plain(value)
    if isinstance(value, datetime):
        return timezone.localtime(value).strftime("%Y-%m-%d %H:%M")
    if isinstance(value, date):
        return value.isoformat()
    text = str(value)
    return "'" + text if isinstance(value, str) and text.startswith(_FORMULA_START) else text


def write_csv(columns, rows) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(columns)
    writer.writerows([_cell(value) for value in row] for row in rows)
    return ("\ufeff" + out.getvalue()).encode("utf-8")


def filename(school, what, extension) -> str:
    return f"{slugify(f'{school.slug} {what}')}.{extension}"


def take(actor, *, kind, format, covering, rows, make) -> bytes:
    """Make a file and record who took it, together or not at all."""
    with transaction.atomic():
        content = make()
        MoneyExport.objects.create(
            kind=kind, format=format, covering=covering[:255], rows=rows,
            exported_by_id=actor.pk, exported_by_name=name_of(actor)[:255],
        )
    return content


# -- payments -----------------------------------------------------------------

PAYMENT_COLUMNS = (
    "Date", "Receipt number", "Type", "Student", "Admission number", "For term", "Amount received (naira)",
    "Method", "Reference", "Details", "Recorded by", "Recorded at", "Reverses receipt",
)

_PAYMENT_TYPES = {
    (FeeEntryKind.PAYMENT, False): "Payment",
    (FeeEntryKind.PAYMENT, True): "Payment reversed",
    (FeeEntryKind.REFUND, False): "Refund",
    (FeeEntryKind.REFUND, True): "Refund reversed",
}


def payments(school, period):
    """Every payment, refund and reversal of one in the period, oldest first. They add up
    to the report's "School fees received"."""
    entries = list(
        FeeLedgerEntry.objects.filter(**period.on("effective_on"))
        .annotate(counts_as=debtors.COUNTS_AS, undone_method=F("reverses__method"))
        .filter(counts_as__in=(FeeEntryKind.PAYMENT, FeeEntryKind.REFUND))
        .select_related("term")
        .order_by("effective_on", "id")
    )
    people = dict(
        User.objects.filter(pk__in={e.recorded_by_id for e in entries if e.recorded_by_id})
        .values_list("pk", "full_name")
    )
    methods = dict(FeeLedgerEntry._meta.get_field("method").choices)
    rows = [
        (
            e.effective_on, receipt_number(school, e.pk), _PAYMENT_TYPES[e.counts_as, e.reverses_id is not None],
            e.student_name, e.student_reference, str(e.term), Money(-e.amount_kobo),
            methods.get(e.method or e.undone_method, ""), e.reference, e.narration,
            people.get(e.recorded_by_id, ""), e.recorded_at,
            receipt_number(school, e.reverses_id) if e.reverses_id else "",
        )
        for e in entries
    ]
    total = Money(-sum(e.amount_kobo for e in entries))
    return PAYMENT_COLUMNS, rows, [("Total", "", "", "", "", "", total)]


# -- the debtor list ----------------------------------------------------------

DEBTOR_COLUMNS = (
    "Class", "Student", "Admission number", "Last class", "Guardian", "Guardian phone",
    "Brought forward (naira)", "Billed this term (naira)", "Discounts (naira)", "Paid this term (naira)",
    "Total owed (naira)", "Last payment",
)

#: `(label, field)`, in the order the sum is read. Printed on the screen and the PDF too.
WORKING_LINES = (
    ("Brought forward from earlier terms", "brought_forward_kobo"),
    ("Plus billed this term", "billed_kobo"),
    ("Less discounts", "discounts_kobo"),
    ("Less payments", "payments_kobo"),
    ("Plus refunds given", "refunds_kobo"),
    ("Plus reversals", "reversals_kobo"),
    ("Plus credit held for families who have paid ahead", "credit_kobo"),
    ("Total owed", "owed_kobo"),
)


def _debtor_total(label, totals):
    return (label, "", "", "", "", "", *(Money(totals[name]) for name in debtors.SUMS), "")


def debtor_list(found):
    rows, count = [], 0
    for section in found.sections:
        for d in section.rows:
            rows.append((
                section.title, d.student, d.reference, d.class_name if section.key == debtors.LEFT else "",
                d.guardian, d.phone, *(Money(getattr(d, name)) for name in debtors.SUMS), d.last_payment_on,
            ))
        rows.append(_debtor_total(f"Total, {section.title}", section.totals))
        count += len(section.rows)
    after = [_debtor_total("Total shown" if found.filters else "Total for the school", found.totals)]
    if found.working is not None:
        after += [()] + [(label, Money(getattr(found.working, name))) for label, name in WORKING_LINES]
    return DEBTOR_COLUMNS, rows, after, count


# -- expenses -----------------------------------------------------------------

EXPENSE_COLUMNS = (
    "Date", "Number", "Type", "Category", "Category when recorded", "Salary month", "Description", "Paid to",
    "Method", "Amount (naira)", "Status", "Counted in reports (naira)", "Recorded by", "Recorded at",
    "Approved by", "Approved at", "Reverses number", "Reason", "Receipt",
)


def expenses(period):
    """Every expense and reversal in the period, oldest first. The counted column adds up
    to the report's "Money out"."""
    found = list(
        Expense.objects.filter(**period.on("spent_on")).select_related("category", "approval")
        .order_by("spent_on", "id")
    )
    counted = set(Expense.objects.counted().filter(pk__in=[e.pk for e in found]).values_list("pk", flat=True))
    waiting = set(Expense.objects.waiting().filter(pk__in=[e.pk for e in found]).values_list("pk", flat=True))
    rows = []
    for e in found:
        approval = getattr(e, "approval", None)
        status = "Counted" if e.pk in counted else "Waiting for approval" if e.pk in waiting else "Never approved"
        rows.append((
            e.spent_on, e.pk, "Reversal" if e.reverses_id else "Expense", e.category.name, e.category_name,
            f"{e.salary_month:%Y-%m}" if e.salary_month else "", e.description, e.paid_to,
            e.get_method_display(), Money(e.amount_kobo), status,
            Money(e.amount_kobo if e.pk in counted else 0), e.recorded_by_name, e.recorded_at,
            approval.approved_by_name if approval else "", approval.approved_at if approval else None,
            e.reverses_id or "", e.reason, "Yes" if e.receipt_key else "",
        ))
    total = Money(sum(e.amount_kobo for e in found if e.pk in counted))
    return EXPENSE_COLUMNS, rows, [("Total", *[""] * 10, total)]


# -- income and expenses ------------------------------------------------------


def income_report(report):
    columns = [c for c in (report.now, report.previous) if c is not None]

    def line(label, read):
        return (label, *(Money(read(c)) for c in columns))

    rows = [
        line("Money in: fee payments received", lambda c: c.payments_kobo),
        line("Money in: less payments reversed", lambda c: -c.payments_reversed_kobo),
        line("Money in: less refunds given", lambda c: -c.refunds_kobo),
        line("School fees received", lambda c: c.received_kobo),
        *(line(f"Money out: {k.name}", lambda c, k=k: c.spent.get(k.pk, 0)) for k in report.categories),
        line("Total money out", lambda c: c.spent_kobo),
        line("Money in minus money out", lambda c: c.left_kobo),
    ]
    after = [
        (),
        line("Total billed", lambda c: c.billed_kobo),
        line("Total still owed", lambda c: c.owed_kobo),
        (),
        (income.LABEL,),
    ]
    header = ("", *(f"{c.period.covering} (naira)" for c in columns))
    return header, rows, after


__all__ = [
    "ExportKind", "Money", "WORKING_LINES", "debtor_list", "expenses", "filename", "income_report",
    "payments", "take", "write_csv",
]
