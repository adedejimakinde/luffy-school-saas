"""Make the free Excel result sheets on `/tools/school-result-sheet-template/`.

    python scripts/result_sheet.py            # into static/website/tools/templates/
    python scripts/result_sheet.py --demo sheet.xlsx   # a made-up class filled in, for the page's picture

Three workbooks from one drawing: for junior secondary, senior secondary and primary. They differ in
their subjects and their grades and in nothing else. Each holds a class of up to `PUPILS`: a class
list, a sheet for each subject, the broadsheet that gathers them, and a report card that prints one
child at a time.

Every figure is a formula, in functions Excel has had since 2007, so the file also works in
LibreOffice, in Google Sheets and on a phone. There are no macros and no links to other files. The
rules are the ones Classnode itself keeps: a paper that has not been marked is a blank and never a
zero, a child with a paper still to come has no total and no position, and the school chooses what
follows a tie.

A file written here has no worked-out values in it until something works them out. Open and save it
in LibreOffice once (or run it through a recalculation) before committing it, so a phone that only
shows a file shows its figures too. `website/tests/test_result_sheet.py` holds the committed files to
what this script writes, cell by cell.
"""

import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Protection, Side
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.page import PageMargins

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "static/website/tools/templates"

PUPILS = 50
#: The first and last rows a child can be on, the same on every sheet.
FIRST, LAST = 6, 5 + PUPILS
ROWS = range(FIRST, LAST + 1)
#: How many grades a scale may have. A school with fewer leaves the last rows blank.
GRADES = 9

SKIP, FOLLOW = "Skip a place (1st, 2nd, 2nd, 4th)", "Follow on (1st, 2nd, 2nd, 3rd)"

KINDS = {
    "jss": {
        "title": "Class result sheet, junior secondary",
        "class": "JSS 1A",
        "child": "Student",
        "head": "Principal",
        "subjects": ("English Language", "Mathematics", "Basic Science", "Basic Technology", "Social Studies", "Civic Education",
                     "Business Studies", "Agricultural Science", "Home Economics", "Computer Studies", "Yoruba",
                     "Religious Studies"),
        # The calculator's scale for JSS (`website.tools.JSS_SCALE`).
        "grades": ((0, "F", "Fail"), (40, "E", "Pass"), (45, "D", "Fair"), (50, "C", "Good"), (60, "B", "Very good"),
                   (70, "A", "Excellent")),
        "scores": ((16, 15, 48), (18, 17, 52), (14, 15, 41), (15, 13, 44), (17, 14, 46), (16, 16, 45), (13, 15, 42), (17, 15, 47),
                   (18, 16, 50), (19, 17, 53), (12, 14, 39), (16, 18, 49)),
    },
    "sss": {
        "title": "Class result sheet, senior secondary",
        "class": "SS 1A",
        "child": "Student",
        "head": "Principal",
        "subjects": ("English Language", "Mathematics", "Civic Education", "Biology", "Chemistry", "Physics", "Economics",
                     "Agricultural Science", "Computer Studies", "Geography", "Government", "Literature in English"),
        # In the WAEC style, and the calculator's scale for SSS (`website.tools.SSS_SCALE`).
        "grades": ((0, "F9", "Fail"), (40, "E8", "Pass"), (45, "D7", "Pass"), (50, "C6", "Credit"), (55, "C5", "Credit"),
                   (60, "C4", "Credit"), (65, "B3", "Good"), (70, "B2", "Very good"), (75, "A1", "Excellent")),
        # She is in the sciences, so three subjects are not hers: a blank row is left off her card.
        "scores": ((16, 15, 48), (18, 17, 52), (14, 15, 41), (15, 13, 44), (17, 14, 46), (16, 16, 45), (13, 15, 42), (17, 15, 47),
                   (18, 16, 50)),
    },
    "primary": {
        "title": "Class result sheet, primary school",
        "class": "Primary 3",
        "child": "Pupil",
        "head": "Head teacher",
        "subjects": ("English Studies", "Mathematics", "Verbal Reasoning", "Quantitative Reasoning", "Basic Science",
                     "Social Studies", "Civic Education", "Computer Studies", "Creative Arts", "Handwriting", "Yoruba",
                     "Religious Studies"),
        "grades": ((0, "E", "Needs help"), (40, "D", "Fair"), (50, "C", "Good"), (60, "B", "Very good"), (70, "A", "Excellent")),
        "scores": ((16, 15, 48), (18, 17, 52), (14, 15, 41), (15, 13, 44), (17, 14, 46), (16, 16, 45), (13, 15, 42), (17, 15, 47),
                   (18, 16, 50), (19, 17, 53), (12, 14, 39), (16, 18, 49)),
    },
}

