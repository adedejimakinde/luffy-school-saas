"""HTTP for the office's teaching setup: subjects, this term's papers, and class teachers.

The screen at `/teaching/` and nothing else reads these. Tenant-host only; there is no school
slug in any path, for the reason `gradebook/api.py` gives. **Every route asks who is asking
before it looks anything up** (the oracle rule), with one sentence for every refusal, so
"you may not" and "there is no such subject" cannot be told apart by their wording.
`gradebook.curriculum` holds every rule.
"""

from typing import List, Optional

from django.http import Http404
from django.shortcuts import get_object_or_404
from ninja import Router, Schema

from academics.models import ClassGroup
from academics.sections import view_for
from accounts.models import Membership, Role
from accounts.session import session_auth
from schools import sections

from . import curriculum
from .models import Assessment, Score, Subject

router = Router(auth=session_auth)

_MAY_NOT = (
    "Subjects, papers and class teachers are set by a principal or an administrator of the school."
)


class MessageOut(Schema):
    detail: str


class PaperOut(Schema):
    assessment_id: int
    name: str
    max_score: int
    #: Whether anybody has a mark in it: if so, what it is out of cannot change and it cannot go.
    has_marks: bool


class SubjectOut(Schema):
    subject_id: int
    name: str
    code: str
    is_active: bool
    #: This term's papers, in print order.
    papers: List[PaperOut]
    #: Papers in every term. Above zero, the subject can only be retired, not removed.
    papers_ever: int
    section: str = sections.SECONDARY
    #: The levels that take it, as `LevelOut.number`; empty is every level of its section.
    levels: List[int] = []


class TeacherOut(Schema):
    membership_id: int
    name: str


class ClassOut(Schema):
    class_group_id: int
    name: str
    class_teacher_id: Optional[int] = None


class LevelOut(Schema):
    number: int
    name: str


class SectionOut(Schema):
    key: str
    label: str
    levels: List[LevelOut]
    #: Whether its subjects have papers: nursery's do not, until its report card comes.
    papers: bool = True


class TeachingOut(Schema):
    term_id: Optional[int] = None
    term: Optional[str] = None
    subjects: List[SubjectOut]
    classes: List[ClassOut]
    teachers: List[TeacherOut]
    #: The sections being looked at, for a school with more than junior and senior
    #: secondary (`docs/sections.md`); empty otherwise, and the page is what it was.
    sections: List[SectionOut] = []


class SubjectIn(Schema):
    name: str
    code: str
    is_active: bool = True
    #: Which section teaches it, and the levels that take it (empty is all of them).
    section: Optional[str] = None
    levels: Optional[List[int]] = None


class PaperIn(Schema):
    name: str
    max_score: int


class TeacherIn(Schema):
    membership_id: int


def _school_of(request):
    school = getattr(request, "school", None)
    if school is None:
        raise Http404("No teaching setup on this host.")
    return school


def _gate(request):
    """`(school, None)` for the office, `(school, refusal)` for anybody else."""
    school = _school_of(request)
    if not curriculum.can_shape(request.user, school):
        return school, (403, MessageOut(detail=_MAY_NOT))
    return school, None


def _subjects(term, view):
    papers = {}
    if term is not None:
        marked = set(
            Score.objects.filter(assessment__term=term).values_list("assessment_id", flat=True).distinct()
        )
        for a in Assessment.objects.filter(term=term):
            papers.setdefault(a.subject_id, []).append(
                PaperOut(assessment_id=a.pk, name=a.name, max_score=a.max_score, has_marks=a.pk in marked)
            )
    ever = {}
    for subject_id in Assessment.objects.values_list("subject_id", flat=True):
        ever[subject_id] = ever.get(subject_id, 0) + 1
    return [
        SubjectOut(
            subject_id=s.pk, name=s.name, code=s.code, is_active=s.is_active,
            papers=papers.get(s.pk, []), papers_ever=ever.get(s.pk, 0),
            section=s.section, levels=s.levels,
        )
        for s in view.subjects(Subject.objects.order_by("name"))
    ]


def _sections(school, view):
    if view.plain:
        return []
    return [
        SectionOut(
            key=group, label=sections.GROUP_LABELS[group], papers=group != sections.NURSERY,
            levels=[
                LevelOut(number=lv.number, name=lv.name)
                for lv in sections.levels_offered(school)
                if sections.group_of(lv.section) == group
            ],
        )
        for group in view.looking_at
    ]


def _overview(request, school):
    view = view_for(request)
    term = curriculum.current_term()
    teachers = curriculum.teachers_of(school)
    assigned = curriculum.class_teacher_ids(term) if term is not None else {}
    return TeachingOut(
        term_id=term.pk if term else None,
        term=str(term) if term else None,
        subjects=_subjects(term, view),
        classes=[
            ClassOut(class_group_id=g.pk, name=g.name, class_teacher_id=assigned.get(g.pk))
            for g in view.classes(ClassGroup.objects.filter(is_active=True))
        ],
        teachers=[TeacherOut(membership_id=m.pk, name=name) for m, name in teachers],
        sections=_sections(school, view),
    )


