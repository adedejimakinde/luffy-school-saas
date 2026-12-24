"""Marking pupils' work and returning it.

A mark names the version it is for. If the pupil has replaced the work since the page was
opened the mark is refused, so nobody is marked on something they had already changed.
Changing a mark is another row, and a family sees one only once it has been returned.
"""

from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone

from academics.models import ClassPlacement
from accounts.models import LIVE_STATUSES, Membership, Role

from . import access
from .models import AnswerBy, Mark, MarkReturn
from .posting import NotYours, Refused, clean_text, name_of
from .work import Standing, hold, standing, standings

MAX_COMMENT = 1000


class WorkReplaced(Refused):
    """The version this mark was for is not the latest, or somebody else has marked it."""


@dataclass
class Row:
    """One pupil on an assignment's list."""

    student_id: int
    name: str
    standing: Standing
    #: Not in this arm any more. Their work is still here to be marked.
    moved: bool = False


def students_in(class_group_id, term, school) -> dict:
    """`{student id: name}`: the children placed in this arm this term who are still here."""
    placed = ClassPlacement.objects.filter(class_group_id=class_group_id, term=term).values_list(
        "student_membership_id", flat=True
    )
    return {
        m.pk: m.user.full_name
        for m in Membership.objects.filter(
            pk__in=list(placed), school=school, role=Role.STUDENT, status__in=LIVE_STATUSES
        ).select_related("user")
    }


def roster(post, school) -> list:
    """Everybody in the arm, and anybody who sent work in and has since moved, by name."""
    here = students_in(post.class_group_id, post.term, school)
    have = {student: s for (_, student), s in standings([post]).items()}
    rows = [Row(pk, name, have.pop(pk, Standing())) for pk, name in here.items()]
    for pk, theirs in have.items():
        known = theirs.latest or theirs.marks[-1]
        rows.append(Row(pk, known.student_name, theirs, moved=True))
    return sorted(rows, key=lambda row: (row.moved, row.name.casefold(), row.student_id))


def counts(posts, school) -> dict:
    """`{post id: {...}}` for a list of one class's posts: submitted, late, not submitted, to mark."""
    asked = [p for p in posts if p.is_assignment]
    have = standings(asked)
    arms = {}
    out = {}
    for post in asked:
        key = (post.class_group_id, post.term_id)
        if key not in arms:
            arms[key] = students_in(post.class_group_id, post.term, school)
        here = arms[key]
        theirs = {student: s for (post_id, student), s in have.items() if post_id == post.pk}
        sent = {student: s for student, s in theirs.items() if s.latest}
        marked = sum(1 for s in theirs.values() if s.mark)
        out[post.pk] = {
            "in_class": len(here),
            "submitted": len(sent),
            "late": sum(1 for s in sent.values() if s.is_late(post)),
            "not_submitted": len(set(here) - set(sent)) if post.is_sent_in else 0,
            "marked": marked,
            "to_mark": sum(1 for s in sent.values() if not s.mark) if post.is_sent_in else len(set(here) - set(theirs)),
            "returned": sum(1 for s in theirs.values() if s.returned),
        }
    return out


def _to_mark(actor, school, post_id):
    found = access.post_for_staff(actor, school, post_id)
    if found is None:
        return None
    post, here = found
    if not here.teaches(post.subject_id, post.class_group_id):
        raise NotYours("Only a teacher of this class and subject can mark this.")
    if not post.is_assignment:
        raise Refused("There is nothing to mark here.")
    return post


def mark_as(actor, school, post_id, student_id, *, mark, comment="", submission_id=None, seen_mark_id=None, now=None):
    """Mark one pupil's latest version. None if there is no such post or pupil for this person.

    `submission_id` is the version on the teacher's screen and `seen_mark_id` the mark it
    showed, so neither a replaced answer nor another teacher's mark is written over unseen.
    """
    post = _to_mark(actor, school, post_id)
    if post is None:
        return None
    comment = clean_text(comment)
    if len(comment) > MAX_COMMENT:
        raise Refused(f"The comment can be at most {MAX_COMMENT:,} characters.")
    if isinstance(mark, bool) or not isinstance(mark, int) or not 0 <= mark <= post.max_mark:
        raise Refused(f"The mark is a whole number from 0 to {post.max_mark}.")
    with transaction.atomic():
        hold(post.pk, student_id)
        now_at = standing(post, student_id)
        if post.answer_by == AnswerBy.IN_CLASS:
            name = students_in(post.class_group_id, post.term, school).get(student_id)
            if name is None and now_at.marks:
                name = now_at.marks[-1].student_name
            if name is None:
                return None
        elif now_at.latest is None:
            if student_id in students_in(post.class_group_id, post.term, school):
                raise Refused("Nothing has been submitted yet, so there is nothing to mark.")
            return None
        else:
            name = now_at.latest.student_name
            if submission_id != now_at.latest.pk:
                raise WorkReplaced("The work was replaced after you opened it. This is the new version: mark this one.")
        if (now_at.mark.pk if now_at.mark else None) != seen_mark_id:
            raise WorkReplaced("Another teacher marked this after you opened it. Look at their mark first.")
        if now_at.mark and (now_at.mark.mark, now_at.mark.comment) == (mark, comment):
            return now_at.mark
        return Mark.objects.create(
            post=post, submission=now_at.latest, student_membership_id=student_id, student_name=name,
            mark=mark, comment=comment, by_id=actor.pk, by_name=name_of(actor), at=now or timezone.now(),
        )


def return_as(actor, school, post_id, student_ids=None, *, now=None):
    """Show the marks to the pupils and parents: these pupils', or everybody's marked so far.

    Returns how many were shown now, or None if this person has no such post.
    """
    post = _to_mark(actor, school, post_id)
    if post is None:
        return None
    if post.taken_down_at:
        raise Refused("This was taken down, so there is nobody to show the marks to.")
    shown = 0
    wanted = student_ids if student_ids is not None else [s for _, s in standings([post])]
    for student_id in sorted(set(wanted)):
        with transaction.atomic():
            hold(post.pk, student_id)
            now_at = standing(post, student_id)
            if now_at.mark is None or now_at.returned:
                continue
            MarkReturn.objects.create(
                mark=now_at.mark, by_id=actor.pk, by_name=name_of(actor), at=now or timezone.now()
            )
            shown += 1
    return shown


__all__ = [
    "MAX_COMMENT",
    "Row",
    "WorkReplaced",
    "counts",
    "mark_as",
    "return_as",
    "roster",
    "students_in",
]