#: The one child already in the file, so a reader sees it work: (name, number, sex, days present). Her scores are her kind's.
EXAMPLE = ("Ada Obi (type over this)", "001", "F", 58)

INK, SOFT, LINE = "14213D", "5B6780", "B9C7E6"
SKY, DEEP = "E9F0FE", "D3E0FB"
thin = Side(style="thin", color=LINE)
BOX = Border(left=thin, right=thin, top=thin, bottom=thin)
FILL = {"sky": PatternFill("solid", fgColor=SKY), "deep": PatternFill("solid", fgColor=DEEP), "white": PatternFill("solid", fgColor="FFFFFF"),
        "warn": PatternFill("solid", bgColor="FBD9D3", fgColor="FBD9D3")}
MIDDLE = Alignment(horizontal="center", vertical="center")
LEFT = Alignment(horizontal="left", vertical="center")
WRAP = Alignment(horizontal="left", vertical="center", wrap_text=True)
#: A long name is drawn smaller, and never cut.
SHRINK = Alignment(horizontal="left", vertical="center", shrink_to_fit=True)

#: 1 as 1st, 12 as 12th, 23 as 23rd.
ORDINAL = '{0}&MID("thstndrdth",MIN(9,2*RIGHT({0})*(MOD({0}-11,100)>2)+1),2)'


def font(size=11, bold=False, color=INK):
    return Font(name="Arial", size=size, bold=bold, color=color)


def put(sheet, at, value=None, *, bold=False, size=11, color=INK, fill=None, box=False, align=None, form=None, mine=False):
    """One cell. `mine` is a cell the teacher fills in: white, and never locked."""
    cell = sheet[at]
    if value is not None:
        cell.value = value
    cell.font = font(size, bold, color)
    if mine or fill:
        cell.fill = FILL["white" if mine else fill]
    if box or mine:
        cell.border = BOX
    if align:
        cell.alignment = align
    if form:
        cell.number_format = form
    cell.protection = Protection(locked=not mine)
    return cell


def rank(column, row):
    """The formula for a place in `column`, ties sharing it, by the rule on the first sheet."""
    cells, this = f"{column}${FIRST}:{column}${LAST}", f"{column}{row}"
    return (f'=IF({this}="","",IF(LEFT(TieRule,4)="Skip",1+COUNTIF({cells},">"&{this}),'
            f'1+SUMPRODUCT(ISNUMBER({cells})*({cells}>{this})/COUNTIF({cells},{cells}&""))))')


def graded(mark, words):
    """The formula for the grade (or its remark, `words`) of the cell `mark`: the last line of the scale it reaches."""
    return f'=IF({mark}="","",IF({mark}<MIN(GradeFrom),"",INDEX({words},COUNTIF(GradeFrom,"<="&{mark}))))'


def page(sheet, *, landscape=False, area=None, paper=9):
    """How a sheet prints: on one page, A4 unless it says A3 (`paper=8`)."""
    sheet.sheet_view.showGridLines = False
    sheet.page_setup.orientation = "landscape" if landscape else "portrait"
    sheet.page_setup.paperSize = paper
    sheet.page_setup.fitToWidth = sheet.page_setup.fitToHeight = 1
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_margins = PageMargins(left=.4, right=.4, top=.5, bottom=.5)
    sheet.print_options.horizontalCentered = True
    if area:
        sheet.print_area = area
    # Formulas are locked so nobody types over one by accident. There is no password: Review, Unprotect Sheet.
    sheet.protection.sheet = True
    sheet.protection.formatColumns = sheet.protection.formatRows = sheet.protection.formatCells = False


