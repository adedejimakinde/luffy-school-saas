"""The national CA upload: a check before it, the file for it, and a record of it.

`docs/national-ca.md`. From the 2026/2027 session, public and approved private
secondary schools upload each term's CA to the exam bodies' portals, linked to
NEDI (first term by January 2027, second by April, third by August). Each record
carries the learner's NLIN, the school's NSIN, the term and session, the CA, the
CA total, the teacher's name and the date the record was entered. No file format
or API has been published, so this is **an export and a pre-upload check, not an
integration**: nothing here talks to a portal.

## Who

The principal, the administrator and the EMIS officer use the page
(`may_use()`). Marking a class uploaded is the principal's or the EMIS
officer's (`may_mark_uploaded()`); reopening it is the principal's alone, with a
written reason (`may_reopen()`). CA from a child's previous school is added by
the principal or the EMIS officer (`may_add_prior_ca()`).

## What counts as CA

Every paper of the term but the one named Exam, the split the cards and the
broadsheet make (`broadsheet._is_exam`). A class's subjects are the ones its
children were marked in this term and the ones somebody is down to teach it
(`gradebook.SubjectTeacher`).

**On the Oyo State sheet** (`docs/oyo-template.md`) the CA total is **CA /30**, the
six parts' sum divided by 2, exactly (25.5 stays 25.5), and the CA maximum is 30.
The Open Day mark is copied to every subject, so on its own it never counts: it
does not put a subject on a class's list, and a child whose only mark in a subject
is Open Day has no CA in it.

## Only approved scores go in the file

The approval chain decides per class and term (`ResultSheet`): a class whose
sheet is approved or released is in the file, from its stored marks exactly as
they are; any other class is left out and the check says why. The chain itself
is not touched.

## Marked as uploaded, the CA stays as it went

`mark_uploaded_as()` writes a `NationalCaUpload` and one cell for every CA paper
of every child on the roster, so the lock asks what went up rather than where a
child sits now (`docs/operating-rules.md` rule 1). The gradebook refuses a change
to a covered mark with a sentence, and a trigger refuses it from anywhere else.
The principal reopens it with a reason (`reopen_as()`), and the class can be
marked uploaded again afterwards. Every export, upload and reopen is written to
the setup log (`audit`).
"""

import csv
import io
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from django.db import transaction
from django.utils import timezone

from academics import national
from academics.models import ClassGroup, ClassPlacement, StudentDetails, Term, TermName
from accounts.models import Membership, Role
from schools.sections import SECONDARY, sections_in

from .models import (
    ClassYear,
    NationalCaReopen,
    NationalCaUpload,
    NationalCaUploadCell,
    PriorSchoolCa,
    ResultSheet,
    SheetState,
)

#: Who uses the page by role. The EMIS officer too, by naming.
USING_ROLES = frozenset({Role.PRINCIPAL.value, Role.ADMIN.value})
#: Who marks a class uploaded by role. The EMIS officer too.
MARKING_ROLES = frozenset({Role.PRINCIPAL.value})
#: Who reopens uploaded CA. Nobody else, by naming or otherwise.
REOPENING_ROLES = frozenset({Role.PRINCIPAL.value})

APPROVED = frozenset({SheetState.APPROVED.value, SheetState.RELEASED.value})

#: Where a class's results are in the approval chain, in the words the page uses.
STATE_WORDS = {
    SheetState.DRAFT.value: "not yet submitted",
    SheetState.SUBMITTED.value: "submitted, waiting for the vice principal",
    SheetState.CHECKED.value: "checked, waiting for the principal",
    SheetState.APPROVED.value: "approved",
    SheetState.RELEASED.value: "approved and released",
}

MAY_NOT_USE = (
    "The national CA upload is prepared by the principal, an administrator or the school's EMIS officer."
)
MAY_NOT_MARK = "A class is marked as uploaded by the principal or the school's EMIS officer."
MAY_NOT_REOPEN = "Uploaded CA is reopened by the principal alone."
MAY_NOT_ADD_PRIOR = "CA from a previous school is added by the principal or the school's EMIS officer."

XLSX, CSV = "xlsx", "csv"
FORMATS = (XLSX, CSV)


class NationalCaRefused(Exception):
    """The request cannot be done as asked. The message is for the person."""


class NotAllowed(Exception):
    pass


# -- who ---------------------------------------------------------------------------


def _roles(actor, school) -> set:
    if not getattr(actor, "is_authenticated", False) or school is None:
        return set()
    return set(actor.roles_at(school))


def may_use(actor, school) -> bool:
    return bool(_roles(actor, school) & USING_ROLES) or national.is_emis_officer(actor, school)


