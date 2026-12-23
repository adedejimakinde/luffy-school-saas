"""The report card snapshot: what one child's card said, at the moment it said it.

Task 3. Everything else in this app freezes one *section* of a card —
`ratings` the conduct, `comments` the remarks, `sessions` the year's last line.
This module freezes the card **itself**: the marks, the totals, the grades, the
position, and above all the row that records that a card went home at all.

## `ReleasedCard` is the artefact, and it is written unconditionally

One row per child on the roster at release, inside the release transaction,
whatever else is or is not true — no marks, no ratings, the conduct section
switched off school-wide, nothing decided. The model docstring has the history;
the short version is that a guard asking *has a card gone home for this child?*
used to have four places to look and a placement join to fall back on, and the
fallback gave the wrong answer for any child the office had moved.

**This is the one guarantee no constraint can hold.** No `CHECK` can say "a row
exists for every child on a roster this transaction has already moved past". It
is held here, and pinned by `test_a_school_with_everything_off_still_freezes_a_card`
plus the control that shows that test failing when the write is made
conditional. If that test is ever deleted, the guarantee is gone and nothing
will say so.

## Written first, before the sections

`services.release()` calls this ahead of `ratings`, `comments` and `sessions`,
because they now hang off the row this writes. That inverts the old "in the
order they print" note over there, which is now the order of the *sections*
under a parent that must exist first.

## Everything the card prints is copied

Not joined to. Every join out of a frozen row goes through something a school
may legitimately edit — its own name, the class's name, the child's name, a
subject's name, an assessment's name, the grading scale, the trait list — and
a released card does not change. `ReleasedTraitRating` made the argument for
trait names; this applies it to the rest of the page.

The two most easily missed are `student_name` and `school_name`, because both
come from `accounts`, which is a **shared** schema whose rows change for reasons
that have nothing to do with this school.

## The grade letter is copied, and must never be re-derived

`grades.grade_for()` is called **here**, at freeze time, and its answer is
stored. Nothing downstream may call it on a frozen percentage. A school
replacing its scale is an ordinary act, and re-deriving would silently rewrite
the letters on every card already in a parent's hand while the percentages
beside them stayed put — a card that said B2 quietly beginning to say B3.

The bands are the ones the class was **approved** under (`rules.of(sheet)`), read
once per release and not once per child, which is what makes a class's cards
internally consistent with each other. A reissued card is graded by the same ones,
so correcting a name never moves a grade.

## What is not frozen

**The class average**, which is computed on demand — it is a statement about the
other forty-four children, and freezing it would leave forty-four unrevised
cards contradicting a revised one. **The promotion decision**, which is read
live from the append-only `PromotionDecision`. `ReleasedCard`'s docstring has
both arguments in full.
"""

from dataclasses import dataclass

from django.db.models import Prefetch

from . import grades, rules
from .models import (
    CardTemplate,
    ReleasedAssessmentScore,
    ReleasedCard,
    ReleasedSubjectResult,
)
from .services import ResultsError


class CardsError(ResultsError):
    """A card could not be frozen or read as asked."""


class TheRosterMovedDuringRelease(CardsError):
    """A section freeze reached for a child the card freeze never saw.

    Issue #43. The freezes below take their roster from `freeze_for_release()`'s
    own return value precisely so this cannot happen on the ordinary path — one
    read, one roster, one set of cards. This exists for the paths that read the
    roster some other way, and for the day somebody adds a fourth section and
    reaches for `positions.roster_ids()` again out of habit.

    **It is the difference between a sentence and a 500.** Without it the same
    condition surfaces as `null value in column "card_id" violates not-null
    constraint`, which names a column and not a cause, on a screen belonging to a
    principal who pressed release and has no idea a placement landed underneath
    them. Retrying is the right answer and the message says so; the release rolls
    back whole, so there is nothing to clean up first.

    Carries `student_membership_id` so a caller can name the child.
    """

    def __init__(self, message, student_membership_id=None):
        super().__init__(message)
        self.student_membership_id = student_membership_id