def _only_section(request, school) -> str:
    """Where a subject goes when the page did not say: the section being looked at."""
    view = view_for(request)
    return sections.SECONDARY if view.plain or view.shows_secondary else view.looking_at[0]


@router.get("/", response={200: TeachingOut, 403: MessageOut})
def overview(request):
    school, refused = _gate(request)
    if refused:
        return refused
    return 200, _overview(request, school)


def _doing(request, act):
    """Run a write, and say what the school's rules said. Returns `(status, body)`."""
    try:
        act()
    except curriculum.NotAllowedToShapeTheCurriculum:
        return 403, MessageOut(detail=_MAY_NOT)
    except curriculum.CurriculumRefused as exc:
        return 422, MessageOut(detail=str(exc))
    return None


_WRITE = {200: TeachingOut, 403: MessageOut, 404: MessageOut, 422: MessageOut}


@router.post("/subjects/", response=_WRITE)
def add_subject(request, payload: SubjectIn):
    school, refused = _gate(request)
    if refused:
        return refused
    failed = _doing(request, lambda: curriculum.create_subject_as(
        request.user, school, payload.name, payload.code,
        section=payload.section or _only_section(request, school), levels=payload.levels or (),
    ))
    return failed or (200, _overview(request, school))


@router.put("/subjects/{int:subject_id}/", response=_WRITE)
def change_subject(request, subject_id: int, payload: SubjectIn):
    school, refused = _gate(request)
    if refused:
        return refused
    subject = get_object_or_404(Subject, pk=subject_id)
    failed = _doing(
        request,
        lambda: curriculum.update_subject_as(
            request.user, school, subject, payload.name, payload.code, payload.is_active,
            levels=payload.levels,
        ),
    )
    return failed or (200, _overview(request, school))


@router.delete("/subjects/{int:subject_id}/", response=_WRITE)
def remove_subject(request, subject_id: int):
    school, refused = _gate(request)
    if refused:
        return refused
    subject = get_object_or_404(Subject, pk=subject_id)
    failed = _doing(request, lambda: curriculum.delete_subject_as(request.user, school, subject))
    return failed or (200, _overview(request, school))


@router.post("/subjects/{int:subject_id}/papers/", response=_WRITE)
def add_paper(request, subject_id: int, payload: PaperIn):
    school, refused = _gate(request)
    if refused:
        return refused
    subject = get_object_or_404(Subject, pk=subject_id)
    failed = _doing(
        request, lambda: curriculum.create_paper_as(request.user, school, subject, payload.name, payload.max_score)
    )
    return failed or (200, _overview(request, school))


@router.put("/papers/{int:assessment_id}/", response=_WRITE)
def change_paper(request, assessment_id: int, payload: PaperIn):
    school, refused = _gate(request)
    if refused:
        return refused
    paper = get_object_or_404(Assessment, pk=assessment_id)
    failed = _doing(
        request, lambda: curriculum.update_paper_as(request.user, school, paper, payload.name, payload.max_score)
    )
    return failed or (200, _overview(request, school))


@router.delete("/papers/{int:assessment_id}/", response=_WRITE)
def remove_paper(request, assessment_id: int):
    school, refused = _gate(request)
    if refused:
        return refused
    paper = get_object_or_404(Assessment, pk=assessment_id)
    failed = _doing(request, lambda: curriculum.delete_paper_as(request.user, school, paper))
    return failed or (200, _overview(request, school))


@router.put("/classes/{int:class_group_id}/teacher/", response=_WRITE)
def set_class_teacher(request, class_group_id: int, payload: TeacherIn):
    school, refused = _gate(request)
    if refused:
        return refused
    group = get_object_or_404(ClassGroup, pk=class_group_id)
    # Looked up in this school's own memberships, so another school's teacher is simply not found.
    teacher = Membership.objects.with_access().filter(
        pk=payload.membership_id, school=school, role=Role.TEACHER
    ).first()
    if teacher is None:
        return 422, MessageOut(detail="That is not one of this school's teachers.")
    failed = _doing(
        request, lambda: curriculum.assign_class_teacher_as(request.user, school, group, teacher)
    )
    return failed or (200, _overview(request, school))


@router.delete("/classes/{int:class_group_id}/teacher/", response=_WRITE)
def clear_class_teacher(request, class_group_id: int):
    school, refused = _gate(request)
    if refused:
        return refused
    group = get_object_or_404(ClassGroup, pk=class_group_id)
    failed = _doing(request, lambda: curriculum.clear_class_teacher_as(request.user, school, group))
    return failed or (200, _overview(request, school))


__all__ = ["router"]
