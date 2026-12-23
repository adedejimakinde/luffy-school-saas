"""The grading scale: what letter a percentage prints as.

School configuration, the same class of thing as `ratings`' trait list — a
school edits its scale without a deploy, and the letter is printed on a card a
parent keeps. `GradeBand` carries the argument for the shape; this module is
the two things done to it: reading a grade, and replacing the scale.

## Two functions, and only one of them writes

`grade_for()` is on the read path of every subject line of every card, and it
**never writes**. `scale()` likewise. The one writer, `set_scale()`, replaces
the whole scale in a transaction — see below for why it is wholesale rather
than per band.

**An approved or released class is not reached by a change of scale.** Its sheet
carries the bands it was approved under, copied and kept by the database, and
everything that shows the class reads those (`results.rules`). `scale()` is the
answer for a class that is not approved yet.

## Why the scale is replaced whole

A band records where it *starts*, so the bands are only meaningful as a set:
deleting one silently widens the one below it, and adding one silently narrows
it. Neither is wrong — it is what the school asked for — but both mean "edit one
band" is really "change the scale", and an API that pretends otherwise invites a
school to remove a band and not notice that a different band now covers the
marks it used to.

Replacing the lot also puts the one invariant that is a fact about the *table*
rather than about a row in exactly one place: **a scale starts at nought.**
Without that, a mark below the lowest band has no grade, and the card prints a
blank where a letter belongs — which looks identical to a subject nobody marked.

## `None` is a real answer

`grade_for(None)` is `None`: an unmarked subject has no percentage, so there is
no grade, and the card prints the line blank. That is the same rule
`positions._percentage()` and `TermLine.average` already keep — not marked is
not zero, and it is not an F either.
"""

from decimal import Decimal, InvalidOperation

from accounts.models import Role
from audit import log
from django.db import transaction

from .models import GradeBand, ReportCardSettings, TieRule
from .services import ResultsError, school_on_this_connection


class GradesError(ResultsError):
    """A grading scale could not be read or set as asked.

    Subclasses `results.services.ResultsError` for `SessionsError`'s reason:
    one app publishes one thing, and a caller wrapping "get this class's
    results out" in `except ResultsError` should not have to know the grading
    scale keeps its refusals somewhere else.
    """


class NotAllowedToConfigureGrades(GradesError):
    """The actor may not change what letter a mark earns. See `CONFIGURING_ROLES`."""


class InvalidGradeScale(GradesError):
    """The scale offered is not a set of bands that covers every mark."""


class InvalidTieRule(GradesError):
    """Not one of the two things that can follow a tie."""


#: Who may change the scale, and what follows a tie. The pair that already decides what the card prints
#: — matching `ratings.CONFIGURING_ROLES` and `sessions.CONFIGURING_ROLES` on
#: purpose: a school's grading scale, its trait list and its averaging
#: convention are the same kind of act by the same people.
CONFIGURING_ROLES = frozenset({Role.PRINCIPAL.value, Role.ADMIN.value})

#: Where a scale has to start. Not a style choice: a mark below the lowest band
#: has no grade, and a blank where a letter belongs is indistinguishable on the
#: page from a subject nobody marked.
BOTTOM = Decimal(0)

FULL_MARKS = Decimal(100)

#: What the columns hold. Read off the fields so the refusals below and the
#: table agree about one number — `ratings.MAX_TRAIT_NAME`'s reason exactly: a
#: service that leaves a width to the column hands the caller a raw `DataError`
#: from inside its own `atomic()`, which is outside `ResultsError`, missed by
#: every `except ResultsError`, and fatal to the enclosing transaction.
MAX_LETTER = GradeBand._meta.get_field("letter").max_length
MAX_REMARK = GradeBand._meta.get_field("remark").max_length

#: The precision `GradeBand.minimum` actually stores. Two bands offered as
#: 49.996 and 50.001 are one band once the column has rounded them, so the
#: duplicate check has to compare what will be *stored* rather than what was
#: typed — otherwise the refusal arrives as an `IntegrityError` from the insert.
PLACES = Decimal(10) ** -GradeBand._meta.get_field("minimum").decimal_places


def scale() -> list[GradeBand]:
    """This school's bands, highest first. **Never writes.**

    A list rather than a queryset, because every caller iterates it more than
    once — `grade_for()` walks it, and a card renders the key beside the marks —
    and a queryset re-queried per subject line is the shape this codebase keeps
    having to unwind.
    """
    return list(GradeBand.objects.all())


