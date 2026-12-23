"""The printed timetable: A4 landscape, one page for each class or teacher.

A Django template drawn by WeasyPrint, as the report card is. Black on white, thin
rules, no fills. The head is the school's crest (or its initials), name and motto.

**One page each, whatever the day.** The rows share the height the page has. If a sheet
still runs over (many periods, or cells holding a three-way split), the whole file is
drawn again in the next smaller size, so every sheet of one file matches.
"""

import base64
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings
from django.template.loader import render_to_string

from . import grid

FONTS = Path(settings.BASE_DIR) / "static" / "web" / "fonts"

#: A subject's name up to this many letters is printed whole. A longer one is printed
#: as the school's own short name (`Subject.code`), with a key under the grid.
LONGEST_NAME = 22

#: What is left for the grid's body on the page, and a break's row, in millimetres.
BODY_MM, BREAK_MM = 148.0, 5.5
#: Point sizes to try, largest first.
SIZES = (9.0, 7.5, 6.5, 5.5)


@dataclass
class Sheet:
    """One page: whose week it is, and the week."""

    title: str
    lessons: list
    #: "class" prints the teacher in each cell; "teacher" prints the class.
    by: str


def _words(view, by):
    """A lesson's lines in one cell: the subject, then who or which class, then the room."""
    short = len(view.subject) > LONGEST_NAME and view.code
    return {
        "subject": view.code if short else view.subject,
        "who": view.teacher if by == "class" else ", ".join(view.classes),
        "with": ", ".join(view.classes) if by == "class" and len(view.classes) > 1 else "",
        "room": view.room,
    }


def _page(sheet, bell):
    week = grid.build(bell, sheet.lessons)
    breaks = sum(not row.is_period for row in week.rows)
    periods = len(week.rows) - breaks
    shortened = {v.code: v.subject for v in sheet.lessons if len(v.subject) > LONGEST_NAME and v.code}
    return {
        "title": sheet.title,
        "days": [name for _, name in week.days],
        "rows": [
            {
                "row": row,
                "cells": [{"cell": c, "lessons": [_words(v, sheet.by) for v in c.lessons]} for c in row.cells],
            }
            for row in week.rows
        ],
        "height": f"{min(17.0, (BODY_MM - BREAK_MM * breaks) / max(periods, 1)):.2f}mm",
        "key": sorted(shortened.items()),
    }


def html_for(sheets, *, school, term, bell, status="", size=SIZES[0]) -> str:
    """The file's HTML before WeasyPrint sees it, so a test can read it as text."""
    from menu import initials
    from results.look import crest_png
    from results.oyo_card import _motto

    crest = crest_png()
    return render_to_string(
        "timetable/print.html",
        {
            "fonts": FONTS.as_uri(),
            "school_name": school.name,
            "motto": _motto(),
            "crest": f"data:image/png;base64,{base64.b64encode(crest).decode()}" if crest else "",
            "initials": initials(school.name),
            "term": str(term),
            "status": status,
            "pages": [_page(sheet, bell) for sheet in sheets],
            "size": f"{size}pt",
            "break_height": f"{BREAK_MM}mm",
        },
    )


def render(sheets, **about) -> bytes:
    """The PDF, one page a sheet, in the largest size that manages it."""
    from weasyprint import HTML
    from weasyprint.text.fonts import FontConfiguration

    for size in SIZES:
        document = HTML(string=html_for(sheets, size=size, **about)).render(font_config=FontConfiguration())
        if len(document.pages) <= len(sheets):
            break
    return document.write_pdf()


__all__ = ["LONGEST_NAME", "SIZES", "Sheet", "html_for", "render"]