def widths(sheet, **by):
    for letter, wide in by.items():
        sheet.column_dimensions[letter].width = wide


def start_here(book, kind):
    sheet = book.active
    sheet.title = "Start here"
    widths(sheet, A=3, B=24, C=36, D=4, E=14, F=12, G=20)
    put(sheet, "B2", kind["title"], bold=True, size=18)
    put(sheet, "B3", f"For a class of up to {PUPILS}. White cells are yours to fill in. Blue cells work themselves out.", color=SOFT)

    put(sheet, "B5", "Your class", bold=True, size=13)
    for row, (label, value, name) in enumerate((("School", "Your School's Name", "School"), ("Class", kind["class"], "ClassName"),
                                                ("Term", "First term", "Term"), ("Session", "2026/2027", "Session"),
                                                ("Days school opened", 60, "DaysOpen"),
                                                ("Next term begins", "Monday 11 January 2027", "NextTerm")), 6):
        put(sheet, f"B{row}", label, fill="sky", box=True, align=LEFT)
        put(sheet, f"C{row}", value, mine=True, align=LEFT)
        book.defined_names[name] = DefinedName(name, attr_text=f"'Start here'!$C${row}")

    put(sheet, "B13", "Papers, and what each is out of", bold=True, size=13)
    for row, (label, value, name) in enumerate((("Test 1", 20, "OutOfTest1"), ("Test 2", 20, "OutOfTest2"), ("Exam", 60, "OutOfExam")), 14):
        put(sheet, f"B{row}", label, fill="sky", box=True, align=LEFT)
        put(sheet, f"C{row}", value, mine=True, align=LEFT)
        book.defined_names[name] = DefinedName(name, attr_text=f"'Start here'!$C${row}")
    put(sheet, "B17", "Total", bold=True, fill="deep", box=True, align=LEFT)
    put(sheet, "C17", "=SUM(C14:C16)", bold=True, fill="deep", box=True, align=LEFT)

    put(sheet, "B19", "After a tie", bold=True, size=13)
    put(sheet, "B20", "Next position", fill="sky", box=True, align=LEFT)
    put(sheet, "C20", SKIP, mine=True, align=LEFT)
    book.defined_names["TieRule"] = DefinedName("TieRule", attr_text="'Start here'!$C$20")
    choice = DataValidation(type="list", formula1=f'"{SKIP.replace(", ", " / ")},{FOLLOW.replace(", ", " / ")}"', allow_blank=False)
    # A comma would end a choice, so the list writes "1st / 2nd / 2nd / 4th".
    sheet["C20"].value = SKIP.replace(", ", " / ")
    choice.showErrorMessage, choice.error = True, "Choose one of the two from the list."
    sheet.add_data_validation(choice)
    choice.add("C20")

    put(sheet, "E5", "Grades", bold=True, size=13)
    for letter, words in zip("EFG", ("From (%)", "Grade", "Remark")):
        put(sheet, f"{letter}6", words, bold=True, fill="deep", box=True, align=MIDDLE)
    last = 6 + GRADES
    for row, values in enumerate((*kind["grades"], *[(None, None, None)] * (GRADES - len(kind["grades"]))), 7):
        for letter, value in zip("EFG", values):
            put(sheet, f"{letter}{row}", value, mine=True, align=MIDDLE)
    for letter, name in zip("EFG", ("GradeFrom", "GradeLetter", "GradeRemark")):
        book.defined_names[name] = DefinedName(name, attr_text=f"'Start here'!${letter}$7:${letter}${last}")
    put(sheet, f"E{last + 1}", "Lowest first. Type over them to use your own scale,", color=SOFT, size=9)
    put(sheet, f"E{last + 2}", "and leave a spare row blank.", color=SOFT, size=9)

    put(sheet, "B23", "How to use it", bold=True, size=13)
    steps = (
        "1. Fill in the white cells above.",
        "2. Type your class into the Class list sheet, one child to a row. Row 1 is an example: type over it.",
        "3. Open each subject's sheet and enter Test 1, Test 2 and the exam. Rename the sheet and the title to change a subject.",
        "4. Leave a cell blank while a paper is not marked. A blank is never counted as zero.",
        "5. Open the Broadsheet for totals, averages and positions. A dash is a subject with a paper still to come.",
        f"6. Open the Report card, type a {kind['child'].lower()}'s number, write the two comments and print. Then type the next number.",
    )
    for row, words in enumerate(steps, 24):
        sheet.merge_cells(f"B{row}:G{row}")
        put(sheet, f"B{row}", words, align=WRAP)
        sheet.row_dimensions[row].height = 32 if len(words) > 104 else 19
    put(sheet, "B31", "To change a formula: Review, Unprotect Sheet. There is no password.", color=SOFT, size=9)
    put(sheet, "B32", "Free from www.classnode.co, where the same sums are done for the whole school.", color=SOFT, size=9)
    page(sheet, area="A1:G32")


