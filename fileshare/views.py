"""The file share's two pages: frames, with no file and no name in them.

`/shared/` is the staff page and `/shared/family/` a parent's, which has no staff menu.
No `login_required`: a redirect on a guessable URL is an oracle. Everything drawn comes
from `fileshare.api`, which asks who is there every time.
"""

from django.shortcuts import render

import pages
from schools.hosts import sign_in_host

#: Every module each page loads, entry point last. `pages.import_map()` says why.
_BOTH = ("web/html.js", "web/http.js", "shared/api.js", "shared/words.js", "shared/received.js")
SHARED_MODULES = (*_BOTH, "shared/photo.js", "shared/send.js", "shared/sent.js", "shared/app.js")
FAMILY_MODULES = (*_BOTH, "shared-family/app.js")


def _frame(request, template, modules):
    return render(
        request, template, {"import_map": pages.import_map(*modules), "portal_host": sign_in_host(request)}
    )


def shared_page(request):
    return _frame(request, "fileshare/page.html", SHARED_MODULES)


def family_page(request):
    return _frame(request, "fileshare/family_page.html", FAMILY_MODULES)


__all__ = ["FAMILY_MODULES", "SHARED_MODULES", "family_page", "shared_page"]
