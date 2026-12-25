"""The free tools on classnode.co: `/tools/`, the class position and grade calculator and the exam paper shuffler.

The calculator is public and needs no account. It is a page and a few modules
(`static/website/tools/`), and **everything runs in the browser**: the server
sends the page and the code and never sees a file or a score. `docs/website-tools.md`
says how it works and what holds the privacy promise in place.

Each page's title and description are in `website.views._PAGES`, with the other
public pages, so the sitemap and `/llms.txt` list them from the same place. The
calculator's title is the owner's own wording and is longer than the 60
characters the other titles keep to (`CALCULATOR_TITLE_MAX`).
"""

from datetime import date

from django.templatetags.static import static
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_http_methods

import pages

from .contact import contact
from .crawlers import site_url
from . import schema
from .views import LASTMOD, site_page

#: The calculator's title is longer than the other pages' 60, on purpose: it is
#: the one search phrase the page is for, as the owner wrote it.
CALCULATOR_TITLE_MAX = 80

#: The grade boundaries the page tells teachers (`static/website/tools/calc.js` is the code that applies them).
JSS_SCALE = "A 70 and above, B 60, C 50, D 45, E 40, F below 40"
SSS_SCALE = "A1 75 and above, B2 70, B3 65, C4 60, C5 55, C6 50, D7 45, E8 40, F9 below 40"

#: Every module the calculator loads before it can be used, entry point last
#: (`pages.import_map`, and `tests/test_pages.py`). The readers and writers of
#: Excel, Word and PDF are not here: each is its own module, fetched only when
#: a file of that kind is chosen or a download is pressed, so the page does not
#: carry them. pdf.js (`static/website/tools/pdfjs/`) is fetched only for a PDF.
CALCULATOR_MODULES = (
    "web/html.js",
    "website/tools/calc.js",
    "website/tools/parse.js",
    "website/tools/table.js",
    "website/tools/app.js",
)

#: The modules fetched on demand, each an entry point of its own with no imports (`tests/test_pages.py`).
ON_DEMAND = {
    "open_file": "website/tools/open-file-app.js",
    "download_xlsx": "website/tools/download-xlsx-app.js",
    "open_pdf": "website/tools/open-pdf-app.js",
    "download_pdf": "website/tools/download-pdf-app.js",
    "pdfjs": "website/tools/pdfjs/pdf.min.mjs",
    "pdfjs_worker": "website/tools/pdfjs/pdf.worker.min.mjs",
}

#: The exam paper shuffler, `/tools/exam-paper-shuffler/` (`docs/website-tools.md`). Its title is long on purpose, like the
#: calculator's: the search phrase and the "Type A and Type B" it is for come first.
SHUFFLER_PATH = "/tools/exam-paper-shuffler/"
SHUFFLER_NAME = "Exam Paper Shuffler"
SHUFFLER_TITLE_MAX = 80

#: When the page's words last changed. The page says the month and year and the structured data says this day
#: (`dateModified`), from this one constant, and `website.views.LASTMOD` is it too (a test holds them together).
#: Change it in the same commit that changes what the page says.
SHUFFLER_UPDATED = "2026-12-11"

#: The most questions one set can hold (`static/website/tools/shuffler/parse.js` has the same number).
SHUFFLER_MAX_QUESTIONS = 200

#: Every module the shuffler loads before it can be used (steps 1 and 2), entry point last. The sample, the Word reader, the
#: shuffle with the third step's screen, the A4 layout with the PDF and print, and the Word writer (with the calculator's zip)
#: are fetched only when they are used. `options-app.js` imports only `web/html.js`, which the page already has.
SHUFFLER_MODULES = (
    "web/html.js",
    "website/tools/shuffler/parse.js",
    "website/tools/shuffler/app.js",
)
SHUFFLER_ON_DEMAND = {
    "open_file": ON_DEMAND["open_file"],
    "sample": "website/tools/shuffler/sample-app.js",
    "options": "website/tools/shuffler/options-app.js",
    "zip": ON_DEMAND["download_xlsx"],
    "output": "website/tools/shuffler/output-app.js",
    "docx": "website/tools/shuffler/docx-app.js",
}

