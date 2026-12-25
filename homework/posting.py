"""Posting a note or an assignment, moving its due date, and taking it down.

What a post says never changes afterwards, so a pupil's work always matches what was
asked. The due date can be moved and the post can be taken down, and each is written with
who did it and when.
"""

from datetime import datetime, timedelta

from django.db import transaction
from django.utils import timezone

from files.desk import NotUsable, one_name_each
from schools.sections import NURSERY

from . import access, uploads
from .models import MOST_MARKS, AnswerBy, DueChange, Post, PostFile, PostKind, PostRemoval

MAX_TITLE = 120
MAX_TEXT = 10_000


class Refused(Exception):
    """It cannot be done as asked. The sentence is for the person who asked."""


class NotYours(Refused):
    """This person may not, whatever they send."""


def name_of(user) -> str:
    return getattr(user, "full_name", "") or getattr(user, "username", "") or "Somebody"


def clean_text(text) -> str:
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if "\x00" in text:
        raise Refused("The text has a character that cannot be kept.")
    return text


def lagos_time(typed):
    """What a date and time field sends ("2027-01-15T16:00"), in the school's own time. None if blank."""
    typed = (typed or "").strip()
    if not typed:
        return None
    try:
        moment = datetime.fromisoformat(typed)
    except ValueError:
        raise Refused("Give the due date and time, for example 15 January 2027 at 16:00.")
    if timezone.is_aware(moment):
        raise Refused("Give the due date and time, for example 15 January 2027 at 16:00.")
    return timezone.make_aware(moment.replace(second=0, microsecond=0))


def _not_past(due, now):
    if due <= now:
        raise Refused("That due date has passed already. Choose a later one.")
    if due > now + timedelta(days=366):
        raise Refused("That due date is more than a year away. Check the year.")


def post_as(
    actor, school, *, kind, class_group_id, subject_id=None, title="", text="", files=(), due="",
    max_mark=None, late_allowed=False, answer_by="", now=None,
) -> Post:
    """Post one. Raises `NotYours` or `Refused`, with nothing written."""
    now = now or timezone.now()
    term = access.current_term()
    if term is None:
        raise Refused(access.NO_TERM)
    here = access.reach(actor, school, term)
    arm = next((a for a in access.arms_to_post_to(school, here) if a.group.pk == class_group_id), None)
    if arm is None:
        raise NotYours(access.NOT_YOUR_CLASS)
    subject = None
    if subject_id is not None:
        subject = next((s for s in arm.subjects if s.pk == subject_id), None)
        if subject is None:
            raise NotYours(access.NOT_YOUR_CLASS)

    if kind not in PostKind.values:
        raise Refused("Choose what to post.")
    if arm.nursery and kind == PostKind.ASSIGNMENT:
        raise Refused("A nursery class has notes and home activities, with no marks.")
    if not arm.nursery and kind == PostKind.ACTIVITY:
        raise Refused("Home activities are for nursery classes. Post a note or an assignment.")
    if subject is None and not (arm.nursery and arm.group.pk in here.arms):
        raise Refused("Choose the subject.")

    title = " ".join((title or "").split())
    text = clean_text(text)
    if not title:
        raise Refused("Give it a title, so the class knows what it is.")
    if len(title) > MAX_TITLE:
        raise Refused(f"The title can be at most {MAX_TITLE} characters.")
    if "\x00" in title:
        raise Refused("The title has a character that cannot be kept.")
    if len(text) > MAX_TEXT:
        raise Refused(f"The text can be at most {MAX_TEXT:,} characters.")
    if not text and not files:
        raise Refused("Write something, or add a file, so there is something to read.")

    due_at = lagos_time(due)
    asked = {}
    if kind == PostKind.ASSIGNMENT:
        if due_at is None:
            raise Refused("Give the due date and time.")
        if answer_by not in AnswerBy.values:
            raise Refused("Choose how the class answers.")
        if max_mark is None or not 1 <= max_mark <= MOST_MARKS:
            raise Refused(f"The maximum mark is a whole number from 1 to {MOST_MARKS}.")
        asked = {
            "max_mark": max_mark,
            "answer_by": answer_by,
            "late_allowed": bool(late_allowed) and answer_by != AnswerBy.IN_CLASS,
        }
    elif kind == PostKind.NOTE:
        due_at = None
    if due_at is not None:
        _not_past(due_at, now)

    with transaction.atomic():
        try:
            chosen = uploads.LESSON.take(actor.pk, list(files), fewest=0)
        except NotUsable as exc:
            raise Refused(str(exc))
        post = Post.objects.create(
            kind=kind, term=term, class_group=arm.group, class_name=arm.group.name,
            subject=subject, subject_name=subject.name if subject else "",
            title=title, text=text, due_at=due_at, by_id=actor.pk, by_name=name_of(actor), at=now, **asked,
        )
        PostFile.objects.bulk_create(
            PostFile(post=post, position=at, name=name, file_key=row.key, file_type=file_type, bytes=row.bytes)
            for at, ((row, _), (name, file_type)) in enumerate(zip(chosen, one_name_each(chosen)), start=1)
        )
    return post


def _mine(actor, school, post_id):
    """The post, locked, if this person teaches its class and subject. `NotYours` to one who
    may only read it, and None to anybody else."""
    found = access.post_for_staff(actor, school, post_id)
    if found is None:
        return None
    post, here = found
    if not here.teaches(post.subject_id, post.class_group_id):
        raise NotYours("Only a teacher of this class and subject can change this.")
    Post.objects.select_for_update().get(pk=post.pk)
    # Read again under the lock: somebody may have moved it or taken it down meanwhile.
    return Post.objects.as_it_is().get(pk=post.pk)


@transaction.atomic
def move_due_as(actor, school, post_id, due, *, now=None):
    """Move the due date. The new one is the date in force, and the old one stays on record."""
    now = now or timezone.now()
    post = _mine(actor, school, post_id)
    if post is None:
        return None
    if post.kind == PostKind.NOTE:
        raise Refused("A note has no due date.")
    if post.taken_down_at:
        raise Refused("This was taken down, so its due date cannot be moved.")
    due_at = lagos_time(due)
    if due_at is None:
        raise Refused("Give the new due date and time.")
    _not_past(due_at, now)
    if due_at == post.due_now:
        raise Refused("That is the due date it has now.")
    DueChange.objects.create(
        post=post, was=post.due_now, due_at=due_at, by_id=actor.pk, by_name=name_of(actor), at=now
    )
    return Post.objects.as_it_is().get(pk=post.pk)


@transaction.atomic
def take_down_as(actor, school, post_id, *, now=None):
    """Take it down. Families stop seeing it at once, and nothing is deleted."""
    post = _mine(actor, school, post_id)
    if post is None:
        return None
    if post.taken_down_at is None:
        PostRemoval.objects.create(post=post, by_id=actor.pk, by_name=name_of(actor), at=now or timezone.now())
    return Post.objects.as_it_is().get(pk=post.pk)


__all__ = [
    "MAX_TEXT",
    "MAX_TITLE",
    "NotYours",
    "Refused",
    "clean_text",
    "lagos_time",
    "move_due_as",
    "name_of",
    "post_as",
    "take_down_as",
]
