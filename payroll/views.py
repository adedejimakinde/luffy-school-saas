"""The payroll pages: frames, with no name and no figure in them.

`/payroll/` and the two under it are the office's; `/payslips/` is a member of staff's own.
What each may show is asked by every route it fetches (`payroll.api`), which answers a flat
404 to everybody else. No `login_required`: a redirect on a guessable URL is an oracle.
"""

from django.shortcuts import render

import pages
from schools.hosts import sign_in_host

_SHARED = ("web/html.js", "web/http.js", "fees/money.js", "money/api.js", "money/states.js", "payroll/states.js")
#: Every module each page loads, entry point last. `pages.import_map()` says why.
PAYROLL_MODULES = (*_SHARED, "web/picker.js", "payroll/app.js")
STAFF_MODULES = (*_SHARED, "web/picker.js", "web/dates.js", "payroll/staff-app.js")
RUN_MODULES = (*_SHARED, "payroll/slip.js", "web/picker.js", "payroll/run-app.js")
PAYSLIPS_MODULES = (*_SHARED, "payroll/slip.js", "payslips/app.js")


def _frame(request, title, modules, current="payroll"):
    return render(request, "payroll/page.html", {
        "title": title,
        "current": current,
        "entry": modules[-1],
        "with_picker": "web/picker.js" in modules,
        "with_dates": "web/dates.js" in modules,
        "import_map": pages.import_map(*modules),
        "portal_host": sign_in_host(request),
        "on_school": getattr(request, "school", None) is not None,
    })


def payroll_page(request):
    return _frame(request, "Payroll", PAYROLL_MODULES)


def staff_page(request):
    return _frame(request, "Payroll staff", STAFF_MODULES)


def run_page(request):
    return _frame(request, "Payroll run", RUN_MODULES)


def payslips_page(request):
    return _frame(request, "Your payslips", PAYSLIPS_MODULES, "payslips")


__all__ = [
    "PAYROLL_MODULES", "PAYSLIPS_MODULES", "RUN_MODULES", "STAFF_MODULES", "payroll_page", "payslips_page",
    "run_page", "staff_page",
]
