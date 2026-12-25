"""Notes, assignments, pupils' work and marks. `docs/assignments.md`.

Everything here is in the school's own schema, so another school's post or photo does not
exist on this one: that, and not a check somebody has to remember, is what makes a copied
link from another school a 404.

**Every table but `PupilSession` and `HomeSignIn` is append-only**, and a trigger in the
second migration holds it, not only these classes. What a thing *is now* is read from its
rows: the due date in force is the latest `DueChange`, the work to mark is the highest
version, the mark a family sees is the latest one with a `MarkReturn`.

People are bare ids with the name they had copied beside them: users and memberships are in
`public`, and a school's table does not point across schemas (`docs/tenancy.md`, option 2).
"""

from django.db import models
from django.db.models import Q
from django.db.models.functions import Coalesce
from django.utils import timezone

from fileshare.models import AppendOnly, AppendOnlyQuerySet, NeverRewritten

MOST_MARKS = 100


class PostKind(models.TextChoices):
    NOTE = "note", "Note"
    ASSIGNMENT = "assignment", "Assignment"
    #: Nursery only. Read at home: nothing is sent in and nothing is marked.
    ACTIVITY = "activity", "Home activity"


class AnswerBy(models.TextChoices):
    UPLOAD = "upload", "Photos or a PDF"
    TYPED = "typed", "Typed answer"
    IN_CLASS = "in_class", "Marked in class"


class PostQuerySet(AppendOnlyQuerySet):
    def as_it_is(self):
        """With `due_now`, the due date in force, and `taken_down_at`, or None."""
        moved = DueChange.objects.filter(post=models.OuterRef("pk")).order_by("-id").values("due_at")[:1]
        down = PostRemoval.objects.filter(post=models.OuterRef("pk")).values("at")[:1]
        return self.annotate(
            due_now=Coalesce(models.Subquery(moved), models.F("due_at")), taken_down_at=models.Subquery(down)
        )


class Post(AppendOnly):
    """One note, assignment or home activity, for one class arm in one term.

    What it says never changes. The due date can be moved (`DueChange`) and it can be taken
    down (`PostRemoval`), and each is a row.
    """

    kind = models.CharField(max_length=12, choices=PostKind)
    term = models.ForeignKey("academics.Term", related_name="homework_posts", on_delete=models.PROTECT)
    class_group = models.ForeignKey("academics.ClassGroup", related_name="homework_posts", on_delete=models.PROTECT)
    #: Copied, so that a class or a subject renamed next year does not rewrite this.
    class_name = models.CharField(max_length=64)
    #: Null only in a nursery arm, whose classes may have no subjects.
    subject = models.ForeignKey(
        "gradebook.Subject", related_name="homework_posts", null=True, blank=True, on_delete=models.PROTECT
    )
    subject_name = models.CharField(max_length=100, blank=True, default="")
    title = models.CharField(max_length=120)
    text = models.TextField(blank=True, default="", max_length=10000)

    #: The first due date. Read `due_now` (`as_it_is()`), not this.
    due_at = models.DateTimeField(null=True, blank=True)
    late_allowed = models.BooleanField(default=False)
    max_mark = models.PositiveSmallIntegerField(null=True, blank=True)
    answer_by = models.CharField(max_length=10, choices=AnswerBy, blank=True, default="")

    by_id = models.PositiveBigIntegerField()
    by_name = models.CharField(max_length=255)
    at = models.DateTimeField(default=timezone.now)

    objects = PostQuerySet.as_manager()

    class Meta:
        ordering = ["-at", "-id"]
        indexes = [models.Index(fields=["term", "class_group"])]
        constraints = [
            models.CheckConstraint(condition=~Q(title=""), name="homework_a_post_has_a_title"),
            models.CheckConstraint(
                condition=Q(
                    kind="assignment", due_at__isnull=False, max_mark__gte=1, max_mark__lte=MOST_MARKS,
                    answer_by__in=["upload", "typed", "in_class"], subject__isnull=False,
                )
                | Q(kind="note", due_at__isnull=True, max_mark__isnull=True, answer_by="", late_allowed=False)
                | Q(kind="activity", max_mark__isnull=True, answer_by="", late_allowed=False),
                name="homework_only_an_assignment_has_marks",
            ),
        ]

    def __str__(self):
        return f"{self.title} ({self.class_name})"

    @property
    def is_assignment(self) -> bool:
        return self.kind == PostKind.ASSIGNMENT

    @property
    def is_sent_in(self) -> bool:
        """Is work sent in for it, or is it read or marked in class?"""
        return self.answer_by in (AnswerBy.UPLOAD, AnswerBy.TYPED)


class _File(AppendOnly):
    """One file. The bytes are `files.StoredFile`'s, found by `file_key`, and may be gone."""

    position = models.PositiveSmallIntegerField()
    name = models.CharField(max_length=160)
    #: Unique, so a file is never in two places, and one address has one answer to "who may".
    file_key = models.CharField(max_length=32, unique=True)
    file_type = models.CharField(max_length=8)
    bytes = models.PositiveBigIntegerField()

    class Meta:
        abstract = True

    def __str__(self):
        return self.name


