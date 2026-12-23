"""What a school spent, and who took a money report away. `docs/money-reports.md`.

`Expense` follows the fee ledger's rule (`fees.models`, #369): whole kobo, signed, and
**append-only**. A mistake is corrected by a reversal, a new row that is the exact
opposite of the one it names, with a reason and a person. The refusals in `save()`,
`delete()` and the queryset are the error a developer sees; the triggers in
`migrations/0002` are the rule.

No total is stored anywhere, and no figure of the fee ledger's is copied here.
"""

from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone


class MoneyRecordIsKept(Exception):
    """Something tried to change or delete a record of money that already exists."""


class KeptQuerySet(models.QuerySet):
    """No bulk rewrite and no bulk delete: neither asks `save()` or `delete()`."""

    def update(self, **kwargs):
        raise MoneyRecordIsKept("A record of money is never changed. Reverse it, with the reason.")

    def bulk_update(self, objs, fields, batch_size=None):
        self.update()

    def delete(self):
        raise MoneyRecordIsKept("A record of money is never deleted. Reverse it, with the reason.")


class Kept(models.Model):
    """A row written once."""

    objects = KeptQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if self.pk is not None and not self._state.adding:
            raise MoneyRecordIsKept(f"{self._meta.verbose_name} {self.pk} is never changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise MoneyRecordIsKept(f"{self._meta.verbose_name} {self.pk} is never deleted.")


class MoneySettings(models.Model):
    """The school's one row of choices about expenses."""

    #: "Expenses need the proprietor's approval." Off by default. Read when an expense
    #: is recorded and stamped on it (`Expense.needs_approval`), never read afterwards.
    expenses_need_approval = models.BooleanField(default=False)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(pk=1), name="money_settings_is_one_row")]

    @classmethod
    def here(cls):
        return cls.objects.filter(pk=1).first() or cls(pk=1)


class ExpenseCategory(models.Model):
    """What an expense was for. Seeded by `migrations/0003`; renamed and added to by the school."""

    name = models.CharField(max_length=60)
    #: The category whose expenses are one total for a month. A flag, so renaming
    #: "Salaries" to "Staff pay" keeps the rule.
    is_salaries = models.BooleanField(default=False)
    position = models.PositiveSmallIntegerField(default=100)

    class Meta:
        ordering = ["position", "id"]
        verbose_name_plural = "expense categories"
        constraints = [
            models.UniqueConstraint(Lower("name"), name="an_expense_category_has_its_own_name"),
            models.CheckConstraint(condition=Q(name__regex=r"\S"), name="an_expense_category_has_a_name"),
            models.UniqueConstraint(
                fields=["is_salaries"], condition=Q(is_salaries=True), name="one_salaries_category"
            ),
        ]

    def __str__(self):
        return self.name


class ExpenseMethod(models.TextChoices):
    CASH = "cash", "Cash"
    TRANSFER = "bank_transfer", "Transfer"
    POS = "pos", "POS"


class ExpenseQuerySet(KeptQuerySet):
    def counted(self):
        """The rows a report adds up: every expense that needed no approval or has it,
        and every reversal of one. A waiting expense counts for nothing, and neither
        does its reversal."""
        return self.filter(
            Q(reverses__isnull=True, needs_approval=False)
            | Q(reverses__isnull=True, approval__isnull=False)
            | Q(reverses__isnull=False, reverses__needs_approval=False)
            | Q(reverses__isnull=False, reverses__approval__isnull=False)
        )

    def waiting(self):
        """Recorded, and still to be approved."""
        return self.filter(
            reverses__isnull=True, needs_approval=True, approval__isnull=True, reversed_by__isnull=True
        )