def may_mark_uploaded(actor, school) -> bool:
    return bool(_roles(actor, school) & MARKING_ROLES) or national.is_emis_officer(actor, school)


def may_reopen(actor, school) -> bool:
    return bool(_roles(actor, school) & REOPENING_ROLES)


may_add_prior_ca = may_mark_uploaded


def _require(allowed, message):
    if not allowed:
        raise NotAllowed(message)


# -- the class and its CA ---------------------------------------------------------------


def is_ca(paper_name) -> bool:
    from .broadsheet import _is_exam

    return not _is_exam(paper_name)


def covering_upload(assessment, student_membership_id) -> Optional[NationalCaUpload]:
    """The upload, not reopened, that covered this child's mark on this CA paper."""
    if not is_ca(assessment.name):
        return None
    return (
        NationalCaUpload.objects.filter(
            term_id=assessment.term_id,
            cells__assessment_id=assessment.pk,
            cells__student_membership_id=student_membership_id,
            reopen__isnull=True,
        )
        .order_by("-at", "-id")
        .first()
    )


@dataclass
class _Term:
    """Everything one term's check and file need, read once for every class."""

    term: object
    classes: list
    #: class id -> [student ids], in name order.
    rosters: dict
    names: dict
    references: dict
    #: student id -> (nin, nlin)
    ids: dict
    sheets: dict
    #: subject id -> [CA assessments in print order]
    papers: dict
    subject_names: dict
    #: (student, assessment) -> Score
    scores: dict
    #: (class id, subject id) -> [teacher membership ids]
    teachers: dict
    teacher_names: dict
    #: class id -> [subject ids], in name order.
    subjects: dict
    out_of_range: list = field(default_factory=list)
    #: subject id -> [its exam papers], for the Oyo sheet's Open Day rule.
    exams: dict = field(default_factory=dict)


def _read(term, classes) -> _Term:
    from gradebook.models import Assessment, Score, Subject, SubjectTeacher

    class_ids = [c.pk for c in classes]
    placements = list(
        ClassPlacement.objects.filter(term=term, class_group_id__in=class_ids).values_list(
            "class_group_id", "student_membership_id"
        )
    )
    student_ids = [s for _, s in placements]
    members = {
        m.pk: m
        for m in Membership.objects.filter(pk__in=student_ids, role=Role.STUDENT).select_related("user")
    }
    names = {pk: (m.display_name or m.user.full_name or "") for pk, m in members.items()}
    references = {pk: m.reference for pk, m in members.items()}
    rosters = {c.pk: [] for c in classes}
    for class_id, student_id in placements:
        if student_id in members:
            rosters[class_id].append(student_id)
    for class_id in rosters:
        rosters[class_id].sort(key=lambda s: (names.get(s, "").casefold(), s))

    details = {
        row[0]: (row[1], row[2])
        for row in StudentDetails.objects.filter(student_membership_id__in=student_ids).values_list(
            "student_membership_id", "nin", "nlin"
        )
    }
    sheets = {
        s.class_group_id: s for s in ResultSheet.objects.filter(term=term, class_group_id__in=class_ids).order_by()
    }
    assessments = list(
        Assessment.objects.filter(term=term).select_related("subject").order_by("subject__name", "position", "id")
    )
    papers, exams = {}, {}
    for a in assessments:
        if is_ca(a.name):
            papers.setdefault(a.subject_id, []).append(a)
        else:
            exams.setdefault(a.subject_id, []).append(a)
    subject_names = {a.subject_id: a.subject.name for a in assessments}

    from gradebook.models import PaperPart

    scores, marked = {}, {}
    class_of = {s: c for c, s in placements}
    for score in Score.objects.filter(assessment__term=term, student_membership_id__in=student_ids).select_related(
        "assessment__subject"
    ):
        scores[(score.student_membership_id, score.assessment_id)] = score
        class_id = class_of.get(score.student_membership_id)
        # An Open Day mark is a copy in every subject, and on its own puts none on the list.
        if class_id is not None and score.assessment.part != PaperPart.OPEN_DAY:
            marked.setdefault(class_id, set()).add(score.assessment.subject_id)

    teachers = {}
    for row in SubjectTeacher.objects.filter(term=term, class_group_id__in=class_ids).values_list(
        "class_group_id", "subject_id", "teacher_membership_id"
    ):
        teachers.setdefault((row[0], row[1]), []).append(row[2])
    teacher_ids = {t for ids in teachers.values() for t in ids}
    teacher_names = {
        m.pk: (m.display_name or m.user.full_name or m.user.username)
        for m in Membership.objects.filter(pk__in=teacher_ids).select_related("user")
    }
    missing_names = {sid for (_, sid) in teachers} - set(subject_names)
    if missing_names:
        subject_names.update(dict(Subject.objects.filter(pk__in=missing_names).values_list("pk", "name")))

    subjects = {}
    for c in classes:
        ids = set(marked.get(c.pk, set())) | {sid for (cid, sid) in teachers if cid == c.pk}
        subjects[c.pk] = sorted(ids, key=lambda sid: (subject_names.get(sid, "").casefold(), sid))

    out_of_range = [
        s for s in scores.values() if s.value > s.assessment.max_score
    ]
    return _Term(
        term=term, classes=list(classes), rosters=rosters, names=names, references=references,
        ids=details, sheets=sheets, papers=papers, subject_names=subject_names, scores=scores,
        teachers=teachers, teacher_names=teacher_names, subjects=subjects, out_of_range=out_of_range,
        exams=exams,
    )


