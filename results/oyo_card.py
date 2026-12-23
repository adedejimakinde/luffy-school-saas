"""What the Oyo State report sheet says, read off the frozen card.

`docs/oyo-template.md`. `card_api.card_payload()` calls `sheet_for()` for a card
released on the Oyo State sheet (`ReleasedCard.template`) and serves the answer as
`ReportCardOut.oyo`; the family's page (`static/card/oyo.js`) and the PDF
(`results/report_card_oyo.html`) both draw from it, so the two cannot disagree.
**Every figure is a string, worked out here**, so neither renderer does arithmetic.

## The figures

Each subject's six CA parts are read off the frozen cells by `part`, never by name.
CA /60 is their sum, CA /30 is CA /60 divided by 2 and the total is CA /30 + Exam,
all exact (`ReleasedSubjectResult.ca_out_of_30` and `total_out_of_100`): 25.5 prints
25.5 and 75 prints 75. The grade is the one frozen from the exact total.

**No figure out of 200 is on this payload.** The exam counts twice in the arithmetic
behind the card (`results.oyo`), and `card_payload()` takes the raw sums off an Oyo
card's payload altogether; this sheet has only CA /30 and the total out of 100.

## Which subjects print

A subject prints once the child has a mark in it other than Open Day. The Open Day
mark is copied to every subject (`gradebook.open_day`), the ones a child does not
take included, and on its own it never makes a subject count: not on this sheet, not
in the number of subjects, the average or the position.

## The third term

Adds each subject's 1st, 2nd and 3rd term totals out of 100 (a "-" for a term with
none), its cumulative average and grade, and the overall cumulative average, all
frozen at release (`results.cumulative`). A subject averaged over fewer than three
terms is named under the table: "Average of 2 terms: English Language." The class
position on a third term sheet is on the overall cumulative average. The promotion
status is the principal's decision as it stood at release, "Not stated" with none;
a later decision never reaches the sheet (`sessions.decide_many_as()`).
"""

import base64
from decimal import Decimal
from typing import Optional

from academics.models import Sex, StudentDetails, Term, TermName
from gradebook.models import CA_PARTS, PaperPart

from . import cumulative, oyo
from .models import (
    CardTemplate,
    PromotionStatus,
    ReleasedAssessmentScore,
    ReleasedCard,
    ReleasedSubjectResult,
    ReportCardSettings,
)

#: The promotion status as the sheet words it. "Repeat", not "Repeating the class".
PROMOTION_WORDS = {
    PromotionStatus.PROMOTED.value: "Promoted",
    PromotionStatus.ON_TRIAL.value: "Promoted on trial",
    PromotionStatus.REPEATED.value: "Repeat",
    PromotionStatus.GRADUATED.value: "Graduated",
    PromotionStatus.WITHDRAWN.value: "Withdrawn",
}
NOT_STATED = "Not stated"

#: The table's short labels and what they stand for, printed as a key under it.
COLUMN_KEY = (
    ("Att", "Attendance"),
    ("NB", "Notebook"),
    ("OD", "Open Day"),
    ("TB", "Textbook"),
    ("ST", "School test"),
    ("TT", "Teacher test"),
)
THIRD_TERM_KEY = (
    ("T1, T2, T3", "1st, 2nd and 3rd term totals out of 100"),
    ("Cum.", "Cumulative average"),
    ("C.Gr", "Cumulative grade"),
)


def promotion_words(status) -> str:
    """The sheet's words for a promotion status; "Not stated" for none."""
    if not status or status == "not_stated":
        return NOT_STATED
    return PROMOTION_WORDS.get(str(status), str(status))


def prints_oyo(card) -> bool:
    return card.template == CardTemplate.OYO


def _date(value) -> str:
    return value.strftime("%d/%m/%Y") if value else ""


def _motto() -> str:
    """The motto on the school's published website (its Crest and motto section), or ""."""
    try:
        from schoolsite.models import SectionKind, SiteRevision
    except ImportError:  # pragma: no cover - the app is always installed
        return ""
    revision = SiteRevision.objects.order_by("-number").first()
    if revision is None:
        return ""
    for page in (revision.snapshot or {}).get("pages", []):
        if not page.get("enabled", True):
            continue
        for section in page.get("sections", []):
            if section.get("kind") == SectionKind.CREST_MOTTO:
                motto = (section.get("data") or {}).get("motto") or ""
                if motto:
                    return motto
    return ""


def _approval_no() -> str:
    row = ReportCardSettings.objects.filter(pk=1).only("ministry_approval_no").first()
    return row.ministry_approval_no if row else ""


def _class_size(card) -> int:
    """How many children the release wrote a card for: the class on the day it went home."""
    return ReleasedCard.objects.filter(sheet_id=card.sheet_id, version=1).count()


def _cells(card) -> dict:
    """`subject_id -> {part: score}` for the card's Oyo papers."""
    found = {}
    for subject_id, part, score in ReleasedAssessmentScore.objects.filter(card=card).exclude(
        part=""
    ).values_list("subject_id", "part", "score"):
        found.setdefault(subject_id, {})[part] = score
    return found


def _sum(values):
    values = [v for v in values if v is not None]
    return sum(values, Decimal(0)) if values else None