#: The short answer under the H1, written to be quoted on its own (40 to 60 words).
SHUFFLER_ANSWER = (
    "The Classnode exam paper shuffler is a free online tool for Nigerian teachers. Paste or upload your "
    "objective questions and it makes Type A, Type B, Type C and Type D versions of the paper, with questions "
    "and options shuffled and an answer key for each type. It runs in your browser, so your questions stay private."
)

#: "How it works": drawn as a numbered list and given to search engines as the HowTo's three steps.
SHUFFLER_STEPS = [
    ("Add your questions",
     "Paste your objective questions, or upload a Word (.docx) or text file. Add the school name, subject, class, "
     "term, time allowed and instructions if you want them on the paper."),
    ("Check the answers",
     "The tool shows every question it found, with its options and the correct answer marked. Fix any text it "
     "could not read, and choose the correct answer from a list for any question that has none."),
    ("Download the papers",
     "Choose 2 to 4 versions and whether to shuffle the questions, the options or both. Then download every paper "
     "and answer key as a PDF, print them, or download a Word file to edit."),
]

SHUFFLER_GETS = [
    "Every type of the question paper, ready to print on A4 with the type in large letters",
    "An answer key for each type",
    "A combined marking sheet that shows the answer in every type side by side",
    "PDF, Word and Print downloads",
]

SHUFFLER_WHY = [
    ("Less copying in crowded exam halls",
     "Students who sit side by side have different papers, so the answer a neighbour writes down is not the answer to the next question."),
    ("The same style WAEC and NECO use",
     "Students already know Type A and Type B papers, so a mock WAEC, NECO or BECE feels like the real exam."),
    ("The same questions for everyone",
     "Every type has the same questions and the same marks, only in a different order, so marking stays fair."),
]

#: Real examples, shown in code type: (what, the ways to write it).
SHUFFLER_FORMATS = [
    ("Question numbers", ["1.", "1)", "(1)", "Q1", "Q1.", "Question 1"]),
    ("Options, on separate lines or all on one line", ["A.", "A)", "(a)", "a)", "A. 40  B. 50  C. 60  D. 70"]),
    ("The correct answer", ["Answer: B", "Ans: B", "*B. 60"]),
]

SHUFFLER_WHO = (
    "Subject teachers, exam officers and vice principals (academics) in JSS and SSS, for class tests, CA tests, "
    "mid-term and terminal exams, and mock WAEC, NECO and BECE papers."
)

SHUFFLER_POINTS = [
    ("Random but repeatable",
     "A paper code decides the shuffle. The same questions with the same code always give the same papers, so you "
     "can reprint them later."),
    ("Answer keys done for you",
     "Every type gets its own answer key, and a marking sheet shows them all together, so you never work out the "
     "new letters by hand."),
    ("Private by design",
     "Your questions are read on your own device. They are never uploaded, logged or stored."),
]

#: The questions, drawn on the page and given to search engines as FAQPage data from this one list. Each answer is a
#: whole sentence that still makes sense when quoted alone.
SHUFFLER_FAQ = [
    ("How do I mark the correct answer?",
     "Put the answer on its own line under the options, as Answer: B or Ans: B, or put an asterisk before the right "
     "option, as in *B. 60. The check step shows the answer it found for every question, and you can choose the "
     "correct answer from a list for any question that has none. The tool never guesses an answer."),
    ("What happens to options like All of the above?",
     "Options such as All of the above, None of the above, Both A and B and A and C stay exactly where you put "
     "them. When an option names other options by letter, the options of that question stay in the order you "
     "wrote them, so the meaning is never broken."),
    ("Can I print the same paper again later?",
     "Yes. Every set of papers has a paper code such as K7M2QX, and the same questions with the same paper code "
     "always give the same papers. To reprint, paste the same questions, choose the same options and type the "
     "same code."),
    ("What happens to pictures in a Word file?",
     "The tool reads the text of your Word file and tells you which questions had a picture, with the number each "
     "one has on every type. It does not copy pictures into the new papers, so add them by hand to those questions."),
    ("Are my questions kept private?",
     "Yes. Everything runs in your browser. Your questions are never sent to our server, never logged and never "
     "stored, and no analytics tool reads them. Close the page or press Start again and they are gone."),
    ("Is it free, and does it work on a phone?",
     "Yes, the exam paper shuffler is free, needs no sign in and has no limit on how many times you use it. It "
     "also works on a phone, because it runs in the browser on a phone, a tablet or a computer, and on a phone "
     "you can download the papers as a PDF."),
    ("Can I edit the papers in Word?",
     "Yes. Press Download as Word and you get a .docx file with every type of the paper, each answer key and the "
     "marking sheet, which you can edit in Word or in any app that opens .docx files before you print it."),
    ("How many questions can I add?",
     f"You can add up to {SHUFFLER_MAX_QUESTIONS} questions at a time, each with 2 to 5 options, and make 2 to 4 "
     "versions of the paper. For a longer exam, make the papers in two parts."),
]

