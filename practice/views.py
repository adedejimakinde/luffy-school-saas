"""The free CBT practice on the public site: `/tools/cbt-practice/`, a page per subject,
the full mock, and the two small routes the page calls (`docs/cbt-practice.md`).

**No school, no login.** These views run on the site host, whose connection stays on
the public schema (`schools.middleware`), and they import no model but this app's own,
which lives there too. `practice/tests/test_separation.py` holds that: no query of a
practice request names a school's schema or table.

**No person.** The paper is drawn and sent; the answers and the score never come back.
The writes are `count`, which adds one to a number (`practice.paper.count`) and keeps
nothing about who asked: no address, no cookie, no time but the day; and the paper's
note of the day a question is first served (`first_served_on`), about the question alone.

**A question's picture** is `picture`, sent only while a live question names it
(`practice.pictures.sendable`), from the platform's own files, as a blog post's picture is.
"""

import json

from django.conf import settings
from django.http import Http404, HttpResponse, JsonResponse
from django.templatetags.static import static
from django.urls import reverse
from django.utils.safestring import mark_safe
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

import pages
from website import schema
from website.crawlers import NOINDEX, site_url
from website.views import site_page

from . import paper as papers
from . import pictures
from .subjects import (
    BY_SLUG, CTA, ENGLISH, HOME, HOME_FAQ, MOCK, MOCK_FAQ, MOCK_OPTIONS, MOCK_QUESTIONS, MOCK_SECONDS,
    NOT_AFFILIATED, SUBJECTS, duration_words,
)

#: Every module the practice page can load, entry point last (`pages.import_map`,
#: `tests/test_pages.py`). The page itself asks only for `app.js` and what it imports
#: (`ready.js`, `store.js`, `web/html.js`); the exam screen and its result (`exam.js` and
#: what it imports) are fetched at Start, with the paper, which is why they are in the
#: map and not in the page's weight (`practice/tests/test_pages.py`). The exam screen's
#: own parts (`static/sit/`) are the school's exam screen, reused.
PRACTICE_MODULES = (
    "web/html.js",
    "web/maths.js",
    "sit/clock.js",
    "sit/calculator.js",
    "sit/screen.js",
    "practice/paper.js",
    "practice/states.js",
    "practice/exam.js",
    "practice/store.js",
    "practice/ready.js",
    "practice/app.js",
)
#: What the page asks for before Start: the entry and its static imports.
BEFORE_START = ("web/html.js", "practice/store.js", "practice/ready.js", "practice/app.js")

#: The exam screen's stylesheet, then the practice's own few lines.
STYLESHEETS = ["sit/sit.css", "practice/practice.css"]

TRAIL = [("Home", "/"), ("Free tools", "/tools/"), ("JAMB CBT practice", "/tools/cbt-practice/")]


def _app(canonical, name, description):
    """The WebApplication node: free, in a browser, in naira."""
    site = site_url()
    return {
        "@type": "WebApplication",
        "name": name,
        "url": canonical,
        "description": description,
        "applicationCategory": "EducationalApplication",
        "operatingSystem": "Any, in a web browser",
        "browserRequirements": "Requires JavaScript",
        "inLanguage": schema.LANGUAGE,
        "isAccessibleForFree": True,
        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "NGN"},
        "publisher": {"@id": schema.organization_id(site)},
    }


def _links(current=""):
    """Every subject page, as (path, name, questions), less the one shown."""
    return [(s.path, s.name, s.questions) for s in SUBJECTS if s.slug != current]


def _tool(request, root, **more):
    """What every practice page carries for the test itself."""
    return {
        "nav_tools": True,
        "stylesheets": STYLESHEETS,
        "import_map": mark_safe(pages.import_map(*PRACTICE_MODULES)),
        "app_script": static("practice/app.js"),
        "not_affiliated": NOT_AFFILIATED,
        "cta": CTA,
        "cta_href": reverse("site-cbt", urlconf=settings.SITE_URLCONF),
        "root": {
            "paper": reverse("site-cbt-practice-paper", urlconf=settings.SITE_URLCONF),
            "count": reverse("site-cbt-practice-count", urlconf=settings.SITE_URLCONF),
            **root,
        },
        **more,
    }


@require_http_methods(["GET", "HEAD"])
def home(request):
    """`/tools/cbt-practice/`: choose one subject or the full mock."""
    canonical = site_url() + request.path
    return site_page(
        request,
        "practice/home.html",
        {
            "nav_tools": True,
            "stylesheets": ["practice/practice.css"],
            "not_affiliated": NOT_AFFILIATED,
            "subjects": _links(),
            "mock_questions": MOCK_QUESTIONS,
            "mock_duration": duration_words(MOCK_SECONDS),
            "faq": HOME_FAQ,
            "cta": CTA,
            "cta_href": reverse("site-cbt", urlconf=settings.SITE_URLCONF),
            "nodes": [
                _app(canonical, "Free JAMB CBT Practice", HOME[2]),
                schema.faq_page(HOME_FAQ),
                schema.breadcrumbs(site_url(), TRAIL),
            ],
        },
    )


