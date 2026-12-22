"""The three-term view: a child's year, and what the school decided about it.

Everything else in this app is reckoned per **term**. This module is the one
place that is not: a Nigerian report card's last lines are the average of the
whole session and the school's decision about the child's year, and neither is
derivable from a single term.

Three kinds of function, answering to three different people:

1. **Configuration** — how this school combines its three terms, and the mark at
   which promotion is suggested. An office act, so `CONFIGURING_ROLES` is the
   principal and the administrator, matching `ratings`.
2. **Reading** — the three term lines and the session average. Staff read the
   whole thing; a parent reads a strict subset, and the difference is not
   cosmetic. See "What a parent must not see" below.
3. **Deciding** — the promotion itself, and **the principal alone**. Release is
   the principal's act, so the decision that follows it is too; the same
   reasoning task 8 settled for revisions.

## The session average, and why it is configurable

Two conventions are both real in Nigerian schools: a straight mean of the three
terms, and a weighting — most often 20/20/60, which counts the third term
heaviest because it is the one that examines the whole year. The number decides
promotions, so it cannot be hardcoded to either. `SessionSettings` holds the
choice; `EQUAL` is the default, because it is what a school that has never
thought about it means.

## A missing term renormalises. It is never a zero

A child who transferred in at second term did not score nothing in first term —
they were not there. Scoring the absence zero would invent a failing grade the
child never earned, drag the session average below the pass mark and produce a
`REPEATED` suggestion out of arithmetic rather than out of anything the child
did. So the weights of the terms actually sat are **renormalised to sum to a
hundred**, and the average is the average of the year the child had.

    configured   20 / 20 / 60
    sat          —  /  ✓ /  ✓
    applied      —  / 25 / 75

The same is true of a term the child *was* enrolled for whose results never
reached release, of a card that went home with no average on it, and of a term
the school never created. All of them renormalise identically — but they are
recorded as different causes, because they need different responses from
staff. `TermAbsence` has that argument.

## Only what went home counts (audit finding G-02)

A term's figure in the year's summary is **the average on the card that was
released for that term**, read from the frozen `ReleasedCard` and never worked
out again from the marks. Three things follow, and each was wrong before:

- the "third term" in the summary is the average at the top of the third-term
  card it is printed on, over whole subjects only: a subject with a paper
  unmarked never enters the year;
- the "first term" and "second term" are what those terms' cards showed. A
  mark changed after a card went home does not move the year's summary;
- a term whose results were never released counts for nothing, whatever marks
  its sheet holds, and is recorded as `NOT_RELEASED`.

The promotion suggestion is taken from the same line (`decide()`), so a child
is never suggested "repeated" on a figure no card showed.

## What a parent must not see

Two things on this page are staff-only, and both leak the same way — by being
in the JSON even when they are off the rendered card:

- **why a term is missing.** "No marks were entered" is a fact about the
  school's filing, not about the child's year, and a parent reading it learns
  only that somebody did not do their job.
- **the promotion *suggestion*, and the gap between it and the decision.** A
  parent seeing "the system said promote, the school said repeat" is being
  handed the inside of a decision that the school made and owns. What prints is
  the decision.

Position is already under this rule for the same reason — see `positions`. The
enforcement is the same as there: exclude at the **serializer**, not merely at
the template, because a card that omits a field whose value is sitting in the
API response has not omitted it.

## Undecided is the absence of a row

There is no `UNDECIDED` status. A child nobody has decided about has no
`PromotionDecision` row, and every caller has to handle that — which is the
point: a default value would promote a whole school without anybody acting.
"""

from dataclasses import dataclass
from decimal import Decimal, localcontext

from django.db import transaction

from academics.models import ClassPlacement, Term, TermName
from accounts.models import Role
from accounts.students import why_not_a_student_here

from . import positions
from .models import (
    DEFAULT_PASS_MARK,
    PromotionDecision,
    PromotionStatus,
    ReleasedSessionResult,
    SessionAveraging,
    SessionSettings,
    SheetState,
    TermAbsence,
)
from .positions import CONTEXT, round_percentage
from .services import ResultsError, school_on_this_connection


class SessionsError(ResultsError):
    """A session could not be configured, read or decided as asked.

    Subclasses `results.services.ResultsError` for `RatingsError`'s reason: this
    is one app publishing one thing, and a caller wrapping "get this class's
    results out" in `except ResultsError` should not have to know the session
    line keeps its refusals somewhere else.
    """


class NotAllowedToDecidePromotion(SessionsError):
    """The actor may not decide whether a child moves up. See `DECIDING_ROLES`."""


class NotAllowedToConfigureSessions(SessionsError):
    """The actor may not change how this school reckons a year."""


class InvalidWeighting(SessionsError):
    """The weights offered are not three numbers summing to a hundred."""


class InvalidPassMark(SessionsError):
    """The pass mark offered is not a percentage."""


class ReasonRequired(SessionsError):
    """A decision that needs a reason came without one, or a reason is too long.

    See `needs_a_reason()`."""


class NotThisSchoolsStudent(SessionsError):
    """The membership named is not a student of the school being written to.

    Its own type here for the reason `fees`, `gradebook` and `ratings` each keep
    one: `accounts.students.why_not_a_student_here()` defines the rule and
    returns a sentence, and each app raises it in its own words and hierarchy.
    """


#: Who may change how this school reckons a year. The pair that already decides
#: what the card prints — see `ratings.CONFIGURING_ROLES`, which this matches on
#: purpose: a school's averaging convention and its trait list are the same kind
#: of act by the same people.
CONFIGURING_ROLES = frozenset({Role.PRINCIPAL.value, Role.ADMIN.value})

