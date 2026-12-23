"""The Open Day mark on the Oyo State sheet: entered once by the class teacher.

`docs/oyo-template.md`. Open Day is one of the sheet's six CA parts, out of 10, and
it is a fact about the child's term rather than about one subject: the class
teacher enters it once per child per term and it is **copied to the Open Day paper
of every subject** that term, including subjects the child does not take. It is
read-only in a subject teacher's grid (`services.set_score_as()` refuses it).

An Open Day mark on its own never makes a subject count: a subject counts for a
child only once the child has another mark in it (`results.positions._subject_totals()`,
`results.national_ca`), so the copy in a subject the child does not take is inert.

Every write goes through `services.set_score()` and `services.clear_score()`, so
the Open Day marks keep every guard the other marks have: the sheet must be in
draft, the card must not have gone home, the database's release trigger holds,
and the write is recorded with who made it. All the copies are written in one
transaction, or none is.
"""

from django.db import transaction

from academics import services as academics
from accounts.models import Role

from . import services
from .models import Assessment, PaperPart, Score


class OpenDayError(services.GradebookError):
    """The Open Day mark was not written."""


class NotTheClassTeacher(services.NotAllowedToMark):
    """Only the class teacher of the child's class enters the Open Day mark."""


def papers(term):
    """Every Open Day paper of the term, one per subject on the Oyo sheet."""
    return list(
        Assessment.objects.filter(term=term, part=PaperPart.OPEN_DAY)
        .select_related("subject")
        .order_by("subject__name", "pk")
    )


def mark_of(membership, term):
    """The child's Open Day mark this term, or None when it has not been entered.

    The copies agree unless a subject was given the sheet's papers after the mark
    was entered; then the mark is the highest copy, and saving it again copies it
    to every subject.
    """
    values = list(
        Score.objects.filter(
            assessment__term=term,
            assessment__part=PaperPart.OPEN_DAY,
            student_membership_id=getattr(membership, "pk", membership),
        ).values_list("value", flat=True)
    )
    return max(values) if values else None


def may_enter(actor, membership, term) -> bool:
    """Is `actor` the class teacher of the class this child sits in this term?"""
    school = membership.school
    if not getattr(actor, "is_authenticated", False):
        return False
    teacher_id = actor.membership_id_at(school, Role.TEACHER)
    placement = academics.placement_of(membership.pk, term)
    if teacher_id is None or placement is None:
        return False
    return academics.is_class_teacher(teacher_id, placement.class_group, term)


def _require_the_class_teacher(actor, membership, term):
    if not may_enter(actor, membership, term):
        raise NotTheClassTeacher(
            "The Open Day mark is entered by the class teacher of the child's class."
        )


def set_as(actor, membership, term, value):
    """Enter or change the child's Open Day mark, in every subject of the term.

    `value` is a whole number from 0 to 10, or None to take the mark back.
    Returns the number of subjects written.
    """
    from results import oyo
    from results.models import CardTemplate

    _require_the_class_teacher(actor, membership, term)
    if oyo.scheme_for(term, academics.placement_of(membership.pk, term).class_group) != CardTemplate.OYO:
        raise OpenDayError("Open Day is a part of the Oyo State sheet, and this term is on another.")
    if value is not None and (isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 10):
        raise services.InvalidScore("The Open Day mark is a whole number from 0 to 10.")
    found = papers(term)
    if not found:
        raise OpenDayError("This term has no Open Day papers yet. The principal sets up the sheet's papers.")
    with transaction.atomic():
        for paper in found:
            if value is None:
                services.clear_score(paper, membership, expected_version=services.ANY_VERSION, by=actor)
            else:
                services.set_score(paper, membership, value, expected_version=services.ANY_VERSION, by=actor)
    return len(found)


__all__ = [
    "NotTheClassTeacher",
    "OpenDayError",
    "mark_of",
    "may_enter",
    "papers",
    "set_as",
]
