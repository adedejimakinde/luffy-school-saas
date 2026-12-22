"""What the free CBT practice keeps: its questions, and two counts per subject a day.

Both are in the **public schema** (`settings.SHARED_APPS`), and in no school's: the
practice belongs to the platform, it has no school context and no login, and it
never reads or writes a school's tables (`practice/tests/test_separation.py`).

Nothing about a person who practises is kept. A test's answers and score stay in
their browser; the server keeps only how many tests were started and finished, by
subject, mode and day (`PracticeCount`), with no address, device, cookie or time
of day.

A question's stem and each option may carry a picture (`practice.pictures`): the key of a
`files.StoredFile` of kind `question_image` in the public schema, uploaded, drawn and kept
as a school's CBT question picture is, with a description that is never blank. An option
with a picture may have no words.

**Questions are changed** on their own page in the admin, or by an import that updates
questions already in the bank (`QuestionImport.Kind.UPDATE`): their words, pictures and
descriptions, never their answers. It keeps what each changed field was, so it can be
undone.

**Maths** in a question's text is written between `\\( \\)` or `\\[ \\]` and drawn by the
page that shows it (`docs/maths.md`); what is kept is the text as typed.

**The import's own records** (`practice.staging`): what a staff superuser has uploaded and
not yet imported (`StagedImport`, its `StagedFile`s and their `StagedChunk`s), kept for a
day; and each import done (`QuestionImport`), with the questions it made, so it can be
undone until a question of it has been put in a paper (`PracticeQuestion.first_served_on`).
That date is all the server knows of a question's use: the answers stay in the browser.
"""

from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from .subjects import CHOICES

LETTERS = "ABCD"
#: A picture's description, at most: the school CBT's own limit (`cbt.models.MAX_IMAGE_ALT`).
MAX_IMAGE_ALT = 200
#: The picture fields, the stem's first: each names a stored file, beside its description.
IMAGE_FIELDS = ("stem_image", "option_a_image", "option_b_image", "option_c_image", "option_d_image")


def _picture(label):
    return models.CharField(
        label, max_length=32, blank=True, default="",
        help_text="The picture's key, set by an upload or an import. Blank when there is none.",
    )


def _alt(label):
    return models.CharField(
        label, max_length=MAX_IMAGE_ALT, blank=True, default="",
        help_text="What the picture shows, for a candidate who cannot see it. Needed whenever there is a picture.",
    )


def _all_described():
    condition = models.Q()
    for field in IMAGE_FIELDS:
        condition &= models.Q(**{field: ""}) | ~models.Q(**{f"{field}_alt": ""})
    return condition


class QuestionQuerySet(models.QuerySet):
    def live(self):
        return self.filter(status=PracticeQuestion.Status.LIVE)


