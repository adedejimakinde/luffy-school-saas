"""The CA ledger's files: WAEC CASS and NECO BECE sheets as Excel, CSV and PDF.

`docs/ca-ledger.md`. One subject per sheet, one class per file. No official format has
been published, so a sheet says what it was prepared for and claims no more.

**The column order is `LAYOUT` and `YEAR_LAYOUT`, and nowhere else.** All three files are
drawn from `columns()`: move, add or drop a name there and every file follows.
"""

import csv
import io
from dataclasses import dataclass
from itertools import groupby
from typing import Optional

from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.text import slugify

from academics import national
from academics.models import TermName

from . import ca_ledger, national_ca
from .ca_ledger import CaLedgerRefused, plain, shown, year_label
from .models import CaExam

#: The columns, in order. "years" stands for `YEAR_LAYOUT`, once for each year.
LAYOUT = ("name", "nlin", "admission", "years", "overall", "count", "notes")
#: Within one year. "terms" stands for its terms, in order.
YEAR_LAYOUT = ("terms", "total", "percentage")

HEADINGS = {
    "name": "Student name", "nlin": "NLIN", "admission": "Admission no.",
    "overall": "Overall %", "count": "Terms counted", "notes": "Notes",
}

PREPARED = {
    CaExam.WAEC.value: "Prepared for entry on the WAEC CASS portal",
    CaExam.NECO.value: "Prepared for NECO BECE CA entry",
}
CENTRE = {CaExam.WAEC.value: "WAEC centre number", CaExam.NECO.value: "NECO centre number"}

#: Under every sheet, word for word.
NOTE = "Each term counts equally, whatever it was marked out of."
BLANK_NOTE = "A blank term has no approved CA. It is not a zero, and the percentages are of the terms there are."

XLSX, CSV, PDF = "xlsx", "csv", "pdf"
FORMATS = (XLSX, CSV, PDF)
CONTENT_TYPES = {
    XLSX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    CSV: "text/csv; charset=utf-8",
    PDF: "application/pdf",
}

ORDINALS = {"first": "1st", "second": "2nd", "third": "3rd"}


# -- the columns -------------------------------------------------------------------------


@dataclass(frozen=True)
class Column:
    key: str
    year: Optional[str] = None
    term: Optional[str] = None


def columns(slots) -> list:
    """The sheet's columns, from the layout above and the terms it covers."""
    years = [(year, [name for _, name in some]) for year, some in groupby(slots, key=lambda s: s[0])]
    out = []
    for key in LAYOUT:
        if key != "years":
            out.append(Column(key))
            continue
        for year, terms in years:
            for part in YEAR_LAYOUT:
                out += [Column("term", year, t) for t in terms] if part == "terms" else [Column(part, year)]
    return out


def _headings(column) -> list:
    """The column's headings in Excel and CSV: a score and what it is out of are two."""
    if column.key == "term":
        what = f"{year_label(column.year)} {TermName(column.term).label.lower()}"
        return [f"{what} CA", f"{what} out of"]
    if column.key == "total":
        return [f"{year_label(column.year)} total", f"{year_label(column.year)} out of"]
    if column.key == "percentage":
        return [f"{year_label(column.year)} %"]
    return [HEADINGS[column.key]]


def _values(column, line, covers) -> list:
    """The line's values under `_headings()`. A missing term is None, never 0."""
    if column.key == "term":
        entry = line.terms.get((column.year, column.term))
        return [entry.score, entry.maximum] if entry else [None, None]
    if column.key == "total":
        return [line.years[column.year].score, line.years[column.year].maximum]
    if column.key == "percentage":
        return [shown(line.years[column.year].percentage)]
    return [{
        "name": line.name, "nlin": line.nlin, "admission": line.admission_number, "overall": shown(line.overall),
        "count": f"{len(line.terms)} of {covers}", "notes": "; ".join(line.notes),
    }[column.key]]


@dataclass
class Table:
    """One subject's sheet, ready to write: what heads it, its headings and its rows."""

    title: str
    subject: str
    header: list
    headings: list
    rows: list


@dataclass
class About:
    """What every sheet's header says that is not the subject."""

    school: str
    nsin: str
    centre: str
    class_name: str
    session: str
    by: str
    on: str


def about(sheets, school, by) -> About:
    numbers = national.settings_row()
    return About(
        school=school.name, nsin=numbers.nsin, centre=ca_ledger.centre_number(sheets.exam, numbers),
        class_name=sheets.class_group.name, session=sheets.session, by=by,
        on=national_ca.localdate_text(timezone.now()),
    )


