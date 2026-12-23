"""The Oyo State template: its papers, the scheme a term keeps, and its CA arithmetic.

`docs/oyo-template.md` is the description. The Oyo State Ministry of Education,
Science and Technology's rule: six CA parts of 10 marks each (Attendance,
Notebook, Open Day, Textbook, School test, Teacher test), the 60 marks divided by
2 to give a CA out of 30, and an exam out of 70.

## Where the arithmetic lives

On the papers. Each part is a `gradebook.Assessment` out of 10 with its `part`
set, and the exam is out of 70 with `weight` 2. Every total in Classnode is a
whole-number sum (`positions._subject_totals()`), and counting the exam twice
makes an Oyo subject CA /60 + 2 x Exam out of 200, whose percentage is
CA /30 + Exam **exactly**, x.5 included. Positions, grades, the freeze, the
triggers and the year's average then need nothing new.

**The half marks are arithmetic only.** Nothing a school, a family or an exam body
reads shows a figure out of 200: every Oyo output works from `split()` below, which
reads the parts and gives CA /60, CA /30 and the total out of 100 as exact
Decimals.

## A term keeps its scheme

A school's choice of template reaches only the terms with no marks yet
(`TermScheme`). `pin_terms()` runs inside `ogun.set_template_as()` whenever the
old or the new choice is the Oyo sheet: a term with marks and no row is pinned to
the scheme it had; a term without marks follows the new choice. A school that
never chooses the Oyo sheet never gets a row, so its cards are as they were.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from django.db import transaction

from academics.models import Term
from gradebook.models import CA_PARTS, Assessment, PaperPart, Score, Subject
from schools.sections import SECONDARY, group_of

from .models import CardTemplate, ReportCardSettings, TermScheme

#: The sheet's papers, in print order: (name, part, out of, weight).
PAPERS = (
    ("Attendance", PaperPart.ATTENDANCE, 10, 1),
    ("Notebook", PaperPart.NOTEBOOK, 10, 1),
    ("Open Day", PaperPart.OPEN_DAY, 10, 1),
    ("Textbook", PaperPart.TEXTBOOK, 10, 1),
    ("School test", PaperPart.SCHOOL_TEST, 10, 1),
    ("Teacher test", PaperPart.TEACHER_TEST, 10, 1),
    ("Exam", PaperPart.EXAM, 70, 2),
)

#: The short headings the sheet prints, with the key under the table.
SHORT = {
    PaperPart.ATTENDANCE.value: "Att",
    PaperPart.NOTEBOOK.value: "NB",
    PaperPart.OPEN_DAY.value: "OD",
    PaperPart.TEXTBOOK.value: "TB",
    PaperPart.SCHOOL_TEST.value: "ST",
    PaperPart.TEACHER_TEST.value: "TT",
}

#: The note under the table, word for word.
CA_NOTE = (
    "CA /30 is the CA /60 divided by 2, as directed by the Oyo State Ministry of "
    "Education, Science and Technology."
)

SETTING_NOTE = (
    "A change of template applies only to terms with no scores entered yet. A term "
    "that already has scores keeps the scheme they were entered under."
)

TWO = Decimal(2)


# -- which scheme ------------------------------------------------------------------


def school_template() -> str:
    row = ReportCardSettings.objects.filter(pk=1).only("template").first()
    return row.template if row else CardTemplate.STANDARD


def is_oyo() -> bool:
    """Does the school print the Oyo State sheet for new terms?"""
    return school_template() == CardTemplate.OYO


def scheme_of(term) -> str:
    """The scheme this term's marks are under: its pin, else the school's choice."""
    if term is None:
        return school_template()
    pinned = TermScheme.objects.filter(term_id=getattr(term, "pk", term)).values_list("scheme", flat=True).first()
    return pinned or school_template()


def is_oyo_term(term) -> bool:
    return scheme_of(term) == CardTemplate.OYO


def scheme_for(term, class_group) -> str:
    """The template one class's cards print in: the term's, for a secondary class only.

    A primary class is always on the Standard card (`docs/sections.md`), whatever the
    school chose for JSS and SS.
    """
    if group_of(class_group.section) != SECONDARY:
        return CardTemplate.STANDARD
    return scheme_of(term)


def _has_marks(term) -> bool:
    # The secondary classes' marks: the state sheets are theirs, so a mark in a primary
    # paper neither pins a term to a scheme nor stops the school changing it.
    return Score.objects.filter(assessment__term=term, assessment__subject__section=SECONDARY).exists()


def pin_terms(old: str, new: str, *, by=None) -> list:
    """Keep every term with marks on the scheme it has; let the rest follow `new`.

    Called inside `ogun.set_template_as()`'s transaction, before the school's row
    changes, and only when `old` or `new` is the Oyo sheet. Returns the terms that
    keep a scheme other than `new`, for the page to name.

    Each term's papers are locked (`SELECT ... FOR UPDATE`) before its marks are
    counted. Entering a mark takes a key-share lock on its paper, so a mark cannot
    land between the count and the pin: it lands first and the term is pinned, or
    after and finds the term on its new scheme.
    """
    if CardTemplate.OYO not in (old, new):
        return []
    kept = []
    for term in Term.objects.select_for_update().order_by("starts_on", "pk"):
        list(Assessment.objects.select_for_update().filter(term=term).values_list("pk", flat=True))
        pin = TermScheme.objects.select_for_update().filter(term=term).first()
        if _has_marks(term):
            scheme = pin.scheme if pin is not None else old
            if pin is None:
                TermScheme.objects.create(term=term, scheme=scheme, set_by_id=getattr(by, "pk", by))
            if scheme != new:
                kept.append(term)
        elif pin is not None:
            # No marks: the term follows the school's choice.
            pin.delete()
    return kept


# -- the papers ------------------------------------------------------------------------


def _is_oyo_set(papers) -> bool:
    return [(a.name, a.part, a.max_score, a.weight) for a in papers] == [
        (name, part.value, out_of, weight) for name, part, out_of, weight in PAPERS
    ]


def apply_assessments(term, applied):
    """The sheet's seven papers for every active secondary subject in `term`.

    Never over a mark, as the Ogun presets: a subject with a mark in the term keeps
    its papers (and is reported as kept unless they are already the sheet's); one
    with papers and no marks has them replaced.
    """
    for subject in Subject.objects.filter(is_active=True, section=SECONDARY).order_by("name"):
        label = f"{subject.name}, {term}"
        papers = list(
            Assessment.objects.select_for_update()
            .filter(term=term, subject=subject)
            .order_by("position", "name", "id")
        )
        ids = [a.pk for a in papers]
        if ids and Score.objects.filter(assessment_id__in=ids).exists():
            if not _is_oyo_set(papers):
                applied.assessments_kept.append(label)
            continue
        if _is_oyo_set(papers):
            continue
        Assessment.objects.filter(pk__in=ids).delete()
        Assessment.objects.bulk_create(
            Assessment(
                term=term, subject=subject, name=name, part=part, max_score=out_of,
                weight=weight, position=position * 10,
            )
            for position, (name, part, out_of, weight) in enumerate(PAPERS)
        )
        applied.assessments_set.append(label)


def after_term_opened(term):
    """An Oyo school's new term gets the sheet's papers as it is opened."""
    if is_oyo() and scheme_of(term) == CardTemplate.OYO:
        from .ogun import Applied

        with transaction.atomic():
            apply_assessments(term, Applied())


# -- the arithmetic ------------------------------------------------------------------------


@dataclass(frozen=True)
class Cell:
    """One paper's mark for one child, by part: what `split()` reads."""

    part: str
    score: Optional[int]


@dataclass(frozen=True)
class Split:
    """One subject's Oyo figures for one child. None where a part is not marked."""

    #: `{part: mark or None}` for the six CA parts.
    parts: dict
    ca_60: Optional[int]
    ca_30: Optional[Decimal]
    exam: Optional[int]
    total: Optional[Decimal]


def split(cells) -> Split:
    """CA /60, CA /30, exam and total from a subject's papers.

    `cells` are anything with `.part` and `.score` (a frozen cell, or a live paper
    with its mark). CA /60 is the sum of the six parts, present only when all six
    are marked (a CA over five parts is not the child's CA). CA /30 is CA /60
    divided by 2, exactly; the total is CA /30 + exam, present only when both are.
    """
    by_part = {}
    for cell in cells:
        if cell.part:
            by_part[cell.part] = cell.score
    parts = {part.value: by_part.get(part.value) for part in CA_PARTS}
    have_all = all(part.value in by_part for part in CA_PARTS)
    ca_60 = sum(parts.values()) if have_all and all(v is not None for v in parts.values()) else None
    ca_30 = (Decimal(ca_60) / TWO) if ca_60 is not None else None
    exam = by_part.get(PaperPart.EXAM.value)
    total = (ca_30 + Decimal(exam)) if ca_30 is not None and exam is not None else None
    return Split(parts=parts, ca_60=ca_60, ca_30=ca_30, exam=exam, total=total)


# -- the third term ---------------------------------------------------------------------


@dataclass(frozen=True)
class ThirdTerm:
    """A class's year on the Oyo third term sheet, read once per release.

    `subjects` is `(student, subject) -> cumulative.SubjectCumulative`; `overall` the
    exact overall cumulative average of every child who has one; `positions` the
    class position on it.
    """

    subjects: dict
    overall: dict
    positions: dict


def third_term_figures(term, results) -> Optional[ThirdTerm]:
    """The cumulative figures for every child in `results`, or None before the third term.

    A term's total is the subject's percentage on the card that went home for it
    (`cards.cards_for()`: the first release, its latest version), on a subject line
    that is whole. Out of 100 under every scheme, so a school that chose the Oyo
    sheet in the third term averages its earlier Standard or Ogun totals too. The
    third term's total is the one being released.

    **Ranked on the overall cumulative average**, among the children the term ranks
    (`results.positions`: whole in every subject this term), by the tie rule those
    positions were reckoned by (`results.tie_rule`).
    """
    from academics.models import TermName

    from . import cards, cumulative
    from .models import ReleasedSubjectResult

    if term.name != TermName.THIRD:
        return None
    ids = list(results.student_ids)
    totals = {}
    for other in Term.objects.filter(
        session=term.session, name__in=[TermName.FIRST, TermName.SECOND]
    ):
        held = cards.cards_for(ids, other)
        for row in ReleasedSubjectResult.objects.filter(
            card__in=list(held.values()), is_complete=True, percentage__isnull=False
        ).values("card__student_membership_id", "subject_id", "percentage"):
            totals[(row["card__student_membership_id"], row["subject_id"], other.name)] = row["percentage"]

    subjects, overall = {}, {}
    for student_id in ids:
        year = []
        for subject_id in results.subject_ids:
            third = (
                results.percentage(student_id, subject_id)
                if results.is_whole(student_id, subject_id)
                else None
            )
            line = cumulative.subject_cumulative(
                {
                    TermName.FIRST.value: totals.get((student_id, subject_id, TermName.FIRST.value)),
                    TermName.SECOND.value: totals.get((student_id, subject_id, TermName.SECOND.value)),
                    TermName.THIRD.value: third,
                }
            )
            subjects[(student_id, subject_id)] = line
            year.append(line)
        value = cumulative.overall_cumulative(year)
        if value is not None:
            overall[student_id] = value
    positions = cumulative.rank(
        {student_id: value for student_id, value in overall.items() if student_id in results.positions},
        results.tie_rule,
    )
    return ThirdTerm(subjects=subjects, overall=overall, positions=positions)


def text(value) -> str:
    """How an Oyo figure prints: "-" for none, 25.5 and 75 as they are, never 75.0."""
    if value is None:
        return "-"
    if isinstance(value, Decimal):
        shown = f"{value:f}"
        if "." in shown:
            shown = shown.rstrip("0").rstrip(".")
        return shown
    return str(value)


def two_places(value) -> str:
    """An average to two places (already rounded half up by the caller), or "-"."""
    return "-" if value is None else f"{value:.2f}"


__all__ = [
    "CA_NOTE",
    "Cell",
    "PAPERS",
    "SETTING_NOTE",
    "SHORT",
    "Split",
    "ThirdTerm",
    "after_term_opened",
    "apply_assessments",
    "is_oyo",
    "is_oyo_term",
    "pin_terms",
    "scheme_for",
    "scheme_of",
    "school_template",
    "split",
    "text",
    "third_term_figures",
    "two_places",
]
