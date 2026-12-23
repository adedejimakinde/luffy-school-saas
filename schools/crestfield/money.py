"""Crestfield's money: last term's fees, who still owes, and what the school spent.

What the Money pages (`docs/money-reports.md`) have to show on a visit: a balance brought
forward from last session's third term, a student who left owing, two terms of expenses
with one mistake reversed, and so a report that compares two terms. Every amount is made
up. The dates hang off the term's own, so a reset in any month reads the same way.
"""

import uuid
from datetime import date, timedelta

KOBO = 100

#: Last session's third term: one charge a student, in naira, by stage. JSS 1 had not joined.
LAST_TERM = {"JSS": 95_000, "SS": 105_000}
#: Who still owes from it, and how much: the last student on each class's list.
STILL_OWING = {
    "JSS 2B": 40_000, "JSS 3A": 25_000, "JSS 3B": 60_000, "SS 1B": 35_000, "SS 2A": 105_000, "SS 3A": 52_500,
}
#: One of them has paid some of it since, this term: `(class, naira)`.
PAID_SINCE = ("SS 2A", 45_000)

#: Who left a few weeks into the term, owing this term's bill: the class, what was paid of it, and why.
LEFT_CLASS, LEFT_PAID, LEFT_REASON = "SS 3B", 30_000, "The family moved to Ilorin"

#: A payment entered twice this term and reversed: the class, how much, and why.
KEYED_TWICE = ("JSS 3B", 20_000, "Entered twice by mistake")

#: Each month's salaries, one total and never a name.
SALARIES = (3_150_000, 3_280_000)

#: `(school week, category, what for, naira, paid to, how)`, last term's and this term's.
SPENT = (
    (
        (1, "Teaching materials", "Chalk, markers and registers", 86_500, "Lantoro Stationery Stores", "cash"),
        (2, "Diesel and power", "Diesel, 200 litres", 236_000, "Ibara Filling Station", "bank_transfer"),
        (4, "Repairs and maintenance", "Roof of the SS block after the rain", 415_000, "Sola Roofing Works", "bank_transfer"),
        (5, "Utilities and internet", "Internet for the ICT Room, one term", 135_000, "Gateway Broadband", "bank_transfer"),
        (6, "Diesel and power", "Electricity bill", 118_400, "Electricity company", "bank_transfer"),
        (8, "Exams and registration fees", "BECE registration, JSS 3", 620_000, "Ministry of Education", "bank_transfer"),
        (9, "Transport", "Bus to the inter-house sports", 74_000, "Panseke Drivers", "cash"),
        (10, "Levies and taxes", "Local government signage levy", 45_000, "Abeokuta South LGA", "bank_transfer"),
    ),
    (
        (1, "Teaching materials", "Registers, markers and lesson notebooks", 142_000, "Lantoro Stationery Stores", "pos"),
        (1, "Repairs and maintenance", "Forty desks mended before resumption", 360_000, "Kuto Carpentry", "bank_transfer"),
        (2, "Diesel and power", "Diesel, 200 litres", 248_000, "Ibara Filling Station", "bank_transfer"),
        (3, "Utilities and internet", "Internet for the ICT Room, one term", 150_000, "Gateway Broadband", "bank_transfer"),
        (5, "Teaching materials", "Reagents and slides for the Laboratory", 268_500, "Scholar Science Supplies", "bank_transfer"),
        (6, "Diesel and power", "Electricity bill", 131_750, "Electricity company", "bank_transfer"),
        (7, "Diesel and power", "Diesel, 180 litres", 224_000, "Ibara Filling Station", "pos"),
        (8, "Food", "Lunch for the staff training day", 96_000, "Mama Tolu Kitchen", "cash"),
        (9, "Exams and registration fees", "WAEC registration, first part", 1_350_000, "WAEC", "bank_transfer"),
        (10, "Transport", "Bus to the science fair", 82_000, "Panseke Drivers", "cash"),
        (11, "Repairs and maintenance", "Borehole pump", 187_000, "Aqua Pumps Abeokuta", "bank_transfer"),
        (12, "Other", "First aid box refilled", 38_750, "Goodwill Pharmacy", "pos"),
    ),
)
#: Keyed with one nought too many in week 4, reversed, and recorded again.
MISTAKE = ("Food", "Water for the staff room", 185_000, 18_500, "Pure Life Water", "cash")
MISTAKE_REASON = "Typed one nought too many"