#: The Federal upload, and the exam bodies' sheets, are for JSS and SS (`docs/sections.md`).
SECONDARY_SECTIONS = sections_in(SECONDARY)
NOT_SECONDARY = "This page is for JSS and SS classes, and your school runs no secondary section."


def secondary_classes():
    """This school's JSS and SS classes: the only ones any of these pages reads."""
    return ClassGroup.objects.filter(section__in=SECONDARY_SECTIONS)


def classes_for(class_group_id=None) -> list:
    """The one class asked for, or every class still taught."""
    if class_group_id:
        group = ClassGroup.objects.filter(pk=class_group_id).first()
        if group is None:
            raise NationalCaRefused("That class is not one of this school's.")
        if group.section not in SECONDARY_SECTIONS:
            raise NationalCaRefused(f"National CA is for JSS and SS classes, and {group.name} is not one.")
        return [group]
    return list(secondary_classes().filter(is_active=True))


def _state_of(read, class_id) -> str:
    sheet = read.sheets.get(class_id)
    return sheet.state if sheet else SheetState.DRAFT.value


def is_approved(read, class_id) -> bool:
    return _state_of(read, class_id) in APPROVED


# -- the readiness check -------------------------------------------------------------------


@dataclass
class Problem:
    """One thing to fix before uploading, in plain words, with where to fix it."""

    key: str
    title: str
    items: list = field(default_factory=list)
    fix_label: str = ""
    fix_href: str = ""


def _item(text, href=""):
    return {"text": text, "href": href}


def _roll_link(student_id) -> str:
    return f"/roll/?child={int(student_id)}"


