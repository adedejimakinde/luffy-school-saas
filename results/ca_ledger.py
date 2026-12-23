"""The CA ledger: each student's CA across JSS 1 to SS 3, from approved records only.

`docs/ca-ledger.md` is the contract. One row per student, subject, session and term
(`Entry`), worked out each time from what the school approved: the card that went home
for the term, else the stored marks of an approved class, else CA recorded from a
previous school. Nothing here can be edited, and nothing but a submission writes.

## Keyed on the student and the session

A term's class is the one on its card, else that term's placement (`_seats()`). A
student's class today is asked only to choose whose names go on a class's sheet.

## Every term counts equally

A term's percentage is its score over its own maximum; a year's is the average of its
terms'; the overall is the average of every term's. They are exact fractions until
`shown()` rounds them, through `positions.round_percentage()`.

## Locks

`submit_as()` writes what each sheet carried (`CaSheetTerm`), and those rows, never a
placement, are what the gradebook, the prior CA form and the session choice ask. The
same rule is in the database (`migrations/0044_the_ca_ledger`).
"""

import re
from collections import OrderedDict, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction
from types import SimpleNamespace
from typing import Optional

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from academics import national
from academics.models import ClassGroup, ClassPlacement, Departure, StudentDetails, Term, TermName
from accounts.models import Membership, Role
from gradebook.models import Assessment, PaperPart, Score, Subject

from . import national_ca
from .models import (
    CaExam,
    CaSheetReopen,
    CaSheetSubmission,
    CaSheetTerm,
    CaYearChoice,
    ClassYear,
    PriorSchoolCa,
    ReleasedAssessmentScore,
    ReleasedCard,
    ResultSheet,
    SheetState,
)
from .national_ca import (
    SECONDARY_SECTIONS,
    NotAllowed,
    Problem,
    _item,
    _roll_link,
    may_mark_uploaded,
    may_reopen,
    may_use,
    secondary_classes,
)
from .positions import round_percentage

MAY_NOT_USE = "The CA ledger is for the principal, an administrator and the school's EMIS officer."
MAY_NOT_SUBMIT = "A CA sheet is marked as submitted by the principal or the school's EMIS officer."
MAY_NOT_REOPEN = "A submitted CA sheet is reopened by the principal alone."
MAY_NOT_CHOOSE = "The session of a repeated year is chosen by the principal or the school's EMIS officer."

YEARS = tuple(ClassYear.values)
TERMS = tuple(TermName.values)
YEAR_INDEX = {year: i for i, year in enumerate(YEARS)}
TERM_INDEX = {name: i for i, name in enumerate(TERMS)}

#: What each sheet covers. JSS 3 is on the NECO sheet only for the terms asked for.
SHEET_YEARS = {
    CaExam.WAEC.value: (ClassYear.SS1.value, ClassYear.SS2.value, ClassYear.SS3.value),
    CaExam.NECO.value: (ClassYear.JSS1.value, ClassYear.JSS2.value, ClassYear.JSS3.value),
}
#: The most JSS 3 terms a NECO sheet takes: those before the exam.
MAX_JSS3_TERMS = 2

MAX_REASON = 1000


class CaLedgerRefused(national_ca.NationalCaRefused):
    """The request cannot be done as asked. The message is for the person."""


# -- which year a class is -------------------------------------------------------------

#: How schools name a year, and the year each number is. The one place to add a spelling.
YEAR_PATTERNS = (
    (re.compile(r"^\s*(?:j\.?\s*s\.?(?:\s*s\.?)?|junior\s+secondary(?:\s+school)?)\s*-?\s*([123])(?!\d)", re.I), 0),
    (re.compile(r"^\s*(?:s\.?\s*s\.?(?:\s*s\.?)?|senior\s+secondary(?:\s+school)?)\s*-?\s*([123])(?!\d)", re.I), 3),
    (re.compile(r"^\s*basic\s*-?\s*([789])(?!\d)", re.I), -6),
    (re.compile(r"^\s*(?:year|grade)\s*-?\s*([789]|1[012])(?!\d)", re.I), -6),
)


def year_of(class_name) -> Optional[str]:
    """`"SS 2 Gold"` is `"ss2"`; `"Primary 4"` is None."""
    for pattern, shift in YEAR_PATTERNS:
        match = pattern.match(class_name or "")
        if match:
            return YEARS[int(match.group(1)) + shift - 1]
    return None


def year_label(year) -> str:
    return ClassYear(year).label


def term_words(year, term_name) -> str:
    """`"SS 1 first term"`."""
    return f"{year_label(year)} {TermName(term_name).label.lower()}"


def years_for(exam) -> tuple:
    if exam not in SHEET_YEARS:
        raise CaLedgerRefused("Choose the WAEC CASS sheet or the NECO BECE sheet.")
    return SHEET_YEARS[exam]


def term_slots(exam, jss3_terms=0) -> list:
    """`[(year, term name)]` the sheet covers, in order."""
    slots = []
    for year in years_for(exam):
        names = TERMS[: max(0, min(int(jss3_terms or 0), MAX_JSS3_TERMS))] if year == ClassYear.JSS3 else TERMS
        slots += [(year, name) for name in names]
    return slots


# -- percentages -----------------------------------------------------------------------


def mean(values) -> Optional[Fraction]:
    values = list(values)
    return sum(values, Fraction(0)) / len(values) if values else None