def class_list(book, kind):
    sheet = book.create_sheet("Class list")
    widths(sheet, A=7, B=40, C=18, D=9, E=16)
    put(sheet, "A1", "Class list", bold=True, size=16)
    put(sheet, "A2", '=ClassName&", "&Term&", "&Session', color=SOFT)
    put(sheet, "A3", "Type each child once, here. Every other sheet reads the names from this one.", color=SOFT, size=9)
    for letter, words in zip("ABCDE", ("No.", "Name", "Admission no.", "Sex", "Days present")):
        put(sheet, f"{letter}5", words, bold=True, fill="deep", box=True, align=MIDDLE)
    for i, row in enumerate(ROWS, 1):
        put(sheet, f"A{row}", i, fill="sky", box=True, align=MIDDLE)
        for letter, align in zip("BCDE", (LEFT, MIDDLE, MIDDLE, MIDDLE)):
            put(sheet, f"{letter}{row}", mine=True, align=align, form="@" if letter == "C" else None)
    for letter, value in zip("BCDE", EXAMPLE):
        sheet[f"{letter}{FIRST}"].value = value
    sheet.freeze_panes = f"C{FIRST}"
    page(sheet)


def subject(book, name, scores):
    sheet = book.create_sheet(name)
    widths(sheet, A=7, B=36, C=9, D=9, E=9, F=9, G=9, H=9, I=11, J=15, K=6, L=3, M=20, N=11)
    put(sheet, "A1", "Subject", color=SOFT, align=LEFT)
    put(sheet, "B1", name, mine=True, bold=True, size=14, align=LEFT)
    put(sheet, "A2", '=ClassName&", "&Term&", "&Session', color=SOFT)
    put(sheet, "A3", "Enter the scores in the white cells. Leave a cell blank until the paper is marked.", color=SOFT, size=9)
    for letter, words in zip("ABCDEFGHIJ", ("No.", "Name", "Test 1", "Test 2", "Exam", "Total", "%", "Grade", "Position", "Remark")):
        put(sheet, f"{letter}4", words, bold=True, fill="deep", box=True, align=MIDDLE)
    for letter, value in zip("ABCDEFGHIJ", ("", "Out of", "=OutOfTest1", "=OutOfTest2", "=OutOfExam", "=SUM(C5:E5)", 100, "", "", "")):
        put(sheet, f"{letter}5", value or None, color=SOFT, fill="sky", box=True, align=LEFT if letter == "B" else MIDDLE)
    for row in ROWS:
        put(sheet, f"A{row}", f"='Class list'!A{row}", fill="sky", box=True, align=MIDDLE)
        put(sheet, f"B{row}", f"=IF('Class list'!B{row}=\"\",\"\",'Class list'!B{row})", fill="sky", box=True, align=SHRINK)
        for letter in "CDE":
            put(sheet, f"{letter}{row}", mine=True, align=MIDDLE)
        put(sheet, f"F{row}", f'=IF(COUNT(C{row}:E{row})=3,SUM(C{row}:E{row}),"")', bold=True, fill="sky", box=True, align=MIDDLE)
        put(sheet, f"G{row}", f'=IF(F{row}="","",ROUND(F{row}/F$5*100,2))', fill="sky", box=True, align=MIDDLE)
        put(sheet, f"H{row}", graded(f"G{row}", "GradeLetter"), fill="sky", box=True, align=MIDDLE)
        put(sheet, f"I{row}", f'=IF(K{row}="","",{ORDINAL.format(f"K{row}")})', bold=True, fill="sky", box=True, align=MIDDLE)
        put(sheet, f"J{row}", graded(f"G{row}", "GradeRemark"), fill="sky", box=True, align=MIDDLE)
        put(sheet, f"K{row}", rank("G", row), color=SOFT, size=9)
    for letter, score in zip("CDE", scores):
        sheet[f"{letter}{FIRST}"].value = score
    # The place as a plain number, for the formula that writes it as 1st or 2nd.
    sheet.column_dimensions["K"].hidden = True
    every = f"C{FIRST}:E{LAST}"
    # A score over what the paper is out of is refused; a paper still to be marked in a row that has begun is shown.
    limit = DataValidation(type="decimal", operator="between", formula1="0", formula2="C$5", allow_blank=True)
    limit.showErrorMessage, limit.errorTitle, limit.error = True, "Check this score", "Type a number from 0 to what the paper is out of."
    sheet.add_data_validation(limit)
    limit.add(every)
    sheet.conditional_formatting.add(every, FormulaRule(
        formula=[f"AND(COUNT($C{FIRST}:$E{FIRST})>0,COUNT($C{FIRST}:$E{FIRST})<3,C{FIRST}=\"\")"], fill=FILL["warn"]))

    marks = f"G{FIRST}:G{LAST}"
    put(sheet, "M4", "This subject", bold=True, fill="deep", box=True, align=LEFT)
    put(sheet, "N4", "%", bold=True, fill="deep", box=True, align=MIDDLE)
    for row, (label, formula) in enumerate((("Highest", f'=IF(COUNT({marks})=0,"",MAX({marks}))'), ("Lowest", f'=IF(COUNT({marks})=0,"",MIN({marks}))'),
                                            ("Class average", f'=IF(COUNT({marks})=0,"",ROUND(AVERAGE({marks}),2))'),
                                            ("Marked in full", f"=COUNT({marks})")), 5):
        put(sheet, f"M{row}", label, fill="sky", box=True, align=LEFT)
        put(sheet, f"N{row}", formula, bold=True, fill="sky", box=True, align=MIDDLE)
    sheet.freeze_panes = f"C{FIRST}"
    page(sheet)


