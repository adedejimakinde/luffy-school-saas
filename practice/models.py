"""What the free CBT practice keeps: its questions, and two counts per subject a day.

Both are in the **public schema** (`settings.SHARED_APPS`), and in no school's: the
practice belongs to the platform, it has no school context and no login, and it
never reads or writes a school's tables (`practice/tests/test_separation.py`).

Nothing about a person who practises is kept. A test's answers and score stay in
their browser; the server keeps only how many tests were started and finished, by
subject, mode and day (`PracticeCount`), with no address, device, cookie or time
of day.
"""

from django.core.exceptions import ValidationError
from django.db import models

from .subjects import CHOICES

LETTERS = "ABCD"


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
    option_a = models.TextField("Option A")
    option_b = models.TextField("Option B")
    option_c = models.TextField("Option C")
    option_d = models.TextField("Option D")
    answer = models.CharField(max_length=1, choices=Answer.choices)
    explanation = models.TextField()
    reviewer = models.CharField(max_length=120, blank=True)
    reviewed_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.DRAFT)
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
        ]

    def __str__(self):
        return f"{self.get_subject_display()}: {self.stem[:60]}"

    @property
    def options(self):
        return [self.option_a, self.option_b, self.option_c, self.option_d]

    @property
    def answer_index(self):
        return LETTERS.index(self.answer)

    def clean(self):
        super().clean()
        errors = {}
        texts = [" ".join(str(o or "").split()).lower() for o in self.options]
        if all(texts) and len(set(texts)) < 4:
            errors["option_d"] = "The four options must all be different."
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