def shown(value: Optional[Fraction]) -> Optional[Decimal]:
    """Two places, half up, by the app's one rounding rule.

    A fraction such as 52/60 never ends as a decimal, so it is cut at three places
    with a last digit saying there was more. That is all half up can depend on.
    """
    if value is None:
        return None
    whole, rest = divmod(value.numerator * 1000, value.denominator)
    return round_percentage(Decimal(whole * 10 + (1 if rest else 0)).scaleb(-4))


# -- the ledger --------------------------------------------------------------------------


@dataclass(frozen=True)
class Seat:
    """Where one student sat one term, and whether their results for it are approved."""

    class_name: str
    class_group_id: int
    year: Optional[str]
    approved: bool
    state: str
    card_id: Optional[int] = None


@dataclass(frozen=True)
class Entry:
    """One student, subject, session and term. Read only; `score` is None when missing."""

    student_id: int
    subject_id: int
    year: str
    session: str
    term_name: str
    score: Optional[Decimal]
    maximum: Optional[Decimal]
    term_id: Optional[int] = None
    class_name: str = ""
    #: The previous school, for transfer-in CA. Blank for this school's own.
    source_school: str = ""
    source_nsin: str = ""
    #: The transfer-in row did not say its class, so the year was counted back.
    counted_back: bool = False
    #: Marks above what their paper is out of: `[(paper, mark, out of)]`.
    out_of_range: tuple = ()

    @property
    def percentage(self) -> Optional[Fraction]:
        if self.score is None or not self.maximum:
            return None
        return Fraction(self.score) * 100 / Fraction(self.maximum)


@dataclass
class Ledger:
    """Every entry of some students up to a session, read once."""

    #: (student, subject) -> {(year, session, term name): Entry}
    entries: dict
    #: (student, session, term name) -> Seat
    seats: dict
    #: (session, term name) -> Term
    terms: dict
    #: student -> {year: [sessions, oldest first]}
    sessions: dict
    #: (student, year) -> CaYearChoice
    choices: dict
    subject_names: dict
    #: Transfer-in rows with no subject of this school's: `[PriorSchoolCa]`.
    unmatched: list = field(default_factory=list)

    def rows(self) -> list:
        """The ledger as rows: one per student, subject, session and term."""
        return [
            by_term[key]
            for _, by_term in sorted(self.entries.items())
            for key in sorted(by_term, key=lambda k: (k[1], TERM_INDEX[k[2]]))
        ]

    def session_used(self, student_id, year) -> Optional[str]:
        """The session a sheet uses for this year: the school's choice, else the latest."""
        sessions = self.sessions.get(student_id, {}).get(year, [])
        if not sessions:
            return None
        choice = self.choices.get((student_id, year))
        return choice.session if choice and choice.session in sessions else sessions[-1]

    def entry(self, student_id, subject_id, year, term_name) -> Optional[Entry]:
        session = self.session_used(student_id, year)
        return self.entries.get((student_id, subject_id), {}).get((year, session, term_name))


def _decimal(value) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(value)


def _seats(student_ids, terms) -> dict:
    """Each student's class for each term: the card's, else the placement's."""
    groups = dict(secondary_classes().values_list("pk", "name"))
    first_sheet, card_of = {}, {}
    # Each term's card is the earliest release's, at its highest version (`cards.cards_for()`).
    cards = list(
        ReleasedCard.objects.filter(student_membership_id__in=student_ids, term_id__in=terms)
        .order_by("version", "created_at", "id")
        .values_list("pk", "student_membership_id", "term_id", "sheet_id", "sheet__class_group_id")
    )
    for pk, student, term_id, sheet_id, class_id in cards:
        if first_sheet.setdefault((student, term_id), sheet_id) == sheet_id:
            card_of[(student, term_id)] = (pk, class_id)
    placed = {
        (student, term_id): class_id
        for student, term_id, class_id in ClassPlacement.objects.filter(
            student_membership_id__in=student_ids, term_id__in=terms
        ).values_list("student_membership_id", "term_id", "class_group_id")
    }
    states = {
        (class_id, term_id): state
        for class_id, term_id, state in ResultSheet.objects.filter(term_id__in=terms)
        .order_by()
        .values_list("class_group_id", "term_id", "state")
    }
    seats = {}
    for key in {**placed, **card_of}:
        student, term_id = key
        card_id, class_id = card_of.get(key, (None, placed.get(key)))
        state = SheetState.RELEASED.value if card_id else states.get((class_id, term_id), SheetState.DRAFT.value)
        name = groups.get(class_id, "")
        term = terms[term_id]
        seats[(student, term.session, term.name)] = Seat(
            class_name=name, class_group_id=class_id, year=year_of(name), card_id=card_id, state=state,
            # Released with no card of their own: placed in after it went home, so
            # nobody approved their marks.
            approved=bool(card_id) or state == SheetState.APPROVED.value,
        )
    return seats


