"""Files staff share, who each was sent to, and who opened it. `docs/file-share.md`.

Everything here is in the school's own schema, so another school's share does not
exist on this one: that, and not a check somebody has to remember, is what makes a
copied link from another school a 404.

**Every table but `ShareEmail` is append-only**, and a trigger in the first migration
holds it, not only these classes. What a share *is now* is read from its rows: it is
withdrawn if it has a `ShareWithdrawal`, and opened by somebody if they have a
`FileOpening`. There is no column to edit, so no history to lose.

People are bare ids with the name they had copied beside them: users are in `public`,
and a school's table does not point across schemas (`docs/tenancy.md`, option 2).
"""

from django.db import models
from django.db.models import Q
from django.utils import timezone


class NeverRewritten(Exception):
    """Something tried to change or delete a row that is only ever added."""


class AppendOnlyQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise NeverRewritten(f"{self.model._meta.db_table} is append-only.")

    def delete(self):
        raise NeverRewritten(f"{self.model._meta.db_table} is append-only.")


class AppendOnly(models.Model):
    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise NeverRewritten(f"{self._meta.db_table} is append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise NeverRewritten(f"{self._meta.db_table} is append-only.")


class Audience(models.TextChoices):
    """Who a share was sent to. One kind a share, never a mixture."""

    ALL_STAFF = "all_staff", "All staff"
    ROLES = "roles", "Staff by role"
    STAFF = "staff", "Chosen staff"
    PARENTS = "parents", "Parents of a class"


class Share(AppendOnly):
    title = models.CharField(max_length=120)
    message = models.TextField(blank=True, default="", max_length=2000)
    audience = models.CharField(max_length=12, choices=Audience)
    #: The audience in words, as it was then: "Parents of JSS 2A". Copied, so that a
    #: class renamed next year does not rewrite who this went to.
    audience_label = models.CharField(max_length=300)
    #: The roles or the class ids it was sent to. A record of what was asked for; who
    #: actually got it is `ShareRecipient` and nothing else.
    sent_to = models.JSONField(default=list, blank=True)
    #: Whether an email was asked for.
    by_email = models.BooleanField(default=False)

    sender_id = models.PositiveBigIntegerField(db_index=True)
    sender_name = models.CharField(max_length=255)
    sent_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-sent_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=~Q(title=""), name="fileshare_a_share_has_a_title"),
        ]

    def __str__(self):
        return f"{self.title} ({self.audience_label})"


class ShareFile(AppendOnly):
    """One file of a share. The bytes are `files.StoredFile`'s, found by `file_key`."""

    share = models.ForeignKey(Share, related_name="files", on_delete=models.PROTECT)
    position = models.PositiveSmallIntegerField()
    #: What it is called when it is saved: the sender's name for it, with the ending of
    #: the type it was found to be (`files.shared`).
    name = models.CharField(max_length=160)
    #: Unique, so a file is never in two shares, and one address has one list of people.
    file_key = models.CharField(max_length=32, unique=True)
    file_type = models.CharField(max_length=8)
    bytes = models.PositiveBigIntegerField()

    class Meta:
        ordering = ["share_id", "position"]
        constraints = [
            models.UniqueConstraint(fields=["share", "position"], name="fileshare_one_file_per_position"),
            models.CheckConstraint(condition=Q(position__gte=1, position__lte=5), name="fileshare_at_most_five_files"),
        ]

    def __str__(self):
        return self.name


class ShareRecipient(AppendOnly):
    """One person on a share's list, written when it was sent and never added to.

    **This row is what lets somebody open the files**, not the class they have a child
    in today: a child who joins later brings nobody here, and one who leaves takes
    nobody away.
    """

    share = models.ForeignKey(Share, related_name="recipients", on_delete=models.PROTECT)
    user_id = models.PositiveBigIntegerField(db_index=True)
    name = models.CharField(max_length=255)
    #: For a parent, the children in the class ("Ada Obi, Bola Obi"); for staff, their
    #: roles. What the sender reads beside the name.
    about = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        ordering = ["name", "id"]
        constraints = [
            models.UniqueConstraint(fields=["share", "user_id"], name="fileshare_a_person_is_listed_once"),
        ]

    def __str__(self):
        return f"{self.name} on share {self.share_id}"


