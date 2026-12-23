"""Recording what the school spent, correcting it, and approving it. `docs/money-reports.md`.

Every write to `money.Expense` is here. An expense is never edited: a mistake is
reversed, once, with a reason and a name, and recorded again. The database holds the
same rules (`money/migrations/0001` and `0002`), for whatever goes around this module.
"""

from datetime import date

from django.db import IntegrityError, transaction
from django.utils import timezone

from audit import log
from files import service as files
from files.kinds import Kind

from . import authority
from .models import Expense, ExpenseApproval, ExpenseCategory, ExpenseMethod, MoneySettings


class ExpenseRefused(Exception):
    """It cannot be done as asked. The message is a sentence for the person."""


class FormAlreadyUsed(ExpenseRefused):
    """A form key that already recorded a different expense."""


class NotAllowed(Exception):
    """This person may not do this. The message is a sentence for them."""


def _name(user) -> str:
    return log.name_of(user)[:255]


def _text(value, *, missing, at_most=255) -> str:
    text = " ".join(str(value or "").split())
    if not text:
        raise ExpenseRefused(missing)
    if len(text) > at_most:
        raise ExpenseRefused(f"Keep it to {at_most} letters or fewer.")
    return text


# -- the school's choices -----------------------------------------------------


def add_category(actor, school, name) -> ExpenseCategory:
    name = _category_name(name)
    with transaction.atomic():
        category = _save_category(ExpenseCategory(name=name))
        log.record(actor, school, action="added", kind="expense-category", item=category,
                   summary=f"Added the expense category {name}.")
    return category


def rename_category(actor, school, category, name) -> ExpenseCategory:
    name, was = _category_name(name), category.name
    if name == was:
        return category
    with transaction.atomic():
        category.name = name
        _save_category(category)
        log.record(actor, school, action="renamed", kind="expense-category", item=category,
                   summary=f"Renamed the expense category {was} to {name}.",
                   before={"name": was}, after={"name": name})
    return category


def _category_name(name) -> str:
    return _text(name, missing="Give the category a name.", at_most=60)


def _save_category(category):
    try:
        with transaction.atomic():
            category.save()
    except IntegrityError as exc:
        if "an_expense_category_has_its_own_name" not in str(exc):
            raise
        raise ExpenseRefused(f"There is already a category called {category.name}.")
    return category


def set_approval(actor, school, needed: bool) -> MoneySettings:
    """Turn "Expenses need the proprietor's approval" on or off, for what is recorded next."""
    if not authority.may_approve(actor, school):
        raise NotAllowed("Only an administrator can change whether expenses need approval.")
    with transaction.atomic():
        row, _ = MoneySettings.objects.select_for_update().get_or_create(pk=1)
        if row.expenses_need_approval == needed:
            return row
        row.expenses_need_approval = needed
        row.save()
        log.record(actor, school, action="changed", kind="expense-approval",
                   summary="Expenses now need the proprietor's approval." if needed
                   else "Expenses no longer need the proprietor's approval.",
                   before={"expenses_need_approval": not needed}, after={"expenses_need_approval": needed})
    return row


# -- recording ----------------------------------------------------------------


def _salary_month(category, month):
    """The first day of the month a salaries total pays, or None for any other category."""
    if not category.is_salaries:
        return None
    if month is None:
        raise ExpenseRefused("Say which month these salaries are for.")
    return date(month.year, month.month, 1)


def _receipt_kind(upload):
    upload.seek(0)
    head = upload.read(5)
    upload.seek(0)
    return Kind.RECEIPT_PDF if head == b"%PDF-" else Kind.RECEIPT_PHOTO


def record(actor, *, spent_on, category, description, amount_kobo, paid_to, method, form_key,
           salary_month=None, receipt=None):
    """Record an expense from a form, once. Returns `(expense, recorded)`.

    `recorded` is False when this form had already recorded it: a double tap, or a phone
    that asked again because it never heard the answer. The unique index on `form_key` is
    what holds when two arrive together.
    """
    if spent_on > timezone.localdate():
        raise ExpenseRefused("That date has not come yet. Use the day the money was spent.")
    if amount_kobo <= 0:
        raise ExpenseRefused("The amount must be more than nothing.")
    if method not in ExpenseMethod.values:
        raise ExpenseRefused("Say how it was paid: cash, transfer or POS.")
    facts = {
        "spent_on": spent_on,
        "category_id": category.pk,
        "salary_month": _salary_month(category, salary_month),
        "description": _text(description, missing="Say what the money was for."),
        "paid_to": _text(paid_to, missing="Say who was paid."),
        "method": method,
        "amount_kobo": amount_kobo,
    }
    earlier = _already(form_key, facts)
    if earlier is not None:
        return earlier, False
    try:
        with transaction.atomic():
            return _record(actor, category, facts, form_key, receipt), True
    except IntegrityError as exc:
        if "an_expense_form_records_once" not in str(exc):
            raise
    return _already(form_key, facts), False


