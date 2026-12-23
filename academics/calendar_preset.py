"""Loading the Oyo State calendar into a school's terms.

Offered to a school on the Oyo State template, from the setup page. The dates
are data (`academics.oyo_calendar`); what may be done with them is here.

**It only fills what is empty.** A term the school has not opened is opened with
the calendar's dates. On a term it has opened, its first and last day are never
touched, and the Open Day and days opened are filled only when blank. Nothing
is written by `preview()`; `apply_as()` writes when the office confirms, and it
reads the terms again under a lock, so a date set since the preview is kept.

**Days opened is a suggestion, never a fact.** Weekdays from the first day to
the last, less the mid-term break. Public holidays move from year to year and
are not in it, so a number is saved only when the office sends one.
"""

from datetime import date, timedelta

from django.db import transaction

from . import oyo_calendar
from . import services
from .models import Term, TermName


class PresetRefused(services.AcademicsError):
    """The calendar cannot be loaded as asked. The sentence says why."""


class NotOyo(PresetRefused):
    pass


NOT_OYO = "This calendar is for schools on the Oyo State template."


def is_offered() -> bool:
    """Is the school on the Oyo State template?"""
    from results import oyo

    return oyo.is_oyo()


def _day(value: date) -> str:
    return f"{value.day} {value:%B %Y}"


def weekdays_opened(starts_on: date, ends_on: date, days_off=()) -> int:
    """Monday to Friday from the first day to the last, both counted, less `days_off`."""
    days = (starts_on + timedelta(n) for n in range((ends_on - starts_on).days + 1))
    return sum(1 for d in days if d.weekday() < 5 and d not in days_off)


def _break(entry) -> set:
    return set(entry["mid_term_break"])


def _plan(entry, term) -> dict:
    """What this term of the calendar would do to `term` (None: not opened yet)."""
    label = TermName(entry["name"]).label
    starts_on = term.starts_on if term else entry["starts_on"]
    ends_on = term.ends_on if term else entry["ends_on"]
    fills, kept = [], []

    if term is None:
        fills.append(f"Open the {label.lower()}: {_day(starts_on)} to {_day(ends_on)}")
    elif (starts_on, ends_on) != (entry["starts_on"], entry["ends_on"]):
        kept.append(
            f"Your term dates are kept: {_day(starts_on)} to {_day(ends_on)}. "
            f"The calendar says {_day(entry['starts_on'])} to {_day(entry['ends_on'])}."
        )

    set_already = term.open_day if term else None
    preset = entry["open_day"]
    if set_already is None:
        if starts_on <= preset <= ends_on:
            fills.append(f"Open Day: {_day(preset)}")
        else:
            kept.append(f"Open Day not filled: {_day(preset)} is outside your term.")
    elif set_already != preset:
        kept.append(f"Your Open Day is kept: {_day(set_already)}. The calendar says {_day(preset)}.")

    suggestion = None
    if term is None or term.school_days is None:
        suggestion = weekdays_opened(starts_on, ends_on, _break(entry)) or None
    else:
        kept.append(f"Days opened is kept: {term.school_days}.")

    return {
        "name": entry["name"],
        "label": label,
        "fills": fills,
        "kept": kept,
        "days": suggestion,
    }


def _term_for(entry, *, lock=False):
    terms = Term.objects.filter(session=oyo_calendar.SESSION, name=entry["name"])
    if lock:
        terms = terms.select_for_update()
    return terms.first()


def preview() -> list:
    """One plan per term of the calendar. Writes nothing."""
    return [_plan(entry, _term_for(entry)) for entry in oyo_calendar.TERMS]


@transaction.atomic
def apply(days=None) -> list:
    """Fill what is empty. `days` is `{term name: days opened}`, for the terms
    the school confirmed a number for. Returns what was filled, in sentences."""
    from results import ogun

    days = dict(days or {})
    unknown = set(days) - {e["name"] for e in oyo_calendar.TERMS}
    if unknown:
        raise PresetRefused("That term is not in this calendar.")

    done = []
    for entry in oyo_calendar.TERMS:
        label = TermName(entry["name"]).label
        term = _term_for(entry, lock=True)
        if term is None:
            open_day = entry["open_day"]
            term = services.create_term(
                oyo_calendar.SESSION,
                entry["name"],
                entry["starts_on"],
                entry["ends_on"],
                open_day=open_day,
            )
            # The template's papers, as for any term opened on the setup page.
            ogun.after_term_opened(term)
            done.append(f"{label} opened with its dates and Open Day.")
        elif term.open_day is None and term.starts_on <= entry["open_day"] <= term.ends_on:
            services.set_open_day(term, entry["open_day"])
            done.append(f"{label}: Open Day set.")

        count = days.get(entry["name"])
        if count is None:
            continue
        if term.school_days is not None:
            continue
        ceiling = weekdays_opened(term.starts_on, term.ends_on)
        if not 1 <= count <= ceiling:
            raise PresetRefused(
                f"{label}: days opened has to be from 1 to {ceiling}, the weekdays in the term."
            )
        services.set_school_days(term, count)
        done.append(f"{label}: days opened set to {count}.")
    return done


def apply_as(actor, school, days=None) -> list:
    """`apply()` for a caller with a request behind it."""
    services._require_setup_authority(actor, school)
    if not is_offered():
        raise NotOyo(NOT_OYO)
    return apply(days)