def broadsheet(book, subjects):
    sheet = book.create_sheet("Broadsheet")
    first, last = 3, 2 + len(subjects)
    a, z = get_column_letter(first), get_column_letter(last)
    count, total, average, place, plain = (get_column_letter(last + i) for i in range(1, 6))
    widths(sheet, A=6, B=38, **{get_column_letter(c): 10 for c in range(first, last + 1)},
           **{count: 11, total: 11, average: 12, place: 12, plain: 6})
    put(sheet, "A1", "=School", bold=True, size=16)
    put(sheet, "A2", '="Broadsheet: "&ClassName&", "&Term&", "&Session', bold=True)
    put(sheet, "A3", "Each figure is a percentage. A dash is a paper still to be marked: that child is ranked when it is in.", color=SOFT, size=9)
    sheet.row_dimensions[5].height = 118
    for letter, words in (("A", "No."), ("B", "Name"), (count, "Subjects"), (total, "Total"), (average, "Average"), (place, "Position")):
        put(sheet, f"{letter}5", words, bold=True, fill="deep", box=True, align=Alignment(horizontal="center", vertical="bottom"))
    for c, name in enumerate(subjects, first):
        put(sheet, f"{get_column_letter(c)}5", f"='{name}'!B1", bold=True, fill="deep", box=True,
            align=Alignment(horizontal="center", vertical="bottom", text_rotation=90, wrap_text=True))
    for row in ROWS:
        put(sheet, f"A{row}", f"='Class list'!A{row}", fill="sky", box=True, align=MIDDLE)
        put(sheet, f"B{row}", f"=IF('Class list'!B{row}=\"\",\"\",'Class list'!B{row})", fill="sky", box=True, align=SHRINK)
        for c, name in enumerate(subjects, first):
            papers = f"'{name}'!C{row}:E{row}"
            put(sheet, f"{get_column_letter(c)}{row}", f"=IF(COUNT({papers})=0,\"\",IF(COUNT({papers})<3,\"-\",'{name}'!G{row}))",
                box=True, align=MIDDLE)
        line = f"{a}{row}:{z}{row}"
        put(sheet, f"{count}{row}", f'=IF(B{row}="","",COUNT({line}))', fill="sky", box=True, align=MIDDLE)
        put(sheet, f"{total}{row}", f'=IF(OR(COUNT({line})=0,COUNTIF({line},"-")>0),"",SUM({line}))', bold=True, fill="sky", box=True, align=MIDDLE)
        put(sheet, f"{average}{row}", f'=IF({total}{row}="","",ROUND(AVERAGE({line}),2))', bold=True, fill="sky", box=True, align=MIDDLE,
            form="0.00")
        put(sheet, f"{place}{row}", f'=IF({plain}{row}="","",{ORDINAL.format(f"{plain}{row}")})', bold=True, fill="sky", box=True, align=MIDDLE)
        put(sheet, f"{plain}{row}", rank(average, row), color=SOFT, size=9)
    sheet.column_dimensions[plain].hidden = True
    for row, (words, work) in enumerate((("Highest", "MAX"), ("Lowest", "MIN"), ("Class average", "AVERAGE")), LAST + 2):
        put(sheet, f"A{row}", None, fill="deep", box=True)
        put(sheet, f"B{row}", words, bold=True, fill="deep", box=True, align=LEFT)
        for c in [*range(first, last + 1), last + 3]:
            letter = get_column_letter(c)
            cells = f"{letter}{FIRST}:{letter}{LAST}"
            put(sheet, f"{letter}{row}", f'=IF(COUNT({cells})=0,"",ROUND({work}({cells}),2))', bold=True, fill="deep", box=True, align=MIDDLE,
                form="0.00" if work == "AVERAGE" or c > last else None)
    sheet.freeze_panes = f"C{FIRST}"
    page(sheet, landscape=True, area=f"A1:{place}{LAST + 4}", paper=8)
    return average, place


