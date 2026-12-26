"""The transport pages: three frames with no name in them, and the switch.

Shells on the broadsheet's terms: who may read what is asked by every route they fetch
(`transport.api`), which answers a flat 404 to a refused reader, to a school with transport
off and on the portal. `/setup/transport/` is a plain form and no script, as School sections
is, because Setup has no room for one.
"""

from django.conf import settings
from django.shortcuts import redirect, render

import pages
from academics.services import SETUP_ROLES
from schools.hosts import sign_in_host

from . import access, fleet
from .refusals import NotAllowed

_SHARED = ("web/html.js", "web/http.js")
#: Every module each page loads, entry point last. `pages.import_map()` says why.
TRANSPORT_MODULES = (
    *_SHARED, "web/picker.js", "web/dates.js", "fees/money.js", "transport/file.js", "transport/api.js",
    "transport/states.js", "transport/forms.js", "transport/app.js",
)
BUS_MODULES = (
    *_SHARED, "web/store.js", "web/snapshots.js", "web/offline.js", "marking/outbox.js",
    "transport/file.js", "transport-bus/outbox.js", "transport-bus/api.js", "transport-bus/states.js",
    "transport-bus/app.js",
)
FAMILY_MODULES = (*_SHARED, "transport-family/app.js")

SWITCH = "transport/switch_page.html"


def _frame(request, template, modules):
    return render(request, template, {
        "import_map": pages.import_map(*modules),
        "portal_host": sign_in_host(request),
        "on_school": getattr(request, "school", None) is not None,
        "time_zone": settings.TIME_ZONE,
    })


def transport_page(request):
    return _frame(request, "transport/transport_page.html", TRANSPORT_MODULES)


def bus_page(request):
    return _frame(request, "transport/bus_page.html", BUS_MODULES)


def family_page(request):
    return _frame(request, "transport/family_page.html", FAMILY_MODULES)


def switch_page(request):
    from onboarding.views import _refusal

    refused = _refusal(request, SWITCH, SETUP_ROLES, "setup")
    if refused is not None:
        return refused
    school, problem = request.school, ""
    if request.method == "POST":
        try:
            fleet.switch_as(request.user, school, request.POST.get("on") == "1")
        except NotAllowed as exc:
            problem = str(exc)
        else:
            return redirect("/setup/transport/")
    return render(request, SWITCH, {
        "state": "transport", "current": "setup", "on": school.transport_on,
        "may_switch": access.may_switch(request.user, school), "problem": problem,
    }, status=403 if problem else 200)


__all__ = [
    "BUS_MODULES", "FAMILY_MODULES", "TRANSPORT_MODULES", "bus_page", "family_page", "switch_page", "transport_page",
]
