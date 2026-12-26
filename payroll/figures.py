"""One person's pay for one month, worked out. `docs/payroll.md`, "How pay is worked out".

Pure: what goes in is a `Pay` and the `Rules`, what comes out is a dict of whole kobo that
the screen, the payslip and the locked line all read. Integers throughout, and one rounding
rule, half up to the kobo, at each line shown.
"""

from dataclasses import dataclass, field
from typing import Tuple

from .rates import Rates

#: Rates are hundredths of a percent.
WHOLE = 10_000
MONTHS = 12


def rounded(top: int, bottom: int) -> int:
    """`top / bottom` to the nearest whole, a half going up (away from nothing below it)."""
    if top < 0:
        return -rounded(-top, bottom)
    return (2 * top + bottom) // (2 * bottom)


def share(kobo: int, rate: int) -> int:
    return rounded(kobo * rate, WHOLE)


@dataclass(frozen=True)
class Rules:
    rates: Rates
    pension: bool = True
    employer: int = 1000
    employee: int = 800
    nhf: bool = False
    itf: bool = True


@dataclass(frozen=True)
class Item:
    name: str
    kobo: int
    item: int = 0


@dataclass(frozen=True)
class Once:
    """A one-time amount: an adjustment. Below nothing takes away."""

    name: str
    kobo: int
    taxable: bool = True
    reason: str = ""
    adjustment: int = 0


@dataclass(frozen=True)
class Pay:
    basic: int = 0
    housing: int = 0
    transport: int = 0
    allowances: Tuple[Item, ...] = field(default=())
    deductions: Tuple[Item, ...] = field(default=())
    nhis: int = 0
    nhf: bool = False
    rent_year: int = 0
    #: The rent document is uploaded, or somebody says they saw it. No relief without it.
    rent_proved: bool = False
    once: Tuple[Once, ...] = field(default=())


def tax_by_band(taxable: int, rates: Rates) -> list:
    """Each band the income reaches: how much falls in it, at what rate, and the tax on it."""
    out, left = [], taxable
    for band in rates.bands:
        inside = left if band.next_kobo is None else min(left, band.next_kobo)
        out.append({"next_kobo": band.next_kobo, "rate": band.rate, "in_band_kobo": inside,
                    "tax_kobo": share(inside, band.rate)})
        left -= inside
        if left <= 0:
            break
    return out


def tax_for_year(taxable: int, gross_year: int, rates: Rates) -> int:
    """A year's tax. Nothing for a year's gross at or below twelve months of the minimum wage."""
    if gross_year <= rates.minimum_wage_kobo * MONTHS:
        return 0
    return sum(b["tax_kobo"] for b in tax_by_band(max(taxable, 0), rates))


def rent_relief(rent_year: int, proved: bool, rates: Rates) -> int:
    return min(share(rent_year, rates.rent_rate), rates.rent_most_kobo) if proved else 0


def work_out(pay: Pay, rules: Rules) -> dict:
    rates = rules.rates
    earnings = [
        line for line in (
            Item("Basic", pay.basic), Item("Housing", pay.housing), Item("Transport", pay.transport), *pay.allowances
        ) if line.kobo
    ]
    regular = sum(line.kobo for line in earnings)
    base = pay.basic + pay.housing + pay.transport
    employee = share(base, rules.employee) if rules.pension else 0
    employer = share(base, rules.employer) if rules.pension else 0
    nhf = share(pay.basic, rates.nhf) if rules.nhf and pay.nhf else 0

    # PAYE: a year of the regular pay, then a one-time amount added to that year once.
    gross_year = regular * MONTHS
    relief = rent_relief(pay.rent_year, pay.rent_proved, rates)
    before_floor = (regular - employee - nhf - pay.nhis) * MONTHS - relief
    taxable = max(before_floor, 0)
    once = sum(line.kobo for line in pay.once if line.taxable)
    year_tax = tax_for_year(taxable, gross_year, rates)
    month_tax = rounded(year_tax, MONTHS)
    once_tax = tax_for_year(before_floor + once, gross_year + once, rates) - year_tax if once else 0
    paye = max(month_tax + once_tax, 0)

    gross = regular + once
    untaxed = sum(line.kobo for line in pay.once if not line.taxable)
    deducted = sum(line.kobo for line in pay.deductions)
    exempt = gross_year + once <= rates.minimum_wage_kobo * MONTHS and gross_year + once > 0
    return {
        "earnings": [{"name": e.name, "kobo": e.kobo} for e in earnings],
        "adjustments": [
            {"adjustment": a.adjustment, "name": a.name, "kobo": a.kobo, "taxable": a.taxable, "reason": a.reason}
            for a in pay.once
        ],
        "deductions": [{"item": d.item, "name": d.name, "kobo": d.kobo} for d in pay.deductions],
        "regular_kobo": regular,
        "gross_kobo": gross,
        "untaxed_kobo": untaxed,
        "pension_base_kobo": base if rules.pension else 0,
        "pension_employee_kobo": employee,
        "pension_employer_kobo": employer,
        "pension_employee_rate": rules.employee if rules.pension else 0,
        "pension_employer_rate": rules.employer if rules.pension else 0,
        "nhf_kobo": nhf,
        "nhis_kobo": pay.nhis,
        "tax": {
            "gross_year_kobo": gross_year,
            "pension_year_kobo": employee * MONTHS,
            "nhf_year_kobo": nhf * MONTHS,
            "nhis_year_kobo": pay.nhis * MONTHS,
            "rent_relief_kobo": relief,
            "taxable_year_kobo": taxable,
            "bands": [] if exempt or gross_year <= rates.minimum_wage_kobo * MONTHS else tax_by_band(taxable, rates),
            "tax_year_kobo": year_tax,
            "month_kobo": month_tax,
            "once_kobo": once,
            "once_tax_kobo": once_tax,
            "exempt": exempt,
            "minimum_wage_kobo": rates.minimum_wage_kobo,
            #: What a one-time amount below nothing would give back beyond this month's tax.
            "not_given_back_kobo": max(-(month_tax + once_tax), 0),
        },
        "paye_kobo": paye,
        "deducted_kobo": deducted,
        "net_kobo": gross + untaxed - employee - nhf - pay.nhis - paye - deducted,
    }


def employer_charges(lines, rules: Rules) -> dict:
    """What the school pays on top. Shown on the summary and taken from nobody."""
    gross = sum(line["gross_kobo"] for line in lines)
    itf = rules.itf and len(lines) >= rules.rates.itf_least_staff
    return {
        "pension_employer_kobo": sum(line["pension_employer_kobo"] for line in lines),
        "nsitf_kobo": share(gross, rules.rates.nsitf),
        "itf_kobo": share(gross, rules.rates.itf) if itf else 0,
    }


TOTALS = ("gross_kobo", "untaxed_kobo", "pension_employee_kobo", "pension_employer_kobo", "nhf_kobo", "nhis_kobo", "paye_kobo",
          "deducted_kobo", "net_kobo")


def totals(lines) -> dict:
    return {name: sum(line[name] for line in lines) for name in TOTALS}


__all__ = [
    "Item", "Once", "Pay", "Rules", "employer_charges", "rent_relief", "rounded", "share", "tax_by_band",
    "tax_for_year", "totals", "work_out",
]