class PostFile(_File):
    post = models.ForeignKey(Post, related_name="files", on_delete=models.PROTECT)

    class Meta:
        ordering = ["post_id", "position"]
        constraints = [
            models.UniqueConstraint(fields=["post", "position"], name="homework_one_post_file_per_position"),
            models.CheckConstraint(
                condition=Q(position__gte=1, position__lte=5), name="homework_at_most_five_post_files"
            ),
        ]


class DueChange(AppendOnly):
    """The due date moved. The latest row is the date in force."""

    post = models.ForeignKey(Post, related_name="due_changes", on_delete=models.PROTECT)
    was = models.DateTimeField(null=True, blank=True)
    due_at = models.DateTimeField()
    by_id = models.PositiveBigIntegerField()
    by_name = models.CharField(max_length=255)
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["post_id", "id"]

    def __str__(self):
        return f"Post {self.post_id} due {self.due_at:%Y-%m-%d %H:%M}"


class PostRemoval(AppendOnly):
    """A post taken down: families stop seeing it, no work is taken, and nothing is deleted."""

    post = models.OneToOneField(Post, related_name="removal", on_delete=models.PROTECT)
    by_id = models.PositiveBigIntegerField()
    by_name = models.CharField(max_length=255)
    at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"Post {self.post_id} taken down by {self.by_name}"


class SentBy(models.TextChoices):
    PUPIL = "pupil", "The pupil"
    PARENT = "parent", "A parent"


class Submission(AppendOnly):
    """One version of one pupil's work. Replacing it is another row with the next number."""

    post = models.ForeignKey(Post, related_name="submissions", on_delete=models.PROTECT)
    #: The child's STUDENT membership, in `public`.
    student_membership_id = models.PositiveBigIntegerField(db_index=True)
    student_name = models.CharField(max_length=255)
    version = models.PositiveIntegerField()
    text = models.TextField(blank=True, default="", max_length=20000)
    submitted_by = models.CharField(max_length=6, choices=SentBy)
    by_id = models.PositiveBigIntegerField()
    by_name = models.CharField(max_length=255)
    #: Whether it came after the due date then in force, by the server's clock.
    late = models.BooleanField(default=False)
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["post_id", "student_membership_id", "version"]
        constraints = [
            models.UniqueConstraint(
                fields=["post", "student_membership_id", "version"], name="homework_one_submission_per_version"
            ),
            models.CheckConstraint(condition=Q(version__gte=1), name="homework_versions_start_at_one"),
            models.CheckConstraint(
                condition=Q(submitted_by__in=["pupil", "parent"]), name="homework_a_pupil_or_a_parent_submits"
            ),
        ]

    def __str__(self):
        return f"{self.student_name}, version {self.version} for post {self.post_id}"


class SubmissionFile(_File):
    submission = models.ForeignKey(Submission, related_name="files", on_delete=models.PROTECT)

    class Meta:
        ordering = ["submission_id", "position"]
        constraints = [
            models.UniqueConstraint(
                fields=["submission", "position"], name="homework_one_submission_file_per_position"
            ),
            models.CheckConstraint(
                condition=Q(position__gte=1, position__lte=5), name="homework_at_most_five_submission_files"
            ),
        ]


class Mark(AppendOnly):
    """One mark, on one version of the work, or for one pupil where it was marked in class.

    Changing a mark is another row, and the latest counts. Nobody at home sees one until it
    has a `MarkReturn`.
    """

    post = models.ForeignKey(Post, related_name="marks", on_delete=models.PROTECT)
    submission = models.ForeignKey(Submission, related_name="marks", null=True, blank=True, on_delete=models.PROTECT)
    student_membership_id = models.PositiveBigIntegerField(db_index=True)
    student_name = models.CharField(max_length=255)
    mark = models.PositiveSmallIntegerField()
    comment = models.TextField(blank=True, default="", max_length=1000)
    by_id = models.PositiveBigIntegerField()
    by_name = models.CharField(max_length=255)
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["post_id", "student_membership_id", "id"]
        constraints = [
            models.CheckConstraint(condition=Q(mark__lte=MOST_MARKS), name="homework_a_mark_is_at_most_a_hundred"),
        ]

    def __str__(self):
        return f"{self.student_name}: {self.mark} for post {self.post_id}"


class MarkReturn(AppendOnly):
    """The mark was shown to the family. A new mark needs a return of its own."""

    mark = models.OneToOneField(Mark, related_name="returned", on_delete=models.PROTECT)
    by_id = models.PositiveBigIntegerField()
    by_name = models.CharField(max_length=255)
    at = models.DateTimeField(default=timezone.now, db_index=True)

    def __str__(self):
        return f"Mark {self.mark_id} returned"


# -- into CA ----------------------------------------------------------------------------