class PracticeQuestion(models.Model):
    """One four-option question. Only a live one is ever served (`practice.paper`)."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        LIVE = "live", "Live"
        RETIRED = "retired", "Retired"

    class Answer(models.TextChoices):
        A = "A", "A"
        B = "B", "B"
        C = "C", "C"
        D = "D", "D"

    subject = models.CharField(max_length=40, choices=CHOICES)
    topic = models.CharField(max_length=120)
    stem = models.TextField()
    stem_image = _picture("Stem picture")
    stem_image_alt = _alt("Stem picture description")
    option_a = models.TextField("Option A", blank=True)
    option_a_image = _picture("Option A picture")
    option_a_image_alt = _alt("Option A picture description")
    option_b = models.TextField("Option B", blank=True)
    option_b_image = _picture("Option B picture")
    option_b_image_alt = _alt("Option B picture description")
    option_c = models.TextField("Option C", blank=True)
    option_c_image = _picture("Option C picture")
    option_c_image_alt = _alt("Option C picture description")
    option_d = models.TextField("Option D", blank=True)
    option_d_image = _picture("Option D picture")
    option_d_image_alt = _alt("Option D picture description")
    answer = models.CharField(max_length=1, choices=Answer.choices)
    explanation = models.TextField()
    reviewer = models.CharField(max_length=120, blank=True)
    reviewed_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.DRAFT)
    #: The import that made it, or None: added by hand, or there before imports were recorded.
    source_import = models.ForeignKey(
        "QuestionImport", null=True, blank=True, editable=False, on_delete=models.SET_NULL,
        related_name="questions", verbose_name="Imported in",
    )
    #: The day it was first put in a practice paper: from then on candidates may have
    #: answered it, so its import can no longer be undone.
    first_served_on = models.DateField("First put in a paper", null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = QuestionQuerySet.as_manager()

    class Meta:
        ordering = ["subject", "topic", "id"]
        indexes = [models.Index(fields=["subject", "status"], name="practice_q_subject_status")]
        constraints = [
            models.CheckConstraint(condition=models.Q(answer__in=list(LETTERS)), name="practice_q_answer_is_a_to_d"),
            models.CheckConstraint(
                condition=models.Q(status__in=["draft", "live", "retired"]), name="practice_q_status_is_known"
            ),
            # A question goes live only once somebody has checked it, and says when.
            models.CheckConstraint(
                condition=~models.Q(status="live") | (~models.Q(reviewer="") & models.Q(reviewed_on__isnull=False)),
                name="practice_q_live_is_reviewed",
            ),
            # Every option has words, a picture, or both; every picture is described.
            *(
                models.CheckConstraint(
                    condition=~models.Q(**{f"option_{x}": ""}) | ~models.Q(**{f"option_{x}_image": ""}),
                    name=f"practice_q_option_{x}_has_words_or_a_picture",
                )
                for x in "abcd"
            ),
            models.CheckConstraint(
                condition=_all_described(),
                name="practice_q_every_picture_is_described",
            ),
        ]

    def __str__(self):
        return f"{self.get_subject_display()}: {self.stem[:60]}"

    @property
    def options(self):
        return [self.option_a, self.option_b, self.option_c, self.option_d]

    @property
    def option_pictures(self):
        """`[(key, description), ...]`, one per option, A first; `("", "")` where there is none."""
        return [(getattr(self, f"option_{x}_image"), getattr(self, f"option_{x}_image_alt")) for x in "abcd"]

    @property
    def picture_keys(self):
        """Every picture this question names, its stem's and its options'."""
        return [k for k in (getattr(self, f) for f in IMAGE_FIELDS) if k]

    @property
    def answer_index(self):
        return LETTERS.index(self.answer)

    def clean(self):
        super().clean()
        errors = {}
        texts = [" ".join(str(o or "").split()).lower() for o in self.options]
        keys = [key for key, _ in self.option_pictures]
        for letter, text, key in zip(LETTERS, texts, keys):
            if not text and not key:
                errors[f"option_{letter.lower()}"] = f"Option {letter} needs words, a picture, or both."
        if not errors and len(set(zip(texts, keys))) < 4:
            errors["option_d"] = "The four options must all be different."
        for field in IMAGE_FIELDS:
            if getattr(self, field) and not (getattr(self, f"{field}_alt") or "").strip():
                errors[f"{field}_alt"] = "Describe the picture for a candidate who cannot see it."
        if self.status == self.Status.LIVE:
            if not (self.reviewer or "").strip():
                errors["reviewer"] = "A live question needs the name of the person who reviewed it."
            if not self.reviewed_on:
                errors["reviewed_on"] = "A live question needs the date it was reviewed."
        if errors:
            raise ValidationError(errors)


class PracticeCount(models.Model):
    """How many practice tests were started and finished: a subject, a mode, a day. Nothing else.

    A full mock counts once under each of its four subjects, with mode `mock`.
    """

    class Mode(models.TextChoices):
        SUBJECT = "subject", "One subject"
        MOCK = "mock", "Full mock"

    day = models.DateField()
    subject = models.CharField(max_length=40, choices=CHOICES)
    mode = models.CharField(max_length=8, choices=Mode.choices)
    started = models.PositiveIntegerField(default=0)
    finished = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-day", "subject", "mode"]
        constraints = [
            models.UniqueConstraint(fields=["day", "subject", "mode"], name="practice_count_one_row_a_day"),
        ]

    def __str__(self):
        return f"{self.day} {self.subject} ({self.mode}): {self.started} started, {self.finished} finished"


class QuestionImport(models.Model):
    """One import of practice questions: who, when, which files, and what it made or changed."""

    class Kind(models.TextChoices):
        ADD = "add", "Add new questions"
        UPDATE = "update", "Update questions already in the bank"

    # `db_default`, here and below: a deploy migrates while the old code still runs, and the
    # old code's inserts name none of these columns (`docs/deployment.md`).
    kind = models.CharField(max_length=8, choices=Kind.choices, default=Kind.ADD, db_default=Kind.ADD)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    #: The names of the files it was made from, as they were uploaded.
    file_names = models.JSONField(default=list)
    created = models.PositiveIntegerField(default=0)
    skipped = models.PositiveIntegerField(default=0)
    pictures = models.PositiveIntegerField(default=0)
    #: The key of each picture it kept, so an undo removes them too.
    picture_keys = models.JSONField(default=list)
    undone_at = models.DateTimeField(null=True, blank=True)
    undone_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    #: How many questions the undo removed, or, for an update, put back as they were.
    removed = models.PositiveIntegerField(default=0)
    #: How many questions an update changed.
    updated = models.PositiveIntegerField(default=0, db_default=0)
    #: What an update changed, so it can be undone:
    #: `[{"question": pk, "fields": {"stem_image": [was, became], ...}}]`.
    changes = models.JSONField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        when = timezone.localtime(self.created_at).strftime("%d %b %Y, %H:%M")
        return f"Import {self.pk} of {when}: {', '.join(self.file_names)}"


#: How long an upload waits to be imported before it is removed.
KEEP_STAGED_FOR = timedelta(hours=24)


def _staged_until():
    return timezone.now() + KEEP_STAGED_FOR


class StagedImport(models.Model):
    """What one staff superuser has uploaded and not yet imported: one at a time each.

    `version` goes up with every change to its files, so an import is of the files that
    were checked and shown, and not of files changed since in another tab.
    """

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    #: What importing these files does: add new questions, or change pictures of those there.
    mode = models.CharField(
        max_length=8, choices=QuestionImport.Kind.choices,
        default=QuestionImport.Kind.ADD, db_default=QuestionImport.Kind.ADD,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    #: A day after the last file was added; then it is removed (`practice.staging.clear_expired`).
    expires_at = models.DateTimeField(default=_staged_until)
    version = models.PositiveIntegerField(default=1)
    #: The check of the files at `report_version`, kept so the page is not checked twice.
    report = models.JSONField(null=True, blank=True)
    report_version = models.PositiveIntegerField(default=0)
    #: A small WebP of each picture the check's first rows show, base64 by its name in
    #: lower case: the preview's thumbnails, sent without reading the zip again.
    thumbs = models.JSONField(default=dict, blank=True)

    def __str__(self):
        return f"Staged import of user {self.user_id}, version {self.version}"


class StagedFile(models.Model):
    """One file uploaded for an import, as it came: a CSV, a zip of pictures, or a zip of both."""

    class Role(models.TextChoices):
        CSV = "csv", "CSV of questions"
        PICTURES = "pictures", "Zip of pictures"
        BUNDLE = "bundle", "Zip with the CSV and the pictures"

    staging = models.ForeignKey(StagedImport, on_delete=models.CASCADE, related_name="files")
    #: Made by the page for this file, so a chunk sent twice is kept once.
    upload_id = models.UUIDField(unique=True)
    name = models.CharField(max_length=255)
    size = models.PositiveIntegerField()
    chunks = models.PositiveIntegerField()
    role = models.CharField(max_length=8, choices=Role.choices, blank=True)
    #: The CSV's name inside a zip of both, or blank.
    csv_name = models.CharField(max_length=255, blank=True)
    data = models.BinaryField(null=True, blank=True)
    complete = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["completed_at", "id"]

    def __str__(self):
        return self.name


class StagedChunk(models.Model):
    """One piece of a file on its way up; joined into the file when the last arrives."""

    file = models.ForeignKey(StagedFile, on_delete=models.CASCADE, related_name="pieces")
    index = models.PositiveIntegerField()
    data = models.BinaryField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["file", "index"], name="practice_staged_chunk_once")]