#: Who may decide a promotion. **The principal, and nobody else.**
#:
#: Narrower than `CONFIGURING_ROLES` above, and deliberately: configuring the
#: averaging is an office act, while deciding that a child repeats a year is the
#: act the parent will come in to argue about. It matches
#: `services.RELEASING_ROLES` rather than `SUBMITTING_ROLES` — release is the
#: principal's, and the decision that follows a release is of the same weight.
#: An administrator is excluded here even though they may configure, which is
#: the one place these two sets are meant to disagree.
DECIDING_ROLES = frozenset({Role.PRINCIPAL.value})

#: The three terms, in the order they are sat and printed. `TermName`'s
#: declaration order, not the alphabetical order of the stored values — which
#: disagrees with it ("first", "second", "third" sorts to first/second/third by
#: luck, and would stop the day a school names one differently).
TERM_ORDER = (TermName.FIRST, TermName.SECOND, TermName.THIRD)

#: Which `SessionSettings` column weights which term. A map rather than a name
#: built at runtime, for `ReportCardSettings.FIELD_FOR`'s reason: an f-string
#: column name is one nothing checks, and a term renamed in `TermName` would go
#: on reading a field that no longer exists.
#: Where each term sits in the year, for breaking ties deliberately. See
#: `_as_percentages()`.
TERM_INDEX = {name.value: index for index, name in enumerate(TERM_ORDER)}

WEIGHT_FIELD_FOR = {
    TermName.FIRST.value: "first_weight",
    TermName.SECOND.value: "second_weight",
    TermName.THIRD.value: "third_weight",
}

FULL_WEIGHT = Decimal(100)

#: The weight applied to a term the school counts for nothing. Two places, so
#: that it reads the same as every other weight on the row rather than as a
#: bare `0` — these columns are `decimal(5, 2)` and are compared by equality.
NO_WEIGHT = Decimal("0.00")


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


def settings() -> SessionSettings:
    """This school's session settings. **Never writes.**

    Falls back to an **unsaved default** where the row is missing, rather than
    creating it — `ratings.settings()`'s reasoning exactly: reading a report
    card should not write to the database, and the unsaved default is a straight
    mean with a pass mark of fifty, which is the answer a school with no row
    should get anyway. Migration `0013` seeds the row for every schema; this is
    what holds if a schema is ever created around it.
    """
    return SessionSettings.objects.filter(pk=1).first() or SessionSettings()


def _require_a_weighting(first, second, third):
    """Three numbers summing to a hundred, or this module's own refusal.

    The database refuses it too — `weights_sum_to_one_hundred` — and both are
    needed for the reason every paired guard in this app is: the constraint
    catches the import and the `psql` session, and this turns the refusal into
    a sentence naming the total the school actually typed. A school that enters
    20/20/50 has made one typo, and every session average it produces is wrong
    in a way nobody notices, because the numbers all still look like
    percentages.
    """
    try:
        weights = [Decimal(str(value)) for value in (first, second, third)]
    except (TypeError, ValueError, ArithmeticError):
        raise InvalidWeighting(
            f"A weighting is three numbers. Got {first!r}, {second!r}, {third!r}."
        ) from None

    if any(not weight.is_finite() or weight < 0 for weight in weights):
        raise InvalidWeighting(
            f"A weight cannot be negative. Got {weights[0]}/{weights[1]}/{weights[2]}."
        )
    if any(weight != weight.quantize(Decimal("0.01")) for weight in weights):
        # The columns keep two places. A third would be rounded on the way in,
        # and three rounded weights need not add up to the hundred just checked.
        raise InvalidWeighting(
            f"A weight has at most two decimal places. Got "
            f"{weights[0]}/{weights[1]}/{weights[2]}."
        )

    total = sum(weights)
    if total != FULL_WEIGHT:
        raise InvalidWeighting(
            f"A weighting has to add up to 100. "
            f"{weights[0]}/{weights[1]}/{weights[2]} adds up to {total}."
        )
    return weights


def _the_settings_row() -> SessionSettings:
    """The row itself, created if this is the first time anybody set anything."""
    row, _ = SessionSettings.objects.get_or_create(pk=1)
    return row


def use_a_straight_mean() -> SessionSettings:
    """Average the terms the child sat, equally. Returns the settings row.

    Clears the weights rather than leaving them where they were. A 20/20/60
    sitting in a row whose mode says `EQUAL` is a field that lies to the next
    reader — it looks like configuration and nothing reads it — and the database
    refuses that combination anyway.
    """
    row = _the_settings_row()
    row.averaging = SessionAveraging.EQUAL
    row.first_weight = row.second_weight = row.third_weight = None
    row.save(
        update_fields=[
            "averaging",
            "first_weight",
            "second_weight",
            "third_weight",
            "updated_at",
        ]
    )
    return row


def use_a_weighting(first, second, third) -> SessionSettings:
    """Weight the three terms, for example 20/20/60. Returns the settings row."""
    first, second, third = _require_a_weighting(first, second, third)
    row = _the_settings_row()
    row.averaging = SessionAveraging.WEIGHTED
    row.first_weight, row.second_weight, row.third_weight = first, second, third
    row.save(
        update_fields=[
            "averaging",
            "first_weight",
            "second_weight",
            "third_weight",
            "updated_at",
        ]
    )
    return row


def set_pass_mark(mark) -> SessionSettings:
    """The average at which promotion is *suggested*. Returns the settings row."""
    try:
        mark = Decimal(str(mark))
    except (TypeError, ValueError, ArithmeticError):
        raise InvalidPassMark(f"A pass mark is a percentage. Got {mark!r}.") from None
    if not mark.is_finite() or not (0 <= mark <= FULL_WEIGHT):
        raise InvalidPassMark(f"A pass mark is between 0 and 100. Got {mark}.")
    if mark != mark.quantize(Decimal("0.01")):
        raise InvalidPassMark(f"A pass mark has at most two decimal places. Got {mark}.")

    row = _the_settings_row()
    row.pass_mark = mark
    row.save(update_fields=["pass_mark", "updated_at"])
    return row