def readiness(term, classes) -> list:
    """Every problem standing between these classes' CA and a clean upload. Writes nothing.

    In a fixed order: the school's NSIN; children with no NIN or NLIN; subjects
    whose scores are not yet approved; missing CA marks; marks above what the
    paper is out of; a subject where every child has the same CA total; a
    subject nobody is down to teach. A NIN is never named, only its absence.
    """
    read = _read(term, classes)
    problems = []

    if not national.settings_row().nsin:
        problems.append(
            Problem(
                "nsin", "The school's NSIN is not set. Every record carries it.",
                fix_label="Fill it in under National numbers", fix_href="#national",
            )
        )

    no_nin, no_nlin = [], []
    for c in read.classes:
        for sid in read.rosters[c.pk]:
            nin, nlin = read.ids.get(sid, ("", ""))
            label = f"{read.names.get(sid) or 'A child with no name'} ({c.name})"
            if not nin:
                no_nin.append(_item(label, _roll_link(sid)))
            if not nlin:
                no_nlin.append(_item(label, _roll_link(sid)))
    if no_nin:
        problems.append(
            Problem(
                "no-nin", f"{len(no_nin)} {_children(len(no_nin))} no NIN recorded.", no_nin,
                fix_label="Fill them in from a spreadsheet", fix_href="/roll/import/#national-ids",
            )
        )
    if no_nlin:
        problems.append(
            Problem(
                "no-nlin", f"{len(no_nlin)} {_children(len(no_nlin))} no NLIN recorded.", no_nlin,
                fix_label="Fill them in from a spreadsheet", fix_href="/roll/import/#national-ids",
            )
        )

    unapproved = []
    for c in read.classes:
        if not read.rosters[c.pk] or is_approved(read, c.pk):
            continue
        subjects = [read.subject_names.get(s, "") for s in read.subjects[c.pk]]
        state = STATE_WORDS.get(_state_of(read, c.pk), "not yet approved")
        listed = ", ".join(subjects) if subjects else "no subjects marked yet"
        unapproved.append(_item(f"{c.name}: {listed}. The class's results are {state}.", "/results/"))
    if unapproved:
        problems.append(
            Problem(
                "not-approved",
                "Some subjects' scores are not yet approved by the principal. Those classes are left out of the file.",
                unapproved, fix_label="Open the results chain", fix_href="/results/",
            )
        )

    missing = []
    for c in read.classes:
        roster = read.rosters[c.pk]
        if not roster:
            continue
        for sid in read.subjects[c.pk]:
            papers = read.papers.get(sid, [])
            subject = read.subject_names.get(sid, "")
            if not papers:
                missing.append(_item(f"{subject}, {c.name}: there is no CA paper this term, only an exam.", "/teaching/"))
                continue
            gaps = []
            for child in roster:
                lacking = [p.name for p in papers if (child, p.pk) not in read.scores]
                if lacking:
                    gaps.append(f"{read.names.get(child, '')} ({', '.join(lacking)})")
            if gaps:
                missing.append(
                    _item(f"{subject}, {c.name}: {len(gaps)} {_children(len(gaps), 'is', 'are')} missing a CA mark: "
                          + "; ".join(gaps) + ".", "/marking/")
                )
    if missing:
        problems.append(Problem("missing-ca", "Some CA marks are missing.", missing,
                                fix_label="Open the marking sheet", fix_href="/marking/"))

    roster_class = {sid: c for c in read.classes for sid in read.rosters[c.pk]}
    wrong = []
    for score in sorted(read.out_of_range, key=lambda s: (read.names.get(s.student_membership_id, ""), s.assessment_id)):
        c = roster_class.get(score.student_membership_id)
        if c is None:
            continue
        a = score.assessment
        wrong.append(
            _item(
                f"{read.names.get(score.student_membership_id, '')} ({c.name}), {a.subject.name} {a.name}: "
                f"{score.value} is more than the paper is out of ({a.max_score}).",
                "/marking/",
            )
        )
    if wrong:
        problems.append(Problem("out-of-range", "Some marks are out of range.", wrong,
                                fix_label="Open the marking sheet", fix_href="/marking/"))

    same = []
    for c in read.classes:
        roster = read.rosters[c.pk]
        for sid in read.subjects[c.pk]:
            totals = [t for t in (_ca_total(read, child, sid)[0] for child in roster) if t is not None]
            if len(roster) >= 2 and len(totals) == len(roster) and len(set(totals)) == 1:
                same.append(
                    _item(
                        f"{read.subject_names.get(sid, '')}, {c.name}: all {len(roster)} children have the same CA "
                        f"total, {totals[0]}. Check the marks were not copied down by mistake.",
                        "/marking/",
                    )
                )
    if same:
        problems.append(Problem("identical", "A subject has the same CA score for every child.", same,
                                fix_label="Open the marking sheet", fix_href="/marking/"))

    untaught = []
    for c in read.classes:
        if not read.rosters[c.pk]:
            continue
        for sid in read.subjects[c.pk]:
            if not read.teachers.get((c.pk, sid)):
                untaught.append(_item(f"{read.subject_names.get(sid, '')}, {c.name}", "/subject-teachers/"))
    if untaught:
        problems.append(
            Problem(
                "no-teacher",
                "Some subjects have no teacher assigned, so the teacher's name would be blank.",
                untaught, fix_label="Say who teaches what", fix_href="/subject-teachers/",
            )
        )
    return problems


def _children(n, singular="has", plural="have") -> str:
    return f"child {singular}" if n == 1 else f"children {plural}"


def ca_figures(papers, marks, exam_marked=False):
    """`(CA total or None, CA maximum, [mark or None per paper])` for one child in one subject.

    `papers` are the subject's CA papers, anything with `.part` and `.max_score`;
    `marks` the child's mark on each, None where unmarked; `exam_marked` whether they
    have one on its exam. The one place CA is added up, for the termly file and the CA
    ledger (`results.ca_ledger`). On the Oyo State sheet the total is CA /30, exact,
    out of 30, and a child whose only mark in the subject is the Open Day copy has no
    CA marks in it at all. Anywhere else a total over a missing paper is None.
    """
    from gradebook.models import PaperPart

    from . import oyo

    if papers and all(p.part for p in papers):
        own = exam_marked or any(m is not None for p, m in zip(papers, marks) if p.part != PaperPart.OPEN_DAY)
        if not own:
            return None, 30, [None] * len(papers)
        return oyo.split(oyo.Cell(p.part, m) for p, m in zip(papers, marks)).ca_30, 30, marks
    whole = bool(papers) and all(m is not None for m in marks)
    return (sum(marks) if whole else None), sum(p.max_score for p in papers), marks


