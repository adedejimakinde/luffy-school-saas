"""The timetable's four pages: frames, and no lesson in them.

Shells on the broadsheet's terms. Who may read what is asked by every route the pages
fetch (`timetable.api`), and those answer a flat 404 both to a refused reader and on the
portal, so the one thing a frame says is whether the host is a school's. No
`login_required`, because a redirect on a guessable URL is an oracle.
"""

from django.shortcuts import render

import pages
from schools.hosts import sign_in_host

#: Every module each page loads, entry point last. `pages.import_map()` says why.
_SHARED = ("web/html.js", "web/http.js")
TIMETABLE_MODULES = (
    *_SHARED, "web/picker.js", "timetable/api.js", "timetable/grid.js", "timetable/select.js",
    "timetable/states.js", "timetable/editor.js", "timetable/app.js",
)
SETUP_MODULES = (
    *_SHARED, "web/picker.js", "timetable/api.js", "timetable/select.js", "timetable/states.js",
    "timetable-setup/states.js", "timetable-setup/app.js",
)
MINE_MODULES = (*_SHARED, "timetable/api.js", "timetable/grid.js", "timetable/states.js", "timetable-mine/app.js")
FAMILY_MODULES = (
    *_SHARED, "timetable/api.js", "timetable/grid.js", "timetable/states.js", "timetable-family/app.js",
)


def _frame(request, template, modules):
    return render(
        request,
        template,
        {
            "import_map": pages.import_map(*modules),
            "portal_host": sign_in_host(request),
            "on_school": getattr(request, "school", None) is not None,
        },
    )


def timetable_page(request):
    return _frame(request, "timetable/timetable_page.html", TIMETABLE_MODULES)


def timetable_setup_page(request):
    return _frame(request, "timetable/setup_page.html", SETUP_MODULES)


def mine_page(request):
    return _frame(request, "timetable/mine_page.html", MINE_MODULES)


def family_page(request):
    return _frame(request, "timetable/family_page.html", FAMILY_MODULES)


__all__ = [
    "FAMILY_MODULES",
    "MINE_MODULES",
    "SETUP_MODULES",
    "TIMETABLE_MODULES",
    "family_page",
    "mine_page",
    "timetable_page",
    "timetable_setup_page",
]