def report_card(book, kind, average, place):
    subjects = kind["subjects"]
    sheet = book.create_sheet("Report card")
    widths(sheet, A=26, B=9, C=9, D=9, E=9, F=9, G=11, H=16, I=3, J=22, K=9)
    put(sheet, "J2", f"{kind['child']}'s number", bold=True, fill="deep", box=True, align=LEFT)
    put(sheet, "K2", 1, mine=True, bold=True, size=14, align=MIDDLE)
    put(sheet, "J3", "Type a number from the class", color=SOFT, size=9)
    put(sheet, "J4", "list, then print this page.", color=SOFT, size=9)
    pick = DataValidation(type="whole", operator="between", formula1="1", formula2=str(PUPILS), allow_blank=False)
    pick.showErrorMessage, pick.error = True, f"Type a number from 1 to {PUPILS}."
    sheet.add_data_validation(pick)
    pick.add("K2")
    of = lambda name, letter: f"INDEX('{name}'!{letter}${FIRST}:{letter}${LAST},$K$2)"  # noqa: E731

    def across(row, height=20):
        sheet.merge_cells(f"A{row}:H{row}")
        sheet.row_dimensions[row].height = height

    across(1, 30)
    put(sheet, "A1", "=School", bold=True, size=18, align=MIDDLE)
    across(2)
    put(sheet, "A2", '="Report card: "&Term&", "&Session', align=MIDDLE, color=SOFT)
    # The name has the whole line, so a long one is not cut.
    sheet.row_dimensions[2].height = 30
    sheet.merge_cells("B3:H3")
    for letter in "ABCDEFGH":
        put(sheet, f"{letter}3", box=True)
    put(sheet, "A3", "Name", fill="sky", box=True, align=LEFT, color=SOFT)
    put(sheet, "B3", f"={of('Class list', 'B')}&\"\"", bold=True, size=13, box=True, align=SHRINK)
    sheet.row_dimensions[3].height = 24
    facts = (("Class", "=ClassName", "Number in class", f"=COUNTIF('Class list'!$B${FIRST}:$B${LAST},\"?*\")"),
             ("Admission no.", f"={of('Class list', 'C')}&\"\"", "Sex", f"={of('Class list', 'D')}&\"\""),
             ("Days present", f"={of('Class list', 'E')}&\" of \"&DaysOpen", "Next term begins", "=NextTerm"))
    for row, (one, value, two, other) in enumerate(facts, 4):
        sheet.merge_cells(f"B{row}:D{row}")
        sheet.merge_cells(f"E{row}:F{row}")
        sheet.merge_cells(f"G{row}:H{row}")
        for letter in "ABCDEFGH":
            put(sheet, f"{letter}{row}", box=True)
        put(sheet, f"A{row}", one, fill="sky", box=True, align=LEFT, color=SOFT)
        put(sheet, f"B{row}", value, bold=True, box=True, align=SHRINK)
        put(sheet, f"E{row}", two, fill="sky", box=True, align=LEFT, color=SOFT)
        put(sheet, f"G{row}", other, bold=True, box=True, align=SHRINK)
        sheet.row_dimensions[row].height = 21
    for letter, words in zip("ABCDEFGH", ("Subject", "Test 1", "Test 2", "Exam", "Total", "Grade", "Position", "Remark")):
        put(sheet, f"{letter}8", words, bold=True, fill="deep", box=True, align=LEFT if letter == "A" else MIDDLE)
    for letter, value in zip("ABCDEFGH", ("Out of", "=OutOfTest1", "=OutOfTest2", "=OutOfExam", "=SUM(B9:D9)", None, None, None)):
        put(sheet, f"{letter}9", value, color=SOFT, fill="sky", box=True, align=LEFT if letter == "A" else MIDDLE)
    top = 10
    for row, name in enumerate(subjects, top):
        papers = f"COUNT({of(name, 'C')},{of(name, 'D')},{of(name, 'E')})"
        # A subject the child has no score in at all is left off the card.
        put(sheet, f"A{row}", f"=IF({papers}=0,\"\",'{name}'!B$1)", box=True, align=LEFT)
        for letter, source in zip("BCDEFGH", "CDEFHIJ"):
            put(sheet, f"{letter}{row}", f'=IF({papers}=0,"",IF({of(name, source)}="","-",{of(name, source)}))', box=True, align=MIDDLE,
                bold=letter == "E")
        sheet.row_dimensions[row].height = 19
    row = top + len(subjects) + 1
    for letters, words, formula in (("AB", "Average", f'=IF({of("Broadsheet", average)}="","-",TEXT({of("Broadsheet", average)},"0.00")&"%")'),
                                    ("CDEF", "Position in class", f'=IF({of("Broadsheet", place)}="","-",{of("Broadsheet", place)}&" of "&COUNT(Broadsheet!{average}{FIRST}:{average}{LAST}))')):
        put(sheet, f"{letters[0]}{row}", words, fill="sky", box=True, align=LEFT, color=SOFT)
        for letter in letters[1:]:
            put(sheet, f"{letter}{row}", box=True)
        if letters == "AB":
            put(sheet, f"B{row}", formula, bold=True, box=True, align=MIDDLE)
        else:
            sheet.merge_cells(f"C{row}:E{row}")
            sheet.merge_cells(f"F{row}:H{row}")
            for letter in "FGH":
                put(sheet, f"{letter}{row}", box=True)
            put(sheet, f"F{row}", formula, bold=True, box=True, align=MIDDLE)
    sheet.row_dimensions[row].height = 22
    for words in ("Class teacher's comment", f"{kind['head']}'s comment"):
        row += 2
        across(row, 18)
        put(sheet, f"A{row}", words, color=SOFT, align=LEFT)
        row += 1
        across(row, 34)
        for letter in "ABCDEFGH":
            put(sheet, f"{letter}{row}", mine=True, align=WRAP)
    row += 2
    across(row, 18)
    put(sheet, f"A{row}", f"Signed: {kind['head'].lower()} ..............................................................     Date ..............................", align=LEFT)
    row += 2
    # The scale in one line, the best grade first and only as many as there are: "A1 75 and above, B2 70, ...".
    line = lambda at: f'INDEX(GradeLetter,COUNT(GradeFrom)-{at})&" "&INDEX(GradeFrom,COUNT(GradeFrom)-{at})'  # noqa: E731
    rest = "".join(f'&IF(COUNT(GradeFrom)>{at},", "&{line(at)},"")' for at in range(1, GRADES))
    across(row, 18)
    put(sheet, f"A{row}", f'="Grades: "&IF(COUNT(GradeFrom)=0,"",{line(0)}&" and above"){rest}', color=SOFT, size=9, align=LEFT)
    page(sheet, area=f"A1:H{row}")