def header(exam, about, subject) -> list:
    return [
        ("School", about.school), ("NSIN", about.nsin or "Not set"), (CENTRE[exam], about.centre or "Not set"),
        ("Subject", subject), ("Class", about.class_name), ("Session", about.session),
        ("Prepared by", f"{about.by} on {about.on}"),
    ]


def tables(sheets, about) -> list:
    cols = columns(sheets.slots)
    covers = len(sheets.slots)
    return [
        Table(
            title=PREPARED[sheets.exam], subject=sheet.subject_name,
            header=header(sheets.exam, about, sheet.subject_name),
            headings=[h for c in cols for h in _headings(c)],
            rows=[[v for c in cols for v in _values(c, line, covers)] for line in sheet.lines],
        )
        for sheet in sheets.sheets
    ]


# -- CSV and Excel -------------------------------------------------------------------------


def cell_text(value, heading="") -> str:
    """A value as a reader sees it: a percentage with its 2 places, a score with no spare zeros."""
    if hasattr(value, "as_tuple"):
        return f"{value:.2f}" if heading.endswith("%") else plain(value)
    return "" if value is None else str(value)


def _csv_cell(value, heading="") -> str:
    return cell_text(value, heading) if hasattr(value, "as_tuple") else national_ca._csv_cell(value)


def write_csv(some) -> bytes:
    """Every subject one after another, each with its header. UTF-8 with a byte-order mark."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    for i, table in enumerate(some):
        if i:
            writer.writerows([[], []])
        writer.writerow([table.title])
        writer.writerows([[k, _csv_cell(v)] for k, v in table.header])
        writer.writerow([])
        writer.writerow(table.headings)
        writer.writerows([[_csv_cell(v, h) for v, h in zip(row, table.headings)] for row in table.rows])
        writer.writerow([])
        writer.writerows([[NOTE], [BLANK_NOTE]])
    return ("\ufeff" + out.getvalue()).encode("utf-8")


def _tab(name, taken) -> str:
    """A worksheet name Excel accepts: 31 characters, none of its reserved ones, one of each."""
    base = "".join(" " if c in "[]:*?/\\" else c for c in name).strip(" '") or "Sheet"
    tab, n = base[:31], 1
    while tab.casefold() in taken:
        n += 1
        tab = f"{base[:31 - len(str(n)) - 1]} {n}"
    taken.add(tab.casefold())
    return tab


def write_xlsx(some, *, title) -> bytes:
    """A workbook with a worksheet per subject: numbers as numbers, IDs and names as text."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter

    book = Workbook()
    book.remove(book.active)
    book.properties.title = title
    book.properties.creator = "Classnode"
    taken = set()

    def put(sheet, row, col, value, bold=False):
        cell = sheet.cell(row=row, column=col)
        if value is None:
            return
        cell.value = value
        if isinstance(value, str):
            cell.data_type = "s"
        if bold:
            cell.font = Font(bold=True)

    for table in some:
        sheet = book.create_sheet(_tab(table.subject, taken))
        put(sheet, 1, 1, table.title, bold=True)
        for r, (key, value) in enumerate(table.header, start=2):
            put(sheet, r, 1, key, bold=True)
            put(sheet, r, 2, value)
        top = len(table.header) + 3
        for col, heading in enumerate(table.headings, start=1):
            put(sheet, top, col, heading, bold=True)
            sheet.cell(row=top, column=col).alignment = Alignment(wrap_text=True, vertical="top")
            wide = {"Student name": 28, "NLIN": 18, "Admission no.": 16, "Notes": 60}.get(heading, 11)
            sheet.column_dimensions[get_column_letter(col)].width = wide
        for r, row in enumerate(table.rows, start=top + 1):
            for col, value in enumerate(row, start=1):
                put(sheet, r, col, value)
                if table.headings[col - 1].endswith("%"):
                    sheet.cell(row=r, column=col).number_format = "0.00"
        end = top + len(table.rows) + 2
        put(sheet, end, 1, NOTE)
        put(sheet, end + 1, 1, BLANK_NOTE)
        sheet.freeze_panes = sheet.cell(row=top + 1, column=2)
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.fitToWidth, sheet.page_setup.fitToHeight = 1, 0
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


# -- PDF -------------------------------------------------------------------------------------


#: In the PDF, notes go under the table and not in a column.
def _pdf_columns(slots) -> list:
    return [c for c in columns(slots) if c.key != "notes"]


