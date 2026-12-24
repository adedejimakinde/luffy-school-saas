"""Which solution page a blog post is about, and which posts a solution page points to.

Internal links are how a search engine, and an AI answer tool, learns which page
is the home of a subject. So every post links to the one solution page it is most
about (`landing_for`), and every solution page links to the posts that are about
it (`posts_for`). Nothing is typed in twice and no editor has to remember: the
match is made from what a post says, by the stems below.

A post scores for a page by the stems found in its title and tags (weight 3), its
summary and search description (weight 2) and its body (weight 1, a stem counted
at most three times). The page with the highest score wins; a tie goes to the page
listed first in `STEMS`; a post that matches none is about the homepage.

There is no `/tools/` section on the site yet, so there are no tool pages to link
to. When there is one, its pages join `STEMS` and the same two functions link them.
"""

import re

from django.conf import settings
from django.urls import reverse

from . import landing as solutions

#: Each solution page and the word stems that say a post is about it, in tie-break order.
STEMS = {
    "site-result-computation": (
        "result", "report card", "report sheet", "broadsheet", "grade", "grading", "score", "position",
        "continuous assessment", "ogun", "ogsera", "marking", "transcript",
    ),
    "site-cbt": (
        "cbt", "computer-based", "computer based", "online test", "exam", "question bank", "jamb",
        "waec", "neco", "item analysis",
    ),
    "site-school-result-checker": (
        "result checker", "checker", "pin slip", "scratch card", "check result", "check their result",
    ),
    "site-fees": (
        "fee", "payment", "bursar", "debt", "outstanding", "receipt", "arrears", "tuition", "owing",
    ),
    "site-school-website": (
        "website", "web site", "gallery", "online presence", "school site",
    ),
    "site-accounting": (
        "expense", "expenditure", "accounting", "bookkeeping", "debtor", "salaries", "diesel",
    ),
    "site-admissions": ("admission", "applicant", "entrance exam", "offer letter", "enrolment"),
    "site-timetable": ("timetable", "bell schedule", "double period"),
    "site-attendance": ("attendance", "absent", "absence", "truancy", "class register"),
    "site-id-cards": ("id card", "identity card", "qr code"),
    "site-app": ("school app", "mobile app", "home screen", "app store", "play store"),
    "site-nursery-primary": ("nursery", "primary school", "primary 6", "common entrance", "kindergarten"),
    "site-best-software": ("school management software", "school management system", "school software"),
    "site-lagos": ("lagos",),
    "site-excel-vs-software": ("excel", "spreadsheet", "manual", "paper record"),
    "site-pricing": ("pricing", "price", "naira", "per student", "free first term"),
}

#: Where a post that matches nothing is sent: the homepage, which is about everything.
HOME = ("site-home", "School management software in Nigeria: Classnode",
        "Results, fees and registers for Nigerian secondary schools.")

#: How many recent posts are looked at when a solution page asks for its posts.
LOOKBACK = 60


def _count(stem, text, cap=None):
    found = len(re.findall(rf"(?<![a-z]){re.escape(stem)}", text))
    return min(found, cap) if cap else found


def scores(post):
    """`{route name: score}` for every solution page, for `post`."""
    headline = " ".join([post.title, " ".join(post.tags or [])]).lower()
    summary = " ".join([post.summary, post.seo_title, post.seo_description]).lower()
    body = (post.body or "").lower()
    return {
        name: sum(
            3 * _count(stem, headline) + 2 * _count(stem, summary) + _count(stem, body, cap=3)
            for stem in stems
        )
        for name, stems in STEMS.items()
    }


def landing_for(post):
    """The solution page `post` is most about, as `{"href", "label", "line"}`.

    The homepage when the post is about none of them.
    """
    found = scores(post)
    best = max(STEMS, key=lambda name: found[name])  # first of equals wins
    if found[best] == 0:
        name, label, line = HOME
    else:
        name, label, line = next(entry for entry in solutions.SOLUTIONS if entry[0] == best)
        line = solutions.fill(line)
    return {"href": reverse(name, urlconf=settings.SITE_URLCONF), "label": label, "line": line}


def posts_for(name, limit=3):
    """The published posts most about the solution page `name`: `[(address, title), ...]`, best first.

    Only posts that score for the page at all, ties to the newest. An empty list
    while there are none, and the template then draws nothing.
    """
    from blog.models import Post

    recent = list(
        Post.objects.published()
        .order_by("-published_at", "-id")
        .only("slug", "title", "summary", "seo_title", "seo_description", "tags", "body")[:LOOKBACK]
    )
    ranked = [(scores(post)[name], position, post) for position, post in enumerate(recent)]
    ranked = [entry for entry in ranked if entry[0] > 0]
    ranked.sort(key=lambda entry: (-entry[0], entry[1]))
    return [(reverse("blog-post", args=[post.slug], urlconf=settings.SITE_URLCONF), post.title)
            for _, _, post in ranked[:limit]]


__all__ = ["HOME", "STEMS", "landing_for", "posts_for", "scores"]
