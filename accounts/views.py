"""The two sign-in pages, on the portal and on each school's host. No data in either.

Two doors, because there are two ways to prove who you are and they have almost
nothing in common. A guardian signs in with a code on a channel the school
verified — `POST /api/guardian/code/` then `POST /api/guardian/session/`, four
steps and a 202 for a shared handset. A member of staff signs in with a
password — `POST /api/login/`, one step and no chooser. Neither page can be the
other with a flag: the four-step flow has no password field and cannot have
one, and the one-step flow has nothing to keep between requests.

Like the report card page both are **shells**: a frame, a stylesheet and a few
ES modules. Neither holds an account, a child or a school, and neither view
reads anything from the database.

## Two doors each: the portal's, and each school's own

Both pages are mounted on the portal (`urls_public.py`) and on every school's
host (`urls.py`). On the portal they are Classnode's, sign in anybody with an
account and name every school the login reaches, which is what a parent with
children at three schools needs. On a school's host they wear the school and
sign in its members alone, in a session good on that host and nowhere else
(`api._door_school()`, `schools.sessions`). Same pages, same routes, same one
refusal; `docs/sign-in-page.md` has the rest.

## Nothing is remembered on either, and the shared handset is why

The guardian flow holds the number and the code in the page's own memory for the
life of the page — see `static/signin/app.js`. The staff flow holds neither:
there is no second request, so the password goes from the field into the POST
body and is copied nowhere. Neither page uses `sessionStorage`, because one
handset in a household is the case this platform exists for and anything left in
a browser's storage is something the next person to pick up the phone can
replay.
"""

from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

import pages
from schools.demo import single_host
from schools.hosts import portal_host, sign_in_host
from schools.sessions import end_every_session, signed_in_here

from .refusals import SchoolAccessRefused

#: Every module the guardian page loads, entry point last. `pages.import_map()`
#: says why each one has to be listed rather than only the entry point.
MODULES = (
    "web/html.js",
    "web/http.js",
    "web/signout.js",
    "signin/states.js",
    "signin/app.js",
)

#: The staff page's own. It shares `web/` with every other page — one escape
#: rule, one CSRF story and one sign-out for the whole platform, which is what
#: `settings.STATICFILES_DIRS` argues for.
STAFF_MODULES = (
    "web/html.js",
    "web/http.js",
    "web/signout.js",
    "staff-signin/states.js",
    "staff-signin/app.js",
)


def sign_in_page(request):
    """The guardian frame. Takes nothing, reads nothing, tells the caller nothing."""
    return render(
        request,
        "accounts/sign_in.html",
        {"import_map": pages.import_map(*MODULES), **_door_brand(request)},
    )


def staff_sign_in_page(request):
    """The staff frame. Identical in what it holds, which is nothing.

    **"Staff" is what this page is for, not what the route behind it checks.**
    `POST /api/login/` resolves any identifier `User.matching_identifier()`
    knows — an email, a phone number, or a school-issued handle — so a student
    with a password can sign in here too and nothing about the page stops them.
    It is framed for staff because staff are who needed a door and had none;
    claiming it refuses anybody else would be a claim the route does not make.

    Served to whoever opens the URL, like its guardian counterpart. A
    `login_required` on a sign-in page is a door that needs a key.
    """
    return render(
        request,
        "accounts/staff_sign_in.html",
        {"import_map": pages.import_map(*STAFF_MODULES), **_door_brand(request)},
    )


def _door_brand(request) -> dict:
    """The school's crest, name and colour when a door is served on its own host.

    On the portal this is Classnode's and reads nothing: `schools.brand.for_request()`
    answers None before any query. On a school's own host it is that school's, shown
    to anybody, because the host is already the school's own public address.
    """
    from cbt.door_link import cbt_is_on
    from homework.door_link import is_used
    from schools.brand import classnode_href, for_request

    brand = for_request(request, door=True)
    # "Take a test" and "Assignments": only on a school's own host, where `/sit/` is its own
    # exam door and `/assignments/mine/` its pupils' own.
    return {
        "door": True, "brand": brand, "classnode_href": classnode_href(),
        "take_a_test": bool(brand) and cbt_is_on(), "assignments": bool(brand) and is_used(),
    }


