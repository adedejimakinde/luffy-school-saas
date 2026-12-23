"""The staff page, `/applicants/`: a frame, a stylesheet and a few modules.

No `login_required`, because a redirect on a guessable URL is an oracle.
`admissions.api` asks who is asking before it reads anything, and answers 403 to
everybody but the three roles in `admissions.access`.
"""

import pages
from django.shortcuts import render

from schools.hosts import sign_in_host

#: The page's modules, entry point last.
APPLICANTS_MODULES = (
    "web/html.js",
    "web/http.js",
    "web/picker.js",
    "applicants/api.js",
    "applicants/panels.js",
    "applicants/states.js",
    "applicants/app.js",
)


def applicants_page(request):
    return render(
        request,
        "admissions/page.html",
        {"import_map": pages.import_map(*APPLICANTS_MODULES), "portal_host": sign_in_host(request)},
    )


__all__ = ["APPLICANTS_MODULES", "applicants_page"]