def sheet_for(card: ReleasedCard, payload, school) -> Optional[dict]:
    """The Oyo sheet's content for one card, or None for a card on another sheet."""
    if not prints_oyo(card):
        return None
    from academics.details import photo_of

    from . import look, pdf, ratings, rules

    details = (
        StudentDetails.objects.filter(student_membership_id=card.student_membership_id)
        .defer("photo")
        .first()
    )
    photo = None
    jpeg = photo_of(card.student_membership_id)
    if jpeg:
        photo = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()

    third = card.term_name == TermName.THIRD
    cells = _cells(card)
    subjects, whole, short = [], [], []
    open_day = None
    for line in ReleasedSubjectResult.objects.filter(card=card).order_by("position", "pk"):
        marks = cells.get(line.subject_id, {})
        if open_day is None and marks.get(PaperPart.OPEN_DAY.value) is not None:
            open_day = marks[PaperPart.OPEN_DAY.value]
        own = [v for part, v in marks.items() if part != PaperPart.OPEN_DAY.value and v is not None]
        if not own:
            # Nothing but the Open Day copy: the child does not take it.
            continue
        figures = oyo.split(oyo.Cell(part, score) for part, score in marks.items())
        total = line.total_out_of_100 if line.is_complete else None
        row = {
            "name": line.subject_name,
            "parts": [oyo.text(figures.parts[p.value]) for p in CA_PARTS],
            "ca_60": oyo.text(figures.ca_60),
            "ca_30": oyo.text(line.ca_out_of_30),
            "exam": oyo.text(figures.exam),
            "total": oyo.text(total),
            "grade": line.grade_letter if line.is_complete else "",
            "remark": line.grade_remark if line.is_complete else "",
        }
        if third:
            row.update(
                first=oyo.text(line.first_term_total),
                second=oyo.text(line.second_term_total),
                third=oyo.text(total),
                cumulative=oyo.two_places(cumulative.shown(line.cumulative_average)),
                cumulative_grade=line.cumulative_letter,
            )
            if line.cumulative_average is not None and (line.cumulative_terms or 0) < len(cumulative.TERMS):
                short.append((line.cumulative_terms, line.subject_name))
        subjects.append(row)
        if line.is_complete:
            whole.append((figures, line))

    totals = {
        "parts": [
            oyo.text(_sum(Decimal(f.parts[p.value]) for f, _ in whole)) if whole else "-"
            for p in CA_PARTS
        ],
        "ca_60": oyo.text(_sum(Decimal(f.ca_60) for f, _ in whole)) if whole else "-",
        "ca_30": oyo.text(_sum(line.ca_out_of_30 for _, line in whole)) if whole else "-",
        "exam": oyo.text(_sum(Decimal(f.exam) for f, _ in whole)) if whole else "-",
        "total": oyo.text(_sum(line.total_out_of_100 for _, line in whole)) if whole else "-",
    }

    traits = []
    for section in payload.sections:
        traits.append(
            {
                "label": section.group_label.split(" (")[0],
                "traits": [{"name": t.trait_name, "score": t.score} for t in section.traits],
            }
        )

    term = Term.objects.filter(pk=card.term_id).first()
    place = payload.place_in_class
    overall = card.cumulative_average if third else None
    # The bands the class was approved under, never the school's of the day.
    bands = rules.of(card.sheet).bands
    overall_band = cumulative.grade(overall, bands=bands)
    notes = []
    for count in (2, 1):
        names = [name for terms, name in short if terms == count]
        if names:
            notes.append(f"Average of {count} term{'s' if count != 1 else ''}: {', '.join(names)}.")

    return {
        "school_name": school.name,
        "address": school.address or "",
        "motto": _motto(),
        "approval_no": _approval_no(),
        #: The crest the school's public page shows, small, for the page's head
        #: (the PDF draws the full one from `look.for_card()`). Null without one.
        "crest": look.for_site(school.name)["crest"],
        "photo": photo,
        "student_name": card.student_name,
        "admission_number": payload.admission_number,
        "class_name": card.class_group_name,
        "sex": Sex(details.sex).label if details and details.sex else "",
        "date_of_birth": _date(details.date_of_birth) if details else "",
        "state_of_origin": details.state_of_origin if details else "",
        "lga_of_origin": details.lga_of_origin if details else "",
        "class_size": _class_size(card),
        #: Printed only where the school prints a position (`ReleasedCard.position_printed`).
        "position": place.label if place is not None else None,
        "days_opened": card.days_open,
        "days_present": card.days_present,
        "days_absent": card.days_absent,
        #: "Yes" for a mark above 0, "No" for 0, "" when it was not entered.
        "open_day_attended": "" if open_day is None else ("Yes" if open_day > 0 else "No"),
        "open_day_date": _date(term.open_day) if term else "",
        "term_ended": _date(term.ends_on) if term else "",
        "next_term_begins": _date(payload.next_term_begins),
        "third_term": third,
        "subjects": subjects,
        "totals": totals,
        "subject_count": len(whole),
        "average": oyo.two_places(cumulative.shown(card.own_average)) if card.own_average is not None else "-",
        "cumulative_average": oyo.two_places(cumulative.shown(overall)) if overall is not None else "-",
        "cumulative_grade": overall_band.letter if overall_band else "",
        "cumulative_notes": notes,
        "promotion": promotion_words(card.promotion_status) if third and card.promotion_frozen else None,
        "traits": traits,
        "key": ratings.scale_of_card(card),
        "grade_key": pdf.grade_key(bands),
        "column_key": [f"{a} = {b}" for a, b in COLUMN_KEY + (THIRD_TERM_KEY if third else ())],
        "ca_note": oyo.CA_NOTE,
    }


__all__ = ["NOT_STATED", "PROMOTION_WORDS", "promotion_words", "prints_oyo", "sheet_for"]
