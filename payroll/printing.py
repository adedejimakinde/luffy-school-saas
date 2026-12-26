"""One payslip as A4, black on white, drawn by WeasyPrint as every other PDF here is."""

import base64
from pathlib import Path

from django.conf import settings
from django.template.loader import render_to_string

from money.amounts import naira

from . import slips
from .sealed import masked

FONTS = Path(settings.BASE_DIR) / "static" / "web" / "fonts"


def _rows(rows) -> list:
    return [
        {**row, "label": row["label"].format(naira(row["of"])) if "of" in row else row["label"], "amount": naira(row["kobo"])}
        for row in rows
    ]


def html_for(line, school) -> str:
    """The file's HTML before WeasyPrint sees it, so a test can read it as text."""
    from menu import initials
    from results.look import crest_png

    crest, f = crest_png(), line.figures
    deducted = slips.deductions(f)
    return render_to_string("payroll/payslip_print.html", {
        "fonts": FONTS.as_uri(),
        "school_name": school.name,
        "crest": f"data:image/png;base64,{base64.b64encode(crest).decode()}" if crest else "",
        "initials": initials(school.name),
        "month": f"{line.run.month:%B %Y}",
        "line": line,
        "account": f"{line.bank_name}, account {masked(line.account_number)}" if line.account_number else "Not recorded",
        "tax_id": masked(line.tax_id) or "Not recorded",
        "rsa_pin": masked(line.rsa_pin) or "Not recorded",
        "earnings": _rows(slips.earnings(f)),
        "gross": naira(f["gross_kobo"]),
        "deductions": _rows(deducted),
        "deducted": naira(sum(d["kobo"] for d in deducted)),
        "untaxed": _rows(slips.untaxed(f)),
        "net": naira(f["net_kobo"]),
        "exempt": f["tax"]["exempt"],
        "minimum_wage": naira(f["tax"]["minimum_wage_kobo"]),
        "tax": _rows(slips.tax_rows(f)),
        "employer": naira(f["pension_employer_kobo"]) if f["pension_employer_kobo"] else "",
        "employer_rate": slips.percent(f["pension_employer_rate"]),
    })


def payslip(line, school) -> bytes:
    from weasyprint import HTML
    from weasyprint.text.fonts import FontConfiguration

    return HTML(string=html_for(line, school)).write_pdf(font_config=FontConfiguration())


__all__ = ["html_for", "payslip"]