def _already(form_key, facts):
    earlier = Expense.objects.filter(form_key=form_key).first()
    if earlier is not None and any(getattr(earlier, field) != value for field, value in facts.items()):
        raise FormAlreadyUsed(
            "This form was already used to record a different expense. Nothing new was "
            "recorded; reload the page and enter it again."
        )
    return earlier


def _record(actor, category, facts, form_key, receipt):
    if category.is_salaries:
        # One standing total for a month. The lock is what makes two at once take turns;
        # a reversal is not a thing an index can look past.
        ExpenseCategory.objects.select_for_update().get(pk=category.pk)
        month = facts["salary_month"]
        if Expense.objects.filter(
            category=category, salary_month=month, reverses__isnull=True, reversed_by__isnull=True
        ).exclude(form_key=form_key).exists():
            raise ExpenseRefused(
                f"{category.name} for {month:%B %Y} are already recorded. They are one total for the "
                "month: reverse it first if it is wrong."
            )
    stored = None
    if receipt is not None:
        stored = files.accept(_receipt_kind(receipt), receipt, by=actor)
    return Expense.objects.create(
        **facts,
        category_name=category.name,
        receipt_key=stored.key if stored is not None else "",
        needs_approval=MoneySettings.here().expenses_need_approval,
        form_key=form_key,
        recorded_by_id=actor.pk,
        recorded_by_name=_name(actor),
    )


# -- correcting and approving -------------------------------------------------


def _locked(expense_id) -> Expense:
    """The row, locked, so a reversal and an approval of one expense take turns."""
    row = Expense.objects.select_for_update().filter(pk=expense_id).first()
    if row is None:
        raise ExpenseRefused("That expense is not in this school's records.")
    return row


@transaction.atomic
def reverse(actor, expense_id, *, reason) -> Expense:
    """Undo an expense by recording its exact opposite, dated today. Returns the reversal."""
    reason = _text(reason, missing="Say why it is being reversed. The reason is kept with it.")
    row = _locked(expense_id)
    if row.reverses_id is not None:
        raise ExpenseRefused("That is itself a reversal. Record the expense again instead.")
    if Expense.objects.filter(reverses=row).exists():
        raise ExpenseRefused("That expense has already been reversed.")
    return Expense.objects.create(
        spent_on=timezone.localdate(),
        category_id=row.category_id,
        category_name=row.category_name,
        salary_month=row.salary_month,
        description=row.description,
        paid_to=row.paid_to,
        method=row.method,
        amount_kobo=-row.amount_kobo,
        reverses=row,
        reason=reason,
        recorded_by_id=actor.pk,
        recorded_by_name=_name(actor),
    )


@transaction.atomic
def approve(actor, school, expense_id) -> ExpenseApproval:
    """Approve a waiting expense: an administrator, and never the one who recorded it."""
    if not authority.may_approve(actor, school):
        raise NotAllowed("Only an administrator can approve an expense.")
    row = _locked(expense_id)
    if row.recorded_by_id == actor.pk:
        raise NotAllowed("You recorded this expense, so another administrator has to approve it.")
    if ExpenseApproval.objects.filter(expense=row).exists():
        raise ExpenseRefused("That expense is already approved.")
    if not Expense.objects.waiting().filter(pk=row.pk).exists():
        raise ExpenseRefused("That expense is not waiting for approval.")
    return ExpenseApproval.objects.create(
        expense=row, approved_by_id=actor.pk, approved_by_name=_name(actor)
    )


__all__ = [
    "ExpenseRefused", "FormAlreadyUsed", "NotAllowed", "add_category", "approve", "record",
    "rename_category", "reverse", "set_approval",
]
