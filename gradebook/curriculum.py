"""What a school teaches: its subjects, this term's papers, and who is class teacher.

The office's three small writes, each of which had a model, a constraint and no writer: only
`seed_demo` could make a subject or a paper, so a real school could not start a term. Every
function here asks **who is asking** first, as `academics.services` does, and the set it asks
is `academics.services.SETUP_ROLES` (a principal or an administrator), for that module's
reason: this is office work, and a teacher who could make a paper could change what every
child's total is out of.

## What may change, and what may not

- A subject can be renamed, recoded and retired at any time. It can be **removed** only while
  no paper, in any term, names it: a paper's marks name the subject, and `PROTECT` says so in
  the database. A subject that has been taught is retired, not removed.
- A paper belongs to the **current term**. It can be renamed whenever (a released card keeps
  the name it printed, `docs/operating-rules.md` rule 2). What it is **out of** is the
  denominator of every percentage built on it, so that changes only while nobody has a mark
  in it, and it is removed only then too.
- Who teaches which subject to which class is not set here but on its own page, by the
  principal (`gradebook.assignments`); until a term has had one, any teacher may mark any paper.
  The assignment made here is the class teacher, per class and term, who submits the class's
  results.
"""

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Max

from academics import services as academics
from academics.models import ClassGroup, Term
from schools import sections
from schools.sections import NURSERY, SECONDARY

from .models import Assessment, Score, Subject


class NotAllowedToShapeTheCurriculum(Exception):
    """The caller is not a principal or an administrator of this school."""


class CurriculumRefused(Exception):
    """The request is well formed and the school's own rules say no. The message is the reason."""


def can_shape(actor, school) -> bool:
    """May `actor` make, change or remove subjects and papers at `school`?"""
    return academics.can_set_up(actor, school)


def _require_authority(actor, school):
    if not can_shape(actor, school):
        raise NotAllowedToShapeTheCurriculum(
            f"{actor} may not change the subjects and papers at {school}. That is done by "
            f"a principal or an administrator of the school."
        )


def _clean(row, what):
    """`full_clean()` and a unique-name collision, as one sentence."""
    try:
        row.full_clean()
        with transaction.atomic():
            row.save()
    except ValidationError as exc:
        raise CurriculumRefused((exc.messages or [str(exc)])[0]) from exc
    except IntegrityError as exc:
        raise CurriculumRefused(f"That {what} is already in use.") from exc
    return row


def _text(value, what, longest):
    text = " ".join(str(value or "").split())
    if not text:
        raise CurriculumRefused(f"A {what} needs a name." if what == "subject" else "A paper needs a name.")
    if len(text) > longest:
        raise CurriculumRefused(f"A {what} name is at most {longest} characters.")
    return text


def _code(value):
    code = "".join(str(value or "").split()).upper()
    if not code:
        raise CurriculumRefused("A subject needs a short code, like MTH.")
    if len(code) > 16:
        raise CurriculumRefused("A subject code is at most 16 characters.")
    return code


def _taken(field, value, section, *, besides=None):
    """Is this name or code another subject's in the same section? Primary has its own
    Mathematics beside Secondary's (`docs/sections.md`)."""
    rows = Subject.objects.filter(**{f"{field}__iexact": value, "section": section})
    if besides is not None:
        rows = rows.exclude(pk=besides)
    return rows.exists()


# -- subjects ---------------------------------------------------------------------------------


def _levels(school, section, wanted) -> list:
    """The levels that take a subject, as numbers. Empty is every level of the section."""
    offered = [lv.number for s in sections.sections_in(section) for lv in sections.levels(school, s)]
    chosen = sorted(set(wanted or ()))
    if any(number not in offered for number in chosen):
        raise CurriculumRefused("Choose levels from the list.")
    return [] if len(chosen) == len(offered) else chosen


def create_subject_as(actor, school, name, code, *, section=SECONDARY, levels=()):
    _require_authority(actor, school)
    if section not in sections.groups(school):
        raise CurriculumRefused("Choose one of the sections your school runs.")
    name, code = _text(name, "subject", 100), _code(code)
    if _taken("name", name, section):
        raise CurriculumRefused(f"{name} is already a subject here.")
    if _taken("code", code, section):
        raise CurriculumRefused(f"The code {code} is already used by another subject.")
    return _clean(
        Subject(name=name, code=code, section=section, levels=_levels(school, section, levels)), "subject"
    )