class FileOpening(AppendOnly):
    """One time one person opened one file. Written before the file is sent."""

    file = models.ForeignKey(ShareFile, related_name="openings", on_delete=models.PROTECT)
    recipient = models.ForeignKey(ShareRecipient, related_name="openings", on_delete=models.PROTECT)
    opened_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["opened_at", "id"]

    def __str__(self):
        return f"{self.recipient_id} opened {self.file_id} at {self.opened_at:%Y-%m-%d %H:%M}"


class ShareWithdrawal(AppendOnly):
    """A share taken back: nobody opens its files from this moment, and it stays in the history."""

    share = models.OneToOneField(Share, related_name="withdrawal", on_delete=models.PROTECT)
    withdrawn_by_id = models.PositiveBigIntegerField()
    withdrawn_by_name = models.CharField(max_length=255)
    withdrawn_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"Share {self.share_id} withdrawn by {self.withdrawn_by_name}"


class ShareReminder(AppendOnly):
    """One press of "Remind". The constraint is what makes it once a day, however fast it is pressed."""

    share = models.ForeignKey(Share, related_name="reminders", on_delete=models.PROTECT)
    #: The Lagos day its emails go out on: tomorrow, for one pressed at night.
    day = models.DateField()
    reminded_by_id = models.PositiveBigIntegerField()
    reminded_by_name = models.CharField(max_length=255)
    reminded_at = models.DateTimeField(default=timezone.now)
    #: How many people were to be emailed, and how many of the rest have no email.
    emails = models.PositiveIntegerField(default=0)
    without_email = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-day"]
        constraints = [
            models.UniqueConstraint(fields=["share", "day"], name="fileshare_one_reminder_a_day"),
        ]

    def __str__(self):
        return f"Reminder about share {self.share_id} on {self.day}"


class EmailState(models.TextChoices):
    WAITING = "waiting", "Waiting to go"
    #: Taken by a worker. One that dies here leaves the email unsent and never sent
    #: twice, as `notices` decided (`docs/messaging.md` D5).
    CLAIMED = "claimed", "Being sent"
    ACCEPTED = "accepted", "Sent"
    SKIPPED = "skipped", "Not needed any more"
    NOT_SENT = "not_sent", "Could not be sent"


class ShareEmail(models.Model):
    """One email to one recipient: that a file was shared, or a reminder.

    The one table here that changes, once: waiting, claimed, then an answer. No
    address is kept on it, because the address is read when it goes.
    """

    recipient = models.ForeignKey(ShareRecipient, related_name="emails", on_delete=models.PROTECT)
    #: Null for the first email; the press of "Remind" it belongs to otherwise.
    reminder = models.ForeignKey(
        ShareReminder, related_name="sent", null=True, blank=True, on_delete=models.PROTECT
    )
    #: Not before this: 07:00 for one asked for at night (`notices.hours`).
    send_after = models.DateTimeField()
    state = models.CharField(max_length=10, choices=EmailState, default=EmailState.WAITING)
    #: Why it was not sent, for whoever debugs it.
    note = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(default=timezone.now)
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["state", "send_after"])]
        constraints = [
            models.UniqueConstraint(
                fields=["recipient"], condition=Q(reminder__isnull=True), name="fileshare_one_first_email_each"
            ),
            models.UniqueConstraint(
                fields=["recipient", "reminder"],
                condition=Q(reminder__isnull=False),
                name="fileshare_one_email_each_reminder",
            ),
        ]

    def __str__(self):
        return f"Email to recipient {self.recipient_id} ({self.state})"


#: Every table the append-only trigger is on. The migration spells them out again.
APPEND_ONLY = (Share, ShareFile, ShareRecipient, FileOpening, ShareWithdrawal, ShareReminder)

__all__ = [
    "APPEND_ONLY",
    "Audience",
    "EmailState",
    "FileOpening",
    "NeverRewritten",
    "Share",
    "ShareEmail",
    "ShareFile",
    "ShareRecipient",
    "ShareReminder",
    "ShareWithdrawal",
]