def grade_for(percentage, *, bands=None) -> GradeBand | None:
    """The band a percentage earns, or `None` if it earns none.

    `None` for `None`: an unmarked subject has no grade, and the card prints the
    line blank. Not an F — that would be the same lie as ranking an unmarked
    child last.

    `None` also for a mark below the lowest band, which `set_scale()` prevents
    and this does not assume: a scale seeded before that guard existed, or one
    edited row by row in `psql`, can leave a hole, and a card printing a blank
    grade is a better answer than an exception thrown while a parent waits.

    `bands` is accepted so a caller rendering forty-five cards reads the scale
    once rather than once per subject line. **It may be in any order.** The
    obvious implementation walks the list and returns the first band at or below
    the mark, which is correct only for a highest-first list — and `bands` is a
    public parameter, so a caller passing `order_by("minimum")` or a hand-built
    list would get the *lowest* band for every mark. Every child on the page
    graded F, no exception, nothing to notice. Taking the greatest qualifying
    minimum instead is the same cost and cannot be held wrong.
    """
    if percentage is None:
        return None
    qualifying = [
        band
        for band in (bands if bands is not None else scale())
        if percentage >= band.minimum
    ]
    return max(qualifying, key=lambda band: band.minimum, default=None)


def checked_scale(bands):
    """A list of `(minimum, letter, remark)`, covering every mark, or a refusal.

    Every check here is also a database constraint except the last, and that is
    the point of the division: the constraints catch the import and the `psql`
    session one row at a time, and this turns the refusal into a sentence about
    the *scale*, which is the thing the school actually typed.

    The coverage check is the one with nowhere else to live. "Is there a band at
    nought?" is a fact about the table, and a row-level `CHECK` cannot see
    another row.
    """
    if not bands:
        raise InvalidGradeScale(
            "Add at least one grade. With none, no letter would print on any card."
        )

    cleaned, seen_minima, seen_letters = [], set(), set()
    for band in bands:
        try:
            minimum, letter, remark = band
        except (TypeError, ValueError):
            raise InvalidGradeScale(
                f"A band is (minimum, letter, remark). Got {band!r}."
            ) from None

        typed = minimum
        try:
            minimum = Decimal(str(typed).strip()).quantize(PLACES)
            if not minimum.is_finite():
                raise InvalidOperation
        except (TypeError, ValueError, ArithmeticError, InvalidOperation):
            who = f"Grade {str(letter).strip()}" if str(letter or "").strip() else "A grade with no letter"
            raise InvalidGradeScale(
                f"{who} needs a mark to start from: a number from 0 to 100."
                + (f' "{str(typed).strip()[:20]}" is not one.' if str(typed or "").strip() else "")
            ) from None

        if not (BOTTOM <= minimum <= FULL_MARKS):
            raise InvalidGradeScale(
                f"Grade {letter} starts from {plain(minimum)}. A grade starts from 0 to 100."
            )

        letter = str(letter or "").strip()
        if not letter:
            raise InvalidGradeScale(
                f"The grade that starts from {plain(minimum)} has no letter. Give it one, such as A1."
            )
        if len(letter) > MAX_LETTER:
            raise InvalidGradeScale(
                f"A grade letter fits {MAX_LETTER} characters and \"{letter}\" has "
                f"{len(letter)}. Put a short letter here and the words in the remark."
            )

        remark = str(remark or "").strip()
        if len(remark) > MAX_REMARK:
            raise InvalidGradeScale(
                f"A remark fits {MAX_REMARK} characters and the one for {letter} has "
                f"{len(remark)}."
            )

        if minimum in seen_minima:
            raise InvalidGradeScale(
                f"Two grades start from {plain(minimum)}. A mark can only earn one grade."
            )
        if letter in seen_letters:
            raise InvalidGradeScale(
                f"The letter {letter} is used twice. Give each grade its own letter, so a "
                f"parent can tell them apart."
            )
        seen_minima.add(minimum)
        seen_letters.add(letter)
        cleaned.append((minimum, letter, remark))

    if BOTTOM not in seen_minima:
        lowest = min(seen_minima)
        raise InvalidGradeScale(
            f"The lowest grade has to start at 0. Yours starts from {plain(lowest)}, so a "
            f"mark below {plain(lowest)} would have no grade and would print blank."
        )

    cleaned.sort(key=lambda band: band[0], reverse=True)
    return cleaned


