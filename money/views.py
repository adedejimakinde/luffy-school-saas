"""The four money pages: frames, and no figure in them.

Shells on the fee book's terms. Who may read is asked by every route they fetch
(`money.api`), which answers a flat 404 to everybody else, so a frame says only whether
the host is a school's. No `login_required`: a redirect on a guessable URL is an oracle.
"""

from django.shortcuts import render

import pages
from schools.hosts import sign_in_host

_SHARED = ("web/html.js", "web/http.js", "fees/money.js", "money/api.js", "money/states.js")
#: Every module each page loads, entry point last. `pages.import_map()` says why.
MONEY_MODULES = (*_SHARED, "money/app.js")
DEBTORS_MODULES = (*_SHARED, "money/chooser.js", "web/picker.js", "money/debtors-app.js")
EXPENSES_MODULES = (*_SHARED, "money/chooser.js", "web/picker.js", "web/dates.js", "money/expenses-app.js")
INCOME_MODULES = (*_SHARED, "money/chooser.js", "web/picker.js", "web/dates.js", "money/income-app.js")


def _frame(request, title, modules):
    return render(request, "money/page.html", {
        "title": title,
        "entry": modules[-1],
        "with_picker": "web/picker.js" in modules,
        "with_dates": "web/dates.js" in modules,
        "import_map": pages.import_map(*modules),
        "portal_host": sign_in_host(request),
        "on_school": getattr(request, "school", None) is not None,
    })


def money_page(request):
    return _frame(request, "Money", MONEY_MODULES)


def debtors_page(request):
    return _frame(request, "Debtor list", DEBTORS_MODULES)


def expenses_page(request):
    return _frame(request, "Expenses", EXPENSES_MODULES)


def income_page(request):
    return _frame(request, "Income and expenses", INCOME_MODULES)


__all__ = [
    "DEBTORS_MODULES", "EXPENSES_MODULES", "INCOME_MODULES", "MONEY_MODULES", "debtors_page", "expenses_page",
    "income_page", "money_page",
]