def build(kind):
    """The workbook for `kind`, with no figure worked out in it."""
    kind = KINDS[kind]
    book = Workbook()
    book.properties.title, book.properties.creator = kind["title"], "Classnode"
    book.properties.description = "Free class result sheet from www.classnode.co"
    start_here(book, kind)
    class_list(book, kind)
    for at, name in enumerate(kind["subjects"]):
        subject(book, name, kind["scores"][at] if at < len(kind["scores"]) else ())
    average, place = broadsheet(book, kind["subjects"])
    report_card(book, kind, average, place)
    return book


def path(kind):
    return OUT / f"school-result-sheet-{kind}.xlsx"


#: The class in the page's picture. Every name and every mark is made up.
DEMO = ("Adeola Adeyinka", "Amarachi Igwe", "Bilkisu Sani", "Busayo Ogunleye", "Chiamaka Anyanwu", "Chinedu Okoro",
        "Chukwuemeka Okoro", "Damilola Ojo", "Emeka Nwosu", "Funmilayo Osuntokun", "Gbenga Akinwumi", "Hadiza Yakubu",
        "Ibukun Akinola", "Ifeoluwa Bamidele", "Kelechi Nnadi", "Kunle Adebayo", "Lawal Garba", "Maryam Danjuma",
        "Musa Danladi", "Ngozi Eze", "Obinna Anyanwu", "Olamide Balogun", "Oluwaseun Olaniyan", "Rabiu Danladi",
        "Sadiq Bello", "Segun Alabi", "Simisola Ajayi", "Tolu Akande", "Tunde Bakare", "Uche Obi", "Victoria Etim",
        "Yemisi Falola", "Yusuf Abubakar", "Zainab Lawal")