def the_card_for(card_by_student, student_id):
    """The card this child's frozen section hangs off, or a sentence saying why not.

    Indexing rather than `.get()`, deliberately: `card_by_student.get(...)`
    returns `None` for a child the card freeze never saw, and `None` then travels
    two more statements before the database rejects it on a NOT NULL — by which
    point the error names `card_id` and nothing about a roster. See
    `TheRosterMovedDuringRelease`.
    """
    try:
        return card_by_student[student_id]
    except KeyError:
        raise TheRosterMovedDuringRelease(
            f"The class roster changed while this term was being released, so "
            f"student {student_id} has a frozen section with no card behind it. "
            f"Nothing has been saved. Release the term again.",
            student_membership_id=student_id,
        ) from None


def _student_names(membership_ids) -> dict[int, str]:
    """`membership_id -> the child's name`, in one query across the shared schema.

    A dictionary rather than a per-child lookup because release calls this for a
    whole roster, and because the name is copied — see the module docstring.

    **The school's name for the child comes first.** `Membership.display_name`
    exists because "a school may know a [person] by a different name than the one
    on their login", and `Membership.name` prefers it; this is the same
    expression, and it belongs on a card more than on any screen. A school that
    admitted a child under an admission name and then had the login name frozen
    onto the card would be reading the wrong name off a row it cannot edit —
    `ReleasedCard` is append-only, so the correction is a whole revision.

    Falls back to the empty string rather than raising: a membership whose user
    row has gone is a data problem that must not stop a release, and a card with
    a blank name is fixable while a refused release is a school unable to
    publish results. Deliberately not falling back to the username the way
    `results.api` does — a username on a screen a teacher reads is a hint, and
    on a card a parent reads it is a mistake in print.
    """
    from accounts.models import Membership

    return {
        row["pk"]: row["display_name"] or row["user__full_name"] or ""
        for row in Membership.objects.filter(pk__in=membership_ids).values(
            "pk", "display_name", "user__full_name"
        )
    }


def _assessments_for(term, subject_ids):
    """Every assessment of these subjects, in the order the card prints them.

    Ordered by `(subject name, position, id)`. `position` is the school's own
    answer to where a paper prints, added for issue #42; before it this sorted
    by `(subject name, id)` — creation order — because `Assessment.Meta.ordering`
    ended in `name` and would have printed "Exam, First CA, Second CA".

    `id` stays on the end, and is not decoration: `position` is deliberately not
    unique, so two papers can share one, and without a total order they could
    swap places between two reads of the same card. It is also what makes this
    ordering identical to the old one for every school that has not set a
    position yet — `0003` numbered existing papers *by* `id`, so the two agree
    row for row. Cards already in parents' hands do not disagree with cards
    released tomorrow.
    """
    from gradebook.models import Assessment

    if not subject_ids:
        return []
    return list(
        Assessment.objects.filter(term=term, subject_id__in=subject_ids)
        .select_related("subject")
        .order_by("subject__name", "position", "id")
    )


def _scores_for(assessments, student_ids) -> dict[tuple[int, int], int]:
    """`(student, assessment) -> value`, in one query. Absent means unmarked."""
    from gradebook.models import Score

    if not assessments or not student_ids:
        return {}
    return {
        (row["student_membership_id"], row["assessment_id"]): row["value"]
        for row in Score.objects.filter(
            assessment__in=assessments, student_membership_id__in=student_ids
        ).values("student_membership_id", "assessment_id", "value")
    }