# ---------------------------------------------------------------------------
# Reading: the three terms, and the year they add up to
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TermLine:
    """One term of a child's session, present or accounted for.

    `average` and `absence` are the two halves of one answer and are never both
    set: a term either contributed a number or says why it did not. The frozen
    table keeps the same pair under a check constraint.
    """

    term_name: str
    term_id: int | None
    average: Decimal | None
    #: A `TermAbsence` value, or `""` when the term contributed.
    absence: str = ""

    @property
    def was_sat(self) -> bool:
        return self.average is not None


@dataclass(frozen=True)
class SessionLine:
    """A child's whole year: three terms, the weighting applied, the average.

    `average` is `None` when no term contributed — a child with no marks at all
    that session, or one whose only terms carry zero weight under the school's
    configuration. A card prints a blank there, which is the honest rendering
    and the reason nothing defaults it to zero.

    `weights` holds only the terms that contributed, keyed by term name, and
    sums to a hundred. It is the weighting **as applied** — renormalised over
    the terms actually sat — and not the school's configured pair.

    The one exception is the school that weights every term this child sat at
    nothing (`0/0/100`, and a child who left before the third term): there is
    no proportion of nothing, so the shares stay at nought and sum to nought
    rather than a hundred. `average` is `None` on exactly those lines, which is
    how a reader tells that case from a real weighting. See `_weigh()`.
    """

    session: str
    terms: tuple[TermLine, ...]
    average: Decimal | None
    averaging: str
    weights: dict[str, Decimal]

    def weight_for(self, term_name) -> Decimal | None:
        return self.weights.get(str(term_name))


def _terms_of(session) -> dict[str, Term]:
    """This school's rows for that session, keyed by term name.

    A session is three terms and there is no session row to point at, which is
    why `Term.session` is a string — see the model. A school part-way through
    the year has one or two of these, and a missing one is `NO_TERM` rather than
    an error: reading a session in progress is the ordinary case.
    """
    return {term.name: term for term in Term.objects.filter(session=session)}


def _lines_for(student_ids, session, snapshot=None) -> dict[int, tuple[TermLine, ...]]:
    """Every named child's three term lines. Batched, because release calls it.

    **Each term's figure is the one on the card that went home for it, and
    nothing else** (audit finding G-02). No live mark is read here:

    - **The term being released** is answered from `snapshot`, the
      `positions.ClassResults` the release or revision read under its lock: its
      placements say who sat (issues #46 and #60, and the note on
      `freeze_for_release()` below), and its `card_averages` is the very figure
      `cards.freeze_for_release()` wrote to `ReleasedCard.own_average` a moment
      earlier in the same transaction. So the "third term" in the year's
      summary is the average at the top of the card it is printed on.
    - **Every other term** is read off the child's released card for that term
      (`cards.cards_for()`: the earliest release, its highest version), so the
      "first term" in the year's summary is the average the first-term card
      showed. A mark changed after that card went home moves nothing here.

    `card_averages` and `own_average` are over **whole subjects only**: a
    subject with a paper unmarked never enters the year's figure, as it never
    entered the card's.

    A term with no released card contributes nothing and says why: the child
    was in no class that term (`NOT_ENROLLED`), or was in one and its results
    never reached release (`NOT_RELEASED`), whatever marks the sheet holds. A
    card that went home with no average on it is `UNMARKED`. All of them
    renormalise the same way.

    With no `snapshot` (the staff's read before the third term is released, and
    a decision recorded then) every term is read from its released card, so the
    term in progress is `NOT_RELEASED` until it is.

    **The query count is per term, not per child**: two for the cards, and one
    for the placements of the children who have none.
    """
    from . import cards as cards_module

    lines = {student_id: {} for student_id in student_ids}
    terms = _terms_of(session)

    for term_name in TERM_ORDER:
        name = term_name.value
        term = terms.get(name)

        if term is None:
            for student_id in student_ids:
                lines[student_id][name] = TermLine(name, None, None, TermAbsence.NO_TERM)
            continue

        if snapshot is not None and term.pk == snapshot.term.pk:
            # The term being released: who sat, and the card's own average,
            # from the one read the locked block made. A child the snapshot
            # does not place was not in this class this term (#46).
            for student_id in student_ids:
                if student_id not in snapshot.placements:
                    lines[student_id][name] = TermLine(
                        name, term.pk, None, TermAbsence.NOT_ENROLLED
                    )
                    continue
                average = snapshot.card_averages.get(student_id)
                if average is None:
                    lines[student_id][name] = TermLine(
                        name, term.pk, None, TermAbsence.UNMARKED
                    )
                    continue
                lines[student_id][name] = TermLine(name, term.pk, average)
            continue

        released = cards_module.cards_for(student_ids, term)
        without = [student_id for student_id in student_ids if student_id not in released]
        # Asked only to choose the sentence for a child with no card: "was not
        # here" or "was here and the term was never released". Never to find a
        # mark.
        placed = (
            set(
                ClassPlacement.objects.filter(
                    term=term, student_membership_id__in=without
                ).values_list("student_membership_id", flat=True)
            )
            if without
            else set()
        )

        for student_id in student_ids:
            card = released.get(student_id)
            if card is None:
                lines[student_id][name] = TermLine(
                    name,
                    term.pk,
                    None,
                    TermAbsence.NOT_RELEASED
                    if student_id in placed
                    else TermAbsence.NOT_ENROLLED,
                )
                continue
            if card.own_average is None:
                lines[student_id][name] = TermLine(
                    name, term.pk, None, TermAbsence.UNMARKED
                )
                continue
            lines[student_id][name] = TermLine(name, term.pk, card.own_average)

    return {
        student_id: tuple(by_name[term.value] for term in TERM_ORDER)
        for student_id, by_name in lines.items()
    }