#: The roll page's own modules.
ROLL_MODULES = (
    "web/html.js",
    "web/http.js",
    "web/picker.js",
    "web/dates.js",
    "web/classes.js",
    "roll/api.js",
    "roll/states.js",
    "roll/app.js",
)


def roll_page(request):
    """The frame for the roll. Reads one row, holds no child.

    The sixth staff surface. A shell: who may admit and who may place are two
    different questions, asked by `accounts.services` and `academics.services`
    respectively, and a view that rendered the roll would be a third place
    asking them.
    """
    return render(
        request,
        "accounts/roll_page.html",
        {
            "import_map": pages.import_map(*ROLL_MODULES),
            "portal_host": sign_in_host(request),
        },
    )


#: The roll import's own modules.
ROLL_IMPORT_MODULES = (
    "web/html.js",
    "web/http.js",
    "roll-import/api.js",
    "roll-import/states.js",
    "roll-import/app.js",
)


def roll_import_page(request):
    """The frame for importing a roll from a spreadsheet. Holds no child.

    A shell, as the roll is: who may import is `enrolment_api._may_import()`'s
    question, asked by the page's first fetch, and a view that answered it too
    would be a second place asking.
    """
    return render(
        request,
        "accounts/roll_import_page.html",
        {
            "import_map": pages.import_map(*ROLL_IMPORT_MODULES),
            "portal_host": sign_in_host(request),
        },
    )


#: The staff page's own modules.
STAFF_PAGE_MODULES = (
    "web/html.js",
    "web/http.js",
    "web/picker.js",
    "staff/api.js",
    "staff/states.js",
    "staff/app.js",
)


def staff_page(request):
    """The frame for staff invitations. Holds no invitation and no name.

    A shell like the roll: who may see the list is `invite_staff()`'s own
    authority, asked by the API, and a view that rendered the list would be a
    second place asking it. The school's slug is rendered in because the
    invitation routes are addressed by it; it is already in the host.
    """
    school = getattr(request, "school", None)
    return render(
        request,
        "accounts/staff_page.html",
        {
            "import_map": pages.import_map(*STAFF_PAGE_MODULES),
            "portal_host": sign_in_host(request),
            "school_slug": school.slug if school is not None else "",
        },
    )


#: The invitation accept page's own modules.
INVITE_MODULES = (
    "web/html.js",
    "web/http.js",
    "invite/api.js",
    "invite/states.js",
    "invite/app.js",
)


def invitation_page(request, token):
    """The frame for accepting an invitation. Holds no token, name or school.

    On the invited school's own host, where the link now goes
    (`settings.INVITATION_ACCEPT_URL`), and on the portal, where every link
    sent before that went. On a school's host the API answers that school's
    invitations alone (`api._validated`). The page reads the token out of its
    own address and asks the API about it, so the frame served for a real
    token and for a guessed one are the same bytes.

    `no-store`, because the address this was served from is a live credential
    until it is used, and a cached copy of the page is a copy of the address in
    whatever keeps it. The referrer policy (settings.py) already keeps the
    address from leaking to another origin.
    """
    response = render(
        request,
        "accounts/invitation_page.html",
        {"import_map": pages.import_map(*INVITE_MODULES)},
    )
    response["Cache-Control"] = "no-store"
    return response