def freeze_for_release(
    sheet, results, *, attendance=None, by=None
) -> dict[int, ReleasedCard]:
    """Copy this class's cards as they read now. Returns `student_id -> card`.

    **The return value is the roster**, and that is the point of it rather than a
    convenience. `ratings` and `comments` freeze their sections against exactly
    these children and take the roster from here rather than reading
    `positions.roster_ids()` a second time — issue #43. Two reads under READ
    COMMITTED are two answers, the lock is on the `ResultSheet` row and not on
    `ClassPlacement`, and the second answer used to be the one that decided who
    got a conduct section. In insertion order, which is roster order.

    `sessions` takes this map *and* the `results` below, because it needs each
    child's placement for the term being released and not only her id — issue
    #60, and the note on `sessions.freeze_for_release()` says what asking twice
    was writing.

    Called by `results.services.release()` **first**, inside the transaction
    that writes the release row, so that the section freezes underneath it have
    a parent to hang off.

    `by` is the **user** who released, stamped onto every card in the class.
    Passed down rather than read off the connection because the actor is already
    an argument to `release()` and a second opinion about who is acting is the
    thing `services.school_on_this_connection()` exists to refuse. Optional only
    so that the backfilled cards of `0017`, which had no actor, are describable
    by the same column; a card written by this function always has one, and it
    can never be filled in afterwards because the table is append-only.

    `attendance` is `attendance.summary.for_term()`'s answer for this roster, and
    it is an **argument for the same reason `results` is**: the three columns it
    fills are on `ReleasedCard`, which is append-only at two layers — the
    `save()` guard and `0018`'s `BEFORE UPDATE OR DELETE` trigger — so they can
    only be written on the INSERT. There is no `attendance.freeze_for_release()`
    beside `ratings` and `comments`, because a module writing after the cards
    exist would need an UPDATE that both layers refuse. Read once at the top of
    `services.release()`'s locked block and handed down, exactly as #60 made
    `results` be. `None` means the caller has nothing to say about attendance
    and every card is written with the three columns null.

    `results` is a `positions.ClassResults` — one roster read and one aggregate
    read — so that every number on every card in the class comes from the same
    instant. Reading them per child would let a mark landing mid-freeze put one
    child's position above another's higher percentage, which is the failure
    `ClassResults` was extracted to prevent.

    **It is an argument rather than a read, and that is issue #60.** This used
    to call `positions.class_results()` itself, which made it the single read
    #43 asked for and left the *other* freezes to ask again — `sessions` still
    read `ClassPlacement` for the term being released, inside the same locked
    block, and could disagree with the card written a moment earlier. The read
    now happens once at the top of the locked block in `services.release()` and
    everything that needs it is handed the same snapshot. What the sheet lock
    cannot give, passing one answer down can.
    """
    if not results.student_ids:
        return {}
    return _freeze(
        sheet,
        results,
        results.student_ids,
        versions={},
        attendance=_attendance_from(attendance, results.student_ids, sheet.term),
        by=by,
    )


def freeze_a_revision(
    sheet, results, student_id, *, version, supersedes=None, by
) -> dict[int, ReleasedCard]:
    """Task 8. One child's card again, at a new version, from live data.

    Returns the same `student_id -> card` mapping `freeze_for_release()` does,
    with one entry — because `ratings`, `comments` and `sessions` take that
    mapping *as the roster* and iterate it, so a one-child dict re-freezes
    exactly one child's sections with no argument any of them has to learn.

    **The class is read whole even though one card is written.** `position` and
    `roster_size` are statements about the other forty-four children, and a
    revision computed against a roster of one would put every revised card
    first out of one. `results` is the whole class's and only the write is
    narrowed.

    That is also the honest reason a revision is per-card rather than per-class:
    a correction that changes a mark changes everyone's *position*, so the
    revised card's rank may now disagree with the forty-four unrevised cards
    around it. `position` is staff-only and prints on nobody's card — see
    `ReleasedCard` — so the disagreement is between two staff screens rather
    than between two families' cards, which is the trade this takes knowingly.
    Issue #55, rather than a silent choice.

    **`results` is passed in, not read here — issue #60.** `revise()` reads the
    class once inside its lock and checks the child is still on that roster
    against the very snapshot this freeze then uses. Read here instead, the
    guard and the freeze asked the same question twice: a placement moving
    between them passed the guard and then wrote a blank version 2 — no marks,
    no totals, no position, no average — over a card that had all four. Every
    value individually legal, so nothing objected. Issue #59.
    """
    return _freeze(
        sheet,
        results,
        [student_id],
        versions={student_id: version},
        attendance=_carried_forward(supersedes, student_id),
        by=by,
        rating_scale=_LIVE_SCALE if supersedes is None else supersedes.rating_scale,
        # Its predecessor's layout where that has one. A predecessor from before
        # layouts were frozen has none to carry, and the revision, a new card,
        # freezes the school's template as it now stands.
        layout=supersedes.template if supersedes is not None and supersedes.template else _LIVE_LAYOUT,
        # The promotion status an Oyo third term card went home with stays on it:
        # it is locked at release, and a later decision never reaches the sheet
        # (`docs/oyo-template.md`). A card that froze none reads it as release does.
        promotion=(
            {student_id: supersedes.promotion_status}
            if supersedes is not None and supersedes.promotion_frozen
            else _LIVE_PROMOTION
        ),
    )


