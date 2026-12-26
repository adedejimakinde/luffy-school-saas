"""A payslip in words and rows, the same for the page and the PDF."""

from .figures import MONTHS


def percent(rate: int) -> str:
    return f"{rate / 100:g}%"


def tax_rows(figures) -> list:
    """The PAYE working: `[{label, kobo, strong}]`, from a year's pay to the month's tax."""
    tax = figures["tax"]
    rows = [{"label": f"Pay for a year ({MONTHS} months)", "kobo": tax["gross_year_kobo"]}]
    for label, key in (("Less staff pension", "pension_year_kobo"), ("Less NHF", "nhf_year_kobo"),
                       ("Less NHIS", "nhis_year_kobo"), ("Less rent relief", "rent_relief_kobo")):
        if tax[key]:
            rows.append({"label": label, "kobo": -tax[key]})
    rows.append({"label": "Taxable for the year", "kobo": tax["taxable_year_kobo"], "strong": True})
    for n, band in enumerate(tax["bands"]):
        first = "First" if n == 0 else "Next"
        rows.append({"label": f"{first} {{}} at {percent(band['rate'])}", "of": band["in_band_kobo"], "kobo": band["tax_kobo"]})
    if tax["tax_year_kobo"] or not tax["exempt"]:
        rows.append({"label": "Tax for the year", "kobo": tax["tax_year_kobo"]})
        rows.append({"label": f"Tax for a month (divided by {MONTHS})", "kobo": tax["month_kobo"]})
    if tax["once_kobo"]:
        rows.append({"label": "Tax on the one-time amount of {}, counted once", "of": tax["once_kobo"], "kobo": tax["once_tax_kobo"]})
    rows.append({"label": "PAYE this month", "kobo": figures["paye_kobo"], "strong": True})
    return rows


def earnings(figures) -> list:
    out = [{"label": e["name"], "kobo": e["kobo"]} for e in figures["earnings"]]
    return out + [{"label": a["name"], "kobo": a["kobo"], "why": a["reason"]} for a in figures["adjustments"] if a["taxable"]]


def deductions(figures) -> list:
    out = []
    if figures["pension_employee_kobo"]:
        out.append({"label": f"Pension, {percent(figures['pension_employee_rate'])}", "kobo": figures["pension_employee_kobo"]})
    for label, key in (("NHF", "nhf_kobo"), ("NHIS", "nhis_kobo")):
        if figures[key]:
            out.append({"label": label, "kobo": figures[key]})
    out.append({"label": "PAYE", "kobo": figures["paye_kobo"]})
    return out + [{"label": d["name"], "kobo": d["kobo"]} for d in figures["deductions"]]


def untaxed(figures) -> list:
    return [{"label": a["name"], "kobo": a["kobo"], "why": a["reason"]} for a in figures["adjustments"] if not a["taxable"]]


__all__ = ["deductions", "earnings", "percent", "tax_rows", "untaxed"]