def _ca_total(read, student_id, subject_id):
    """`(total or None, maximum, last entered or None, [mark or None per paper])`: `ca_figures()`
    on this child's stored marks."""
    papers = read.papers.get(subject_id, [])
    marks, last = [], None
    for paper in papers:
        score = read.scores.get((student_id, paper.pk))
        marks.append(score.value if score else None)
        if score is not None and (last is None or score.updated_at > last):
            last = score.updated_at
    exam_marked = any((student_id, a.pk) in read.scores for a in read.exams.get(subject_id, []))
    total, maximum, shown = ca_figures(papers, marks, exam_marked)
    if papers and all(m is None for m in shown):
        last = None
    return total, maximum, last, shown


# -- the file -------------------------------------------------------------------------------

#: The columns before and after the CA papers, as the file heads them.
LEADING = (
    "NLIN", "NIN", "NSIN", "Session", "Term", "Class", "Admission number", "Student name", "Subject",
)
TRAILING = ("CA total", "CA maximum", "Subject teacher", "Date last entered", "Previous school")


@dataclass
class Export:
    columns: list
    rows: list
    #: The classes whose scores are in it, and the ones left out as not approved.
    included: list
    left_out: list
    prior_rows: int = 0


def build_export(term, classes) -> Export:
    """One row per child per subject, from the stored marks of approved classes only.

    Plus a row for each piece of CA recorded from a child's previous school for
    this term and session, the latest for each subject. Writes nothing.
    """
    read = _read(term, classes)
    nsin = national.settings_row().nsin
    term_label = TermName(term.name).label

    component_names = []
    for c in read.classes:
        if not is_approved(read, c.pk):
            continue
        for sid in read.subjects[c.pk]:
            for paper in read.papers.get(sid, []):
                if paper.name not in component_names:
                    component_names.append(paper.name)

    rows, included, left_out = [], [], []
    for c in read.classes:
        if not read.rosters[c.pk]:
            continue
        if not is_approved(read, c.pk):
            left_out.append(c.name)
            continue
        included.append(c.name)
        for sid in read.rosters[c.pk]:
            nin, nlin = read.ids.get(sid, ("", ""))
            for subject_id in read.subjects[c.pk]:
                total, maximum, last, marks = _ca_total(read, sid, subject_id)
                by_name = {p.name: m for p, m in zip(read.papers.get(subject_id, []), marks)}
                teacher = " and ".join(
                    sorted(read.teacher_names.get(t, "") for t in read.teachers.get((c.pk, subject_id), []))
                )
                rows.append(
                    [nlin, nin, nsin, term.session, term_label, c.name, read.references.get(sid, ""),
                     read.names.get(sid, ""), read.subject_names.get(subject_id, "")]
                    + [by_name.get(name) for name in component_names]
                    + [total, maximum or None, teacher, timezone.localdate(last) if last else None, ""]
                )

    prior = _prior_rows(term, classes, read, len(component_names))
    rows += prior
    return Export(
        columns=list(LEADING) + component_names + list(TRAILING),
        rows=rows, included=included, left_out=left_out, prior_rows=len(prior),
    )


def latest_prior(rows):
    """The latest of each (child, session, term, subject): the one a file carries."""
    chosen = {}
    for row in sorted(rows, key=lambda r: (r.at, r.pk)):
        chosen[(row.student_membership_id, row.session, row.term_name, row.subject_name.casefold())] = row
    return list(chosen.values())


def _prior_rows(term, classes, read, components):
    """CA from previous schools for this term: each child's class this term, else now."""
    rows = latest_prior(PriorSchoolCa.objects.filter(session=term.session, term_name=term.name))
    if not rows:
        return []
    ids = {r.student_membership_id for r in rows}
    class_names = {c.pk: c.name for c in ClassGroup.objects.all()}
    placed = dict(
        ClassPlacement.objects.filter(term=term, student_membership_id__in=ids).values_list(
            "student_membership_id", "class_group_id"
        )
    )
    current = Term.objects.filter(is_current=True).first()
    now = {}
    if current is not None:
        now = dict(
            ClassPlacement.objects.filter(term=current, student_membership_id__in=ids).values_list(
                "student_membership_id", "class_group_id"
            )
        )
    wanted = {c.pk for c in classes}
    every_class = {c.pk for c in secondary_classes().filter(is_active=True)} <= wanted
    details = {
        r[0]: (r[1], r[2])
        for r in StudentDetails.objects.filter(student_membership_id__in=ids).values_list(
            "student_membership_id", "nin", "nlin"
        )
    }
    members = {
        m.pk: m for m in Membership.objects.filter(pk__in=ids, role=Role.STUDENT).select_related("user")
    }
    out = []
    for r in sorted(rows, key=lambda r: (r.student_name.casefold(), r.subject_name.casefold())):
        class_id = placed.get(r.student_membership_id) or now.get(r.student_membership_id)
        if class_id is None and not every_class:
            continue
        if class_id is not None and class_id not in wanted:
            continue
        nin, nlin = details.get(r.student_membership_id, ("", ""))
        member = members.get(r.student_membership_id)
        out.append(
            [nlin, nin, r.previous_school_nsin, r.session, TermName(r.term_name).label,
             class_names.get(class_id, ""), member.reference if member else "",
             (member.display_name or member.user.full_name) if member else r.student_name, r.subject_name]
            + [None] * components
            + [r.ca_total, r.ca_maximum, r.teacher_name, timezone.localdate(r.at), r.previous_school_name]
        )
    return out