@dataclass(frozen=True)
class _CardAttendance:
    """The three numbers one card carries, together only here.

    `attendance.summary.TermAttendance` deliberately holds present and absent
    and **not** `days_open`, because the term's length is the school's
    declaration about a calendar rather than an observation about a child, and
    an object pairing them would invite a caller to treat the pair as one
    measurement. The card is exactly where they do belong side by side: the
    difference between what was observed and what the school declared is the
    unmarked remainder, which is the quantity A4 exists to keep visible.

    They are paired here, for the length of one INSERT, and nowhere else.
    """

    present: int | None
    absent: int | None
    open: int | None


def _attendance_from(summary, student_ids, term) -> dict:
    """Pair each child's observed marks with the term the school declared.

    `summary` is `attendance.summary.for_term()`'s answer, or `None` when the
    caller has nothing to say — a release of a term nobody kept a register for,
    or any caller predating this slice. `None` writes all three columns null,
    which is "this card carries no attendance", and is a different row from a
    child whose register was simply never taken: she gets `0, 0, 62`, and the
    renderer must never turn that into "present on none of 62 days".

    `term.school_days` is read here rather than passed, because it is one column
    on a row this function already holds and re-reading it per child would be
    the `#60` mistake in miniature. It is nullable — a school that has not
    declared its term length yet — and a null denominator with real counts is a
    legal row that prints what was observed and nothing about the calendar.
    """
    if summary is None:
        return {}
    school_days = term.school_days
    return {
        sid: _CardAttendance(
            present=marks.present, absent=marks.absent, open=school_days
        )
        for sid, marks in summary.items()
        if sid in set(student_ids)
    }


def _carried_forward(supersedes, student_id) -> dict:
    """D7. A revision keeps the attendance the card it supersedes was sent with.

    **Not recomputed.** Sharing `_card_for()` with the release path would
    otherwise mean a March revision fixing a comment typo silently restating the
    attendance numbers a parent read in December — every value individually
    legal, nothing objecting, and the correction to one field quietly rewriting
    another. That is the failure this codebase keeps finding in exactly this
    shape; issue #59 is the same bug about marks.

    The difference lives **here, at the call site**, rather than as a flag inside
    `_card_for()`. A boolean threaded down would make one function behave two
    ways and would put the decision in the place least able to explain it: the
    release path and the revision path disagree about where these three numbers
    come from, and that disagreement is the decision, not a mode.

    Correcting attendance itself is therefore an explicit input — a caller that
    means to change it passes the new numbers rather than relying on a re-read
    to pick them up. `None` for a revision with no predecessor, which is the
    task 8 case of a child placed into a term after it was released: she has no
    earlier card to carry anything forward from, and inventing numbers for her
    would be the same lie from the other direction.
    """
    if supersedes is None:
        return {}
    return {
        student_id: _CardAttendance(
            present=supersedes.days_present,
            absent=supersedes.days_absent,
            open=supersedes.days_open,
        )
    }


#: `_freeze()`'s default for the rating key: read the school's scale as it is now.
_LIVE_SCALE = object()
#: And for the layout: the scheme the term's marks were entered under.
_LIVE_LAYOUT = object()
#: And for an Oyo third term card's promotion status: the latest decisions now.
_LIVE_PROMOTION = object()


