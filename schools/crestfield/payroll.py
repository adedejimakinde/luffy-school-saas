"""Crestfield's payroll: what the Payroll pages and My payslips have to show on a visit.

Two months approved and this month's draft, so the visitor sees a locked run with its files,
and a draft with the things to look at before approving: a bank account changed since the last
run, a teacher who joined part of the way through the month with the deduction suggested, and
an adjustment waiting. The principal may view it, because the principal is the login a visit
signs in with; `cfc.teacher` has two payslips. Every person, amount, bank, pension fund and
number is made up.
"""

from datetime import timedelta

from django.utils import timezone

from . import people, young

BANKS = ("First Demo Bank", "Second Demo Bank", "Third Demo Bank")
FUNDS = ("Demo Pensions One", "Demo Pensions Two")

#: By key: `(role, basic, housing, transport)`, in naira a month.
OFFICE = {
    "principal": ("Principal", 190_000, 90_000, 50_000),
    "vp": ("Vice principal", 150_000, 70_000, 40_000),
    "admin": ("Administrator", 120_000, 55_000, 35_000),
    "bursar": ("Bursar", 115_000, 50_000, 30_000),
}
#: Teachers, by turn: experience differs and so does pay.
TEACHING = ((78_000, 34_000, 20_000), (70_000, 30_000, 18_000), (62_000, 27_000, 16_000))
YOUNG = (56_000, 22_000, 14_000)
#: Staff with no login: `(name, role, employment, basic, housing, transport)`.
OTHERS = (
    ("Mr Sunday Okafor", "Security guard", "full_time", 42_000, 18_000, 12_000),
    ("Mrs Rukayat Salami", "Cleaner", "part_time", 28_000, 10_000, 7_000),
    ("Mr Gbenga Adeleke", "Driver", "contract", 45_000, 20_000, 15_000),
)
#: `cfc.teacher`, whose payslip a visit opens: a class teacher's allowance, a loan with an end, and rent.
TEACHER = {
    "items": [
        {"kind": "allowance", "name": "Class teacher", "amount": "10,000"},
        {"kind": "deduction", "name": "Cooperative", "amount": "5,000"},
        {"kind": "deduction", "name": "Loan repayment", "amount": "7,500", "months": "6"},
    ],
    "rent_year": "450,000",
}
#: Joined on the eleventh of this month, and whose bank account changed since the last run.
JOINED, MOVED_BANK = "t15", "t08"
ADJUSTMENT = ("t06", "Holiday lessons", "25,000", "Three Saturdays of SS 3 revision")


def _month(day, back):
    at = day.year * 12 + day.month - 1 - back
    return day.replace(year=at // 12, month=at % 12 + 1, day=1)


def _form(n, name, job, pay, started, **more):
    basic, housing, transport = pay
    return {
        "full_name": name, "staff_number": f"CFC/S{n:02d}", "job": job, "employment": "full_time",
        "starts_on": started.isoformat(), "bank_name": BANKS[n % 3], "account_name": name,
        "account_number": f"{9_000_000_000 + n * 1_111}", "tax_id": f"{10_000_000_000 + n * 7_777}",
        "pfa": FUNDS[n % 2], "rsa_pin": f"PEN{100_000_000_000 + n * 3_333}", "basic": str(basic),
        "housing": str(housing), "transport": str(transport), "items": [], **more,
    }


def build(school, staff):
    """Through the same services the pages use. Nothing before January 2026, when the rates start."""
    from payroll import choices, records, runs

    admin, today = staff["admin"].user, timezone.localdate()
    this, last, before = (_month(today, n) for n in range(3))
    if before.year < 2026:
        return
    for name in ("payroll_on", "payroll_principal_views", "payroll_bursar_prepares"):
        choices.switch_as(admin, school, name, True)

    long_ago = before - timedelta(days=700)
    kept, forms = {}, {}
    cast = [(key, name, *OFFICE[key][:1], OFFICE[key][1:]) for key, _role, name in people.OFFICE]
    cast += [(key, name, "Teacher", TEACHING[n % 3]) for n, (key, name, _) in enumerate(people.TEACHERS)]
    cast += [(key, name, "Class teacher", YOUNG) for key, name, _ in young.TEACHERS]
    for n, (key, name, job, pay) in enumerate(cast, 1):
        if key == JOINED:
            continue
        more = {"user_id": str(staff[key].user.pk)}
        if key == "teacher":
            more |= {**TEACHER, "rent_seen_by": people.OFFICE[2][2], "rent_seen_on": before.isoformat()}
        forms[key] = _form(n, name, job, pay, long_ago, **more)
        kept[key] = records.save_as(admin, school, forms[key])
    for n, (name, job, employment, *pay) in enumerate(OTHERS, len(cast) + 1):
        records.save_as(admin, school, _form(n, name, job, pay, long_ago, employment=employment))

    for month in (before, last):
        run = runs.prepare_as(staff["bursar"].user, school, month)
        runs.approve_as(admin, school, run.pk, runs.build(run).mark)

    n, (key, name, job, pay) = next((n, c) for n, c in enumerate(cast, 1) if c[0] == JOINED)
    records.save_as(admin, school, _form(n, name, job, pay, this.replace(day=11), user_id=str(staff[key].user.pk)))
    records.save_as(
        admin, school, {**forms[MOVED_BANK], "bank_name": BANKS[0], "account_number": "9000454545"}, kept[MOVED_BANK].pk
    )
    who, name, naira, why = ADJUSTMENT
    runs.adjust_as(staff["bursar"].user, school, kept[who].pk, name=name, amount=naira, takes_away=False, reason=why)
    runs.prepare_as(staff["bursar"].user, school, this)


__all__ = ["build"]
