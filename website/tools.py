"""The free tools on classnode.co: `/tools/` and the class position and grade calculator.

The calculator is public and needs no account. It is a page and a few modules
(`static/website/tools/`), and **everything runs in the browser**: the server
sends the page and the code and never sees a file or a score. `docs/website-tools.md`
says how it works and what holds the privacy promise in place.

Each page's title and description are in `website.views._PAGES`, with the other
public pages, so the sitemap and `/llms.txt` list them from the same place. The
calculator's title is the owner's own wording and is longer than the 60
characters the other titles keep to (`CALCULATOR_TITLE_MAX`).
"""

from django.templatetags.static import static
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_http_methods

import pages

from .contact import contact
from .crawlers import site_url
from . import schema
from .views import site_page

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

#: Three short points under the tool.
POINTS = [
    ("Ties done right",
     "Students on the same total share a position, written with an equals sign: 3rd=, 3rd=, 3rd=. "
     "The next student is 6th, as on a proper report card."),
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
     "They share a position, written with an equals sign. If two students score higher and three "
     "score 89, all three are 3rd=, and the next student is 6th. Totals are compared exactly, so "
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
            "publisher": {"@id": schema.organization_id(site)},
        },
        schema.faq_page(FAQ),
        schema.breadcrumbs(site, CALCULATOR_TRAIL),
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
            "stylesheets": ["website/tools.css"],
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