_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _csv_cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        # A spreadsheet reads a cell starting with these as a formula.
        return "'" + value if value.startswith(_FORMULA_START) else value
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def write_csv(export) -> bytes:
    """UTF-8 with a byte-order mark, so Excel opens names with their accents intact."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(export.columns)
    for row in export.rows:
        writer.writerow([_csv_cell(v) for v in row])
    return ("\ufeff" + out.getvalue()).encode("utf-8")


def write_xlsx(export, *, title) -> bytes:
    """The same rows as a workbook: numbers as numbers, IDs and names as text."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    book = Workbook()
    sheet = book.active
    sheet.title = "National CA"
    book.properties.title = title
    book.properties.creator = "Classnode"
    for col, heading in enumerate(export.columns, start=1):
        cell = sheet.cell(row=1, column=col, value=heading)
        cell.font = Font(bold=True)
        sheet.column_dimensions[get_column_letter(col)].width = max(12, len(heading) + 4)
    for r, row in enumerate(export.rows, start=2):
        for col, value in enumerate(row, start=1):
            cell = sheet.cell(row=r, column=col)
            if isinstance(value, str):
                cell.value = value
                cell.data_type = "s"
            elif value is not None:
                cell.value = value
                if hasattr(value, "isoformat"):
                    cell.number_format = "YYYY-MM-DD"
    sheet.freeze_panes = "A2"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def export_as(actor, school, term, class_group_id, fmt):
    """The file, and a line in the setup log saying who made it, when, and of what.

    Returns `(bytes, filename, Export)`. Refused when no class asked for is approved.
    """
    from django.utils.text import slugify

    from audit import log

    _require(may_use(actor, school), MAY_NOT_USE)
    if fmt not in FORMATS:
        raise NationalCaRefused("The national CA file is made as an Excel workbook or a CSV file.")
    classes = classes_for(class_group_id)
    export = build_export(term, classes)
    if not export.included and not export.prior_rows:
        raise NationalCaRefused(
            "No class asked for has approved scores for this term yet, so there is nothing to export. "
            "The principal approves them on the results page."
        )
    which = classes[0].name if class_group_id else "all classes"
    title = f"National CA, {which}, {term}"
    content = write_xlsx(export, title=title) if fmt == XLSX else write_csv(export)
    words = " ".join(["national ca", term.session.replace("/", "-"), term.name, "term", which])
    filename = f"{slugify(words)}.{fmt}"
    with transaction.atomic():
        log.record(
            actor, school,
            action="exported", kind="national-ca",
            item_name=f"{which}, {term}"[:255],
            summary=(
                f"Exported the national CA file for {which}, {term}, as {fmt.upper()}: "
                f"{len(export.rows)} rows from {', '.join(export.included) or 'no class'}"
                + (f", {export.prior_rows} from previous schools" if export.prior_rows else "")
                + "."
            )[:500],
            after={
                "term_id": term.pk,
                "term": str(term),
                "class_group_id": int(class_group_id) if class_group_id else None,
                "classes": export.included,
                "left_out": export.left_out,
                "format": fmt,
                "rows": len(export.rows),
            },
        )
    return content, filename, export


# -- marking a class uploaded, and reopening it ------------------------------------------------


def upload_in_force(class_group, term) -> Optional[NationalCaUpload]:
    return (
        NationalCaUpload.objects.filter(class_group=class_group, term=term, reopen__isnull=True)
        .order_by("-at", "-id")
        .first()
    )


def status_of(term, classes) -> dict:
    """`class id -> {"uploaded": ..., "reopened": ...}` for the latest upload of each."""
    latest = {}
    for upload in (
        NationalCaUpload.objects.filter(term=term, class_group__in=classes)
        .select_related("reopen")
        .order_by("at", "id")
    ):
        latest[upload.class_group_id] = upload
    out = {}
    for class_id, upload in latest.items():
        try:
            reopen = upload.reopen
        except NationalCaReopen.DoesNotExist:
            reopen = None
        out[class_id] = {"upload": upload, "reopen": reopen}
    return out