@require_POST
def sign_out(request):
    """The menu's Sign out: end the session, then go to the staff door.

    A form post and not the API's `/api/logout/`, so the one button in the
    shared menu works on every page without a page's module wiring it up. It is
    still CSRF-checked, by Django's middleware, for the reason the API route
    gives: a sign-out any other origin could trigger would throw away a
    teacher's session in the middle of marking. POST only, so a link or a
    prefetch cannot sign anybody out.

    A session signed in on this school's own door lands back on that door, on
    this host. Any other lands on the portal's staff sign-in, which is on
    another host, so the link is the portal's full name. Where no portal is
    configured it goes back to the page it came from, which draws its own
    "Please sign in"; `next` is checked against this host first, so the form
    cannot be used to send somebody anywhere else.
    """
    here = signed_in_here(request)
    on_a_school = sign_in_host(request) == request.get_host()
    end_every_session(request)
    # On a school's host, back to that school's own door whichever session
    # ended (a portal session sent beside it included): never to the portal.
    # The single-host demo has no other host to send anybody to.
    if here or on_a_school or single_host():
        return HttpResponseRedirect("/staff-sign-in/")
    host = portal_host()
    if host:
        return HttpResponseRedirect(f"//{host}/staff-sign-in/")
    back = request.POST.get("next") or "/"
    if not url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}):
        back = "/"
    return HttpResponseRedirect(back)


def server_error(request):
    """The 500 page, in the school's crest and name where that can be read.

    Django's own handler renders it with no context. This tries once with the
    request, so a school's host wears the school; if anything at all goes wrong
    (the database being the likeliest) it falls back to that handler.
    """
    from django.views.defaults import server_error as default

    try:
        return render(request, "500.html", status=500)
    except Exception:
        return default(request)


def refused(request, exception=None):
    """The 403 page, which says what happened and whether anything fixes it.

    Issue #122. `SchoolAccessMiddleware` has always raised `PermissionDenied`
    carrying a sentence written for the person it refuses, and with no
    `403.html` in the repository Django's default handler rendered
    `ERROR_PAGE_TEMPLATE` with empty `details` and threw the sentence away.

    **The remedy is read off the exception's type, never off its text.**
    `accounts.refusals` says why at length: the two refusals this middleware
    raises are one password apart and infinitely far apart respectively, and a
    template branching on prose would start offering the wrong one the day
    somebody reworded a sentence.

    Three things are deliberately narrow here.

    `detail` **and** the remedy are both gated on `SchoolAccessRefused`, and on
    the same `isinstance` rather than on two tests that could disagree. Any
    other `PermissionDenied` — from the admin, from a future view — renders the
    page with no sentence and no remedy: an arbitrary exception's `str()` is
    written for whoever debugs it, and an error page is not where to start
    trusting that. Reading the attribute off whatever arrived with `getattr()`
    was the first shape of this, and it would have offered the staff door to a
    class that merely happened to carry the name.

    `portal_host()` is called **only** when a password is the remedy. It is a
    database query, and a page answering a refusal should not make one it has
    no use for.

    And there is no link when that query comes back empty. A deployment with no
    primary `Domain` for the public schema gets the sentence without the link,
    which is the rule `schools.hosts.portal_host()` states and the card page
    already keeps: a dead link is worse than being told to go back the way you
    came.
    """
    ours = isinstance(exception, SchoolAccessRefused)
    a_password_fixes_it = ours and exception.a_password_fixes_it
    return render(
        request,
        "403.html",
        {
            "detail": str(exception) if ours else "",
            "a_password_fixes_it": a_password_fixes_it,
            "portal_host": sign_in_host(request) if a_password_fixes_it else "",
        },
        status=403,
    )


def csrf_failed(request, reason=""):
    """The page Django shows when a form's CSRF check fails (`CSRF_FAILURE_VIEW`).

    Django's own is a bare "Forbidden (403) CSRF verification failed" with a
    paragraph about cookies. In practice it is an expired page: a form left open
    past the session, or a browser that will not keep the cookie. So it says that
    in one sentence and offers the page again, which is a plain link to the path
    that was posted to: a GET, never a repeat of the POST. `reason` is for the
    log, and Django has already logged it; it is not shown.
    """
    return render(
        request, "csrf_failure.html", {"retry_path": request.path}, status=403
    )


__all__ = [
    "sign_in_page",
    "staff_sign_in_page",
    "roll_page",
    "staff_page",
    "invitation_page",
    "refused",
    "csrf_failed",
    "ROLL_MODULES",
    "STAFF_PAGE_MODULES",
    "INVITE_MODULES",
    "MODULES",
    "STAFF_MODULES",
]