#: Three short points under the tool.
POINTS = [
    ("Ties done right",
     "Students on the same total share a position, written with an equals sign: 3rd=, 3rd=, 3rd=. "
     "The next student is 6th, or 4th if you choose not to skip."),
    ("Blanks are not zeros",
     "A blank, ABS or a dash is a missing score, not nought. That student shows as Incomplete, with "
     "no position, so nobody is ranked on marks they never had."),
    ("Private by design",
     "Your file is read on your own device. The scores are never uploaded, logged or stored, so you "
     "can use a real class list."),
]

#: The five questions, drawn on the page and given to search engines as FAQPage data from this one list.
FAQ = [
    ("How are students with the same total ranked?",
     "They share a position, written with an equals sign. After three students on 3rd=, the next "
     "is 6th, or 4th if you choose \"Next position follows on\". Totals are compared exactly, so "
     "89.4 and 89.5 are not a tie."),
    ("What happens when a score is blank or marked ABS?",
     "A blank, ABS, absent or a dash is not counted as zero. The student shows as Incomplete, gets "
     "no position and is listed last, so everyone else is ranked fairly. Fill in the score in your "
     "sheet and run it again to include them."),
    ("Can I upload a PDF?",
     "Yes, if it is a typed PDF, such as one saved from Word or Excel. We read its text and rebuild "
     "the rows. A scanned or photographed PDF has no text to read, so we say so and ask for the "
     "Excel or Word file. You always see a preview to check before the results."),
    ("What grade boundaries does it use?",
     f"For JSS: {JSS_SCALE}. For SSS, in the WAEC style: {SSS_SCALE}. Schools differ, so check "
     "these against your school's own scale. With several subjects, the grade is on the average."),
    ("Is my class list kept private?",
     "Yes. Everything runs in your browser. The file and the scores are never sent to our server, "
     "never logged and never stored, and no analytics tool reads your table. Close the tab or press "
     "Start again and they are gone."),
]


def _nodes(canonical):
    """What the calculator adds to the site's graph: the app, its questions and its breadcrumbs."""
    site = site_url()
    return [
        {
            "@type": "WebApplication",
            "name": "Class Position and Grade Calculator",
            "url": canonical,
            "description": "Free calculator for Nigerian teachers. Upload or paste a score sheet "
                           "and get totals, grades and class positions, with ties and missing "
                           "scores handled correctly. It runs in the browser and sends nothing to a server.",
            "applicationCategory": "EducationalApplication",
            "operatingSystem": "Any, in a web browser",
            "browserRequirements": "Requires JavaScript",
            "inLanguage": "en-NG",
            "isAccessibleForFree": True,
            "offers": {"@type": "Offer", "price": "0", "priceCurrency": "NGN"},
            "dateModified": LASTMOD["site-tool-class-position"],
            "publisher": {"@id": schema.organization_id(site)},
        },
        schema.faq_page(FAQ),
        schema.breadcrumbs(site, CALCULATOR_TRAIL),
    ]