def _pdf_cell(column, line, covers) -> str:
    """As the PDF prints it: a score over what it is out of, starred when it is transfer-in."""
    if column.key in ("term", "total"):
        score, out_of = _values(column, line, covers)
        if score is None:
            return ""
        entry = line.terms.get((column.year, column.term))
        return f"{plain(score)}/{plain(out_of)}{'*' if entry and entry.source_school else ''}"
    value = _values(column, line, covers)[0]
    return "" if value is None else str(value)


def _pdf_heading(column) -> str:
    return {
        "term": ORDINALS.get(column.term, ""), "total": "Total", "percentage": "%", "count": "Terms",
    }.get(column.key) or HEADINGS[column.key]


def html_for(sheets, about) -> str:
    """The PDF's HTML before WeasyPrint sees it, so a test can read it as text."""
    from timetable.printing import FONTS

    cols = _pdf_columns(sheets.slots)
    covers = len(sheets.slots)
    groups = [
        {"label": year_label(year) if year else "", "span": len(list(some))}
        for year, some in groupby(cols, key=lambda c: c.year)
    ]
    return render_to_string("results/ca_sheet_print.html", {
        "fonts": FONTS.as_uri(), "title": PREPARED[sheets.exam], "about": about, "note": NOTE, "blank_note": BLANK_NOTE,
        "groups": groups, "columns": [{"key": c.key, "heading": _pdf_heading(c)} for c in cols],
        "pages": [
            {
                "header": header(sheets.exam, about, sheet.subject_name),
                "rows": [
                    [{"key": c.key, "text": _pdf_cell(c, line, covers)} for c in cols] for line in sheet.lines
                ],
                "notes": [(line.name, "; ".join(line.notes)) for line in sheet.lines if line.notes],
                "transfers": any(e.source_school for line in sheet.lines for e in line.terms.values()),
            }
            for sheet in sheets.sheets
        ],
    })


def write_pdf(sheets, about) -> bytes:
    from weasyprint import HTML
    from weasyprint.text.fonts import FontConfiguration

    return HTML(string=html_for(sheets, about)).write_pdf(font_config=FontConfiguration())


# -- the file ----------------------------------------------------------------------------------


def write(sheets, about, fmt) -> bytes:
    if fmt == PDF:
        return write_pdf(sheets, about)
    some = tables(sheets, about)
    title = f"{CaExam(sheets.exam).label}, {about.class_name}, {about.session}"
    return write_xlsx(some, title=title) if fmt == XLSX else write_csv(some)


def export_as(actor, school, exam, class_group, session, fmt, *, jss3_terms=0, subject_id=None):
    """The file, and a line in the setup log saying who made it and of what.

    Returns `(bytes, filename)`. Refused when there is no approved CA to put on a sheet.
    """
    from audit import log

    if not ca_ledger.may_use(actor, school):
        raise ca_ledger.NotAllowed(ca_ledger.MAY_NOT_USE)
    if fmt not in FORMATS:
        raise CaLedgerRefused("The sheets are made as an Excel workbook, a CSV file or a PDF.")
    sheets = ca_ledger.build(exam, class_group, session, jss3_terms=jss3_terms, subject_id=subject_id)
    if not sheets.sheets:
        raise CaLedgerRefused(
            f"{class_group.name} has no approved CA for {session} yet, so there is no sheet to make. "
            "The principal approves scores on the results page."
        )
    content = write(sheets, about(sheets, school, log.name_of(actor)), fmt)
    label = CaExam(exam).label
    subjects = [s.subject_name for s in sheets.sheets]
    which = subjects[0] if subject_id else "all subjects"
    words = [label, class_group.name, session.replace("/", "-")] + ([which] if subject_id else [])
    with transaction.atomic():
        log.record(
            actor, school, action="exported", kind="ca-ledger", item_name=f"{label}, {class_group.name} {session}"[:255],
            summary=f"Exported the {label} sheets for {class_group.name}, {session} ({which}), as {fmt.upper()}."[:500],
            after={"exam": exam, "class_group_id": class_group.pk, "session": session, "format": fmt,
                   "jss3_terms": sheets.jss3_terms, "subjects": subjects, "students": len(sheets.roster)},
        )
    return content, f"{slugify(' '.join(words))}.{fmt}"


__all__ = [
    "BLANK_NOTE", "CONTENT_TYPES", "FORMATS", "LAYOUT", "NOTE", "PREPARED", "YEAR_LAYOUT",
    "about", "cell_text", "columns", "export_as", "html_for", "tables", "write", "write_csv", "write_pdf", "write_xlsx",
]