def _freeze(
    sheet, results, whose, *, versions, attendance=None, by, rating_scale=_LIVE_SCALE,
    layout=_LIVE_LAYOUT, promotion=_LIVE_PROMOTION,
) -> dict[int, ReleasedCard]:
    """The card rows and their two content tables, for `whose`.

    Split out of `freeze_for_release()` when task 8 needed the same freeze for
    one child at a new version. `whose` is who gets a card written; `results` is
    the whole class, because the numbers on a card are partly about the class.
    """
    term = sheet.term
    school_name = _school_name()
    names = _student_names(whose)
    # Once per release, not once per child: a class's cards have to agree with
    # each other about what 72.00 is worth.
    bands = rules.of(sheet).bands

    subjects = _subjects_in_print_order(results.subject_ids)
    assessments = _assessments_for(term, results.subject_ids)
    scores = _scores_for(assessments, whose)

    released_by_id = getattr(by, "pk", by)
    # Once per release, for the reason the bands are read once above: one
    # class's cards agree about whether they print a position.
    from .look import prints_position

    position_printed = prints_position(sheet.class_group)
    # The layout, read once for the same reason: one class's cards print in one
    # template. A revision hands in its predecessor's, so reissuing a card never
    # redraws it in a template the school has chosen since.
    #
    # The scheme the term's marks were entered under (`TermScheme`), which is the
    # school's template for every term of a school that has never chosen the Oyo
    # sheet: `oyo.scheme_of()` reads a pin only where one was written.
    if layout is _LIVE_LAYOUT:
        from . import oyo

        layout = oyo.scheme_for(term, sheet.class_group)
    # The Oyo sheet's own figures, read once per release for the whole class:
    # the third term's cumulative average ranks the class, so it is about the
    # other children too (`oyo.third_term_figures()`).
    year = None
    if layout == CardTemplate.OYO:
        from . import oyo

        year = oyo.third_term_figures(term, results)
        if year is not None and promotion is _LIVE_PROMOTION:
            from .sessions import decisions_for

            promotion = {
                student_id: decision.status
                for student_id, decision in decisions_for(whose, term.session).items()
            }
    if promotion is _LIVE_PROMOTION:
        promotion = None
    # The key to the rating scale, read once for the reason the bands are: one
    # class's cards agree about what a 4 is called. A revision hands in the
    # predecessor's own key instead, so reissuing a card never rewords it.
    if rating_scale is _LIVE_SCALE:
        from . import ratings

        rating_scale = ratings.frozen_scale()
    cards = [
        _card_for(
            sheet,
            term,
            school_name,
            names,
            results,
            student_id,
            released_by_id,
            versions.get(student_id, 1),
            (attendance or {}).get(student_id),
            position_printed=position_printed,
            rating_scale=rating_scale,
            layout=layout,
            year=year,
            promotion=promotion,
        )
        for student_id in whose
    ]
    ReleasedCard.objects.bulk_create(cards)

    lines, cells = [], []
    for card in cards:
        student_id = card.student_membership_id
        for position, subject in enumerate(subjects, start=1):
            line = _subject_line(card, subject, position, results, student_id, bands)
            if layout == CardTemplate.OYO:
                _add_oyo_figures(line, assessments, scores, student_id, year, bands)
            lines.append(line)
        for position, assessment in enumerate(assessments, start=1):
            cells.append(_score_cell(card, assessment, position, scores, student_id))

    ReleasedSubjectResult.objects.bulk_create(lines)
    ReleasedAssessmentScore.objects.bulk_create(cells)

    # Built from the list just written rather than by re-reading through
    # `cards_by_student()`: that would be a third query answering a question this
    # function already knows the answer to, and — the part that matters — it
    # would put the roster back at the mercy of a read, which is the whole
    # complaint in #43.
    return {card.student_membership_id: card for card in cards}


def _school_name() -> str:
    """The school this connection is on, by name, copied onto every card."""
    from .services import school_on_this_connection

    return str(school_on_this_connection())


def _subjects_in_print_order(subject_ids):
    """The subjects this class was marked in, ordered by name.

    Not by primary key, which is what `ClassResults.subject_ids` sorts by and is
    arbitrary to a school — the same complaint issue #24 makes about broadsheet
    row order. The order is frozen onto each line, so a school reordering its
    subject list later cannot reshuffle a card that has gone home.
    """
    from gradebook.models import Subject

    if not subject_ids:
        return []
    return list(Subject.objects.filter(pk__in=subject_ids).order_by("name", "pk"))