def dates_of_last_term(starts):
    """Last session's third term: twelve weeks that ended eight weeks before `starts`."""
    return starts - timedelta(weeks=20), starts - timedelta(weeks=8) - timedelta(days=3)


def _months(first, last):
    """The 26th of each month from `first` to `last`, which is payday."""
    day = date(first.year, first.month, 26)
    while day <= last:
        if day >= first:
            yield day
        day = date(day.year + day.month // 12, day.month % 12 + 1, 26)


def owed_from_last_term(last_term, placed, bursar):
    """Last term's bill for everybody who was here, paid, but for the few who still owe."""
    from fees import services as fees

    for name, students in placed.items():
        if name.startswith("JSS 1"):
            continue
        billed = LAST_TERM[name.split()[0]]
        for n, child in enumerate(students):
            fees.charge(child, last_term, billed * KOBO, narration="Tuition and levies",
                        effective_on=last_term.starts_on, recorded_by=bursar)
            owing = STILL_OWING.get(name, 0) if child is students[-1] else 0
            if billed > owing:
                fees.record_payment(child, last_term, (billed - owing) * KOBO, method="pos" if n % 3 else "cash",
                                    effective_on=last_term.starts_on + timedelta(days=n % 25), recorded_by=bursar)
    name, paid = PAID_SINCE
    fees.record_payment(placed[name][-1], last_term, paid * KOBO, method="cash",
                        effective_on=last_term.ends_on + timedelta(weeks=9), recorded_by=bursar)


def payment_keyed_twice(student, term, bursar):
    """A payment entered a second time by mistake, and reversed."""
    from fees import services as fees

    class_name, naira, reason = KEYED_TWICE
    day = term.starts_on + timedelta(weeks=5)
    again = fees.record_payment(student, term, naira * KOBO, method="cash", effective_on=day, recorded_by=bursar)
    fees.reverse_entry(again, reason=reason, recorded_by=bursar)


def left_owing(student, group, term, billed_kobo, principal, bursar):
    """A student billed this term, who paid some of it and left in the fourth week."""
    from academics import leaving
    from academics import services as academics
    from fees import services as fees

    academics.place_student(group, term, student)
    fees.charge(student, term, billed_kobo, narration="Tuition and levies", effective_on=term.starts_on, recorded_by=bursar)
    fees.record_payment(student, term, LEFT_PAID * KOBO, method="cash",
                        effective_on=term.starts_on + timedelta(days=2), recorded_by=bursar)
    leaving.take_off_the_roll_as(principal, student, reason=LEFT_REASON, left_on=term.starts_on + timedelta(weeks=3))


def spending(last_term, term, bursar):
    """Both terms' expenses, each on its day, recorded by the bursar."""
    from money import expenses
    from money.models import ExpenseCategory

    categories = {c.name: c for c in ExpenseCategory.objects.all()}

    def spend(day, category, description, naira, paid_to, method, **more):
        expense, _ = expenses.record(
            bursar, spent_on=day, category=categories[category], description=description, amount_kobo=naira * KOBO,
            paid_to=paid_to, method=method, form_key=uuid.uuid4(), **more,
        )
        return expense

    ends = (term.starts_on - timedelta(days=1), term.ends_on)
    for which, end, salaries, lines in zip((last_term, term), ends, SALARIES, SPENT):
        for day in _months(which.starts_on, end):
            spend(day, "Salaries", f"Salaries for {day:%B %Y}", salaries, "All staff", "bank_transfer", salary_month=day)
        for week, *line in lines:
            # Never past the term's last day, which may be a Monday (`term_dates`).
            spend(min(which.starts_on + timedelta(weeks=week - 1, days=week % 5), which.ends_on), *line)

    category, description, wrong, right, paid_to, method = MISTAKE
    day = term.starts_on + timedelta(weeks=3, days=1)
    mistake = spend(day, category, description, wrong, paid_to, method)
    expenses.reverse(bursar, mistake.pk, reason=MISTAKE_REASON)
    spend(day, category, description, right, paid_to, method)


__all__ = ["dates_of_last_term", "left_owing", "owed_from_last_term", "payment_keyed_twice", "spending"]
