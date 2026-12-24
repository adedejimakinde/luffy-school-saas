"""The free Excel result sheets: `/tools/school-result-sheet-template/`.

Three workbooks, for junior secondary, senior secondary and primary, made by `scripts/result_sheet.py`
and served as files. The page says what is in them, how to use them, and the formulas a teacher needs
to build one of their own: how to work out a total, an average, a grade and a position in Excel. Every
formula on the page was worked out in a spreadsheet before it was written here (`FORMULAS`).
"""

from django.templatetags.static import static
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_http_methods

from . import landing, schema
from .crawlers import site_url
from .solution import Shot

PATH = "/tools/school-result-sheet-template/"
NAME = "School Result Sheet Template in Excel"
TITLE = "School Result Sheet Template in Excel (Free) | Classnode"
DESCRIPTION = (
    "Free school result sheet template in Excel for primary and secondary: totals, grades, positions, broadsheet "
    "and report card worked out for you."
)

#: The files, as (what a reader calls it, the file, the name it is saved under).
FILES = (
    ("Download for JSS", "website/tools/templates/school-result-sheet-jss.xlsx", "School result sheet (JSS).xlsx"),
    ("Download for SSS", "website/tools/templates/school-result-sheet-sss.xlsx", "School result sheet (SSS).xlsx"),
    ("Download for primary", "website/tools/templates/school-result-sheet-primary.xlsx",
     "School result sheet (primary).xlsx"),
)

SHEETS = (
    ("Start here", "your school, class and term, what each paper is out of, your grading scale and your rule for a tie."),
    ("Class list", "up to 50 children, typed once. Every other sheet reads the names from it."),
    ("Twelve subject sheets", "Test 1, Test 2 and the exam go in; the total, grade, position and remark come out."),
    ("Broadsheet", "every child and every subject on one A3 page, with averages, positions, and the highest and lowest."),
    ("Report card", "type a number and that child's card is ready to print, with room for both comments."),
)

#: The broadsheet of a made-up class, filled in and printed (`scripts/result_sheet.py --demo`).
PICTURE = Shot(
    "landing-result-sheet",
    "The broadsheet from the free Excel template, filled in for JSS 2A at Crestfield College (Demo), a demo school: twelve "
    "subjects for each child, with the total, the average and the position.",
    640, 298,
)

STEPS = (
    "Open <b>Start here</b> and fill in the white cells. If your tests are out of 15, or your grades are different, change "
    "them there.",
    "Type the class into <b>Class list</b>. The first row is an example, so type over it.",
    "Open each subject and enter the scores. To change a subject, change the title on its sheet.",
    "Leave a cell blank while a paper is still to be marked. The row shows pink until every score is in.",
    "Open <b>Broadsheet</b> and check it, then print it on A3.",
    "Open <b>Report card</b>, type a child's number, write the comments and print. Then type the next number.",
)

#: What to work out, the formula, and what to know about it. Forty children, on rows 2 to 41.
FORMULAS = (
    ("Total", '=IF(COUNT(C2:E2)=3,SUM(C2:E2),"")', "Adds two tests and an exam, and stays empty until all three are in."),
    ("Average", "=AVERAGE(C2:N2)", "Leaves out a blank cell. It counts a zero, so never type 0 for a child who was absent."),
    ("Position", '=COUNTIF(F$2:F$41,">"&F2)+1', "Two children who tie are both 2nd, and the next is 4th. RANK gives the same answer."),
    ("Position, with nobody skipped", "=SUMPRODUCT((F$2:F$41>F2)/COUNTIF(F$2:F$41,F$2:F$41))+1",
     "Two children who tie are both 2nd, and the next is 3rd. Every row must have a total."),
    ("Grade", '=LOOKUP(F2,{0,40,45,50,55,60,65,70,75},{"F9","E8","D7","C6","C5","C4","B3","B2","A1"})',
     "Finds the grade for a total out of 100, in the WAEC style."),
)

FAQ = [
    ("How do I calculate position in Excel?",
     'If the totals are in F2 to F41, type =COUNTIF(F$2:F$41,">"&F2)+1 beside the first child and copy it down. Two '
     "children on the same total share a position. The dollar signs keep the range still as you copy."),
    ("How do I calculate a student's average in Excel?",
     "Type =AVERAGE( and select that student's subject totals, as in =AVERAGE(C2:N2). Excel leaves out blank cells, so "
     "leave a subject blank if the student does not offer it. A zero is counted, and pulls the average down."),
    ("Is there a result sheet template for primary school?",
     "Yes. The primary file has primary subjects, verbal and quantitative reasoning among them, a grading scale from A to "
     "E, and a line for the head teacher's comment."),
    ("Can I change the subjects and the grading scale?",
     "Yes. Change a subject's title on its own sheet, and the broadsheet and the report card follow. The grading scale, the "
     "marks for each paper and the rule for a tie are on the first sheet. The JSS file starts with A to F, and the SSS file "
     "with A1 to F9, in the WAEC style."),
    ("Does it work in Google Sheets or on a phone?",
     "Yes. Upload the file to Google Drive and open it with Google Sheets, or open it in Excel on a phone. It has no macros. "
     "A computer is easier for typing a whole class."),
    ("Is the template free?",
     "Yes. It is free, it needs no sign in, and your class's scores stay on your own device."),
]

TRAIL = [("Home", "/"), ("Free tools", "/tools/"), (NAME, PATH)]


@require_http_methods(["GET", "HEAD"])
def result_sheet(request):
    """The page. The files are static, so nothing a teacher types ever reaches the server."""
    from .views import LASTMOD, site_page, updated

    site = site_url()
    return site_page(
        request,
        "website/tools/result_sheet.html",
        {
            "nav_tools": True,
            "stylesheets": ["website/landing.css", "website/sheets.css"],
            "files": [(label, static(path), name) for label, path, name in FILES],
            "sheets": SHEETS,
            "steps": [mark_safe(step) for step in STEPS],
            "formulas": FORMULAS,
            "picture": landing.picture(PICTURE),
            "faq": FAQ,
            "updated": updated("site-tool-result-sheet"),
            "modified": LASTMOD["site-tool-result-sheet"],
            "nodes": [schema.faq_page(FAQ), schema.breadcrumbs(site, TRAIL)],
        },
    )