class Expense(Kept):
    """One line of what the school spent, or the reversal of one."""

    #: The day the money was spent. A reversal's is the day it was made.
    spent_on = models.DateField()
    category = models.ForeignKey(ExpenseCategory, related_name="expenses", on_delete=models.PROTECT)
    #: As it was that day (`docs/operating-rules.md`, rule 2). Reports group by `category`.
    category_name = models.CharField(max_length=60)
    #: For a salaries total, the first day of the month it paid.
    salary_month = models.DateField(null=True, blank=True)
    description = models.CharField(max_length=255)
    paid_to = models.CharField(max_length=255)
    method = models.CharField(max_length=16, choices=ExpenseMethod)
    #: Whole kobo. Above zero for an expense, below it for a reversal, so what was
    #: spent is the plain sum.
    amount_kobo = models.BigIntegerField()
    #: The receipt's key in the upload service (`files`), or "".
    receipt_key = models.CharField(max_length=32, blank=True, default="")
    #: The school's setting as it stood when this was recorded.
    needs_approval = models.BooleanField(default=False)

    reverses = models.ForeignKey(
        "self", null=True, blank=True, related_name="reversed_by", on_delete=models.PROTECT
    )
    #: Why, on a reversal. Empty on an expense.
    reason = models.CharField(max_length=255, blank=True, default="")

    form_key = models.UUIDField(null=True, blank=True, editable=False)
    recorded_by_id = models.PositiveBigIntegerField(help_text="accounts.User id.")
    recorded_by_name = models.CharField(max_length=255)
    recorded_at = models.DateTimeField(default=timezone.now)

    objects = ExpenseQuerySet.as_manager()

    class Meta:
        ordering = ["-spent_on", "-id"]
        indexes = [models.Index(fields=["spent_on"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(reverses__isnull=True, amount_kobo__gt=0)
                | Q(reverses__isnull=False, amount_kobo__lt=0),
                name="an_expense_is_money_out_and_a_reversal_is_not",
            ),
            models.CheckConstraint(
                condition=Q(description__regex=r"\S", paid_to__regex=r"\S"),
                name="an_expense_says_what_and_who_was_paid",
            ),
            models.CheckConstraint(
                condition=Q(reverses__isnull=True, reason="") | Q(reverses__isnull=False, reason__regex=r"\S"),
                name="an_expense_reversal_says_why",
            ),
            models.CheckConstraint(
                condition=Q(recorded_by_name__regex=r"\S", recorded_by_id__gt=0),
                name="an_expense_says_who_recorded_it",
            ),
            models.CheckConstraint(
                condition=Q(method__in=ExpenseMethod.values), name="an_expense_says_how_it_was_paid"
            ),
            models.CheckConstraint(
                condition=Q(salary_month__isnull=True) | Q(salary_month__day=1),
                name="a_salary_month_is_its_first_day",
            ),
            models.UniqueConstraint(
                fields=["reverses"], condition=Q(reverses__isnull=False), name="an_expense_is_reversed_at_most_once"
            ),
            models.UniqueConstraint(
                fields=["form_key"], condition=Q(form_key__isnull=False), name="an_expense_form_records_once"
            ),
        ]

    def __str__(self):
        return f"{self.spent_on}: {self.description} ({self.amount_kobo} kobo)"


class ExpenseApproval(Kept):
    """Who approved an expense that needed it, and when. Never the person who recorded
    it: `money_approval_is_a_second_person` (`migrations/0002`)."""

    expense = models.OneToOneField(Expense, related_name="approval", on_delete=models.PROTECT)
    approved_by_id = models.PositiveBigIntegerField(help_text="accounts.User id.")
    approved_by_name = models.CharField(max_length=255)
    approved_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(approved_by_name__regex=r"\S", approved_by_id__gt=0),
                name="an_approval_says_who_gave_it",
            ),
        ]


class ExportKind(models.TextChoices):
    PAYMENTS = "payments", "Payments"
    DEBTORS = "debtors", "Debtor list"
    EXPENSES = "expenses", "Expenses"
    INCOME = "income", "Income and expenses"


class MoneyExport(Kept):
    """One money report taken away as a file: who, when, which, and how it was narrowed."""

    kind = models.CharField(max_length=16, choices=ExportKind)
    format = models.CharField(max_length=3, choices=[("csv", "CSV"), ("pdf", "PDF")])
    #: The term, dates and filters it was made with, in words a person reads.
    covering = models.CharField(max_length=255)
    rows = models.PositiveIntegerField()
    exported_by_id = models.PositiveBigIntegerField(help_text="accounts.User id.")
    exported_by_name = models.CharField(max_length=255)
    exported_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(exported_by_name__regex=r"\S", exported_by_id__gt=0),
                name="a_money_export_says_who_took_it",
            ),
        ]


__all__ = [
    "Expense", "ExpenseApproval", "ExpenseCategory", "ExpenseMethod", "ExportKind", "MoneyExport",
    "MoneyRecordIsKept", "MoneySettings",
]