@require_http_methods(["GET", "HEAD"])
def subject_page(request):
    """`/tools/cbt-practice/<subject>/`: one subject at UTME pace. The route names the subject."""
    subject = BY_SLUG[request.resolver_match.url_name.removeprefix("site-cbt-practice-")]
    canonical = site_url() + request.path
    faq = subject.faq()
    return site_page(
        request,
        "practice/test.html",
        _tool(
            request,
            {
                "mode": "subject",
                "subject": subject.slug,
                "name": subject.name,
                "questions": subject.questions,
                "duration": subject.duration,
            },
            subject=subject,
            h1=subject.h1,
            intro=subject.intro,
            facts=[
                ("Questions", subject.questions),
                ("Time", subject.duration),
                ("Calculator", "On screen"),
            ],
            faq=faq,
            faq_title=f"Questions about the {subject.name} practice",
            subjects=_links(subject.slug),
            nodes=[
                _app(canonical, f"JAMB {subject.name} CBT Practice Test", subject.description),
                schema.faq_page(faq),
                schema.breadcrumbs(site_url(), [*TRAIL, (subject.name, subject.path)]),
            ],
        ),
    )


@require_http_methods(["GET", "HEAD"])
def mock(request):
    """`/tools/cbt-practice/mock/`: English and three chosen subjects, 180 questions in 2 hours."""
    canonical = site_url() + request.path
    english = BY_SLUG[ENGLISH]
    return site_page(
        request,
        "practice/test.html",
        _tool(
            request,
            {
                "mode": "mock",
                "english": english.slug,
                "english-name": english.name,
                "options": json.dumps([{"slug": s.slug, "name": s.name} for s in MOCK_OPTIONS]),
            },
            h1="Free JAMB UTME mock exam on a CBT screen",
            intro=(
                f"Sit a full UTME mock: {english.name} and three subjects you choose, {MOCK_QUESTIONS} "
                f"questions in {duration_words(MOCK_SECONDS)}, with the timer, question grid, subject tabs "
                "and calculator of a CBT exam. You get a score out of 100 for each subject, a total out "
                "of 400, and every answer explained."
            ),
            facts=[
                ("Questions", MOCK_QUESTIONS),
                ("Time", duration_words(MOCK_SECONDS)),
                ("Subjects", f"{english.name} and 3 you choose"),
            ],
            faq=MOCK_FAQ,
            faq_title="Questions about the full mock",
            subjects=_links(),
            nodes=[
                _app(canonical, "JAMB UTME Mock Exam", MOCK[2]),
                schema.faq_page(MOCK_FAQ),
                schema.breadcrumbs(site_url(), [*TRAIL, ("Full UTME mock", "/tools/cbt-practice/mock/")]),
            ],
        ),
    )


def _json(body, status=200):
    response = JsonResponse(body, status=status)
    response["Cache-Control"] = "no-store"
    response["X-Robots-Tag"] = NOINDEX
    return response


@require_GET
def paper(request):
    """A fresh paper of live questions, with its answers: the test is marked in the browser.

    `?mode=subject&subjects=biology`, or `?mode=mock&subjects=use-of-english,physics,chemistry,biology`.
    Never kept by a cache: every Start draws again.
    """
    subjects = [s for s in request.GET.get("subjects", "").split(",") if s]
    try:
        body = papers.draw(request.GET.get("mode", ""), subjects)
    except papers.NoQuestions as exc:
        return _json({"detail": str(exc)}, 404)
    except papers.Refused as exc:
        return _json({"detail": str(exc)}, 400)
    return _json(body)


@csrf_exempt
@require_POST
def count(request):
    """One more test started or finished. Keeps a number and nothing about who sent it.

    Exempt from the CSRF check because there is nothing to forge: no session, no
    account and no data of anybody's, only a count. It must still be JSON, so a form on
    another site cannot send it without the browser asking first.
    """
    if request.content_type != "application/json":
        return _json({"detail": "Send the count as JSON."}, 415)
    try:
        body = json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        body = None
    if not isinstance(body, dict):
        return _json({"detail": "Send the count as JSON."}, 400)
    try:
        papers.count(body.get("event"), body.get("mode"), body.get("subjects"))
    except papers.Refused as exc:
        return _json({"detail": str(exc)}, 400)
    response = HttpResponse(status=204)
    response["Cache-Control"] = "no-store"
    response["X-Robots-Tag"] = NOINDEX
    return response


@require_http_methods(["GET", "HEAD"])
def picture(request, key, small=False):
    """A live question's picture, as WebP: `/tools/cbt-practice/pictures/<key>.webp`, or `-small.webp`.

    Anything else is a 404: a draft's or a retired question's picture, a key no question
    names, one still being drawn. Kept by a browser for an hour, so a test that loses its
    network keeps the pictures it has shown, and a picture whose question is retired stops
    being sent here at once and in a browser within the hour.
    """
    from files.views import send

    stored = pictures.sendable(key)
    if stored is None:
        raise Http404("No such picture.")
    response = send(stored, "small.webp" if small else "full.webp", cache_control="public, max-age=3600")
    response["X-Robots-Tag"] = NOINDEX
    return response


@require_http_methods(["GET", "HEAD"])
def picture_small(request, key):
    return picture(request, key, small=True)