def _marked(seats, terms_by_key, subject_id):
    """`(student, session, term name, subject) -> [paper with its mark]` for every approved seat."""
    found = defaultdict(list)
    narrowed = {"subject_id": subject_id} if subject_id else {}

    by_card = {seat.card_id: key for key, seat in seats.items() if seat.card_id}
    with_lines = set()
    for card_id, subject, name, out_of, mark, part in (
        ReleasedAssessmentScore.objects.filter(card_id__in=by_card, **narrowed)
        .order_by("card_id", "position", "id")
        .values_list("card_id", "subject_id", "assessment_name", "max_score", "score", "part")
    ):
        with_lines.add(card_id)
        found[(*by_card[card_id], subject)].append(
            SimpleNamespace(name=name, max_score=out_of, mark=mark, part=part)
        )

    # An approved class not yet released: its stored marks, as the termly export reads them.
    live = {
        (student, terms_by_key[(session, name)].pk): (student, session, name)
        for (student, session, name), seat in seats.items()
        if seat.approved and not seat.card_id
    }
    if live:
        papers = defaultdict(list)
        for a in Assessment.objects.filter(term_id__in={t for _, t in live}, **narrowed).order_by("position", "id"):
            papers[a.term_id].append(a)
        marks = {
            (student, paper): value
            for student, paper, value in Score.objects.filter(
                student_membership_id__in={s for s, _ in live},
                assessment_id__in=[a.pk for some in papers.values() for a in some],
            ).values_list("student_membership_id", "assessment_id", "value")
        }
        for (student, term_id), key in live.items():
            for a in papers[term_id]:
                found[(*key, a.subject_id)].append(
                    SimpleNamespace(name=a.name, max_score=a.max_score, mark=marks.get((student, a.pk)), part=a.part)
                )
    return found


def _own_entries(seats, terms_by_key, subject_id):
    for (student, session, name, subject), papers in _marked(seats, terms_by_key, subject_id).items():
        seat = seats[(student, session, name)]
        if seat.year is None:
            continue
        # A copied Open Day mark on its own puts no subject on a student's list.
        if not any(p.mark is not None and p.part != PaperPart.OPEN_DAY for p in papers):
            continue
        ca = [p for p in papers if national_ca.is_ca(p.name)]
        exam_marked = any(p.mark is not None for p in papers if not national_ca.is_ca(p.name))
        total, maximum, _ = national_ca.ca_figures(ca, [p.mark for p in ca], exam_marked)
        total = total if maximum else None
        yield Entry(
            student_id=student, subject_id=subject, year=seat.year, session=session, term_name=name,
            score=None if total is None else _decimal(total),
            maximum=None if total is None else _decimal(maximum),
            term_id=terms_by_key[(session, name)].pk, class_name=seat.class_name,
            out_of_range=tuple(
                (p.name, p.mark, p.max_score) for p in ca if p.mark is not None and p.mark > p.max_score
            ),
        )


def _start(session) -> int:
    return int(session[:4]) if session[:4].isdigit() else 0


def _prior_year(row, own_years):
    """`(year or None, counted back?)` for a transfer-in row.

    `own_years` is `{session: year}` for the classes this student has had here.
    """
    if row.class_year:
        return row.class_year, False
    if not own_years:
        return None, True
    near = min(own_years, key=lambda s: (abs(_start(s) - _start(row.session)), s))
    index = YEAR_INDEX[own_years[near]] + _start(row.session) - _start(near)
    return (YEARS[index] if 0 <= index < len(YEARS) else None), True


def read(student_ids, *, through=None, subject_id=None) -> Ledger:
    """The ledger of these students, up to and including session `through`. Writes nothing.

    The number of statements does not grow with the students, the terms or the subjects.
    """
    student_ids = list(student_ids)
    every = Term.objects.all() if through is None else Term.objects.filter(session__lte=through)
    terms = {t.pk: t for t in every}
    by_key = {(t.session, t.name): t for t in terms.values()}
    seats = _seats(student_ids, terms)

    entries = defaultdict(dict)
    sessions = defaultdict(lambda: defaultdict(set))
    own_years = defaultdict(dict)
    for (student, session, _name), seat in sorted(seats.items(), key=lambda i: (i[0][1], TERM_INDEX[i[0][2]])):
        if seat.year:
            sessions[student][seat.year].add(session)
            own_years[student][session] = seat.year
    for entry in _own_entries(seats, by_key, subject_id):
        entries[(entry.student_id, entry.subject_id)][(entry.year, entry.session, entry.term_name)] = entry

    subject_names = dict(Subject.objects.values_list("pk", "name"))
    by_name = {name.strip().casefold(): pk for pk, name in subject_names.items()}
    prior = PriorSchoolCa.objects.filter(student_membership_id__in=student_ids)
    if through is not None:
        prior = prior.filter(session__lte=through)
    unmatched = []
    for row in national_ca.latest_prior(prior):
        student = row.student_membership_id
        year, counted = _prior_year(row, own_years.get(student, {}))
        subject = row.subject_id if row.subject_id in subject_names else by_name.get(row.subject_name.strip().casefold())
        if year is None or subject is None:
            unmatched.append(row)
            continue
        sessions[student][year].add(row.session)
        if subject_id and subject != subject_id:
            continue
        here = entries[(student, subject)].get((year, row.session, row.term_name))
        if here is not None and here.score is not None:
            continue  # This school's own approved CA comes first.
        entries[(student, subject)][(year, row.session, row.term_name)] = Entry(
            student_id=student, subject_id=subject, year=year, session=row.session, term_name=row.term_name,
            score=_decimal(row.ca_total), maximum=_decimal(row.ca_maximum),
            source_school=row.previous_school_name, source_nsin=row.previous_school_nsin, counted_back=counted,
        )

    choices = {}
    for choice in CaYearChoice.objects.filter(student_membership_id__in=student_ids).order_by("at", "id"):
        choices[(choice.student_membership_id, choice.class_year)] = choice
    return Ledger(
        entries={k: v for k, v in entries.items() if v}, seats=seats, terms=by_key,
        sessions={s: {y: sorted(v) for y, v in years.items()} for s, years in sessions.items()},
        choices=choices, subject_names=subject_names, unmatched=unmatched,
    )


