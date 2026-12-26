"""Staff pay records, one-time amounts, and the months that were run. `docs/payroll.md`.

Whole kobo throughout. A locked run and its lines follow the ledgers' rule (#369, #413):
never changed, never deleted. The refusals here are the error a developer sees; the triggers
in `migrations/0002` are the rule.
"""

from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone

from .sealed import SealedField


class PayrollIsKept(Exception):
    """Something tried to change or delete a payroll record that is kept as it was."""


class KeptQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise PayrollIsKept("A payroll record is never changed. Put it right in the next run, with the reason.")

    def bulk_update(self, objs, fields, batch_size=None):
        self.update()

    def delete(self):
        raise PayrollIsKept("A payroll record is never deleted.")


class Kept(models.Model):
    """A row written once."""

    objects = KeptQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if self.pk is not None and not self._state.adding:
            raise PayrollIsKept(f"{self._meta.verbose_name} {self.pk} is never changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PayrollIsKept(f"{self._meta.verbose_name} {self.pk} is never deleted.")


class PayrollSettings(models.Model):
    """The school's one row of choices. Who may open payroll is on `schools.School`."""

    pension_applies = models.BooleanField(default=True)
    #: Hundredths of a percent. `payroll.settings_as` refuses one below the law's minimum.
    pension_employer_rate = models.PositiveIntegerField(default=1000)
    pension_employee_rate = models.PositiveIntegerField(default=800)
    nhf_applies = models.BooleanField(default=False)
    itf_applies = models.BooleanField(default=True)
    #: Blank until the school saves its own; `payroll.notice` holds the starter text.
    privacy_notice = models.TextField(blank=True, default="")

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(pk=1), name="payroll_settings_is_one_row"),
            models.CheckConstraint(
                condition=Q(pension_employer_rate__lte=10000, pension_employee_rate__lte=10000),
                name="a_pension_rate_is_a_share_of_pay",
            ),
        ]

    @classmethod
    def here(cls):
        return cls.objects.filter(pk=1).first() or cls(pk=1)


class Employment(models.TextChoices):
    FULL_TIME = "full_time", "Full time"
    PART_TIME = "part_time", "Part time"
    CONTRACT = "contract", "Contract"


class StaffRecord(models.Model):
    """One member of staff, with or without a login. Written by `payroll.records` only."""

    full_name = models.CharField(max_length=255)
    staff_number = models.CharField(max_length=32)
    job = models.CharField("role", max_length=80)
    employment = models.CharField(max_length=16, choices=Employment)
    starts_on = models.DateField()
    ends_on = models.DateField(null=True, blank=True)
    #: The `accounts.User` who may read these payslips. Bare: no foreign key into `accounts`.
    user_id = models.PositiveBigIntegerField(null=True, blank=True)

    bank_name = models.CharField(max_length=80, blank=True, default="")
    account_name = models.CharField(max_length=255, blank=True, default="")
    account_number = SealedField(blank=True, default="")
    tax_id = SealedField(blank=True, default="")
    pfa = models.CharField(max_length=120, blank=True, default="")
    rsa_pin = SealedField(blank=True, default="")
    nhf_number = SealedField(blank=True, default="")

    basic_kobo = models.BigIntegerField(default=0)
    housing_kobo = models.BigIntegerField(default=0)
    transport_kobo = models.BigIntegerField(default=0)
    nhis_kobo = models.BigIntegerField(default=0)
    nhf_opted_in = models.BooleanField(default=False)

    #: A year's rent, and the proof that lets it reduce tax: a document, or who saw it and when.
    rent_year_kobo = models.BigIntegerField(default=0)
    rent_document_key = models.CharField(max_length=32, blank=True, default="")
    rent_seen_by = models.CharField(max_length=255, blank=True, default="")
    rent_seen_on = models.DateField(null=True, blank=True)

    #: When they said they had read the privacy notice shown with their first payslip.
    notice_read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["full_name", "pk"]
        constraints = [
            models.UniqueConstraint(Lower("staff_number"), name="a_staff_number_is_one_persons"),
            models.UniqueConstraint(
                fields=["user_id"], condition=Q(user_id__isnull=False), name="a_login_has_one_staff_record"
            ),
            models.CheckConstraint(
                condition=Q(full_name__regex=r"\S", staff_number__regex=r"\S"), name="a_staff_record_names_somebody"
            ),
            models.CheckConstraint(
                condition=Q(basic_kobo__gte=0, housing_kobo__gte=0, transport_kobo__gte=0, nhis_kobo__gte=0,
                            rent_year_kobo__gte=0),
                name="pay_is_never_below_nothing",
            ),
            models.CheckConstraint(
                condition=Q(ends_on__isnull=True) | Q(ends_on__gte=models.F("starts_on")),
                name="staff_end_after_they_start",
            ),
        ]

    def __str__(self):
        return f"{self.full_name} ({self.staff_number})"

    def delete(self, *args, **kwargs):
        raise PayrollIsKept("A staff record is kept. Give it an end date instead.")

    @property
    def rent_proved(self) -> bool:
        return bool(self.rent_document_key or (self.rent_seen_by and self.rent_seen_on))