def _card_for(
    sheet,
    term,
    school_name,
    names,
    results,
    student_id,
    released_by_id,
    version=1,
    attendance=None,
    *,
    position_printed=False,
    rating_scale=None,
    layout="",
    year=None,
    promotion=None,
) -> ReleasedCard:
    """One child's card row. **Never conditional** — see the module docstring.

    `attendance` is a `TermAttendance` or `None`, and `None` writes all three
    columns null. Null is not zero here and the difference is the whole of A4:
    null means this card carries no attendance at all, while `present=0` with a
    term length means a register could have been kept and was not — a school's
    admin gap, which must never print as a child being away. The renderer tells
    them apart and `docs/attendance.md` D13 is the table.
    """
    # The card a family reads counts whole subjects only: a subject with a paper
    # unmarked has no total and is left out of the summary and the average
    # (`positions`, "A subject with a paper unmarked"). The staff's figures for
    # that subject are kept on its line, marked incomplete.
    scored, available = results.card_total(student_id)

    position = results.positions.get(student_id)
    roster_size = len(results.positions)
    oyo_third = {}
    if year is not None:
        # The Oyo third term sheet ranks the class on the overall cumulative
        # average (`oyo.third_term_figures()`), and freezes the principal's
        # promotion decision as it stands now: "Not stated" with none.
        position = year.positions.get(student_id)
        roster_size = len(year.positions)
        oyo_third = {
            "cumulative_average": year.overall.get(student_id),
            "promotion_status": (promotion or {}).get(student_id, ""),
            "promotion_frozen": True,
        }

    return ReleasedCard(
        sheet=sheet,
        student_membership_id=student_id,
        term=term,
        version=version,
        session=term.session,
        term_name=term.name,
        class_group=sheet.class_group,
        class_group_name=str(sheet.class_group),
        school_name=school_name,
        student_name=names.get(student_id, ""),
        template=layout,
        whole_subjects_only=True,
        total_scored=scored,
        total_available=available,
        own_average=results.card_averages.get(student_id),
        position=position,
        # Out of the children ranked, not the roster: "4th of 30" is a statement
        # about thirty children who were compared with each other.
        roster_size=roster_size,
        position_printed=position_printed,
        rating_scale=rating_scale,
        days_present=attendance.present if attendance else None,
        days_absent=attendance.absent if attendance else None,
        days_open=attendance.open if attendance else None,
        released_by_id=released_by_id,
        **oyo_third,
    )


def _add_oyo_figures(line, assessments, scores, student_id, year, bands):
    """The Oyo State sheet's figures on one subject line, from the exact marks.

    CA /30 is CA /60 divided by 2 and the total CA /30 + Exam, both exact
    (`oyo.split()`); the total is written only on a whole line, where it is the
    line's percentage. On the third term, the subject's year: the two earlier
    totals, the exact cumulative average, how many terms it is of, and its grade,
    taken from the exact value.
    """
    from . import cumulative, oyo

    figures = oyo.split(
        oyo.Cell(paper.part, scores.get((student_id, paper.pk)))
        for paper in assessments
        if paper.subject_id == line.subject_id
    )
    line.ca_out_of_30 = figures.ca_30
    line.total_out_of_100 = figures.total if line.is_complete else None
    if year is None:
        return
    held = year.subjects.get((student_id, line.subject_id))
    if held is None:
        return
    line.first_term_total = held.terms.get("first")
    line.second_term_total = held.terms.get("second")
    line.cumulative_average = held.average
    line.cumulative_terms = held.count if held.average is not None else None
    band = cumulative.grade(held.average, bands=bands)
    line.cumulative_letter = band.letter if band else ""
    line.cumulative_remark = band.remark if band else ""


def _subject_line(card, subject, position, results, student_id, bands):
    scored, available = results.scored_and_available(student_id, subject.pk)
    percentage = results.percentage(student_id, subject.pk)
    complete = results.is_whole(student_id, subject.pk)
    # No grade on a subject that is not whole: a letter for a total that is not
    # one would be the card saying what the subject came to.
    band = grades.grade_for(percentage, bands=bands) if complete else None

    return ReleasedSubjectResult(
        card=card,
        subject=subject,
        subject_name=subject.name,
        subject_code=subject.code,
        position=position,
        total_scored=scored,
        total_available=available,
        percentage=percentage,
        is_complete=complete,
        grade_letter=band.letter if band else "",
        grade_remark=band.remark if band else "",
        subject_position=results.subject_position(student_id, subject.pk),
    )


