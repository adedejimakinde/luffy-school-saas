"""The printed debtor list: A4 landscape, one class to a page, black on white.

Drawn by WeasyPrint from a template, as the timetable is (`timetable.printing`): the
school's crest (or its initials) and name at the top of each class. A class too long for
one page runs on to the next with its column headings again. The whole school's list ends
with a page of totals and how they are made.
"""

import base64
from pathlib import Path

from django.conf import settings
from django.template.loader import render_to_string

from . import debtors
from .amounts import naira
from .exports import WORKING_LINES
from .periods import day_words

FONTS = Path(settings.BASE_DIR) / "static" / "web" / "fonts"


def _money(totals) -> list:
    return [naira(totals[name]) for name in debtors.SUMS]


def html_for(found, *, school, narrowed="", today) -> str:
    """The file's HTML before WeasyPrint sees it, so a test can read it as text."""
    from menu import initials
    from results.look import crest_png

    crest = crest_png()
    return render_to_string("money/debtors_print.html", {
        "fonts": FONTS.as_uri(),
        "school_name": school.name,
        "crest": f"data:image/png;base64,{base64.b64encode(crest).decode()}" if crest else "",
        "initials": initials(school.name),
        "term": str(found.term),
        "narrowed": narrowed,
        "today": day_words(today),
        "sections": [
            {
                "title": section.title,
                "left": section.key == debtors.LEFT,
                "rows": [
                    {
                        "d": d,
                        "money": [naira(getattr(d, name)) for name in debtors.SUMS],
                        "last": day_words(d.last_payment_on) if d.last_payment_on else "None",
                    }
                    for d in section.rows
                ],
                "count": len(section.rows),
                "totals": _money(section.totals),
            }
            for section in found.sections
        ],
        "count": len(found.rows),
        "totals": _money(found.totals),
        "working": [(label, naira(getattr(found.working, name))) for label, name in WORKING_LINES]
        if found.working is not None else [],
    })


def render(found, **about) -> bytes:
    from weasyprint import HTML
    from weasyprint.text.fonts import FontConfiguration

    return HTML(string=html_for(found, **about)).write_pdf(font_config=FontConfiguration())


__all__ = ["html_for", "render"]