def mark_uploaded_as(actor, school, class_group, term) -> NationalCaUpload:
    """Write down that this class's CA for this term went up, and lock what it covered."""
    from audit import log

    from .services import locked_sheet_for

    _require(may_mark_uploaded(actor, school), MAY_NOT_MARK)
    with transaction.atomic():
        sheet = locked_sheet_for(class_group, term)
        if sheet is None or sheet.state not in APPROVED:
            raise NationalCaRefused(
                f"{class_group}'s scores for {term} are not approved yet, so they cannot have been uploaded. "
                "Export the file once the principal has approved them."
            )
        current = upload_in_force(class_group, term)
        if current is not None:
            raise NationalCaRefused(
                f"{class_group}'s CA for {term} was already marked as uploaded on "
                f"{timezone.localtime(current.at):%d %B %Y} by {current.marked_by_name}."
            )
        read = _read(term, [class_group])
        roster = read.rosters[class_group.pk]
        if not roster:
            raise NationalCaRefused(f"{class_group} has no children this term.")
        papers = [p for sid in read.subjects[class_group.pk] for p in read.papers.get(sid, [])]
        upload = NationalCaUpload.objects.create(
            class_group=class_group, term=term,
            class_group_name=str(class_group)[:64], term_label=str(term)[:64],
            marked_by_id=actor.pk, marked_by_name=log.name_of(actor)[:255],
        )
        NationalCaUploadCell.objects.bulk_create(
            [
                NationalCaUploadCell(upload=upload, assessment_id=p.pk, student_membership_id=child)
                for child in roster
                for p in papers
            ],
            batch_size=1000,
        )
        log.record(
            actor, school,
            action="uploaded", kind="national-ca", item=upload,
            item_name=f"{class_group}, {term}"[:255],
            summary=f"Marked {class_group}'s CA for {term} as uploaded to the national portal.",
            after={"class_group_id": class_group.pk, "term_id": term.pk, "children": len(roster), "papers": len(papers)},
        )
    return upload


def reopen_as(actor, school, class_group, term, reason: str) -> NationalCaReopen:
    """The principal lets an uploaded class's CA change again, and says why."""
    from audit import log

    _require(may_reopen(actor, school), MAY_NOT_REOPEN)
    reason = (reason or "").strip()
    if not reason:
        raise NationalCaRefused("Say why the CA is being reopened. The reason is kept with your name.")
    if len(reason) > 1000:
        raise NationalCaRefused("Keep the reason under 1,000 characters.")
    with transaction.atomic():
        upload = (
            # `of=("self",)`: the reopen is the outer join's nullable side, which
            # Postgres will not lock; the upload row is what two principals race for.
            NationalCaUpload.objects.select_for_update(of=("self",))
            .filter(class_group=class_group, term=term, reopen__isnull=True)
            .order_by("-at", "-id")
            .first()
        )
        if upload is None:
            raise NationalCaRefused(f"{class_group}'s CA for {term} is not marked as uploaded, so it is already open.")
        row = NationalCaReopen.objects.create(
            upload=upload, by_id=actor.pk, by_name=log.name_of(actor)[:255], reason=reason
        )
        log.record(
            actor, school,
            action="reopened", kind="national-ca", item=upload,
            item_name=f"{class_group}, {term}"[:255],
            summary=f"Reopened {class_group}'s uploaded CA for {term}: {reason}"[:500],
            after={"class_group_id": class_group.pk, "term_id": term.pk, "reason": reason},
        )
    return row


# -- CA from a previous school ----------------------------------------------------------------


MAX_SCHOOL = PriorSchoolCa._meta.get_field("previous_school_name").max_length
MAX_NSIN = PriorSchoolCa._meta.get_field("previous_school_nsin").max_length
MAX_TEACHER = PriorSchoolCa._meta.get_field("teacher_name").max_length
MAX_SUBJECT = PriorSchoolCa._meta.get_field("subject_name").max_length


def _session(text) -> str:
    text = "".join(str(text or "").split())
    parts = text.split("/")
    if len(parts) != 2 or not all(p.isdigit() and len(p) == 4 for p in parts) or int(parts[1]) != int(parts[0]) + 1:
        raise NationalCaRefused("Write the session as two years, like 2025/2026.")
    return text


def _whole(value, what) -> int:
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        raise NationalCaRefused(f"The {what} is a whole number, like 24.")
    if number < 0 or number > 1000:
        raise NationalCaRefused(f"The {what} has to be between 0 and 1,000.")
    return number