def _applied_weights(sat, config) -> dict[str, Decimal]:
    """The school's weight for each term actually sat, before renormalising.

    Keyed by term name, and **including the terms the school weights at
    nothing**. Whether they add up to anything is `_weigh()`'s question, not
    this one: a term sat under a `0/0/100` weighting still had a weight
    applied to it, and that weight was nought.
    """
    if config.averaging == SessionAveraging.EQUAL:
        return {line.term_name: Decimal(1) for line in sat}
    return {
        line.term_name: getattr(config, WEIGHT_FIELD_FOR[line.term_name]) or Decimal(0)
        for line in sat
    }


def _as_percentages(raw) -> dict[str, Decimal]:
    """The applied weighting, rounded to two places and summing to exactly 100.

    Rounding each share independently does not sum to a hundred — a straight
    mean of three terms is 33.33 three times, which is 99.99 — and a stored
    weighting that does not add up is one every reader has to explain away. So
    the rounding drift is handed to the largest remainders, which is the
    standard apportionment rule and the one that moves each share by at most a
    hundredth.

    **The session average is not computed from these.** It is computed from the
    exact ratios and rounded once, so a straight mean stays a true third each
    rather than becoming the mean of 33.33/33.33/33.34. These exist to record
    *the weighting*, which is what the school must not be able to change after
    the fact; `ReleasedSessionResult` says the same thing from the other side.
    """
    total = sum(raw.values())
    with localcontext(CONTEXT):
        exact = {name: weight * FULL_WEIGHT / total for name, weight in raw.items()}
    shares = {name: round_percentage(value) for name, value in exact.items()}

    step = Decimal("0.01")
    drift = FULL_WEIGHT - sum(shares.values())
    steps = int((drift / step).to_integral_value())
    if steps:
        # Biggest leftover first when handing hundredths out, smallest first
        # when taking them back, so the share moved is always the one with the
        # weakest claim to its current value.
        #
        # **The tie is broken on the term, and it had to be broken on
        # something.** A straight mean gives all three terms an identical
        # remainder, so the sort is entirely ties and a stable sort would hand
        # the odd hundredth to whichever term happened to be inserted first —
        # a number on a school's screen decided by dictionary order. Later
        # terms win it instead: every weighting a Nigerian school actually uses
        # counts the third term heaviest, so the end of the year is the least
        # surprising place for a spare hundredth to land.
        order = sorted(
            shares,
            key=lambda name: (exact[name] - shares[name], TERM_INDEX[name]),
            reverse=steps > 0,
        )
        for index in range(abs(steps)):
            name = order[index % len(order)]
            shares[name] += step if steps > 0 else -step
    return shares


def _weigh(terms, config, session) -> SessionLine:
    """Combine the term lines into a session line under this configuration.

    **A weighting may legitimately give a term zero.** `0/0/100` is a school
    that counts the third term alone, and `_require_a_weighting()` allows it
    because it sums to a hundred. A child who sat only the terms such a school
    weights at nothing has a total weight of zero, and there is nothing to
    renormalise: no proportion of nothing is a hundred. That child has no
    session average, which is the truthful answer — the school has said those
    terms count for nothing — and it leaves the promotion suggestion blank so a
    person has to decide rather than the arithmetic inventing a `REPEATED`.

    **The terms they sat still carry the weight that was applied, and it is
    nought.** Not an absent weight: the child sat the term, it was marked, and
    the school's configuration counted it for nothing — which is a different
    statement from "there was no term here", and the frozen row has a column
    for each. Dropping the weight instead of recording the zero produced a row
    saying a term was both present (an average) and unaccounted for (no weight
    and no absence reason), which `the_*_term_is_present_or_explained` refuses
    — so the whole third-term release failed on an `IntegrityError`, for every
    child on the roster, because one school counts one term.

    Note the same row is written with a `0.00` weight already whenever *some
    other* term carries weight — `0/40/60` has always frozen `first_weight_used
    = 0.00` beside a first-term average. The all-zero case was the one path
    that spelled the same fact a second way.
    """
    sat = [line for line in terms if line.was_sat]
    raw = _applied_weights(sat, config)
    total = sum(raw.values())

    if total <= 0:
        # Either the child sat no term at all — nothing to weight, and the
        # dictionary is empty — or every term they sat is weighted nothing.
        return SessionLine(
            session,
            tuple(terms),
            None,
            config.averaging,
            {name: NO_WEIGHT for name in raw},
        )

    with localcontext(CONTEXT):
        weighted = sum(line.average * raw[line.term_name] for line in sat)
        average = round_percentage(weighted / total)

    return SessionLine(
        session, tuple(terms), average, config.averaging, _as_percentages(raw)
    )


def session_line(membership, session, *, config=None) -> SessionLine:
    """One child's year as it stands **right now**: the cards released so far,
    combined under the school's weighting as it is today.

    Each term is the average on its released card and a term not yet released
    is absent (`_lines_for()`), so no live mark reaches this either. What is
    live is which cards exist and the weighting. Once the third term has been
    released a card must *not* use this — `released_session_line()` is that,
    and `card_session_line()` picks between them the way
    `ratings.card_sections()` does.

    `config` is accepted so a caller freezing a whole class reads the settings
    row once rather than once per child.
    """
    student_id = getattr(membership, "pk", membership)
    terms = _lines_for([student_id], session)[student_id]
    return _weigh(terms, config or settings(), session)


# ---------------------------------------------------------------------------
# The freeze
# ---------------------------------------------------------------------------