class PayItem(models.Model):
    """A named allowance, or a regular deduction, on one person's pay."""

    class Kind(models.TextChoices):
        ALLOWANCE = "allowance", "Allowance"
        DEDUCTION = "deduction", "Deduction"

    staff = models.ForeignKey(StaffRecord, related_name="items", on_delete=models.PROTECT)
    kind = models.CharField(max_length=16, choices=Kind)
    name = models.CharField(max_length=60)
    amount_kobo = models.BigIntegerField()
    #: A deduction ends after this month (its first day), or after this many runs, or, with
    #: neither, when somebody takes it off.
    last_month = models.DateField(null=True, blank=True)
    months = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["kind", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_kobo__gt=0, name__regex=r"\S"), name="a_pay_item_has_a_name_and_an_amount"
            ),
            models.CheckConstraint(
                condition=Q(last_month__isnull=True) | Q(months__isnull=True), name="a_deduction_ends_one_way"
            ),
        ]


class PayChange(Kept):
    """One change to somebody's pay, bank details or payslip login: who, when and what.

    Read by the administrator before approving a run, and by the person it is about. Numbers
    in it are masked. The one thing that changes afterwards is what came of the email, which
    `payroll.alerts` writes and the trigger allows.
    """

    class Email(models.TextChoices):
        WAITING = "waiting", "Being sent"
        CLAIMED = "claimed", "Being sent now"
        SENT = "sent", "Emailed"
        NOT_SENT = "not_sent", "Not emailed"

    staff = models.ForeignKey(StaffRecord, related_name="changes", on_delete=models.PROTECT)
    #: Whether it touches these: what the email says, and how the approval screen groups it.
    added = models.BooleanField(default=False)
    bank = models.BooleanField(default=False)
    pay = models.BooleanField(default=False)
    login = models.BooleanField(default=False)
    #: `[{"label": "Basic", "was": "₦100,000.00", "now": "₦120,000.00"}]`
    details = models.JSONField(default=list)
    #: Whom to tell: the login linked before the change, or the new one when there was none.
    tell_user_id = models.PositiveBigIntegerField(null=True, blank=True)
    email = models.CharField(max_length=16, choices=Email, default=Email.WAITING)
    by_id = models.PositiveBigIntegerField(help_text="accounts.User id.")
    by_name = models.CharField(max_length=255)
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-pk"]


class RunState(models.TextChoices):
    DRAFT = "draft", "Draft"
    LOCKED = "locked", "Approved and locked"


