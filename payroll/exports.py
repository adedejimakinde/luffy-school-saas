"""The files a locked run gives, and the row each leaves in the audit trail. `docs/payroll.md`.

The bank file and the three schedules are the only places an account number or an ID is
written whole. A file and its audit row are made together: one that cannot be recorded is
not sent. The CSV rules are `money.exports`': a byte-order mark, plain naira, nothing a
spreadsheet would run as a formula.
"""

from django.db import transaction

from audit import log
from money.exports import Money, filename, write_csv

from .models import PayrollLine

NO_PFA = "No fund administrator recorded"
KINDS = {
    "bank": "Bank transfer file",
    "paye": "PAYE schedule",
    "pension": "Pension schedule",
    "nhf": "NHF schedule",
    "summary": "Payroll summary",
}


def _lines(run):
    return list(PayrollLine.objects.filter(run=run))


def in_bank_file(line) -> bool:
    return bool(line.account_number and line.bank_name and line.net_kobo)


def _bank(run, lines, _):
    """No totals row: banks read every row of an upload as a payment."""
    columns = ("Name", "Bank", "Account number", "Account name", "Amount", "Narration")
    return columns, [
        (x.full_name, x.bank_name, x.account_number, x.account_name or x.full_name, Money(x.net_kobo),
         f"Salary {run.month:%B %Y}")
        for x in lines if in_bank_file(x)
    ], []


def _total(rows, first_money, columns):
    sums = [Money(sum(r[n] for r in rows)) for n in range(first_money, columns)]
    return [("Total", *[""] * (first_money - 1), *sums)]


def _paye(run, lines, _):
    columns = ("Staff number", "Name", "Tax ID or NIN", "Gross pay for the month (naira)",
               "Taxable income for the year (naira)", "One-time taxable amount (naira)", "PAYE for the month (naira)", "Note")
    rows = [
        (x.staff_number, x.full_name, x.tax_id, Money(x.figures["gross_kobo"]),
         Money(x.figures["tax"]["taxable_year_kobo"]), Money(x.figures["tax"]["once_kobo"]),
         Money(x.figures["paye_kobo"]), "Exempt: national minimum wage" if x.figures["tax"]["exempt"] else "")
        for x in lines
    ]
    return columns, rows, _total(rows, 3, 7)


def pfa_of(line) -> str:
    return line.pfa or NO_PFA


def funds(lines) -> list:
    """The fund administrators this run pays, each once whatever its capitals."""
    found = {}
    for line in lines:
        if line.figures["pension_employee_kobo"]:
            found.setdefault(pfa_of(line).casefold(), pfa_of(line))
    return sorted(found.values(), key=str.casefold)


def _pension(run, lines, pfa):
    columns = ("Staff number", "Name", "RSA PIN", "Staff share (naira)", "School's share (naira)", "Total (naira)")
    rows = []
    for x in lines:
        staff, school = x.figures["pension_employee_kobo"], x.figures["pension_employer_kobo"]
        if staff and pfa_of(x).casefold() == pfa.casefold():
            rows.append((x.staff_number, x.full_name, x.rsa_pin, Money(staff), Money(school), Money(staff + school)))
    return columns, rows, _total(rows, 3, 6)


def _nhf(run, lines, _):
    columns = ("Staff number", "Name", "NHF number", "NHF (naira)")
    rows = [(x.staff_number, x.full_name, x.nhf_number, Money(x.figures["nhf_kobo"])) for x in lines if x.figures["nhf_kobo"]]
    return columns, rows, _total(rows, 3, 4)


#: `(label, key in run.totals)`, in the order the page and the file give them.
STAFF_TOTALS = (
    ("Gross pay", "gross_kobo"), ("One-time amounts not taxed", "untaxed_kobo"), ("Staff pension", "pension_employee_kobo"),
    ("NHF", "nhf_kobo"), ("NHIS", "nhis_kobo"), ("PAYE", "paye_kobo"), ("Other deductions", "deducted_kobo"),
    ("Net pay", "net_kobo"),
)
SCHOOL_TOTALS = (("Employer pension", "pension_employer_kobo"), ("NSITF", "nsitf_kobo"), ("ITF", "itf_kobo"))


def cost_of(totals) -> int:
    """What the month costs the school: pay, and what it pays on top."""
    return totals["gross_kobo"] + totals["untaxed_kobo"] + sum(totals[key] for _, key in SCHOOL_TOTALS)


def _summary(run, lines, _):
    columns = ("Staff number", "Name", "Role", *[f"{label} (naira)" for label, _ in STAFF_TOTALS])
    rows = [(x.staff_number, x.full_name, x.job, *[Money(x.figures[key]) for _, key in STAFF_TOTALS]) for x in lines]
    after = _total(rows, 3, len(columns)) + [("",), ("The school also pays",)]
    after += [(label, "", "", Money(run.totals[key])) for label, key in SCHOOL_TOTALS]
    after += [("Total cost to the school", "", "", Money(cost_of(run.totals)))]
    return columns, rows, after


_MAKERS = {"bank": _bank, "paye": _paye, "pension": _pension, "nhf": _nhf, "summary": _summary}


def offered(run, lines=None) -> list:
    """`[{kind, label, pfa}]` for this run: one pension file a fund, NHF only when anybody pays it."""
    lines = _lines(run) if lines is None else lines
    out = [{"kind": k, "label": KINDS[k], "pfa": ""} for k in ("bank", "paye")]
    out += [{"kind": "pension", "label": f"{KINDS['pension']}: {pfa}", "pfa": pfa} for pfa in funds(lines)]
    if any(x.figures["nhf_kobo"] for x in lines):
        out.append({"kind": "nhf", "label": KINDS["nhf"], "pfa": ""})
    return out + [{"kind": "summary", "label": KINDS["summary"], "pfa": ""}]


def record_file(actor, school, run, what, rows, item=None):
    log.record(actor, school, action="exported", kind="payroll-file", item=item or run,
               summary=f"Took the {what} for {run.month:%B %Y}, {rows} staff.")


def take(actor, school, run, kind, pfa=""):
    """`(name, bytes)`, with the audit row in the same transaction."""
    lines = _lines(run)
    if not any(f["kind"] == kind and f["pfa"].casefold() == pfa.casefold() for f in offered(run, lines)):
        return None
    with transaction.atomic():
        columns, rows, after = _MAKERS[kind](run, lines, pfa)
        content = write_csv(columns, [*rows, *after])
        what = KINDS[kind] + (f" ({pfa})" if pfa else "")
        record_file(actor, school, run, what, len(rows))
    return filename(school, f"{KINDS[kind]} {pfa} {run.month:%Y-%m}", "csv"), content


def take_payslip(actor, school, line):
    from . import printing

    with transaction.atomic():
        content = printing.payslip(line, school)
        record_file(actor, school, line.run, f"payslip of {line.full_name}", 1, item=line.staff)
    return filename(school, f"Payslip {line.staff_number} {line.run.month:%Y-%m}", "pdf"), content


__all__ = ["KINDS", "SCHOOL_TOTALS", "STAFF_TOTALS", "cost_of", "in_bank_file", "offered", "take", "take_payslip"]