def update_subject_as(actor, school, subject, name, code, is_active, *, levels=None):
    """`levels` is left as it is when it is None."""
    _require_authority(actor, school)
    section = subject.section
    name, code = _text(name, "subject", 100), _code(code)
    if _taken("name", name, section, besides=subject.pk):
        raise CurriculumRefused(f"{name} is already a subject here.")
    if _taken("code", code, section, besides=subject.pk):
        raise CurriculumRefused(f"The code {code} is already used by another subject.")
    subject.name, subject.code, subject.is_active = name, code, bool(is_active)
    if levels is not None:
        subject.levels = _levels(school, section, levels)
    return _clean(subject, "subject")


def delete_subject_as(actor, school, subject):
    _require_authority(actor, school)
    with transaction.atomic():
        if Assessment.objects.select_for_update().filter(subject=subject).exists():
            raise CurriculumRefused(
                f"{subject.name} has papers, so it cannot be removed. Mark it as no longer taught instead."
            )
        subject.delete()


# -- papers (this term's assessments) ---------------------------------------------------------


def current_term():
    return Term.objects.filter(is_current=True).first()


def _marks_in(assessment) -> int:
    return Score.objects.filter(assessment=assessment).count()


def _out_of(value):
    try:
        out_of = int(value)
    except (TypeError, ValueError):
        raise CurriculumRefused("What a paper is out of is a whole number, like 20.")
    if not 1 <= out_of <= 1000:
        raise CurriculumRefused("A paper is out of at least 1 and at most 1000 marks.")
    return out_of


def _require_no_class_in_the_chain(term, subject, doing):
    """Refuse while a class marked in this subject has results with a signatory.

    A child is whole in a subject only with a mark in every one of its papers
    (`results.positions`). So a paper added to Mathematics while JSS 2A is
    submitted, checked or approved makes Mathematics incomplete for all of
    JSS 2A, and the new paper cannot be marked because the sheet is locked: the
    class would release with no Mathematics total and nobody ranked. Removing
    an unmarked paper moves the same totals the other way. Audit finding F-02.

    **"A subject in a class" is read off the marks**, as `class_results()`
    reads it: the class has the subject when a child on its roster has a mark
    in it this term. There is no other record of which class takes what, and a
    class with no mark in the subject is not changed by its papers.

    A draft, an unopened class and a released class do not refuse. A released
    card is frozen and a paper cannot reach it.

    **The term's sheets are locked, and the caller writes in the same
    transaction**, so a submit either lands first and is seen here or waits.
    `order_by("pk")` for the reason `academics.services` gives. Must be called
    inside `transaction.atomic()`.

    A late import: `results` imports this app.
    """
    from academics.models import ClassPlacement
    from results.models import ResultSheet, SheetState

    in_the_chain = {
        SheetState.SUBMITTED: "are waiting for approval",
        SheetState.CHECKED: "are waiting for approval",
        SheetState.APPROVED: "have been approved",
    }
    sheets = (
        ResultSheet.objects.select_for_update(of=("self",))
        .filter(term=term)
        .order_by("pk")
    )
    for sheet in sheets:
        if sheet.state not in in_the_chain:
            continue
        roster = ClassPlacement.objects.filter(
            term=term, class_group_id=sheet.class_group_id
        ).values("student_membership_id")
        if Score.objects.filter(
            assessment__term=term,
            assessment__subject=subject,
            student_membership_id__in=roster,
        ).exists():
            raise CurriculumRefused(
                f"{sheet.class_group}'s results {in_the_chain[sheet.state]}. "
                f"Send them back first to {doing} {subject.name}."
            )


def _require_not_the_oyo_sheet(term, subject, doing):
    """The Oyo State sheet's seven papers are the Ministry's, and are not reshaped here.

    `docs/oyo-template.md`. A term on the Oyo scheme has exactly the sheet's papers
    (`results.oyo.PAPERS`): another paper, or a part out of more than 10, would
    make a CA that is not the Ministry's. Renaming is refused too, so the papers
    keep the names the sheet prints.
    """
    from results import oyo

    if subject.section == SECONDARY and oyo.is_oyo_term(term):
        raise CurriculumRefused(
            f"This term is on the Oyo State sheet, whose papers are fixed by the Ministry, "
            f"so you cannot {doing} here."
        )