def demo(to):
    """The junior secondary sheet filled in for a made-up class, with one paper still to be marked."""
    from random import Random

    chance, book = Random(11), build("jss")
    first, roll = book["Start here"], book["Class list"]
    first["C6"].value, first["C7"].value = "Crestfield College (Demo)", "JSS 2A"
    strength = {name: chance.uniform(-.22, .3) for name in DEMO}
    for row, name in enumerate(DEMO, FIRST):
        for letter, value in zip("BCDE", (name, f"CFC/{row + 45:03d}", "FM"[row % 2], chance.randint(52, 60))):
            roll[f"{letter}{row}"].value = value
    for title in KINDS["jss"]["subjects"]:
        for row, name in enumerate(DEMO, FIRST):
            for letter, most in zip("CDE", (20, 20, 60)):
                mark = round(most * (.68 + strength[name] * .6 + chance.uniform(-.12, .12)))
                book[title][f"{letter}{row}"].value = max(most // 3, min(most, mark))
    book["Home Economics"][f"E{FIRST + DEMO.index('Emeka Nwosu')}"].value = None
    book.save(to)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--demo"]:
        demo(sys.argv[2])
        raise SystemExit
    OUT.mkdir(parents=True, exist_ok=True)
    for name in sys.argv[1:] or KINDS:
        build(name).save(path(name))
        print(path(name), path(name).stat().st_size, "bytes")
