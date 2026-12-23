"""One school's applicants, in its own schema. `docs/admissions.md`.

An application is not a student. It holds its own copy of what the parent
typed, and names a student (`student_membership_id`, a bare id across the
schema boundary, the policy `academics.ClassPlacement` follows) only once it is
accepted. `an_accepted_application_has_its_student` holds the two together in
the database, whatever wrote the row.

`PrivacyNotice` and `ApplicationEvent` are append-only: `save()` and `delete()`
refuse here, and a trigger refuses everybody else
(`migrations/0002_append_only`).
"""

from django.db import models
from django.db.models import Q

from accounts.models import Relationship
from schools.sections import SECTION_CHOICES


class RowIsKept(Exception):
    """A row that is never changed or deleted was asked to be."""


class _Kept(models.Model):
    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if self.pk is not None and not self._state.adding:
            raise RowIsKept(f"{type(self).__name__} {self.pk} is a record and does not change.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RowIsKept(f"{type(self).__name__} {self.pk} is a record and is never deleted.")


class Status(models.TextChoices):
    NEW = "new", "New"
    INVITED = "invited", "Invited for test"
    SCORED = "scored", "Test scored"
    OFFERED = "offered", "Offered"
    ACCEPTED = "accepted", "Accepted"
    DECLINED = "declined", "Declined"
    WITHDRAWN = "withdrawn", "Withdrawn"
    NOT_ADMITTED = "not_admitted", "Not admitted"


class FeeMethod(models.TextChoices):
    CASH = "cash", "Cash"
    TRANSFER = "transfer", "Bank transfer"
    CARD = "card", "Card or POS"
    OTHER = "other", "Other"


class ApplicantSex(models.TextChoices):
    #: The values of `academics.models.Sex`, which they are copied into.
    FEMALE = "female", "Female"
    MALE = "male", "Male"


class AdmissionSettings(models.Model):
    """The school's own choices. One row, made the first time it is saved."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    #: "Accept online applications". Off until somebody turns it on.
    is_on = models.BooleanField(default=False)
    #: The levels open, by number (`schools.sections.Level.number`). One in a section that is
    #: switched off stays here, so it is open again when the section is on again.
    open_levels = models.JSONField(default=list, blank=True)
    #: The last day applications are taken, or none.
    closes_on = models.DateField(null=True, blank=True)
    #: The letters a reference starts with. Blank means the school's initials.
    reference_letters = models.CharField(max_length=8, blank=True, default="")
    #: The form fee, shown on the form. **A note, not a charge**: see `Application.fee_*`.
    form_fee_kobo = models.PositiveBigIntegerField(null=True, blank=True)
    #: The school's own words on the offer letter.
    offer_text = models.TextField(max_length=1500, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(id=1), name="a_school_has_one_admission_settings_row")]


class PrivacyNotice(_Kept):
    """One saved version of the school's privacy notice. The newest is the one shown."""

    text = models.TextField(max_length=6000)
    saved_at = models.DateTimeField(auto_now_add=True)
    saved_by_id = models.PositiveBigIntegerField()
    saved_by_name = models.CharField(max_length=255)

    class Meta:
        ordering = ["-id"]


class ReferenceCounter(models.Model):
    """The last number given out in one year. Its row is locked by every submission."""

    year = models.PositiveSmallIntegerField(primary_key=True)
    last_number = models.PositiveIntegerField(default=0)


class Application(models.Model):
    reference = models.CharField(max_length=32, unique=True)
    status = models.CharField(max_length=16, choices=Status, default=Status.NEW, db_index=True)
    submitted_at = models.DateTimeField(auto_now_add=True, db_index=True)

    # -- the child --
    first_name = models.CharField(max_length=60)
    other_names = models.CharField(max_length=80, blank=True, default="")
    surname = models.CharField(max_length=58)
    date_of_birth = models.DateField()
    sex = models.CharField(max_length=8, choices=ApplicantSex)
    #: The words as they were on the form ("JSS 1"), so a class renamed later changes nothing here.
    class_applied_for = models.CharField(max_length=64)
    #: That level's number (`schools.sections.Level.number`).
    level = models.SmallIntegerField()
    #: The section the child would join: the level applied for, then the level offered. What
    #: the switcher shows it under, and whose classes it can be accepted into.
    section = models.CharField(max_length=8, choices=SECTION_CHOICES, db_index=True)
    previous_school = models.CharField(max_length=160, blank=True, default="")
    state_of_origin = models.CharField(max_length=40)
    lga_of_origin = models.CharField(max_length=60, blank=True, default="")

    # -- the parent or guardian --
    guardian_name = models.CharField(max_length=200)
    relationship = models.CharField(max_length=16, choices=Relationship)
    #: E.164, as `accounts.identifiers` stores every number.
    guardian_phone = models.CharField(max_length=20, db_index=True)
    guardian_email = models.EmailField(max_length=254, blank=True, default="")
    guardian_address = models.CharField(max_length=300)

    # -- consent --
    #: The version the parent was shown. It cannot change, so this is the exact wording.
    privacy_notice = models.ForeignKey(PrivacyNotice, on_delete=models.PROTECT, related_name="+")
    consented_at = models.DateTimeField()

    # -- the form it came from --
    #: The signed token's own number: a form sent twice is one application.
    form_nonce = models.CharField(max_length=32, unique=True)
    #: A keyed hash of the network address, for the daily limit. Never the address.
    address_hash = models.CharField(max_length=64, db_index=True, blank=True, default="")

    #: Papers sent that the store had no room for, by label. The parent is told to bring them.
    papers_not_kept = models.JSONField(default=list, blank=True)

    # -- the entrance test --
    test_on = models.DateField(null=True, blank=True)
    test_at = models.TimeField(null=True, blank=True)
    test_venue = models.CharField(max_length=200, blank=True, default="")
    test_score = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    test_out_of = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)

    # -- the offer, as it was made --
    offered_class = models.CharField(max_length=64, blank=True, default="")
    offered_level = models.SmallIntegerField(null=True, blank=True)
    resumes_on = models.DateField(null=True, blank=True)
    offered_on = models.DateField(null=True, blank=True)
    offer_text = models.TextField(max_length=1500, blank=True, default="")

    # -- the form fee: a note on this application, never a payment in the fee books --
    fee_received_at = models.DateTimeField(null=True, blank=True)
    fee_amount_kobo = models.PositiveBigIntegerField(null=True, blank=True)
    fee_method = models.CharField(max_length=16, choices=FeeMethod, blank=True, default="")
    fee_reference = models.CharField(max_length=80, blank=True, default="")

    #: The student this became: an `accounts.Membership` id. Set once, by accepting.
    student_membership_id = models.PositiveBigIntegerField(null=True, blank=True, db_index=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-submitted_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(status="accepted", student_membership_id__isnull=False)
                | (~Q(status="accepted") & Q(student_membership_id__isnull=True)),
                name="an_accepted_application_has_its_student",
            ),
            models.CheckConstraint(condition=Q(status__in=Status.values), name="an_application_status_is_known"),
            models.CheckConstraint(
                condition=Q(test_score__isnull=True)
                | Q(test_score__gte=0, test_out_of__gt=0, test_score__lte=models.F("test_out_of")),
                name="a_test_score_is_within_its_total",
            ),
        ]

    def __str__(self):
        return f"{self.reference} {self.child_name}"

    @property
    def child_name(self) -> str:
        return " ".join(part for part in (self.first_name, self.other_names, self.surname) if part)


class ApplicationEvent(_Kept):
    """Something that happened to an application: every status change, and every fee note."""

    application = models.ForeignKey(Application, on_delete=models.PROTECT, related_name="events")
    at = models.DateTimeField(auto_now_add=True)
    #: Who: an `accounts.User` id, their name and their roles as they were. No id is the public form.
    by_id = models.PositiveBigIntegerField(null=True, blank=True)
    by_name = models.CharField(max_length=255)
    by_roles = models.CharField(max_length=100, blank=True, default="")
    from_status = models.CharField(max_length=16, choices=Status, blank=True, default="")
    to_status = models.CharField(max_length=16, choices=Status)
    #: One sentence a person reads: "Offered JSS 1, resuming 13 Sep 2027."
    summary = models.CharField(max_length=300)
    note = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        ordering = ["id"]


__all__ = [
    "AdmissionSettings",
    "Application",
    "ApplicantSex",
    "ApplicationEvent",
    "FeeMethod",
    "PrivacyNotice",
    "ReferenceCounter",
    "RowIsKept",
    "Status",
]