def _score_cell(card, assessment, position, scores, student_id):
    return ReleasedAssessmentScore(
        card=card,
        subject=assessment.subject,
        assessment=assessment,
        assessment_name=assessment.name,
        max_score=assessment.max_score,
        position=position,
        score=scores.get((student_id, assessment.pk)),
        part=assessment.part,
        weight=assessment.weight,
    )


# ---------------------------------------------------------------------------
# Reading a frozen card
# ---------------------------------------------------------------------------


def card_for(membership, term) -> ReleasedCard | None:
    """This child's card for that term, or `None` if none went home.

    **The earliest release, then its highest version**, and both halves matter.

    A child can collect more than one card for one term in two ways that
    compose. Two sheets: release JSS 1A, move the child to JSS 3B, release JSS
    3B — `ClassPlacement` allows one group per child per term, so "a child is on
    exactly one roster" is true at any instant and false over time. Two
    versions: a revision (task 8) writes a new row and both stand.

    The card is the **first** release, because a released card keeps saying what
    it said and a later release cannot reach backwards into one already in a
    parent's hand — the rule `0010`, `0011` and issue #27 all turn on. Within
    that release, the **latest** version is what holds, because that is what a
    revision means.

    Ordered explicitly on `(created_at, id)` and then on `version`, never left
    to `Meta.ordering`: `QuerySet.first()` adds an `ORDER BY` on the primary key
    when a queryset has none, so a test asserting merely that an ordering exists
    proves nothing — task 9 learned that twice. A "which card is this" that
    resolves arbitrarily between two rows is one that changes when nothing
    changed.
    """
    student_id = getattr(membership, "pk", membership)
    first = (
        ReleasedCard.objects.filter(
            term=term, student_membership_id=student_id, version=1
        )
        .order_by("created_at", "id")
        .first()
    )
    if first is None:
        return None
    return (
        ReleasedCard.objects.filter(
            sheet_id=first.sheet_id, student_membership_id=student_id
        )
        .order_by("-version", "-id")
        .first()
    )


def card_as_of(membership, term, moment) -> ReleasedCard | None:
    """`card_for()` as it would have answered at `moment`: the card a later card
    was issued beside.

    The earliest release for the term, if it had happened by then, and the
    highest version of it that existed by then. A third-term card that prints a
    first-term figure reads it through this with its own `created_at`, so the
    figure is the one that stood when the third-term card was issued and a
    later revision of the first-term card does not reword it. The revision that
    should reach it reissues the third-term card in the same transaction
    (`revision._update_the_years_summary()`), and the new version then reads
    the new figure.
    """
    student_id = getattr(membership, "pk", membership)
    first = (
        ReleasedCard.objects.filter(
            term=term, student_membership_id=student_id, version=1
        )
        .order_by("created_at", "id")
        .first()
    )
    if first is None or first.created_at > moment:
        return None
    return (
        ReleasedCard.objects.filter(
            sheet_id=first.sheet_id,
            student_membership_id=student_id,
            created_at__lte=moment,
        )
        .order_by("-version", "-id")
        .first()
    )


def cards_for(student_ids, term) -> dict[int, ReleasedCard]:
    """`card_for()` for many children at once: `{student_id: card}`.

    A child with no card for the term is absent from the mapping. The same rule
    as `card_for()`, read in two queries for the whole list: each child's
    earliest release for the term, then that release's highest version.
    """
    ids = [getattr(student, "pk", student) for student in student_ids]
    if not ids:
        return {}
    first_sheet = {}
    for student_id, sheet_id in (
        ReleasedCard.objects.filter(term=term, student_membership_id__in=ids, version=1)
        .order_by("created_at", "id")
        .values_list("student_membership_id", "sheet_id")
    ):
        first_sheet.setdefault(student_id, sheet_id)
    found = {}
    for card in ReleasedCard.objects.filter(
        term=term, student_membership_id__in=list(first_sheet), sheet_id__in=set(first_sheet.values())
    ).order_by("version", "id"):
        if first_sheet[card.student_membership_id] == card.sheet_id:
            # Ascending, so the last one kept is the highest version.
            found[card.student_membership_id] = card
    return found


