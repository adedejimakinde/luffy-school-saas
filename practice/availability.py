"""Which practice subjects are public: the ones with enough live questions.

A subject page is only public once its subject has `settings.PRACTICE_MIN_LIVE_QUESTIONS`
live questions (`settings.PRACTICE_MIN_LIVE_QUESTIONS_ENGLISH` for Use of English). Below
that its page still answers, but says noindex, and it is left out of `sitemap.xml`,
`/llms.txt` and the `/tools/cbt-practice/` list. The full mock offers only the subjects
that meet the number, and is itself public only when it can be sat: English and at least
`MOCK_CHOICES` others.

One grouped query on the public schema answers all of it, so the pages, the sitemap and
`/llms.txt` cannot disagree. A subject that drops below the number is out at the next
request; there is no cache to wait for.
"""

from django.conf import settings
from django.db.models import Count

from .models import PracticeQuestion
from .subjects import ENGLISH, HOME, MOCK, MOCK_CHOICES, MOCK_OPTIONS, SUBJECTS


def threshold(slug):
    """The live questions `slug` needs to be public."""
    if slug == ENGLISH:
        return settings.PRACTICE_MIN_LIVE_QUESTIONS_ENGLISH
    return settings.PRACTICE_MIN_LIVE_QUESTIONS


def live_counts():
    """Live questions by subject slug (a subject with none is absent)."""
    rows = PracticeQuestion.objects.live().order_by().values("subject").annotate(n=Count("id"))
    return {row["subject"]: row["n"] for row in rows}


def public_subjects(counts=None):
    """The subjects that meet their number, in the practice's order."""
    counts = live_counts() if counts is None else counts
    return [s for s in SUBJECTS if counts.get(s.slug, 0) >= threshold(s.slug)]


def public_slugs(counts=None):
    return {s.slug for s in public_subjects(counts)}


def mock_options(counts=None):
    """The subjects a mock may add to English: those that are public."""
    slugs = public_slugs(counts)
    return [s for s in MOCK_OPTIONS if s.slug in slugs]


def mock_is_public(counts=None):
    """A mock can be sat only with English and enough other subjects to choose three from."""
    counts = live_counts() if counts is None else counts
    return ENGLISH in public_slugs(counts) and len(mock_options(counts)) >= MOCK_CHOICES


def public_routes():
    """The route names of the practice pages that are public: the choice page, the mock if it can be sat, the subjects that qualify."""
    counts = live_counts()
    routes = [HOME[0]]
    if mock_is_public(counts):
        routes.append(MOCK[0])
    return routes + [s.route for s in public_subjects(counts)]
