"""The two pages: frames, with no post, no child and no mark in them.

`/assignments/` is the staff page. `/assignments/mine/` is a parent's and a pupil's, with no
staff menu, and holds the pupil's sign-in. No `login_required`: a redirect on a guessable
URL is an oracle. Everything drawn comes from `homework.api` and `homework.home_api`, which
ask who is there every time.
"""

from django.http import Http404
from django.shortcuts import render

import pages
from schools import brand
from schools.hosts import sign_in_host

#: Every module each page loads, entry point last. `pages.import_map()` says why.
STAFF_MODULES = (
    "web/html.js",
    "web/http.js",
    "web/picker.js",
    "web/dates.js",
    "shared/api.js",
    "shared/photo.js",
    "shared/words.js",
    "assignments/files.js",
    "assignments/api.js",
    "assignments/post.js",
    "assignments/mark.js",
    "assignments/ca.js",
    "assignments/app.js",
)
HOME_MODULES = (
    "web/html.js",
    "web/http.js",
    "shared/api.js",
    "shared/photo.js",
    "shared/words.js",
    "assignments/files.js",
    "assignments-home/api.js",
    "assignments-home/states.js",
    "assignments-home/draft.js",
    "assignments-home/app.js",
)


def staff_page(request):
    return render(
        request, "homework/page.html",
        {"import_map": pages.import_map(*STAFF_MODULES), "portal_host": sign_in_host(request)},
    )


def home_page(request):
    if getattr(request, "school", None) is None:
        raise Http404("Assignments are on each school's own address.")
    return render(
        request, "homework/home_page.html",
        {
            "import_map": pages.import_map(*HOME_MODULES),
            "portal_host": sign_in_host(request),
            "school_brand": brand.for_request(request, door=True),
        },
    )


__all__ = ["HOME_MODULES", "STAFF_MODULES", "home_page", "staff_page"]