def create_paper_as(actor, school, subject, name, max_score):
    _require_authority(actor, school)
    term = current_term()
    if term is None:
        raise CurriculumRefused("No term is open, so there is nothing to add a paper to. Set the current term first.")
    if subject.section == NURSERY:
        raise CurriculumRefused("Nursery has no papers yet: the nursery report is coming soon.")
    _require_not_the_oyo_sheet(term, subject, "add a paper")
    name, out_of = _text(name, "paper", 64), _out_of(max_score)
    if Assessment.objects.filter(term=term, subject=subject, name__iexact=name).exists():
        raise CurriculumRefused(f"{subject.name} already has a paper called {name} this term.")
    with transaction.atomic():
        _require_no_class_in_the_chain(term, subject, "add a paper to")
        last = Assessment.objects.filter(term=term, subject=subject).aggregate(m=Max("position"))["m"]
        paper = Assessment(
            term=term, subject=subject, name=name, max_score=out_of,
            position=0 if last is None else last + 10,
        )
        return _clean(paper, "paper")


def update_paper_as(actor, school, paper, name, max_score):
    _require_authority(actor, school)
    name, out_of = _text(name, "paper", 64), _out_of(max_score)
    with transaction.atomic():
        paper = Assessment.objects.select_for_update().get(pk=paper.pk)
        if paper.part:
            _require_not_the_oyo_sheet(paper.term, paper.subject, "change one of its papers")
        if (
            Assessment.objects.filter(term=paper.term, subject=paper.subject, name__iexact=name)
            .exclude(pk=paper.pk)
            .exists()
        ):
            raise CurriculumRefused(f"{paper.subject.name} already has a paper called {name} this term.")
        if out_of != paper.max_score and _marks_in(paper):
            raise CurriculumRefused(
                f"{paper.name} already has marks, so what it is out of cannot change. "
                f"You can still rename it."
            )
        paper.name, paper.max_score = name, out_of
        return _clean(paper, "paper")


def delete_paper_as(actor, school, paper):
    _require_authority(actor, school)
    with transaction.atomic():
        paper = Assessment.objects.select_for_update().get(pk=paper.pk)
        if paper.part:
            _require_not_the_oyo_sheet(paper.term, paper.subject, "remove one of its papers")
        if _marks_in(paper):
            raise CurriculumRefused(f"{paper.name} already has marks, so it cannot be removed.")
        _require_no_class_in_the_chain(paper.term, paper.subject, "remove a paper from")
        paper.delete()


# -- class teachers ---------------------------------------------------------------------------


def teachers_of(school):
    """The school's teachers who can act now: `[(membership, name)]`, by name."""
    from accounts.models import Membership, Role

    rows = (
        Membership.objects.with_access()
        .filter(school=school, role=Role.TEACHER)
        .select_related("user")
    )
    named = [(m, m.display_name or m.user.full_name or m.user.username) for m in rows]
    return sorted(named, key=lambda pair: pair[1].lower())


def class_teacher_ids(term):
    """`{class_group_id: teacher_membership_id}` for the term."""
    from academics.models import ClassTeacher

    return dict(
        ClassTeacher.objects.filter(term=term).values_list("class_group_id", "teacher_membership_id")
    )


def assign_class_teacher_as(actor, school, class_group, membership):
    term = current_term()
    if term is None:
        raise CurriculumRefused("No term is open, so there is no one to be class teacher of. Set the current term first.")
    try:
        return academics.assign_class_teacher_as(actor, class_group, term, membership)
    except academics.NotAllowedToAssignClassTeachers as exc:
        raise NotAllowedToShapeTheCurriculum(str(exc)) from exc
    except academics.NotThisSchoolsTeacher as exc:
        raise CurriculumRefused("That is not one of this school's teachers.") from exc


def clear_class_teacher_as(actor, school, class_group):
    term = current_term()
    if term is None:
        return False
    try:
        return academics.unassign_class_teacher_as(actor, school, class_group, term)
    except academics.NotAllowedToAssignClassTeachers as exc:
        raise NotAllowedToShapeTheCurriculum(str(exc)) from exc


__all__ = [
    "CurriculumRefused",
    "NotAllowedToShapeTheCurriculum",
    "assign_class_teacher_as",
    "can_shape",
    "clear_class_teacher_as",
    "class_teacher_ids",
    "create_paper_as",
    "create_subject_as",
    "current_term",
    "delete_paper_as",
    "delete_subject_as",
    "teachers_of",
    "update_paper_as",
    "update_subject_as",
]