# -- a class's sheets --------------------------------------------------------------------


@dataclass
class YearFigures:
    """One year of one line: its total, what that is out of, and its percentage."""

    score: Optional[Decimal]
    maximum: Optional[Decimal]
    percentage: Optional[Fraction]


@dataclass
class Line:
    """One student on one subject's sheet."""

    student_id: int
    name: str
    nlin: str
    admission_number: str
    #: (year, term name) -> Entry, only where there is a score.
    terms: dict
    #: The entries read for this line, with the ones a CA mark is missing from.
    entries: list
    years: dict
    overall: Optional[Fraction]
    notes: list


@dataclass
class Sheet:
    subject_id: int
    subject_name: str
    lines: list


@dataclass
class ClassSheets:
    """Every subject's sheet for one class and session."""

    exam: str
    class_group: object
    session: str
    jss3_terms: int
    slots: list
    ledger: Ledger
    names: dict
    #: The class's list, in name order, and who left during the session: `[(name, date)]`.
    roster: list
    left: list
    nlins: dict
    sheets: list


def sessions_offered() -> list:
    """Every session the school has had, newest first."""
    return sorted(set(Term.objects.order_by().values_list("session", flat=True)), reverse=True)


def classes_offered() -> list:
    """`[(class, year)]` for every class whose name says its year."""
    return [(g, year) for g in secondary_classes().filter(hidden_by_section=False) if (year := year_of(g.name))]


def class_for(exam, class_group_id):
    """The class, refused in words when it is not one this sheet is for."""
    years = years_for(exam)
    group = ClassGroup.objects.filter(pk=class_group_id).first() if class_group_id else None
    if group is None:
        raise CaLedgerRefused("That class is not one of this school's.")
    if group.section not in SECONDARY_SECTIONS or year_of(group.name) not in years:
        raise CaLedgerRefused(
            f"The {CaExam(exam).label} sheet is for {year_label(years[0])} to {year_label(years[-1])}, "
            f"and {group.name} is not one of them."
        )
    return group


def _roster(class_group, session):
    """`(student ids, left)`: whose last class of the session was this one."""
    terms = {t.pk: t for t in Term.objects.filter(session=session)}
    if not terms:
        raise CaLedgerRefused("This school has no such session.")
    last = {}
    for student, term_id, class_id in ClassPlacement.objects.filter(term_id__in=terms).values_list(
        "student_membership_id", "term_id", "class_group_id"
    ):
        order = TERM_INDEX[terms[term_id].name]
        if student not in last or order > last[student][0]:
            last[student] = (order, class_id)
    ids = {student for student, (_, class_id) in last.items() if class_id == class_group.pk}
    begins, ends = min(t.starts_on for t in terms.values()), max(t.ends_on for t in terms.values())
    gone = {
        d.student_membership_id: d.left_on
        for d in Departure.objects.filter(student_membership_id__in=ids, left_on__range=(begins, ends)).order_by("created_at")
    }
    live = set(Membership.objects.live().filter(pk__in=gone).values_list("pk", flat=True)) if gone else set()
    gone = {student: day for student, day in gone.items() if student not in live}
    return ids, gone


def _other_session(ledger, subject_id, student_id, year, session) -> str:
    """`"In 2023/2024: first term 11/40, second term 12/40"`: the time round a sheet does not use."""
    own = ledger.entries.get((student_id, subject_id), {})
    some = [e for name in TERMS if (e := own.get((year, session, name))) and e.score is not None]
    words = [f"{TermName(e.term_name).label.lower()} {plain(e.score)}/{plain(e.maximum)}" for e in some]
    return f"In {session}: {_list(words) or 'no approved CA'}"


def _notes(ledger, subject_id, student_id, entries, slots) -> list:
    """What a sheet says beside a line: transfer-in CA and its school, then a repeat, both sessions."""
    by_school = OrderedDict()
    for e in entries:
        if e.source_school:
            by_school.setdefault((e.source_school, e.source_nsin), []).append(term_words(e.year, e.term_name))
    notes = [
        f"From {school}{f' (NSIN {nsin})' if nsin else ''}: {', '.join(words)}"
        for (school, nsin), words in by_school.items()
    ]
    for year in OrderedDict.fromkeys(y for y, _ in slots):
        sessions, used = ledger.sessions.get(student_id, {}).get(year, []), ledger.session_used(student_id, year)
        if len(sessions) > 1:
            others = [_other_session(ledger, subject_id, student_id, year, s) for s in sessions if s != used]
            notes.append(". ".join([f"Repeated {year_label(year)}: {used} used", *others]))
    return notes


def _line(ledger, subject_id, student_id, slots, about) -> Optional[Line]:
    read_here = [e for slot in slots if (e := ledger.entry(student_id, subject_id, *slot))]
    if not read_here:
        return None
    terms = {(e.year, e.term_name): e for e in read_here if e.score is not None}
    years = {}
    for year in OrderedDict.fromkeys(y for y, _ in slots):
        some = [e for (y, _), e in terms.items() if y == year]
        years[year] = YearFigures(
            score=sum(e.score for e in some) if some else None,
            maximum=sum(e.maximum for e in some) if some else None,
            percentage=mean(e.percentage for e in some),
        )
    return Line(
        student_id=student_id, terms=terms, entries=read_here, years=years,
        overall=mean(e.percentage for e in terms.values()),
        notes=_notes(ledger, subject_id, student_id, terms.values(), slots), **about,
    )


