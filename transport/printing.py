"""The bus list on paper: A4, black on white, marked confidential on every page.

Drawn by WeasyPrint from a template, as the debtor list is (`money.printing`). Making one is
written in the audit trail in the same transaction, so a list that cannot be recorded is not
sent.
"""

import base64

from django.db import transaction
from django.template.loader import render_to_string
from django.utils.text import slugify

from audit import log
from money.periods import day_words
from money.printing import FONTS

CONFIDENTIAL = "Confidential: for the driver and attendant only"


def html_for(found, *, school) -> str:
    """The file's HTML before WeasyPrint sees it, so a test can read it as text."""
    from menu import initials
    from results.look import crest_png

    crest = crest_png()
    return render_to_string("transport/bus_list_print.html", {
        "fonts": FONTS.as_uri(),
        "confidential": CONFIDENTIAL,
        "school_name": school.name,
        "crest": f"data:image/png;base64,{base64.b64encode(crest).decode()}" if crest else "",
        "initials": initials(school.name),
        "bus": found.bus,
        "direction": found.direction.label,
        "verb": "pickup" if found.direction == "morning" else "drop",
        "day": f"{found.day:%A} {day_words(found.day)}",
        "routes": found.routes,
        "count": len(found.lines),
        "over": found.over,
    })


def render(found, *, school) -> bytes:
    from weasyprint import HTML
    from weasyprint.text.fonts import FontConfiguration

    return HTML(string=html_for(found, school=school)).write_pdf(font_config=FontConfiguration())


@transaction.atomic
def print_as(actor, school, found) -> tuple:
    """`(the PDF, its filename)`, recorded."""
    log.record(
        actor, school, action="printed", kind="transport-bus-list", item=found.bus,
        summary=f"Printed the {found.direction.label.lower()} list of {found.bus.name} for {day_words(found.day)}.",
        after={"direction": found.direction.value, "day": found.day.isoformat(), "pupils": len(found.lines)},
    )
    name = slugify(f"{school.slug} bus list {found.bus.name} {found.direction.value} {found.day.isoformat()}")
    return render(found, school=school), f"{name}.pdf"


__all__ = ["CONFIDENTIAL", "html_for", "print_as", "render"]