def locked_settings() -> ReportCardSettings:
    """The school's settings row under a lock, written if it is missing."""
    ReportCardSettings.objects.get_or_create(pk=1)
    return ReportCardSettings.objects.select_for_update().get(pk=1)


def set_scale(bands) -> list[GradeBand]:
    """Replace this school's scale with these bands. Returns them, highest first.

    Wholesale and in one transaction, for the reason in the module docstring: a
    band records where it starts, so the bands mean something only as a set, and
    "delete one band" silently rewrites the meaning of another.

    **The rows are new rows.** Nothing tries to match an offered band to an
    existing one and update it in place: there is no stable identity to match on
    — a school moving "B2" from 70 to 72 has edited a band, and a school
    replacing "B2 at 70" with "B at 70" has replaced one — and guessing which
    produces a scale nobody asked for.

    ## Classes already approved

    Nothing points at a band: a card copies its letters at release, and a sheet
    copies the whole scale at approval (`results.rules`, migration 0044). The
    settings row is locked while the bands are replaced, because the approval's copy
    locks it too: an approval landing now gets all of one scale or all of the other.
    """
    cleaned = checked_scale(bands)
    with transaction.atomic():
        locked_settings()
        GradeBand.objects.all().delete()
        GradeBand.objects.bulk_create(
            [
                GradeBand(minimum=minimum, letter=letter, remark=remark)
                for minimum, letter, remark in cleaned
            ]
        )
    return scale()


# ---------------------------------------------------------------------------
# Actor-checked entry points.
# ---------------------------------------------------------------------------


def can_configure_grades(actor, school) -> bool:
    if not getattr(actor, "is_authenticated", False):
        return False
    return bool(set(actor.roles_at(school)) & CONFIGURING_ROLES)


def _require_configuring_authority(actor):
    school = school_on_this_connection()
    if not getattr(actor, "is_authenticated", False):
        raise NotAllowedToConfigureGrades(
            "Signing in is required to change a grading scale."
        )
    if not can_configure_grades(actor, school):
        raise NotAllowedToConfigureGrades(
            f"{actor} may not change how {school} grades a mark. The scale is "
            f"set by a principal or an administrator of the school."
        )
    return school


def set_scale_as(actor, bands) -> list[GradeBand]:
    """`set_scale()` for a caller with a request behind it. Written to the log."""
    school = _require_configuring_authority(actor)
    with transaction.atomic():
        locked_settings()
        before = scale()
        after = set_scale(bands)
        if as_kept(before) != as_kept(after):
            log.record(
                actor, school, action="changed", kind="grade-bands", item_name="Grade bands",
                summary=f"Changed the grade bands to {in_words(after)}.",
                before=as_kept(before), after=as_kept(after),
            )
    return after


def set_tie_rule_as(actor, rule) -> str:
    """What position follows a tie at this school from now on. Written to the log.

    Reaches every class that is not approved yet. An approved or released one keeps
    the rule it was approved under.
    """
    school = _require_configuring_authority(actor)
    if rule not in TieRule.values:
        raise InvalidTieRule("Choose what position follows a tie: it follows on, or it is skipped.")
    rule = TieRule(rule)
    with transaction.atomic():
        row = locked_settings()
        before = TieRule(row.tie_rule)
        if before != rule:
            row.tie_rule = rule.value
            row.save(update_fields=["tie_rule", "updated_at"])
            log.record(
                actor, school, action="changed", kind="tie-rule", item_name="After a tie",
                summary=f'Changed "After a tie" from "{before.label}" to "{rule.label}".',
                before=before.value, after=rule.value,
            )
    return rule.value


def as_kept(bands) -> list[dict]:
    """The bands as a sheet and the log keep them."""
    return [{"minimum": str(b.minimum), "letter": b.letter, "remark": b.remark} for b in bands]


def in_words(bands) -> str:
    """"A1 from 75, B2 from 70": short enough for one line of the log."""
    return ", ".join(f"{b.letter} from {plain(b.minimum)}" for b in bands)


def plain(value: Decimal) -> str:
    """75 for 75.00, 74.5 for 74.50: a mark as a person writes it."""
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


__all__ = [
    "BOTTOM",
    "CONFIGURING_ROLES",
    "GradesError",
    "InvalidGradeScale",
    "InvalidTieRule",
    "NotAllowedToConfigureGrades",
    "as_kept",
    "can_configure_grades",
    "checked_scale",
    "grade_for",
    "in_words",
    "locked_settings",
    "plain",
    "scale",
    "set_scale",
    "set_scale_as",
    "set_tie_rule_as",
]