def build(exam, class_group, session, *, jss3_terms=0, subject_id=None) -> ClassSheets:
    """Every subject's sheet for this class and session. Writes nothing."""
    slots = term_slots(exam, jss3_terms)
    ids, gone = _roster(class_group, session)
    members = {
        m.pk: m for m in Membership.objects.filter(pk__in=ids, role=Role.STUDENT).select_related("user")
    }
    names = {pk: (m.display_name or m.user.full_name or "") for pk, m in members.items()}
    order = sorted(members, key=lambda pk: (names[pk].casefold(), pk))
    roster = [pk for pk in order if pk not in gone]
    nlins = dict(
        StudentDetails.objects.filter(student_membership_id__in=roster).values_list("student_membership_id", "nlin")
    )
    ledger = read(roster, through=session, subject_id=subject_id)
    sheets = []
    wanted = {subject for _, subject in ledger.entries}
    for subject in sorted(wanted, key=lambda s: (ledger.subject_names.get(s, "").casefold(), s)):
        lines = []
        for pk in roster:
            line = _line(ledger, subject, pk, slots, {
                "name": names[pk], "nlin": nlins.get(pk, ""), "admission_number": members[pk].reference or "",
            })
            if line is not None:
                lines.append(line)
        if lines:
            sheets.append(Sheet(subject, ledger.subject_names.get(subject, ""), lines))
    return ClassSheets(
        exam=exam, class_group=class_group, session=session, jss3_terms=jss3_terms, slots=slots, ledger=ledger,
        names=names, roster=roster, left=[(names[pk], gone[pk]) for pk in order if pk in gone],
        nlins=nlins, sheets=sheets,
    )


# -- the readiness check ------------------------------------------------------------------


def _list(words) -> str:
    return ", ".join(words)


def _count(n, noun="student") -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def _missing(sheets: ClassSheets) -> list:
    """Every gap in a term already reached, each said once and as widely as it is true."""
    ledger, today = sheets.ledger, timezone.localdate()
    class_year = YEAR_INDEX[year_of(sheets.class_group.name)]
    unapproved = defaultdict(list)
    late, unmarked, nothing = [], defaultdict(list), defaultdict(list)
    absent = defaultdict(lambda: defaultdict(list))
    offers = defaultdict(list)
    for sheet in sheets.sheets:
        for line in sheet.lines:
            offers[line.student_id].append(sheet)
    lines = {(s.subject_id, line.student_id): line for s in sheets.sheets for line in s.lines}

    for pk in sheets.roster:
        for year, term_name in sheets.slots:
            if YEAR_INDEX[year] > class_year:
                continue
            session = ledger.session_used(pk, year)
            term = ledger.terms.get((session, term_name))
            # Not reached: this session's term has not begun, or is not set up yet.
            if (term is not None and term.starts_on > today) or (term is None and session == sheets.session):
                continue
            if session is None and year == year_of(sheets.class_group.name):
                continue
            seat = ledger.seats.get((pk, session, term_name))
            here = [s for s in offers[pk] if (year, term_name) not in lines[(s.subject_id, pk)].terms]
            if not here and offers[pk]:
                continue
            if seat is not None and seat.year == year and not seat.approved:
                if seat.state == SheetState.RELEASED.value:
                    late.append(_item(
                        f"{sheets.names[pk]} joined {seat.class_name} after its {term} results were released, "
                        "so none of their marks for it are approved.", _roll_link(pk),
                    ))
                else:
                    unapproved[(session, TERM_INDEX[term_name], seat.class_name, seat.state)].append(pk)
            elif seat is not None and seat.year == year:
                # Away for the whole term is one gap to see to, not one a subject.
                if not here or len(here) == len(offers[pk]) > 1:
                    nothing[pk].append(term_words(year, term_name))
                    continue
                for s in here:
                    unmarked[(s.subject_name, session, TERM_INDEX[term_name], year)].append(sheets.names[pk])
            else:
                subjects = [s.subject_name for s in here]
                absent[pk][tuple(subjects) if len(subjects) < len(offers[pk]) else ()].append(term_words(year, term_name))

    items = []
    for (session, t, name, state), who in sorted(unapproved.items()):
        items.append(_item(
            f"{name}, {TermName(TERMS[t]).label} {session}: {national_ca.STATE_WORDS.get(state, 'not yet approved')} "
            f"({_count(len(who))} here).", "/results/",
        ))
    for (subject, session, t, year), who in sorted(unmarked.items()):
        items.append(_item(
            f"{subject}, {year_label(year)}, {TermName(TERMS[t]).label} {session}: approved with no full CA for "
            f"{_list(who)}.", "/results/",
        ))
    items += late
    items += [
        _item(f"{sheets.names[pk]}: approved with no CA in any subject for {_list(words)}.", _roll_link(pk))
        for pk, words in nothing.items()
    ]
    for pk in sheets.roster:
        for subjects, words in absent[pk].items():
            items.append(_item(
                f"{sheets.names[pk]}: no record for {_list(words)}{f' in {_list(subjects)}' if subjects else ''}. "
                "If they were at another school, add that CA on their record.", _roll_link(pk),
            ))
    return items


