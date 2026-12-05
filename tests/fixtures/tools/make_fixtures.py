"""Rebuilds the three sample score sheets the browser tests read (tests/js/tools_files.test.js).

    python tests/fixtures/tools/make_fixtures.py

Needs openpyxl, python-docx and reportlab, which the app itself does not. The files are checked in, so
nothing needs to run this unless a fixture changes. Every name and score is made up.
"""

from pathlib import Path

HERE = Path(__file__).parent

TITLE = "Crestfield Demo College, JSS 2A Mathematics, First Term"
HEADER = ["S/N", "Student Name", "Admission No", "CA 1", "CA 2", "Exam", "Total", "Position", "Grade"]
ROWS = [
    ["Damilola Ojo", "CDC/24/001", 19, 18, 57],
    ["Ọlámidé Adéyẹmí", "CDC/24/002", 17, 16, 56],
    ["Chinedu Okafor", "CDC/24/003", 18, 17, 54],
    ["Zainab Bello", "CDC/24/004", 20, 15, 54],
    ["Emeka Nwosu", "CDC/24/005", 15, 14, 40],
    ["Funke Balogun", "CDC/24/006", 16, 15, "ABS"],
    ["Ibrahim Musa", "CDC/24/007", 12, "", 33],
    ["Ngozi Eze", "CDC/24/008", 10, 9, 21],
]


def body():
    for n, (name, adm, *scores) in enumerate(ROWS, 1):
        yield [n, name, adm, *scores]


def xlsx():
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "JSS 2A Maths"
    sheet.append([TITLE])
    sheet.append([])
    sheet.append(HEADER)
    for row in body():
        sheet.append([*row, None, None, None])
    other = book.create_sheet("JSS 2B Maths")
    other.append(["Crestfield Demo College, JSS 2B Mathematics, First Term"])
    other.append(HEADER)
    other.append([1, "Tunde Alabi", "CDC/24/101", 14, 12, 40, None, None, None])
    other.append([2, "Kemi Ajayi", "CDC/24/102", 18, 17, 50, None, None, None])
    book.save(HERE / "scores.xlsx")


def docx():
    from docx import Document

    doc = Document()
    doc.add_paragraph(TITLE)
    table = doc.add_table(rows=1, cols=len(HEADER))
    for cell, text in zip(table.rows[0].cells, HEADER):
        cell.text = text
    for row in body():
        cells = table.add_row().cells
        for cell, text in zip(cells, [*row, "", "", ""]):
            cell.text = str(text)
    small = doc.add_table(rows=2, cols=2)
    small.rows[0].cells[0].text = "Prepared by"
    small.rows[0].cells[1].text = "Mr Ojo"
    doc.save(HERE / "scores.docx")

    notes = Document()
    notes.add_paragraph("JSS 2A Mathematics")
    for name, adm, *scores in ROWS[:4]:
        notes.add_paragraph(f"{name} {' '.join(str(s) for s in scores)}")
    notes.save(HERE / "scores-no-table.docx")


def pdf():
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    page = canvas.Canvas(str(HERE / "scores.pdf"), pagesize=A4)
    page.setFont("Helvetica-Bold", 13)
    page.drawString(50, 790, TITLE)
    columns = [50, 85, 250, 330, 370, 410, 455]
    page.setFont("Helvetica-Bold", 10)
    for x, text in zip(columns, ["S/N", "Student Name", "Admission No", "CA 1", "CA 2", "Exam", "Total"]):
        page.drawString(x, 750, text)
    page.setFont("Helvetica", 10)
    y = 730
    for n, (name, adm, *scores) in enumerate(ROWS, 1):
        plain = name.encode("ascii", "ignore").decode() if name.isascii() else "Olamide Adeyemi"
        page.drawString(columns[0], y, str(n))
        page.drawString(columns[1], y, plain)
        page.drawString(columns[2], y, adm)
        for x, score in zip(columns[3:6], scores):
            if score != "":
                page.drawString(x, y, str(score))
        y -= 20
    page.save()

    blank = canvas.Canvas(str(HERE / "scanned.pdf"), pagesize=A4)
    blank.rect(50, 500, 400, 200)
    blank.save()


#: The exam paper shuffler's sample question files (tests/js/shuffler_files.test.js): the same five questions,
#: once with a picture in the third. Question numbers are Word's own automatic list, so the reader has to write them out.
QUESTIONS = [
    ("Simplify 3x + 5x.", ["15x", "8x", "8x^2", "35x"], "B"),
    ("What is the value of 3 \u00d7 4 + 6?", ["18", "30", "72", "42"], "A"),
    ("Look at the triangle. What is the size of angle x?", ["40 degrees", "50 degrees", "60 degrees", "70 degrees"], "C"),
    ("Which of the following are even numbers?", ["2", "4", "6", "All of the above"], "D"),
    ("Express 0.75 as a fraction in its simplest form.", ["1/4", "3/4", "7/5", "None of the above"], "B"),
]


def picture():
    """A 40 by 30 pixel PNG, made by hand so nothing needs an imaging library."""
    import struct
    import zlib

    width, height = 40, 30
    rows = b"".join(b"\x00" + bytes([30, 80, 160] * width) for _ in range(height))

    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def questions(with_picture):
    import io

    from docx import Document
    from docx.shared import Cm

    doc = Document()
    doc.add_paragraph("Crestfield Demo College, JSS 2 Mathematics")
    for n, (stem, options, answer) in enumerate(QUESTIONS):
        doc.add_paragraph(stem, style="List Number")
        if with_picture and n == 2:
            doc.add_paragraph().add_run().add_picture(io.BytesIO(picture()), width=Cm(3))
        if n == 1:
            # Options on one paragraph, split by line breaks, as many teachers type them.
            run = doc.add_paragraph().add_run()
            for i, text in enumerate(options):
                run.add_text(f"{'abcd'[i]}) {text}")
                if i < 3:
                    run.add_break()
        else:
            for letter, text in zip("ABCD", options):
                doc.add_paragraph(f"{letter}. {text}")
        doc.add_paragraph(f"Answer: {answer}")
    doc.save(HERE / ("questions-with-picture.docx" if with_picture else "questions.docx"))


if __name__ == "__main__":
    xlsx()
    docx()
    pdf()
    questions(False)
    questions(True)