def a_card_went_home(membership, term) -> bool:
    """The question every release guard asks, and the one row that answers it.

    Deliberately **not** "is there a frozen rating / remark / session line",
    which is what the guards had to ask before this table existed, and
    deliberately not a placement join, which answers a different question and
    gives the wrong answer for any child the office has moved. See
    `ReleasedCard`.

    Any version counts. A revision does not un-send the card that went home.
    """
    return ReleasedCard.objects.filter(
        term=term, student_membership_id=getattr(membership, "pk", membership)
    ).exists()


def cards_by_student(sheet) -> dict[int, ReleasedCard]:
    """`student_membership_id -> the card this release wrote`, for one sheet.

    **The release path does not call this, and must not start.** It used to be
    how `ratings`, `comments` and `sessions` found the row to hang their frozen
    sections off, and that was the second roster read issue #43 is about: a read
    against a table the sheet's lock does not cover, answering a question
    `freeze_for_release()` had already answered. The three of them now take that
    function's return value as an argument instead. Reaching for this inside a
    freeze puts the gap straight back — `the_card_for()` is the thing to reach
    for, and `TheRosterMovedDuringRelease` says why.

    This is a **read** helper: the cards of a sheet, after the fact, for a caller
    that has a sheet and wants its cards.

    Version 1 only. A revision (task 8) freezes its own sections against its own
    card, and reaching for "the latest version" here would attach a first
    release's conduct section to a second release's card.
    """
    return {
        card.student_membership_id: card
        for card in ReleasedCard.objects.filter(sheet=sheet, version=1)
    }


def card_lines(card):
    """One card's subject lines and score cells, fetched by `card_id`.

    Two queries, whatever the card's size. The row-per-cell shape is paid for
    here — see `ReleasedAssessmentScore` — and the read path is prefetch by card
    id from the start rather than a lookup per line, because task 7 renders
    forty-five of these into a PDF in one job.
    """
    lines = list(card.subject_results.all())
    cells = list(card.assessment_scores.all())
    by_subject = {}
    for cell in cells:
        by_subject.setdefault(cell.subject_id, []).append(cell)
    return [(line, by_subject.get(line.subject_id, [])) for line in lines]


def cards_on(sheet):
    """Every child's **current** card on that sheet, with its lines, in few queries.

    `Prefetch` rather than a join per card, for any reader that wants a whole
    class at once: a per-card query is forty-five round trips.

    **It said "task 7's PDF job walks a whole class", and that was never true.**
    Task 7 renders one card per job, deliberately — `results/tasks.py` gives the
    two reasons, both of them about redelivery — and issue #56's enqueuer, which
    is the walk that was actually missing, does not call this either: it hands
    ids straight off `card_by_student`, which is already one card per child at
    release time, rather than prefetching every line and cell of forty-five
    cards to throw them away. So this function has no caller today. It is kept
    because the `DISTINCT ON` below is the rule any future batch reader needs,
    and rewriting that rule from memory later is how a superseded version gets
    sent home.

    **One row per child, and that is not what this used to return.** It filtered
    on the sheet and ordered `("student_membership_id", "version")`, which was
    exactly right while a sheet could hold one card per child. Task 8 makes a
    revision a second row on the same sheet, so a forty-five child class came
    back as forty-six — and the batch that walks it would have rendered the
    superseded version 1 alongside version 2 and sent both home. Its sibling
    `cards_by_student()` was given `version=1` for the mirror-image reason;
    this one is the read side and wants the opposite end.

    `DISTINCT ON` with the version descending, so the row kept per child is the
    highest — the same rule `card_for()` states. Between *sheets* the earliest
    release wins, but a sheet is what this takes, so that half does not arise.
    """
    return list(
        ReleasedCard.objects.filter(sheet=sheet)
        .order_by("student_membership_id", "-version")
        .distinct("student_membership_id")
        .prefetch_related(
            Prefetch("subject_results"), Prefetch("assessment_scores")
        )
    )


__all__ = [
    "CardsError",
    "TheRosterMovedDuringRelease",
    "the_card_for",
    "a_card_went_home",
    "cards_by_student",
    "card_as_of",
    "card_for",
    "cards_for",
    "card_lines",
    "cards_on",
    "freeze_for_release",
]