class SentToCA(AppendOnly):
    """One send of an assignment's marks into a CA part, as `cbt.CaTransfer` is for a test."""

    class Existing(models.TextChoices):
        KEEP = "keep", "Keep their mark"
        REPLACE = "replace", "Replace it with the assignment mark"

    post = models.ForeignKey(Post, related_name="sent_to_ca", on_delete=models.PROTECT)
    assessment = models.ForeignKey("gradebook.Assessment", related_name="homework_sends", on_delete=models.PROTECT)
    assessment_name = models.CharField(max_length=64)
    max_score = models.PositiveSmallIntegerField()
    out_of = models.PositiveSmallIntegerField()
    existing = models.CharField(max_length=8, choices=Existing)
    number = models.PositiveIntegerField()
    by_id = models.PositiveBigIntegerField()
    by_name = models.CharField(max_length=255)
    role = models.CharField(max_length=24)
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["post", "number"], name="homework_one_send_per_number"),
            models.CheckConstraint(
                condition=Q(existing__in=["keep", "replace"]), name="homework_a_send_keeps_or_replaces"
            ),
        ]

    def __str__(self):
        return f"Post {self.post_id} into {self.assessment_name}, send {self.number}"


class SentToCALine(AppendOnly):
    """What one send did for one pupil: their mark here, the CA mark before and after."""

    class Outcome(models.TextChoices):
        WRITTEN = "written", "Written"
        KEPT = "kept", "Kept as it was"
        NO_MARK = "no_mark", "Not marked, so nothing sent"
        LOCKED = "locked", "Results locked, not sent"
        CHANGED_MEANWHILE = "changed_meanwhile", "Changed since the preview, not sent"

    send = models.ForeignKey(SentToCA, related_name="lines", on_delete=models.PROTECT)
    student_membership_id = models.PositiveBigIntegerField()
    student_name = models.CharField(max_length=255)
    #: Out of the assignment's maximum, and what that is out of the CA part's.
    earned = models.PositiveSmallIntegerField(null=True, blank=True)
    mark = models.PositiveSmallIntegerField(null=True, blank=True)
    outcome = models.CharField(max_length=20, choices=Outcome)
    #: The mark in CA before, and its version, as the preview showed them.
    previous_value = models.PositiveSmallIntegerField(null=True, blank=True)
    previous_version = models.PositiveIntegerField(null=True, blank=True)
    detail = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        ordering = ["send_id", "student_name", "id"]
        constraints = [
            models.UniqueConstraint(fields=["send", "student_membership_id"], name="homework_one_ca_line_each"),
            models.CheckConstraint(
                condition=~Q(outcome="no_mark") | Q(mark__isnull=True, earned__isnull=True),
                name="homework_no_mark_is_never_a_zero",
            ),
            models.CheckConstraint(
                condition=~Q(outcome="written") | Q(mark__isnull=False), name="homework_a_written_line_names_its_mark"
            ),
        ]

    def __str__(self):
        return f"{self.student_name}: {self.outcome}"


# -- signed in at home -------------------------------------------------------------------


class PupilSession(models.Model):
    """A phone a pupil signed in on at home. The one credential `/assignments/mine/` takes from them.

    Only a digest of the cookie is kept. It is good while it has not ended or run out, its
    PIN has not been cancelled by a new slip, the PIN's term is the current one and the
    pupil is still here (`homework.door.pupil_of`).
    """

    token_digest = models.CharField(max_length=64, unique=True)
    student_membership_id = models.PositiveBigIntegerField(db_index=True)
    pin = models.ForeignKey("cbt.ExamPin", related_name="home_sessions", on_delete=models.PROTECT)
    started_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Home session of {self.student_membership_id}"


class HomeSignIn(models.Model):
    """Wrong tries at home against one pupil's PIN, wherever they came from.

    One row for each PIN, so a new slip starts again. Never read by `/sit/`: an exam sign-in
    is not affected by anything here.
    """

    pin = models.OneToOneField("cbt.ExamPin", related_name="home_sign_in", on_delete=models.PROTECT)
    #: Wrong tries since the last pause or the last time it opened.
    in_a_row = models.PositiveSmallIntegerField(default=0)
    #: When each wrong try of the last day was, in seconds since 1970.
    tries = models.JSONField(default=list, blank=True)
    paused_until = models.DateTimeField(null=True, blank=True)
    #: Set at the twentieth in a day, and never cleared: the next PIN has its own row.
    locked_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Home sign-in with PIN {self.pin_id}"


#: Every table the append-only trigger is on. The migration spells them out again.
APPEND_ONLY = (
    Post, PostFile, DueChange, PostRemoval, Submission, SubmissionFile, Mark, MarkReturn, SentToCA, SentToCALine,
)

__all__ = [
    "APPEND_ONLY",
    "AnswerBy",
    "DueChange",
    "HomeSignIn",
    "MOST_MARKS",
    "Mark",
    "MarkReturn",
    "NeverRewritten",
    "Post",
    "PostFile",
    "PostKind",
    "PostRemoval",
    "PupilSession",
    "SentBy",
    "SentToCA",
    "SentToCALine",
    "Submission",
    "SubmissionFile",
]