def freeze_for_release(sheet, card_by_student, results) -> int:
    """Copy this class's session lines as they read now. Returns rows written.

    Called by `results.services.release()` **inside the transaction that writes
    the release row**, alongside `ratings.freeze_for_release()` and
    `comments.freeze_for_release()`, so a sheet that says `released` has the
    whole card behind it rather than part of one.

    **Third term only, and silent otherwise.** A session average is not a thing
    until the year it averages is over: freezing one at first-term release would
    write a number that is the first term's average wearing a session's name,
    and it would then be frozen — unfixable except by revision — while the year
    was still being taught. So first and second term releases write nothing here
    and the card prints no session line, which is what a real first-term card
    looks like.

    Writes a row for **every child on the roster**, including those with nothing
    to average: the child who transferred in for third term alone still has a
    session line, and it says so. `TermAbsence` is what it says it with. That is
    the same rule `ratings.freeze_for_release()` follows in writing a row for
    every visible trait including the ones nobody rated — what is being frozen
    is the *line*, and "there was nothing here" is a thing the line has to be
    able to go on saying.

    `card_by_student` is `cards.freeze_for_release()`'s return value, and **it is
    the roster** — see #43 and the note on `ratings.freeze_for_release()`. One
    read decides who is on this release; a second one is a second answer.

    **`results` is the second half of that guarantee, and it is issue #60.**
    Knowing *who* is on the release was never enough here: `_lines_for()` also
    has to know which class group each child sat in for the term being released,
    and it used to ask `ClassPlacement` again — a read the sheet's lock covers
    no better than the one #43 removed. A placement deleted or moved between the
    card freeze and this line wrote a session row contradicting the card written
    moments earlier in the same transaction.

    So the `positions.ClassResults` the release read under its lock is passed in
    and carries that term's placements with it. The fix considered and rejected
    was a lock covering `ClassPlacement` for the class and term: it serialises
    the office against every release during the one week both happen constantly,
    and it makes the two reads *agree* rather than removing the second one,
    leaving the next reader two reads and no reason to trust either.
    """
    if sheet.term.name != TermName.THIRD:
        return 0

    roster = list(card_by_student)
    if not roster:
        return 0

    config = settings()
    session = sheet.term.session
    lines = _lines_for(roster, session, snapshot=results)

    # Every frozen row hangs off the card its release wrote. `cards` runs first
    # inside this same transaction — see `services.release()` — so a card exists
    # for every child on the roster. One answer to "did a card go home", not
    # four; `ReleasedCard` has the argument.
    from . import cards as cards_module

    rows = []
    for student_id in roster:
        line = _weigh(lines[student_id], config, session)
        columns = {}
        for term in TERM_ORDER:
            name = term.value
            term_line = next(t for t in line.terms if t.term_name == name)
            columns[f"{name}_average"] = term_line.average
            columns[f"{name}_absence"] = term_line.absence
            columns[f"{name}_weight_used"] = line.weights.get(name)
        rows.append(
            ReleasedSessionResult(
                sheet=sheet,
                card=cards_module.the_card_for(card_by_student, student_id),
                student_membership_id=student_id,
                session=session,
                averaging=line.averaging,
                session_average=line.average,
                **columns,
            )
        )

    ReleasedSessionResult.objects.bulk_create(rows)
    return len(rows)


def released_session_line(membership, session) -> ReleasedSessionResult | None:
    """The frozen row for this child's session, or `None` if none was written.

    **The earliest one, and there can be more than one.** The tempting claim is
    that at most one exists — `freeze_for_release()` writes a row per child on
    the third term's roster, and `ClassPlacement` allows a child one group per
    term, so a child is on exactly one roster. That is true at any *instant* and
    not true over time:

        JSS 1A releases its third term   -> the child is frozen here
        the child is moved to JSS 3B     -> the placement row is rewritten
        JSS 3B releases its third term   -> the child is on that roster too

    Both rows are real records of two releases that happened, and the table is
    append-only, so neither is deleted. What has to be decided is which one is
    *the card*, and it is the first: a released card keeps saying what it said,
    and the second release cannot reach backwards into a card already in a
    parent's hand. The same rule `0010`, `0011` and issue #27's mark guard turn
    on — a guard on a released artefact keys off the artefact, and the artefact
    here is the release that happened first.

    Ordered explicitly on `created_at` and then `id`, never left to
    `Meta.ordering`: the tie-break matters for the same reason it does on
    `PromotionDecision`, and a "which card is this" that resolves arbitrarily
    between two rows is one that changes when nothing changed.

    ## And then the highest version within it, which is the other half

    "The earliest" is the right rule **between sheets** and the wrong one
    **between versions of one sheet**, and task 8 made the second case real. A
    revision writes a second row on the same sheet, later; taking the earliest
    returned the **superseded** line, so `card_session_line()` and `decide()`
    (which freezes `session_average` and the promotion *suggestion* off this
    row, and since audit finding G-04 off nothing else) read version 1 while
    `card_api` served version 2 to the
    family. The two genuinely differ: the revised line carries the revised
    card's third-term average, and is weighted as the school weights the year
    on the day of the revision.

    So: earliest sheet, then its highest version. Exactly the rule
    `cards.card_for()` states, and it has to be the same rule or the card and
    its session line describe different releases.
    """
    rows = ReleasedSessionResult.objects.filter(
        session=session, student_membership_id=getattr(membership, "pk", membership)
    )
    earliest = rows.order_by("created_at", "id").first()
    if earliest is None:
        return None
    return (
        rows.filter(sheet_id=earliest.sheet_id)
        .order_by("-card__version", "-id")
        .first()
    )


def _as_session_line(frozen) -> SessionLine:
    """A frozen row, read back in the shape the live computation returns.

    So that a caller rendering a session line does not have to know which side
    of a release it is on — the same service `ratings.card_sections()` performs
    for the conduct section.
    """
    terms, weights = [], {}
    for term in TERM_ORDER:
        name = term.value
        average = getattr(frozen, f"{name}_average")
        terms.append(
            TermLine(name, None, average, getattr(frozen, f"{name}_absence"))
        )
        weight = getattr(frozen, f"{name}_weight_used")
        if weight is not None:
            weights[name] = weight
    return SessionLine(
        frozen.session, tuple(terms), frozen.session_average, frozen.averaging, weights
    )


