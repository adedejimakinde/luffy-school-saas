"""A pupil's work: sending it in, replacing it, and what is true of it now.

Late or not is decided here, by the server's clock against the due date in force, and
written on the row. Every version is a row of its own, so nothing a pupil sent is lost by
sending again, and the highest version is the one the teacher marks.

**One pupil's work for one post is one thing at a time.** Sending and marking take the same
lock (`hold()`), so a mark is never put on a version that was being replaced, and late work
is never taken a moment after it was marked.
"""

from dataclasses import dataclass, field
from typing import List, Optional

from django.db import connection, transaction
from django.utils import timezone

from files.desk import NotUsable, one_name_each

from . import uploads
from .models import AnswerBy, Mark, SentBy, Submission, SubmissionFile
from .posting import Refused, clean_text

MAX_ANSWER = 20_000

LATE = "The due time has passed, and late work is not taken for this assignment."
MARKED = "This has been marked, so it cannot be changed now."


class NotTaken(Refused):
    """Work is not taken for this now: too late, or marked already."""


def hold(post_id, student_id):
    """One pupil's work for one post, for the rest of this transaction. Per school's schema."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtext(%s))",
            [f"homework:{connection.schema_name}:{post_id}:{student_id}"],
        )


@dataclass
class Standing:
    """Where one pupil's work for one post is now."""

    latest: Optional[Submission] = None
    #: The latest mark on the latest version, or in class. None if that version has none yet.
    mark: Optional[Mark] = None
    #: The latest mark the family has been shown, whichever version it was for.
    shown: Optional[Mark] = None
    versions: List[Submission] = field(default_factory=list)
    marks: List[Mark] = field(default_factory=list)

    @property
    def returned(self) -> bool:
        """Has the family been shown the mark that counts now?"""
        return self.mark is not None and self.shown is not None and self.shown.pk == self.mark.pk

    def is_late(self, post) -> bool:
        """Late when it came, and still after the due date now that it may have moved."""
        return bool(self.latest and self.latest.late and self.latest.at > post.due_now)


def fold(submissions, marks) -> Standing:
    """The standing of one pupil from their rows, oldest first. `marks` with `returned` read."""
    out = Standing(versions=list(submissions), marks=list(marks))
    out.latest = out.versions[-1] if out.versions else None
    wanted = out.latest.pk if out.latest else None
    for mark in out.marks:
        if mark.submission_id == wanted:
            out.mark = mark
        if hasattr(mark, "returned"):
            out.shown = mark
    return out


def standings(posts, student_ids=None) -> dict:
    """`{(post id, student id): Standing}` for everybody with work or a mark. Two queries."""
    ids = [post.pk for post in posts]
    if not ids:
        return {}
    sent = Submission.objects.filter(post_id__in=ids)
    marks = Mark.objects.filter(post_id__in=ids).select_related("returned")
    if student_ids is not None:
        sent = sent.filter(student_membership_id__in=student_ids)
        marks = marks.filter(student_membership_id__in=student_ids)
    rows = {}
    for submission in sent.order_by("version"):
        rows.setdefault((submission.post_id, submission.student_membership_id), ([], []))[0].append(submission)
    for mark in marks.order_by("id"):
        rows.setdefault((mark.post_id, mark.student_membership_id), ([], []))[1].append(mark)
    return {key: fold(*both) for key, both in rows.items()}


def standing(post, student_id) -> Standing:
    return standings([post], [student_id]).get((post.pk, student_id), Standing())


def why_not_taken(post, now_at: Standing, now) -> str:
    """Why work cannot be sent or replaced now, or "". The one rule, for the screen and the server."""
    if not post.is_sent_in or post.taken_down_at is not None:
        return "Work is not sent in here for this one."
    if post.late_allowed:
        return MARKED if now_at.mark is not None else ""
    return LATE if now > post.due_now else ""


def submit(post, student, *, submitted_by, by, by_name, text="", files=(), now=None) -> Submission:
    """Take one version of `student`'s work for `post`, already shown to be theirs to send.

    `post` is as it is now (`Post.objects.as_it_is()`); `student` is their STUDENT membership
    and `by` whoever is signed in, whose uploads these must be. All or nothing.
    """
    with transaction.atomic():
        hold(post.pk, student.pk)
        # Read again under the lock: the due date may have moved while this waited.
        post = type(post).objects.as_it_is().get(pk=post.pk)
        now = now or timezone.now()
        before = standing(post, student.pk)
        why_not = why_not_taken(post, before, now)
        if why_not:
            raise NotTaken(why_not)
        chosen = []
        if post.answer_by == AnswerBy.TYPED:
            text = clean_text(text)
            if not text:
                raise Refused("Type your answer first.")
            if len(text) > MAX_ANSWER:
                raise Refused(f"The answer can be at most {MAX_ANSWER:,} characters.")
            if files:
                raise Refused("This assignment takes a typed answer, with no files.")
        else:
            text = ""
            try:
                chosen = uploads.WORK.take(by.pk, list(files))
            except NotUsable as exc:
                raise Refused(str(exc))
        made = Submission.objects.create(
            post=post, student_membership_id=student.pk, student_name=student.user.full_name,
            version=(before.latest.version if before.latest else 0) + 1,
            text=text, submitted_by=SentBy(submitted_by), by_id=by.pk, by_name=by_name,
            late=now > post.due_now, at=now,
        )
        SubmissionFile.objects.bulk_create(
            SubmissionFile(
                submission=made, position=at, name=name, file_key=row.key, file_type=file_type, bytes=row.bytes
            )
            for at, ((row, _), (name, file_type)) in enumerate(zip(chosen, one_name_each(chosen)), start=1)
        )
    return made


__all__ = [
    "LATE",
    "MARKED",
    "MAX_ANSWER",
    "NotTaken",
    "Standing",
    "fold",
    "hold",
    "standing",
    "standings",
    "submit",
    "why_not_taken",
]