class PayrollRun(models.Model):
    """One month. A draft holds no figures; approving writes the lines and locks it."""

    month = models.DateField(unique=True)
    state = models.CharField(max_length=8, choices=RunState, default=RunState.DRAFT)
    prepared_by_id = models.PositiveBigIntegerField(help_text="accounts.User id.")
    prepared_by_name = models.CharField(max_length=255)
    prepared_at = models.DateTimeField(default=timezone.now)
    approved_by_id = models.PositiveBigIntegerField(null=True, blank=True)
    approved_by_name = models.CharField(max_length=255, blank=True, default="")
    approved_at = models.DateTimeField(null=True, blank=True)
    #: Totals and the employer's charges, as they were locked.
    totals = models.JSONField(default=dict, blank=True)
    #: The newest `PayChange` the administrator was shown when approving.
    changes_to = models.PositiveBigIntegerField(default=0)

    class Meta:
        ordering = ["-month"]
        constraints = [
            models.CheckConstraint(condition=Q(month__day=1), name="a_payroll_month_is_its_first_day"),
            models.UniqueConstraint(fields=["state"], condition=Q(state="draft"), name="one_payroll_draft_at_a_time"),
            models.CheckConstraint(
                condition=Q(state="draft", approved_at__isnull=True)
                | Q(state="locked", approved_at__isnull=False, approved_by_id__isnull=False,
                    approved_by_name__regex=r"\S"),
                name="a_locked_run_says_who_approved_it",
            ),
        ]

    def __str__(self):
        return f"Payroll for {self.month:%B %Y}"

    @property
    def is_locked(self) -> bool:
        return self.state == RunState.LOCKED

    def save(self, *args, **kwargs):
        if self.pk and not self._state.adding and PayrollRun.objects.filter(pk=self.pk, state=RunState.LOCKED).exists():
            raise PayrollIsKept(f"{self} is locked and does not change.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.is_locked:
            raise PayrollIsKept(f"{self} is locked and is never deleted.")
        return super().delete(*args, **kwargs)


class PayrollLine(Kept):
    """One person's payslip in a locked run, with their details as they were that day."""

    run = models.ForeignKey(PayrollRun, related_name="lines", on_delete=models.PROTECT)
    staff = models.ForeignKey(StaffRecord, related_name="lines", on_delete=models.PROTECT)
    full_name = models.CharField(max_length=255)
    staff_number = models.CharField(max_length=32)
    job = models.CharField(max_length=80)
    bank_name = models.CharField(max_length=80, blank=True, default="")
    account_name = models.CharField(max_length=255, blank=True, default="")
    account_number = SealedField(blank=True, default="")
    tax_id = SealedField(blank=True, default="")
    pfa = models.CharField(max_length=120, blank=True, default="")
    rsa_pin = SealedField(blank=True, default="")
    nhf_number = SealedField(blank=True, default="")
    #: Everything `figures.work_out()` gave, the PAYE working included.
    figures = models.JSONField()
    net_kobo = models.BigIntegerField()

    class Meta:
        ordering = ["full_name", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["run", "staff"], name="one_payslip_a_person_a_month"),
            models.CheckConstraint(condition=Q(net_kobo__gte=0), name="nobody_is_paid_below_nothing"),
        ]


class Adjustment(models.Model):
    """A one-time amount for one person. It waits for the next run to be approved, which
    stamps it with `run`; from then on it is kept like the run."""

    staff = models.ForeignKey(StaffRecord, related_name="adjustments", on_delete=models.PROTECT)
    name = models.CharField(max_length=60)
    amount_kobo = models.BigIntegerField()
    taxable = models.BooleanField(default=True)
    reason = models.CharField(max_length=255)
    #: Set when it answers a "started or left part of the way through" warning: that month.
    part_month = models.DateField(null=True, blank=True)
    added_by_id = models.PositiveBigIntegerField(help_text="accounts.User id.")
    added_by_name = models.CharField(max_length=255)
    added_at = models.DateTimeField(default=timezone.now)
    run = models.ForeignKey(PayrollRun, null=True, blank=True, related_name="adjustments", on_delete=models.PROTECT)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(condition=~Q(amount_kobo=0), name="an_adjustment_is_an_amount"),
            models.CheckConstraint(
                condition=Q(name__regex=r"\S", reason__regex=r"\S"), name="an_adjustment_says_what_and_why"
            ),
        ]


__all__ = [
    "Adjustment", "Employment", "PayChange", "PayItem", "PayrollIsKept", "PayrollLine", "PayrollRun",
    "PayrollSettings", "RunState", "StaffRecord",
]