def _transfers(sheets) -> list:
    items = []
    for pk in sheets.roster:
        by_school = OrderedDict()
        for sheet in sheets.sheets:
            for line in sheet.lines:
                if line.student_id != pk:
                    continue
                for e in line.terms.values():
                    if e.source_school:
                        by_school.setdefault((e.source_school, e.year, e.session, e.counted_back), OrderedDict())[sheet.subject_name] = None
        for (school, year, session, counted), subjects in by_school.items():
            text = f"{sheets.names[pk]}: {year_label(year)} ({session}) CA from {school} in {_list(subjects)}."
            if counted:
                text += (
                    f" The entry does not say which class it was, so {year_label(year)} was counted back from their "
                    "class here. If that is wrong, add it again with the class."
                )
            items.append(_item(text, _roll_link(pk)))
    for row in sheets.ledger.unmatched:
        items.append(_item(
            f"{row.student_name}: {row.subject_name} CA from {row.previous_school_name} ({row.session}) is not on a sheet, "
            "because its subject or class is not one the ledger can place. Add it again with both.",
            _roll_link(row.student_membership_id),
        ))
    return items


@dataclass
class Repeat:
    student_id: int
    name: str
    year: str
    sessions: list
    used: str
    choice: Optional[CaYearChoice]


def repeats(sheets) -> list:
    out = []
    for pk in sheets.roster:
        for year in OrderedDict.fromkeys(y for y, _ in sheets.slots):
            sessions = sheets.ledger.sessions.get(pk, {}).get(year, [])
            if len(sessions) > 1:
                out.append(Repeat(
                    pk, sheets.names[pk], year, sessions, sheets.ledger.session_used(pk, year),
                    sheets.ledger.choices.get((pk, year)),
                ))
    return out


def readiness(sheets: ClassSheets) -> list:
    """What to look at before these sheets are used, in plain words. Stops nothing."""
    problems = []
    numbers = national.settings_row()
    if not numbers.nsin:
        problems.append(Problem("nsin", "The school's NSIN is not set. Every sheet carries it.",
                                fix_label="Fill it in under National numbers", fix_href="/results/national-ca/#national"))
    if not centre_number(sheets.exam, numbers):
        body = "WAEC" if sheets.exam == CaExam.WAEC else "NECO"
        problems.append(Problem("centre", f"The school's {body} centre number is not set. Every sheet carries it.",
                                fix_label="Fill it in under National numbers", fix_href="/results/national-ca/#national"))

    no_nlin = [_item(sheets.names[pk], _roll_link(pk)) for pk in sheets.roster if not sheets.nlins.get(pk)]
    if no_nlin:
        problems.append(Problem("no-nlin", f"{_count(len(no_nlin))} with no NLIN recorded.", no_nlin,
                                fix_label="Fill them in from a spreadsheet", fix_href="/roll/import/#national-ids"))
    missing = _missing(sheets)
    if missing:
        problems.append(Problem("missing-terms", "Some terms are missing. They are blank on the sheets, never zero.", missing))
    transfers = _transfers(sheets)
    if transfers:
        problems.append(Problem("transfer-in", "Some CA came from a previous school. Check it against the transfer papers.", transfers))
    repeated = [
        _item(f"{r.name} did {year_label(r.year)} in {' and '.join(r.sessions)}. The sheets use {r.used}.")
        for r in repeats(sheets)
    ]
    if repeated:
        problems.append(Problem("repeated", "Some students repeated a year. The sheets use the latest session unless you choose the other.",
                                repeated, fix_label="Choose the session", fix_href="#repeats"))

    same, wrong = [], []
    for sheet in sheets.sheets:
        for slot in sheets.slots:
            own = [line.terms[slot] for line in sheet.lines if slot in line.terms and not line.terms[slot].source_school]
            if len(own) >= 2 and len({(e.score, e.maximum) for e in own}) == 1:
                same.append(_item(
                    f"{sheet.subject_name}, {term_words(*slot)}: all {len(own)} students have the same CA, "
                    f"{plain(own[0].score)} out of {plain(own[0].maximum)}. Check the marks were not copied down by mistake."
                ))
        for line in sheet.lines:
            for e in line.entries:
                for paper, mark, out_of in e.out_of_range:
                    wrong.append(_item(
                        f"{line.name}, {sheet.subject_name}, {term_words(e.year, e.term_name)}: {paper} is {mark}, "
                        f"more than it is out of ({out_of})."
                    ))
    if same:
        problems.append(Problem("identical", "A class has the same CA for every student.", same))
    if wrong:
        problems.append(Problem("out-of-range", "Some scores are out of range.", wrong))
    return problems


def centre_number(exam, numbers=None) -> str:
    numbers = numbers or national.settings_row()
    return numbers.waec_centre_number if exam == CaExam.WAEC else numbers.neco_centre_number


def plain(value) -> str:
    """`25.5`, `20`: a Decimal with no trailing zeros and never an exponent."""
    if value is None:
        return ""
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


# -- choosing the session of a repeated year -------------------------------------------------


def _reason(text, what) -> str:
    text = (text or "").strip()
    if not text:
        raise CaLedgerRefused(f"Say why {what}. The reason is kept with your name.")
    if len(text) > MAX_REASON:
        raise CaLedgerRefused("Keep the reason under 1,000 characters.")
    return text