def _shuffler_nodes(canonical):
    """What the shuffler adds to the site's graph: the app, its questions, its three steps and its breadcrumbs."""
    site = site_url()
    return [
        {
            "@type": "WebApplication",
            "name": SHUFFLER_NAME,
            "url": canonical,
            "description": SHUFFLER_ANSWER,
            "applicationCategory": "EducationalApplication",
            "operatingSystem": "Any, in a web browser",
            "browserRequirements": "Requires JavaScript",
            "inLanguage": "en-NG",
            "isAccessibleForFree": True,
            "offers": {"@type": "Offer", "price": "0", "priceCurrency": "NGN"},
            "dateModified": SHUFFLER_UPDATED,
            "publisher": {"@id": schema.organization_id(site)},
        },
        schema.faq_page(SHUFFLER_FAQ),
        {
            "@type": "HowTo",
            "name": "How to make Type A and Type B exam papers from your objective questions",
            "description": "Add your questions, check the answers and download every type of the paper with its answer key.",
            "step": [
                {"@type": "HowToStep", "position": n, "name": name, "text": text, "url": f"{canonical}#how-it-works"}
                for n, (name, text) in enumerate(SHUFFLER_STEPS, start=1)
            ],
        },
        schema.breadcrumbs(site, SHUFFLER_TRAIL),
    ]


#: Home, the tools, the shuffler: its breadcrumbs.
SHUFFLER_TRAIL = [
    ("Home", "/"),
    ("Free tools", "/tools/"),
    (SHUFFLER_NAME, SHUFFLER_PATH),
]

#: Home, the tools, the calculator: the calculator's breadcrumbs (`schema.breadcrumbs`).
CALCULATOR_TRAIL = [
    ("Home", "/"),
    ("Free tools", "/tools/"),
    ("Class Position and Grade Calculator", "/tools/class-position-calculator/"),
]


@require_http_methods(["GET", "HEAD"])
def tools(request):
    """`/tools/`: the list of free tools: the calculator and the CBT practice (`practice.views`)."""
    site = site_url()
    return site_page(
        request,
        "website/tools/index.html",
        {"nav_tools": True, "nodes": [schema.breadcrumbs(site, CALCULATOR_TRAIL[:2])]},
    )


@require_http_methods(["GET", "HEAD"])
def class_position_calculator(request):
    """`/tools/class-position-calculator/`: public, no account, and nothing leaves the browser."""
    canonical = site_url() + request.path
    return site_page(
        request,
        "website/tools/class_position.html",
        {
            "nav_tools": True,
            "stylesheets": ["website/tools.css", "website/calculator.css"],
            "import_map": mark_safe(pages.import_map(*CALCULATOR_MODULES)),
            "app_script": static("website/tools/app.js"),
            "on_demand": {name: static(path) for name, path in ON_DEMAND.items()},
            "points": POINTS,
            "faq": [(question, answer) for question, answer in FAQ],
            "nodes": _nodes(canonical),
            "jss_scale": JSS_SCALE,
            "sss_scale": SSS_SCALE,
        },
    )


@require_http_methods(["GET", "HEAD"])
def exam_paper_shuffler(request):
    """`/tools/exam-paper-shuffler/`: public, no account, and nothing leaves the browser."""
    canonical = site_url() + request.path
    return site_page(
        request,
        "website/tools/exam_paper_shuffler.html",
        {
            "nav_tools": True,
            "stylesheets": ["website/tools.css", "website/shuffler.css", "website/art-types.css"],
            "import_map": mark_safe(pages.import_map(*SHUFFLER_MODULES)),
            "app_script": static("website/tools/shuffler/app.js"),
            "on_demand": {name: static(path) for name, path in SHUFFLER_ON_DEMAND.items()},
            "answer": SHUFFLER_ANSWER,
            "steps": SHUFFLER_STEPS,
            "gets": SHUFFLER_GETS,
            "why": SHUFFLER_WHY,
            "formats": SHUFFLER_FORMATS,
            "who": SHUFFLER_WHO,
            "points": SHUFFLER_POINTS,
            "faq": [(question, answer) for question, answer in SHUFFLER_FAQ],
            "updated": date.fromisoformat(SHUFFLER_UPDATED).strftime("%B %Y"),
            "updated_iso": SHUFFLER_UPDATED,
            "nodes": _shuffler_nodes(canonical),
        },
    )