def card_session_line(membership, session) -> SessionLine:
    """The session line as the card shows it: frozen if released, live if not.

    The one function a renderer should call. Reading the freeze when it exists
    is not an optimisation — it is the whole guarantee. A released card's last
    line has to go on saying what it said, and everything the live computation
    reads through (the school's weighting, a first term's marks, a placement)
    is a row somebody may legitimately change afterwards.
    """
    frozen = released_session_line(membership, session)
    return _as_session_line(frozen) if frozen else session_line(membership, session)


# ---------------------------------------------------------------------------
# Promotion: a suggestion, and a decision that is nobody's but a person's
# ---------------------------------------------------------------------------


def suggested_status(average, *, config=None) -> str | None:
    """What the arithmetic proposes for this average. `None` when it proposes nothing.

    **Two outcomes only, and never the interesting ones.** A pass mark can
    separate `PROMOTED` from `REPEATED` and cannot reach `ON_TRIAL` or
    `WITHDRAWN`: the first is a judgement about a child who fell short and is
    worth carrying anyway, and the second is not an academic outcome at all.
    Both are things a school knows and a threshold cannot, which is the whole
    reason this returns a *suggestion* and something else records the decision.

    `None` for a child with no session average — a child who sat no term of this
    session with a mark in it. There is nothing to compare to a pass mark, and
    guessing `REPEATED` from an absence of data is exactly the arithmetic-driven
    failure this module refuses everywhere else.
    """
    if average is None:
        return None
    config = config or settings()
    return (
        PromotionStatus.PROMOTED
        if average >= config.pass_mark
        else PromotionStatus.REPEATED
    ).value


def _require_student_of_this_school(membership):
    """The school is read off the connection, not passed in. See that function.

    A school handed in as an argument is a second opinion that can disagree
    with the `search_path` the row is about to land in — and when it disagrees,
    the decision is checked against one school and written into another's
    tables.
    """
    refusal = why_not_a_student_here(
        membership, subject="a promotion decision", holder="results"
    )
    if refusal:
        raise NotThisSchoolsStudent(refusal)
    return membership


def _require_a_status(status) -> str:
    """One of the four, and never a defaulted one.

    `PromotionStatus` has no `UNDECIDED` member and this refuses anything
    outside the four for the same reason: undecided is the absence of a row, and
    a caller passing something falsy is asking to record a decision that is not
    one.
    """
    try:
        return PromotionStatus(status).value
    except ValueError:
        raise SessionsError(
            f"{status!r} is not a promotion outcome. It is one of: "
            f"{', '.join(choice.value for choice in PromotionStatus)}."
        ) from None


def promotion_of(membership, session) -> PromotionDecision | None:
    """This child's promotion decision for that session, or `None` if undecided.

    The **latest** row, because a principal who changes their mind writes a
    second one and both stand. `Meta.ordering` puts newest first and breaks the
    timestamp tie on `-id`, which is not decoration: `decided_at` is
    `auto_now_add`, two decisions recorded in one request can share it to the
    microsecond, and a promotion status that resolves arbitrarily between two
    rows is one that changes when nothing changed.

    `None` is a real answer and not a missing one. Nothing here defaults it,
    and no caller should: a child nobody has decided about has not been
    promoted.
    """
    return PromotionDecision.objects.filter(
        student_membership_id=getattr(membership, "pk", membership), session=session
    ).first()


def decide(membership, session, status, *, note="", by=None) -> PromotionDecision:
    """Record what the school decided about a child's year. Returns the row.

    Always an insert. A principal changing their mind writes a second row and
    both stand — `PromotionDecision` refuses an update in `save()` and again in
    the database, and `promotion_of()` reads the latest.

    **The suggestion is computed here and frozen into the row**, together with
    the session average and the pass mark that produced it. Not recomputed on
    read, and the reason is the whole point of keeping it: the gap between
    `suggested` and `status` is the record that a person went against the
    arithmetic, and a suggestion recomputed under a weighting the school changed
    afterwards would make the same row read as agreement or override depending
    on when it was asked — inventing overrides no principal ever performed, on
    precisely the rows kept to prove who decided what.

    **The average comes from the freeze, and from nowhere else** (audit finding
    G-04). A released third-term card's session line is what the parent is
    holding, so the suggestion is made on that number and never on a
    reckoning of the cards released so far. A child whose year has not been
    frozen (the third term is not released, or they have no third-term card)
    gets **no suggestion**: the row's `suggested` is blank, and a person
    decides with nothing proposed to them.
    """
    _require_student_of_this_school(membership)
    status = _require_a_status(status)
    config = settings()
    suggested, average = _suggestion_for(membership, session, config)
    return _record(membership, session, status, note, by, suggested, average, config)


def _suggestion_for(membership, session, config) -> tuple[str, Decimal | None]:
    """`(suggested, average)` from the child's frozen year, or `("", None)`.

    The frozen year and nothing else (audit finding G-04): the `ReleasedSessionResult`
    of the child's released third-term card. With none, nothing is suggested.
    """
    frozen = released_session_line(membership, session)
    average = frozen.session_average if frozen is not None else None
    return suggested_status(average, config=config) or "", average


def _record(
    membership, session, status, note, by, suggested, average, config, *, released_status=""
) -> PromotionDecision:
    """The INSERT, with the suggestion it was made against frozen beside it."""
    # No `atomic()` here, and deliberately: this is a single INSERT, which is
    # already atomic. Two principals deciding at once is not a race to be
    # locked out; it is two rows, both real, the later of which holds.
    return PromotionDecision.objects.create(
        student_membership_id=membership.pk,
        session=session,
        status=status,
        # Blank, not null: the column is a `CharField` with choices, and
        # `a_suggestion_carries_what_produced_it` ties the three together.
        suggested=suggested,
        session_average=average if suggested else None,
        pass_mark_used=config.pass_mark if suggested else None,
        note=note,
        released_status=released_status,
        decided_by_id=getattr(by, "pk", by),
    )