def _student(school, student_membership_id) -> Membership:
    member = (
        Membership.objects.filter(pk=student_membership_id, school=school, role=Role.STUDENT)
        .select_related("user").first()
    )
    if member is None:
        raise CaLedgerRefused("That is not a student of this school's.")
    return member


def _in_force():
    return CaSheetTerm.objects.filter(submission__reopen__isnull=True)


def _locked_words(submission) -> str:
    return (
        f"{submission.subject_name} is on {submission.class_group_name}'s {submission.get_exam_display()} sheet for "
        f"{submission.session}, marked as submitted on {timezone.localtime(submission.at):%d %B %Y} by "
        f"{submission.marked_by_name}"
    )


#: The sentence every lock ends with.
REOPEN_HOW = "The principal can reopen it, with a written reason, on the CA ledger page."


def choose_session_as(actor, school, student_membership_id, year, session, reason) -> CaYearChoice:
    """Use `session` for this student's repeated `year` on the sheets, and say why."""
    from audit import log

    if not may_mark_uploaded(actor, school):
        raise NotAllowed(MAY_NOT_CHOOSE)
    if year not in YEARS:
        raise CaLedgerRefused("Choose a year from JSS 1 to SS 3.")
    member = _student(school, student_membership_id)
    reason = _reason(reason, "this session is used")
    ledger = read([member.pk])
    sessions = ledger.sessions.get(member.pk, {}).get(year, [])
    if len(sessions) < 2:
        raise CaLedgerRefused(f"{member.name} did not repeat {year_label(year)}, so there is no session to choose.")
    if session not in sessions:
        raise CaLedgerRefused(f"{member.name} was in {year_label(year)} in {' and '.join(sessions)}. Choose one of them.")
    before = ledger.session_used(member.pk, year)
    if session == before:
        raise CaLedgerRefused(f"The sheets already use {session} for {member.name}'s {year_label(year)}.")
    with transaction.atomic():
        held = (
            _in_force().filter(student_membership_id=member.pk, class_year=year)
            .select_related("submission").order_by("pk").first()
        )
        if held is not None:
            raise CaLedgerRefused(
                f"{_locked_words(held.submission)}, so the session used for {year_label(year)} cannot change. {REOPEN_HOW}"
            )
        row = CaYearChoice.objects.create(
            student_membership_id=member.pk, student_name=member.name[:255], class_year=year, session=session,
            reason=reason, by_id=actor.pk, by_name=log.name_of(actor)[:255],
        )
        log.record(
            actor, school, action="session-chosen", kind="ca-ledger", item=row, item_name=member.name,
            summary=f"Chose {session} for {member.name}'s repeated {year_label(year)} on the CA sheets: {reason}"[:500],
            before={"session": before}, after={"session": session, "year": year, "reason": reason,
                                               "student_membership_id": member.pk},
        )
    return row


# -- marking a sheet submitted, and reopening it ------------------------------------------------


def _submissions(exam, class_group, session):
    return CaSheetSubmission.objects.filter(exam=exam, class_group=class_group, session=session)


def _covered(submissions) -> set:
    return set(
        CaSheetTerm.objects.filter(submission__in=submissions).values_list(
            "submission__subject_id", "student_membership_id", "session", "term_name"
        )
    )


def _keys(sheet) -> set:
    return {(sheet.subject_id, line.student_id, e.session, e.term_name) for line in sheet.lines for e in line.entries}


def status_of(sheets: ClassSheets) -> dict:
    """`subject id -> {"submission", "reopen", "in_force", "more"}` for each sheet ever submitted.

    `more` says the sheet now has a term the records in force do not cover.
    """
    rows = list(_submissions(sheets.exam, sheets.class_group, sheets.session).select_related("reopen").order_by("at", "id"))
    in_force = [r for r in rows if not hasattr(r, "reopen")]
    covered = _covered(in_force) if in_force else set()
    held = {r.subject_id for r in in_force}
    by_subject = {s.subject_id: s for s in sheets.sheets}
    out = {}
    for row in rows:
        out[row.subject_id] = {
            "submission": row, "reopen": getattr(row, "reopen", None), "in_force": row.subject_id in held,
            "more": row.subject_id in by_subject and bool(_keys(by_subject[row.subject_id]) - covered),
        }
    return out