def add_prior_ca_as(
    actor, school, membership, *, session, term_name, subject_id=None, subject_name="",
    ca_total, ca_maximum, previous_school_name, previous_school_nsin="", teacher_name="", class_year="",
) -> PriorSchoolCa:
    """Record CA a child earned at their previous school. Kept as it is written, for good."""
    from audit import log
    from gradebook.models import Subject

    _require(may_add_prior_ca(actor, school), MAY_NOT_ADD_PRIOR)
    if membership.school_id != school.pk or membership.role != Role.STUDENT:
        raise NationalCaRefused("That is not a child on this school's roll.")
    session = _session(session)
    if term_name not in TermName.values:
        raise NationalCaRefused("Choose the first, second or third term.")
    class_year = str(class_year or "").strip().lower()
    if class_year and class_year not in ClassYear.values:
        raise NationalCaRefused("Choose the class they were in that year, JSS 1 to SS 3.")
    subject = None
    if subject_id:
        subject = Subject.objects.filter(pk=subject_id).first()
        if subject is None:
            raise NationalCaRefused("Choose a subject from the list.")
        subject_name = subject.name
    subject_name = " ".join(str(subject_name or "").split())
    if not subject_name:
        raise NationalCaRefused("Choose the subject.")
    if len(subject_name) > MAX_SUBJECT:
        raise NationalCaRefused(f"A subject's name is at most {MAX_SUBJECT} characters.")
    total = _whole(ca_total, "CA total")
    maximum = _whole(ca_maximum, "CA maximum")
    if maximum < 1:
        raise NationalCaRefused("The CA maximum is what the CA was out of, at least 1.")
    if total > maximum:
        raise NationalCaRefused(f"A CA total of {total} is more than its maximum of {maximum}.")
    school_name = " ".join(str(previous_school_name or "").split())
    if not school_name:
        raise NationalCaRefused("Write the name of the school the child came from.")
    if len(school_name) > MAX_SCHOOL:
        raise NationalCaRefused(f"A school's name is at most {MAX_SCHOOL} characters.")
    nsin = " ".join(str(previous_school_nsin or "").split())
    if len(nsin) > MAX_NSIN:
        raise NationalCaRefused(f"An NSIN is at most {MAX_NSIN} characters.")
    teacher = " ".join(str(teacher_name or "").split())[:MAX_TEACHER]

    from . import ca_ledger

    with transaction.atomic():
        ca_ledger.require_prior_ca_open(membership, subject.pk if subject else None, subject_name, class_year)
        row = PriorSchoolCa.objects.create(
            student_membership_id=membership.pk,
            student_name=(membership.display_name or membership.user.full_name or "")[:255],
            session=session, term_name=term_name, class_year=class_year,
            subject_id=subject.pk if subject else None, subject_name=subject_name,
            ca_total=total, ca_maximum=maximum,
            previous_school_name=school_name, previous_school_nsin=nsin, teacher_name=teacher,
            recorded_by_id=actor.pk, recorded_by_name=log.name_of(actor)[:255],
        )
        log.record(
            actor, school,
            action="added", kind="prior-school-ca", item=row,
            item_name=row.student_name,
            summary=(
                f"Added {row.student_name}'s {subject_name} CA for the {TermName(term_name).label.lower()} "
                f"of {session} from {school_name}: {total} out of {maximum}."
            )[:500],
        )
    return row


def prior_ca_for(membership_id) -> list:
    """Every row for this child, newest session first, each saying whether a later one replaced it."""
    rows = list(PriorSchoolCa.objects.filter(student_membership_id=membership_id))
    current = {r.pk for r in latest_prior(rows)}
    for r in rows:
        r.replaced = r.pk not in current
    return rows


def terms_offered() -> list:
    """Every term the school has, newest session first, in term order within it."""
    order = {name: i for i, name in enumerate(TermName.values)}
    terms = list(Term.objects.all())
    return sorted(terms, key=lambda t: (-int(t.session[:4]) if t.session[:4].isdigit() else 0, order.get(t.name, 9)))


def localdate_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        value = timezone.localtime(value)
    return f"{value:%d %B %Y}".lstrip("0")


__all__ = [
    "APPROVED",
    "STATE_WORDS",
    "CSV",
    "FORMATS",
    "LEADING",
    "MAY_NOT_ADD_PRIOR",
    "MAY_NOT_MARK",
    "MAY_NOT_REOPEN",
    "MAY_NOT_USE",
    "NationalCaRefused",
    "NotAllowed",
    "Problem",
    "TRAILING",
    "XLSX",
    "add_prior_ca_as",
    "build_export",
    "classes_for",
    "covering_upload",
    "export_as",
    "is_ca",
    "latest_prior",
    "mark_uploaded_as",
    "may_add_prior_ca",
    "may_mark_uploaded",
    "may_reopen",
    "may_use",
    "prior_ca_for",
    "readiness",
    "reopen_as",
    "status_of",
    "terms_offered",
    "upload_in_force",
    "write_csv",
    "write_xlsx",
]