def frozen_years(student_ids, session) -> dict[int, ReleasedSessionResult]:
    """`released_session_line()` for many children: `{student_id: frozen row}`.

    The same rule, read in one query: each child's earliest sheet, then that
    sheet's highest card version. A child whose year has not been frozen is
    absent from the mapping.
    """
    ids = [getattr(student, "pk", student) for student in student_ids]
    if not ids:
        return {}
    rows = list(
        ReleasedSessionResult.objects.filter(
            session=session, student_membership_id__in=ids
        )
        .select_related("card")
        .order_by("created_at", "id")
    )
    first_sheet = {}
    for row in rows:
        first_sheet.setdefault(row.student_membership_id, row.sheet_id)
    found = {}
    for row in rows:
        if row.sheet_id != first_sheet[row.student_membership_id]:
            continue
        held = found.get(row.student_membership_id)
        if held is None or (row.card.version, row.pk) > (held.card.version, held.pk):
            found[row.student_membership_id] = row
    return found


def decisions_for(student_ids, session) -> dict[int, PromotionDecision]:
    """`promotion_of()` for many children: `{student_id: the latest decision}`.

    A child nobody has decided about is absent from the mapping, which is the
    answer and not a gap: undecided is the absence of a row.
    """
    ids = [getattr(student, "pk", student) for student in student_ids]
    if not ids:
        return {}
    found = {}
    # `Meta.ordering` is newest first within a child, tie broken on `-id`;
    # spelled out here so the rule does not depend on it.
    for row in PromotionDecision.objects.filter(
        session=session, student_membership_id__in=ids
    ).order_by("student_membership_id", "-decided_at", "-id"):
        found.setdefault(row.student_membership_id, row)
    return found


# ---------------------------------------------------------------------------
# Actor-checked entry points.
# ---------------------------------------------------------------------------


def can_decide_promotions(actor, school) -> bool:
    if not getattr(actor, "is_authenticated", False):
        return False
    return bool(set(actor.roles_at(school)) & DECIDING_ROLES)


def can_configure_sessions(actor, school) -> bool:
    if not getattr(actor, "is_authenticated", False):
        return False
    return bool(set(actor.roles_at(school)) & CONFIGURING_ROLES)


def _require_configuring_authority(actor):
    school = school_on_this_connection()
    if not can_configure_sessions(actor, school):
        raise NotAllowedToConfigureSessions(
            f"{actor} may not change how {school} reckons a session. The "
            f"averaging and the pass mark are set by a principal or an "
            f"administrator of the school."
        )
    return school


def _require_deciding_authority(actor):
    """The principal, and not the administrator who may configure the averaging.

    The one place `CONFIGURING_ROLES` and `DECIDING_ROLES` are meant to
    disagree. Setting a school's weighting is an office act; telling a family
    their child repeats the year is the act they will come in to argue about,
    and it belongs to the person who released the results.
    """
    school = school_on_this_connection()
    if not getattr(actor, "is_authenticated", False):
        raise NotAllowedToDecidePromotion(
            "Signing in is required to decide a promotion."
        )
    if not can_decide_promotions(actor, school):
        raise NotAllowedToDecidePromotion(
            f"{actor} may not decide promotions at {school}. Whether a child "
            f"moves up is the principal's decision."
        )
    return school


#: The longest reason kept with a decision; a paragraph, not an essay.
MAX_REASON = 1000


#: The outcomes that always need a reason, whatever was suggested: a child's
#: enrolment ends on them, and "which, and why" is what the record is for.
ALWAYS_SAY_WHY = frozenset({PromotionStatus.GRADUATED.value, PromotionStatus.WITHDRAWN.value})


def needs_a_reason(status, suggested) -> bool:
    """Whether a decision has to say why (audit finding G-04, as decided).

    Only when the principal goes against Classnode's suggestion, or decides
    "graduated" or "leaving" (`withdrawn`). Agreeing with the suggestion needs
    no reason; nor does a decision where nothing was suggested (no released
    year), since there is nothing to disagree with. Every decision is logged
    either way: the row keeps who, when, what and what was suggested.
    """
    return status in ALWAYS_SAY_WHY or bool(suggested and suggested != status)


def _clean_reason(note) -> str:
    reason = " ".join((note or "").split())
    if len(reason) > MAX_REASON:
        raise ReasonRequired(f"Keep the reason under {MAX_REASON} characters.")
    return reason


def _why_needed(status, suggested) -> str:
    if status in ALWAYS_SAY_WHY:
        return f"{PromotionStatus(status).label.lower()} ends the enrolment"
    return f"Classnode suggested {PromotionStatus(suggested).label.lower()}"


def decide_as(actor, membership, session, status, *, note="") -> PromotionDecision:
    """`decide()` for a caller with a request behind it.

    A reason only where `needs_a_reason()` says so.
    """
    return decide_many_as(actor, session, {membership: status}, reason=note)[0]