def submit_as(actor, school, exam, class_group, session, subject_id, *, jss3_terms=0) -> CaSheetSubmission:
    """Write down that this subject's sheet was submitted, and lock what it carried."""
    from audit import log

    if not may_mark_uploaded(actor, school):
        raise NotAllowed(MAY_NOT_SUBMIT)
    with transaction.atomic():
        # Two people pressing at once: the class's row is what they queue for, and
        # its results sheets are held so none is sent back between the read and the lock.
        ClassGroup.objects.select_for_update(no_key=True).get(pk=class_group.pk)
        _hold_sheets_of(class_group, session)
        sheets = build(exam, class_group, session, jss3_terms=jss3_terms, subject_id=subject_id)
        sheet = next((s for s in sheets.sheets if s.subject_id == subject_id), None)
        if sheet is None:
            raise CaLedgerRefused(
                f"{class_group.name} has no approved CA in that subject for {session}, so there is no sheet to submit."
            )
        current = (
            _submissions(exam, class_group, session)
            .filter(subject_id=subject_id, reopen__isnull=True).order_by("-at", "-id").first()
        )
        if current is not None and not _keys(sheet) - _covered(
            _submissions(exam, class_group, session).filter(subject_id=subject_id, reopen__isnull=True)
        ):
            raise CaLedgerRefused(
                f"{sheet.subject_name} for {class_group.name} was already marked as submitted on "
                f"{timezone.localtime(current.at):%d %B %Y} by {current.marked_by_name}."
            )
        row = CaSheetSubmission.objects.create(
            exam=exam, class_group=class_group, class_group_name=class_group.name, session=session,
            subject_id=subject_id, subject_name=sheet.subject_name,
            marked_by_id=actor.pk, marked_by_name=log.name_of(actor)[:255],
        )
        CaSheetTerm.objects.bulk_create(
            [
                CaSheetTerm(
                    submission=row, student_membership_id=line.student_id, student_name=line.name[:255],
                    class_year=e.year, session=e.session, term_name=e.term_name, term_id=e.term_id,
                    score=e.score, maximum=e.maximum, source_school=e.source_school,
                )
                for line in sheet.lines
                for e in line.entries
            ],
            batch_size=1000,
        )
        log.record(
            actor, school, action="submitted", kind="ca-ledger", item=row, item_name=str(row)[:255],
            summary=f"Marked the {row.get_exam_display()} sheet for {sheet.subject_name}, {class_group.name} {session}, as submitted.",
            after={"exam": exam, "class_group_id": class_group.pk, "session": session, "subject_id": subject_id,
                   "students": len(sheet.lines)},
        )
    return row


def _hold_sheets_of(class_group, session):
    """Lock the results sheets this class's students' terms hang off, in `pk` order.

    `services.send_back()` locks the same rows, so a class is not sent back to draft
    and re-marked between a sheet being read and its lock being written.
    """
    ids, _ = _roster(class_group, session)
    seats = ClassPlacement.objects.filter(student_membership_id__in=ids, term__session__lte=session)
    pairs = set(seats.order_by().values_list("class_group_id", "term_id"))
    wanted = [
        pk for pk, class_id, term_id in ResultSheet.objects.order_by().values_list("pk", "class_group_id", "term_id")
        if (class_id, term_id) in pairs
    ]
    list(ResultSheet.objects.select_for_update(of=("self",)).filter(pk__in=wanted).order_by("pk").values_list("pk", flat=True))


def reopen_as(actor, school, exam, class_group, session, subject_id, reason) -> list:
    """The principal lets a submitted sheet's CA change again, and says why."""
    from audit import log

    if not may_reopen(actor, school):
        raise NotAllowed(MAY_NOT_REOPEN)
    reason = _reason(reason, "the sheet is being reopened")
    with transaction.atomic():
        rows = list(
            CaSheetSubmission.objects.select_for_update(of=("self",))
            .filter(exam=exam, class_group=class_group, session=session, subject_id=subject_id, reopen__isnull=True)
            .order_by("pk")
        )
        if not rows:
            raise CaLedgerRefused("That sheet is not marked as submitted, so it is already open.")
        done = [
            CaSheetReopen.objects.create(
                submission=row, by_id=actor.pk, by_name=log.name_of(actor)[:255], reason=reason
            )
            for row in rows
        ]
        row = rows[-1]
        log.record(
            actor, school, action="reopened", kind="ca-ledger", item=row, item_name=str(row)[:255],
            summary=f"Reopened the {row.get_exam_display()} sheet for {row.subject_name}, {class_group.name} {session}: {reason}"[:500],
            after={"exam": exam, "class_group_id": class_group.pk, "session": session, "subject_id": subject_id,
                   "reason": reason, "submissions": [r.pk for r in rows]},
        )
    return done


# -- what the locks ask ---------------------------------------------------------------------


def covering_submission(assessment, student_membership_id) -> Optional[CaSheetSubmission]:
    """The submitted sheet, not reopened, that carried this student's CA for this paper's term."""
    if not national_ca.is_ca(assessment.name):
        return None
    held = (
        _in_force()
        .filter(student_membership_id=student_membership_id, term_id=assessment.term_id,
                submission__subject_id=assessment.subject_id)
        .select_related("submission").order_by("-pk").first()
    )
    return held.submission if held else None


def require_prior_ca_open(membership, subject_id, subject_name, class_year=""):
    """Refuse CA from a previous school in a subject on this student's submitted sheet."""
    held = _in_force().filter(student_membership_id=membership.pk).filter(
        Q(submission__subject_id=subject_id) | Q(submission__subject_name__iexact=subject_name)
    )
    if class_year:
        exam = CaExam.NECO if class_year.startswith("jss") else CaExam.WAEC
        held = held.filter(submission__exam=exam)
    row = held.select_related("submission").order_by("-pk").first()
    if row is not None:
        raise CaLedgerRefused(
            f"{_locked_words(row.submission)}, so CA from a previous school cannot be added to it. {REOPEN_HOW}"
        )


__all__ = [
    "CaLedgerRefused", "ClassSheets", "Entry", "Ledger", "Line", "MAY_NOT_USE", "Repeat", "Sheet", "YEAR_PATTERNS",
    "build", "centre_number", "choose_session_as", "class_for", "classes_offered", "covering_submission", "mean",
    "may_use", "plain", "read", "readiness", "reopen_as", "repeats", "require_prior_ca_open", "sessions_offered",
    "shown", "status_of", "submit_as", "term_slots", "term_words", "year_label", "year_of",
]
