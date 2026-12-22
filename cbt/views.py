"""The exam slips screen: a frame, and not a PIN in it.

A shell like every staff page (`gradebook/views.py` says why): a frame, a stylesheet
and a few ES modules, with **no `login_required`**, because a redirect on a guessable
URL is an oracle. `cbt.api` asks who is asking before it reads anything.
"""

import pages
from django.shortcuts import render

from schools.hosts import sign_in_host

#: The exam slips page's modules, entry point last.
EXAM_SLIPS_MODULES = (
    "web/html.js",
    "web/http.js",
    "web/picker.js",
    "exam-slips/print.js",
    "exam-slips/api.js",
    "exam-slips/states.js",
    "exam-slips/app.js",
)


#: The Tests page's modules, entry point last.
TESTS_MODULES = (
    "web/html.js",
    "web/maths.js",
    "web/http.js",
    "web/picker.js",
    "web/dates.js",
    "tests/api.js",
    "tests/states.js",
    "tests/app.js",
)


#: A test's results page's modules (CBT step 5), entry point last.
RESULTS_MODULES = (
    "web/html.js",
    "web/maths.js",
    "web/http.js",
    "web/picker.js",
    "test-results/api.js",
    "test-results/states.js",
    "test-results/app.js",
)


#: A test's sitting page's modules, entry point last.
SITTING_MODULES = (
    "web/html.js",
    "web/http.js",
    "web/picker.js",
    "exam-slips/print.js",
    "test-sitting/api.js",
    "test-sitting/states.js",
    "test-sitting/app.js",
)


#: The live view's modules (`docs/cbt.md`, "Live invigilation"), entry point last.
LIVE_MODULES = (
    "web/html.js",
    "web/http.js",
    "test-live/api.js",
    "test-live/states.js",
    "test-live/app.js",
)


#: Choose the questions' modules, entry point last.
CHOOSE_MODULES = (
    "web/html.js",
    "web/maths.js",
    "web/http.js",
    "web/picker.js",
    "test-choose/api.js",
    "test-choose/states.js",
    "test-choose/app.js",
)


#: The mode page's modules (CBT step 6), entry point last.
MODE_MODULES = (
    "web/html.js",
    "web/http.js",
    "web/picker.js",
    "test-mode/api.js",
    "test-mode/states.js",
    "test-mode/app.js",
)


def mode_page(request):
    """The frame for `/tests/mode/`: a draft's mode, a class test, UTME-style practice or
    WASSCE-style objectives, with its subjects and numbers (`docs/cbt.md`, step 6).

    Its own page beside the Tests page, as Choose the questions is. `cbt.bank_api` answers
    only who writes the test, and never the administrator.
    """
    return render(
        request,
        "cbt/test_mode_page.html",
        {
            "import_map": pages.import_map(*MODE_MODULES),
            "portal_host": sign_in_host(request),
        },
    )


def choose_page(request):
    """The frame for `/tests/choose/`: how a draft's questions are chosen (at random, by
    topic, or by hand), with the bank a page at a time.

    Its own page beside the Tests page, as the sitting and the results are, so the Tests
    page stays light. No question is in the frame: `cbt.bank_api` answers only who writes
    the test, and never the administrator.
    """
    return render(
        request,
        "cbt/test_choose_page.html",
        {
            "import_map": pages.import_map(*CHOOSE_MODULES),
            "portal_host": sign_in_host(request),
        },
    )


def sitting_page(request):
    """The frame for `/tests/sitting/`: a test's code, classes, sitting log and exam slips.

    Its own page beside the Tests page, as the results are, so the Tests page stays light.
    No student, code or PIN is in the frame. `cbt.sitting_api` asks who is asking before it
    reads anything, and the slip routes ask again before they print.
    """
    return render(
        request,
        "cbt/test_sitting_page.html",
        {
            "import_map": pages.import_map(*SITTING_MODULES),
            "portal_host": sign_in_host(request),
        },
    )


def live_page(request):
    """The frame for `/tests/live/`: the live view of a running sitting, and with no test
    named, the tests this login invigilates (`docs/cbt.md`, "Live invigilation").

    Its own page, light, for a screen left open in a computer room: no student is in the
    frame, and `cbt.live_api` asks who is asking before it reads one.
    """
    return render(
        request,
        "cbt/test_live_page.html",
        {
            "import_map": pages.import_map(*LIVE_MODULES),
            "portal_host": sign_in_host(request),
        },
    )


def results_page(request):
    """The frame for `/tests/results/`: a test's results, item analysis, release and Send to
    CA. Its own page beside the Tests page, so neither carries the other's modules.

    No score and no question is in the frame. `cbt.results_api` asks who is asking before
    it reads one, and serves the administrator the released scores alone.
    """
    return render(
        request,
        "cbt/test_results_page.html",
        {
            "import_map": pages.import_map(*RESULTS_MODULES),
            "portal_host": sign_in_host(request),
        },
    )


def tests_page(request):
    """The frame for `/tests/`: question banks, setting a test, and approving one.

    No question is in the frame. `cbt.bank_api` asks who is asking before it reads one,
    and never answers the administrator, a bursar, a parent or a student with one.
    """
    return render(
        request,
        "cbt/tests_page.html",
        {
            "import_map": pages.import_map(*TESTS_MODULES),
            "portal_host": sign_in_host(request),
        },
    )


def exam_slips_page(request):
    """The frame for `/exam-slips/`: print exam slips, and the principal names exam officers."""
    return render(
        request,
        "cbt/exam_slips_page.html",
        {
            "import_map": pages.import_map(*EXAM_SLIPS_MODULES),
            "portal_host": sign_in_host(request),
        },
    )


__all__ = [
    "CHOOSE_MODULES",
    "MODE_MODULES",
    "EXAM_SLIPS_MODULES",
    "LIVE_MODULES",
    "RESULTS_MODULES",
    "SITTING_MODULES",
    "TESTS_MODULES",
    "choose_page",
    "mode_page",
    "exam_slips_page",
    "live_page",
    "results_page",
    "sitting_page",
    "tests_page",
]