def decide_many_as(actor, session, choices, *, reason="") -> list[PromotionDecision]:
    """One reason, several children: every decision is recorded, or none is.

    `choices` is `{Membership: status}`. A principal confirming a class does it
    in one act, with one sentence where one is needed, and that sentence is
    written on every row, because each row has to be readable on its own.

    **The reason is required only for the children who need one**
    (`needs_a_reason()`): decided against what Classnode suggested, graduated
    or leaving. A blank reason with any such child refuses the whole act,
    naming them. Agreeing with the suggestion needs none.

    **A decision that differs from a released Oyo State sheet** (`docs/oyo-template.md`)
    needs a reason too, and the refusal is the warning: it names the status the sheet
    went home with and says the sheet will not change. The row keeps both, the new
    status and the released one (`PromotionDecision.released_status`).

    Authority, every status and the reason are checked, against the suggestion
    each row will carry, before the first row is written; the rows are written
    in one transaction, so a refusal leaves everybody undecided. The suggestion
    is worked out once per child and the same value is the one checked and the
    one stored.
    """
    _require_deciding_authority(actor)
    reason = _clean_reason(reason)
    if not choices:
        raise SessionsError("Choose at least one child to decide about.")
    config = settings()
    checked = []
    for membership, status in choices.items():
        _require_student_of_this_school(membership)
        status = _require_a_status(status)
        suggested, average = _suggestion_for(membership, session, config)
        checked.append((membership, status, suggested, average))
    released = released_statuses([m for m, *_ in checked], session)
    differs = {
        membership.pk: released[membership.pk]
        for membership, status, _, _ in checked
        if membership.pk in released and released[membership.pk] != status
    }

    unexplained = [
        f"{_name_of(membership)} ({_why_needed(status, suggested)})"
        for membership, status, suggested, _ in checked
        if needs_a_reason(status, suggested) and membership.pk not in differs
    ] + [
        f"{_name_of(membership)} (the released sheet says {_status_words(differs[membership.pk])}; "
        f"this says {_status_words(status)}, and the released sheet will not change)"
        for membership, status, _, _ in checked
        if membership.pk in differs
    ]
    if unexplained and not reason:
        shown = ", ".join(unexplained[:3]) + (
            f" and {len(unexplained) - 3} more" if len(unexplained) > 3 else ""
        )
        raise ReasonRequired(
            f"Say why for {shown}. A reason is kept with a decision that goes "
            f"against the suggestion, and with graduated and leaving. Nothing "
            f"was recorded."
        )

    with transaction.atomic():
        return [
            _record(
                membership, session, status, reason, actor, suggested, average, config,
                released_status=_stored(differs.get(membership.pk)),
            )
            for membership, status, suggested, average in checked
        ]


#: How a frozen status that is blank ("Not stated") is kept on a decision row.
NOT_STATED = "not_stated"


def _stored(frozen):
    if frozen is None:
        return ""
    return frozen or NOT_STATED


def _status_words(status) -> str:
    """"Promoted", "Promoted on trial", "Repeat", ..., or "Not stated" for none."""
    from .oyo_card import promotion_words

    return f'"{promotion_words(status)}"'


def released_statuses(student_ids, session) -> dict:
    """`{student: the promotion status frozen on their released Oyo third term sheet}`.

    The status is `PromotionStatus` or "" for "Not stated". A child with no such sheet
    is absent. The card is the one that went home (`cards.cards_for()`), so a later
    revision that carried the status forward reads the same.
    """
    from academics.models import Term, TermName

    from .cards import cards_for

    ids = [getattr(s, "pk", s) for s in student_ids]
    found = {}
    for term in Term.objects.filter(session=session, name=TermName.THIRD):
        for sid, card in cards_for(ids, term).items():
            if card.promotion_frozen:
                found.setdefault(sid, card.promotion_status)
    return found


def _name_of(membership) -> str:
    user = getattr(membership, "user", None)
    return membership.display_name or (user.full_name if user else "") or (
        user.username if user else f"child {membership.pk}"
    )


def configure_as(actor, *, averaging=None, weights=None, pass_mark=None) -> SessionSettings:
    """Set how the year is reckoned and the pass mark, together or not at all.

    `averaging` is `"equal"` or `"weighted"` (with `weights`, three numbers
    adding up to 100); `pass_mark` is a percentage. Anything left `None` is left
    as it is. One transaction, so a refused pass mark does not leave a new
    weighting behind.

    **What it reaches.** The weighting is read when a third term is released
    and frozen on each card's year summary; the pass mark is read when a
    decision is recorded and kept beside it. Neither reaches a card that has
    gone home or a decision already made.
    """
    _require_configuring_authority(actor)
    with transaction.atomic():
        if averaging is not None:
            if averaging == SessionAveraging.EQUAL:
                use_a_straight_mean()
            elif averaging == SessionAveraging.WEIGHTED:
                use_a_weighting(*(weights or (None, None, None)))
            else:
                raise InvalidWeighting(
                    "The terms are averaged equally, or weighted."
                )
        if pass_mark is not None:
            set_pass_mark(pass_mark)
    return settings()


def use_a_straight_mean_as(actor) -> SessionSettings:
    _require_configuring_authority(actor)
    return use_a_straight_mean()


def use_a_weighting_as(actor, first, second, third) -> SessionSettings:
    _require_configuring_authority(actor)
    return use_a_weighting(first, second, third)


def set_pass_mark_as(actor, mark) -> SessionSettings:
    _require_configuring_authority(actor)
    return set_pass_mark(mark)


__all__ = [
    "CONFIGURING_ROLES",
    "DECIDING_ROLES",
    "TERM_ORDER",
    "InvalidPassMark",
    "InvalidWeighting",
    "ALWAYS_SAY_WHY",
    "MAX_REASON",
    "NotAllowedToConfigureSessions",
    "NotAllowedToDecidePromotion",
    "NotThisSchoolsStudent",
    "ReasonRequired",
    "SessionLine",
    "SessionsError",
    "TermLine",
    "can_configure_sessions",
    "can_decide_promotions",
    "card_session_line",
    "configure_as",
    "decide",
    "decide_as",
    "decide_many_as",
    "decisions_for",
    "freeze_for_release",
    "frozen_years",
    "needs_a_reason",
    "promotion_of",
    "released_session_line",
    "session_line",
    "set_pass_mark",
    "set_pass_mark_as",
    "settings",
    "suggested_status",
    "use_a_straight_mean",
    "use_a_straight_mean_as",
    "use_a_weighting",
    "use_a_weighting_as",
]
