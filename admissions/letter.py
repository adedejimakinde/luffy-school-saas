"""The offer letter: one A4 page, black on white. `docs/admissions.md`.

Drawn by WeasyPrint from a Django template, as the timetable and the report card
are. The class, the resumption date and the school's own words are the ones kept
on the application when the offer was made, so a letter printed again next month
says the same. If the school's words run onto a second page the letter is drawn
again in the next smaller size.
"""

import base64
import re
from pathlib import Path

from django.conf import settings
from django.template.loader import render_to_string

from .models import Status

FONTS = Path(settings.BASE_DIR) / "static" / "web" / "fonts"

#: Point sizes to try, largest first.
SIZES = (11.5, 10.5, 9.5, 8.5, 7.5)

#: An offer still open, or one taken up.
PRINTABLE = frozenset({Status.OFFERED, Status.ACCEPTED})


def html_for(application, school, *, size=SIZES[0]) -> str:
    """The letter's HTML before WeasyPrint sees it, so a test can read it as text."""
    from menu import initials
    from results.look import crest_png

    crest = crest_png()
    return render_to_string(
        "admissions/letter.html",
        {
            "fonts": FONTS.as_uri(),
            "school": school,
            "crest": f"data:image/png;base64,{base64.b64encode(crest).decode()}" if crest else "",
            "initials": initials(school.name),
            "application": application,
            "paragraphs": [p.strip() for p in re.split(r"\n\s*\n", application.offer_text) if p.strip()],
            "size": f"{size}pt",
        },
    )


def render(application, school) -> bytes:
    from weasyprint import HTML
    from weasyprint.text.fonts import FontConfiguration

    for size in SIZES:
        document = HTML(string=html_for(application, school, size=size)).render(font_config=FontConfiguration())
        if len(document.pages) == 1:
            break
    return document.write_pdf()


def filename(application) -> str:
    return f"offer-letter-{application.reference}.pdf"


__all__ = ["PRINTABLE", "SIZES", "filename", "html_for", "render"]
