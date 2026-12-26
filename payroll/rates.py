"""The rates in force for a month, read from `rates.json` and from nowhere else.

Each list in the file holds dated sets; a month uses the newest set that had started by its
first day. A change in the law is a new set in the file, with its date and its source, and
the runs already locked keep the figures they were locked with. Percentages are read into
whole hundredths of a percent and naira into kobo, so nothing here is ever a float.
"""

import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Optional, Tuple

FILE = Path(__file__).with_name("rates.json")
KOBO = 100


class NoRates(Exception):
    """No rates cover that month. The message is a sentence for the person."""


@dataclass(frozen=True)
class Band:
    #: How much of the income falls in this band, in kobo; None for the last one.
    next_kobo: Optional[int]
    #: Hundredths of a percent.
    rate: int


@dataclass(frozen=True)
class Rates:
    bands: Tuple[Band, ...]
    paye_source: str
    rent_rate: int
    rent_most_kobo: int
    minimum_wage_kobo: int
    least_employer: int
    least_employee: int
    nhf: int
    nsitf: int
    itf: int
    itf_least_staff: int


def _hundredths(percent: str) -> int:
    value = Decimal(percent) * 100
    if value != int(value):
        raise ValueError(f"{percent}% is finer than a hundredth of a percent")
    return int(value)


@lru_cache(maxsize=1)
def _file() -> dict:
    return json.loads(FILE.read_text(encoding="utf-8"))


def _in_force(name: str, day: date) -> dict:
    started = [s for s in _file()[name] if date.fromisoformat(s["from"]) <= day]
    if not started:
        raise NoRates(f"Classnode has no rates for {day:%B %Y}. The earliest month it can work out is January 2026.")
    return max(started, key=lambda s: s["from"])


def for_month(month: date) -> Rates:
    day = month.replace(day=1)
    paye, pension, itf = _in_force("paye", day), _in_force("pension", day), _in_force("itf", day)
    return Rates(
        bands=tuple(
            Band(None if b["next_naira"] is None else b["next_naira"] * KOBO, _hundredths(b["percent"]))
            for b in paye["bands"]
        ),
        paye_source=paye["source"],
        rent_rate=_hundredths(paye["rent_relief"]["percent"]),
        rent_most_kobo=paye["rent_relief"]["at_most_naira"] * KOBO,
        minimum_wage_kobo=_in_force("minimum_wage", day)["monthly_naira"] * KOBO,
        least_employer=_hundredths(pension["least_employer_percent"]),
        least_employee=_hundredths(pension["least_employee_percent"]),
        nhf=_hundredths(_in_force("nhf", day)["percent"]),
        nsitf=_hundredths(_in_force("nsitf", day)["percent"]),
        itf=_hundredths(itf["percent"]),
        itf_least_staff=itf["least_staff"],
    )


__all__ = ["Band", "NoRates", "Rates", "for_month"]
