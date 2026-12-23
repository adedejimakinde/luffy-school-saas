"""The sign-up doors: sign up, the code and preparing on the portal; the handoff on the school.

`docs/signup.md` has the whole flow. Each page works with no script at all:
plain forms that post back, and "Preparing your school" asks again by itself
with a meta refresh. A small script makes it better where there is one: the
code button says "Checking your code..." and cannot be sent twice, and
"Preparing your school" asks a status URL quietly instead of reloading. The
other script is Cloudflare's, on the sign-up form, when Turnstile's keys are set.

## The browser stays on the portal until the school is there

Confirming the code never sends the browser to the new school's address in the
same answer. It lands on "Preparing your school" on the portal, which moves on by
itself once the school exists, through a one-time link on the school's address
(`handoff`) that signs the administrator in there and opens the next setup step.
The sign-up stays in this browser's session until then and after: a refresh at
any point comes back to the same screen, and the sign-up form, opened again,
says "You have already created <school>" with a button in.
"""

import math
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import login as start_session
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from accounts import throttling
from accounts.models import SignInScope
from schools.hosts import school_host
from schools.sections import SECTION_CHOICES

from . import service, turnstile
from .models import HeardFrom, Role, SignUp

#: The one script the sign-up's doors load (the code page and "Preparing your
#: school"): no imports, so no import map. Listed for `tests/test_pages.py`.
SIGNUP_FLOW_MODULES = ("signup/signup-flow-app.js",)

#: The session keys of a sign-up in progress: its row, and the address the
#: page says the code went to (also set for a honeypot, which has no row).
SIGNUP_ID = "signup.id"
SIGNUP_EMAIL = "signup.email"
#: Where this browser came from on its first visit to /signup/: the address's
#: `utm_*` and the referring page. Set once, never overwritten, and saved on
#: the sign-up when the form is sent (`service.start`).
SOURCE = "signup.source"
#: The form's fields, as the page shows them back (never the password).
FORM_FIELDS = ("full_name", "role", "school_name", "email", "phone", "heard_from", "referral_code", "agree")


def _referrer(request):
    """The page the browser came from: scheme, host and path, nothing after them.

    Our own pages set `SECURE_REFERRER_POLICY = "same-origin"`, so a link from
    the public site (another host) sends none; search engines and social sites
    usually send their origin."""
    from urllib.parse import urlsplit

    raw = request.META.get("HTTP_REFERER", "")
    try:
        parts = urlsplit(raw)
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return ""
    return f"{parts.scheme}://{parts.netloc}{parts.path}"[:300]


def _note_source(request):
    """Keep the first visit's `utm_*` and referring page in the session, once."""
    if SOURCE in request.session:
        return
    request.session[SOURCE] = {
        "utm_source": request.GET.get("utm_source", "").strip()[:100],
        "utm_medium": request.GET.get("utm_medium", "").strip()[:100],
        "utm_campaign": request.GET.get("utm_campaign", "").strip()[:100],
        "referrer": _referrer(request),
    }


def _support():
    return settings.SIGNUP_INBOX or "hello@classnode.co"


def origin_of(request, host):
    """`scheme://host[:port]` for another host served by this same deployment."""
    port = request.get_port()
    default = "443" if request.is_secure() else "80"
    suffix = "" if str(port) == default else f":{port}"
    return f"{request.scheme}://{host}{suffix}"


def _site(path):
    from website.crawlers import site_url

    return f"{site_url()}{path}"


def _context(request, **extra):
    demo_host = settings.SIGNUP_DEMO_HOST
    context = {
        "support": _support(),
        "sign_in_href": reverse("staff-sign-in"),
        "demo_href": origin_of(request, demo_host) + "/" if demo_host else "",
        "terms_href": _site("/terms/"),
        "privacy_href": _site("/privacy/"),
        "home_href": _site("/"),
    }
    context.update(extra)
    return context


def _pending(request):
    signup_id = request.session.get(SIGNUP_ID)
    if signup_id is None:
        return None
    return SignUp.objects.select_related("school").filter(pk=signup_id).first()


def _confirmed(request):
    """The sign-up this browser confirmed, or None."""
    signup = _pending(request)
    if signup is None or signup.verified_at is None or signup.user_id is None:
        return None
    return signup


def _hold(request, signup):
    """Keep `signup` in this browser's session: every later page finds it there."""
    request.session[SIGNUP_ID] = signup.pk
    request.session[SIGNUP_EMAIL] = signup.email


def _forget(request):
    request.session.pop(SIGNUP_ID, None)
    request.session.pop(SIGNUP_EMAIL, None)


def _onward(signup):
    """Where a confirmed sign-up goes: "already created" once its school exists, else preparing."""
    return redirect("signup-created" if signup.school_id is not None else "signup-preparing")


@never_cache
@require_http_methods(["GET", "POST"])
def sign_up(request):
    closed = not settings.SIGNUP_OPEN
    form = dict.fromkeys(FORM_FIELDS, "")
    if request.method == "GET":
        _note_source(request)
    if request.method == "GET" and request.GET.get("new"):
        # "Sign up another school" on the "already created" screen.
        _forget(request)
        return redirect("signup")
    confirmed = _confirmed(request)
    if request.method == "GET" and confirmed is not None:
        # This browser already made a school: never an empty form again.
        return _onward(confirmed)
    if request.method == "GET" and request.GET.get("again"):
        pending = _pending(request)
        if pending is not None and pending.verified_at is None:
            form.update(
                sections=pending.sections,
                full_name=pending.full_name,
                role=pending.role,
                school_name=pending.school_name,
                phone=pending.phone,
                heard_from=pending.heard_from,
                referral_code=pending.referral_code,
            )
    error = error_field = None
    if request.method == "POST" and not closed:
        form = {key: request.POST.get(key, "").strip() for key in form}
        form["sections"] = request.POST.getlist("sections")
        try:
            signup = service.start(
                request.POST,
                address=throttling.client_address(request),
                confirmed_here=confirmed.pk if confirmed is not None else None,
                source=request.session.get(SOURCE),
            )
        except service.Honeypot:
            request.session.pop(SIGNUP_ID, None)
            request.session[SIGNUP_EMAIL] = form["email"]
            return redirect("signup-code")
        except service.AlreadyCreated as done:
            _hold(request, done.signup)
            return _onward(done.signup)
        except service.Refused as refusal:
            error, error_field = refusal.message, refusal.field
        else:
            _hold(request, signup)
            return redirect("signup-code")
    return render(
        request,
        "signup/sign_up.html",
        _context(
            request,
            form=form,
            error=error,
            error_field=error_field,
            closed=closed,
            roles=Role.choices,
            sections=SECTION_CHOICES,
            heard_choices=HeardFrom.choices,
            turnstile_key=turnstile.site_key(),
        ),
        status=400 if error else 200,
    )


def _into_school(request, signup):
    """Send the new administrator onto their school's own address, signed in there.

    A one-time link (`service.issue_handoff`, `handoff` below): the school's
    host signs them in with a session of its own and opens the next setup step.
    A new link each time, so a refresh or the Continue button always works."""
    token = service.issue_handoff(signup)
    host = school_host(signup.school)
    return HttpResponseRedirect(origin_of(request, host) + reverse("signup-handoff", args=[token]))


@never_cache
@require_http_methods(["GET", "POST"])
def code(request):
    email = request.session.get(SIGNUP_EMAIL)
    if not email:
        return redirect("signup")
    signup = _pending(request)
    if signup is not None and signup.verified_at is not None:
        # Confirmed already (a refresh, a second tap, the back button).
        return redirect("signup-preparing")
    error = None
    if request.method == "POST":
        if signup is None:
            # The honeypot's page: every code is wrong, as it would be.
            error = service.WRONG
        else:
            try:
                signup = service.confirm(signup.pk, request.POST.get("code", ""))
            except service.Refused as refusal:
                error = refusal.message
            else:
                # Always the portal's own page next, never the school's address
                # in this answer: the session keeps the sign-up, so whatever
                # happens on the way, a refresh comes back here.
                return redirect("signup-preparing")
    notice = request.session.pop("signup.notice", None)
    return render(
        request,
        "signup/code.html",
        _context(
            request,
            email=email,
            error=error,
            notice=notice,
            minutes=max(1, round(settings.SIGNUP_CODE_TTL / 60)),
            resend_in=_resend_in(signup),
            open_gmail=email.rsplit("@", 1)[-1].lower() in GMAIL_HOSTS,
        ),
        status=400 if error else 200,
    )


#: Addresses that get an "Open Gmail" button on the code page.
GMAIL_HOSTS = ("gmail.com", "googlemail.com")


def _resend_in(signup):
    """Whole seconds until a new code may be asked for (0 when it may be now)."""
    if signup is None or signup.code_sent_at is None:
        return 0
    ready = signup.code_sent_at + timedelta(seconds=settings.SIGNUP_RESEND_AFTER)
    return max(0, math.ceil((ready - timezone.now()).total_seconds()))


@never_cache
@require_POST
def resend(request):
    signup = _pending(request)
    if signup is None:
        if request.session.get(SIGNUP_EMAIL):
            request.session["signup.notice"] = "We sent a new code."
        return redirect("signup-code" if request.session.get(SIGNUP_EMAIL) else "signup")
    try:
        service.resend(signup)
    except service.Refused as refusal:
        request.session["signup.notice"] = refusal.message
    else:
        request.session["signup.notice"] = "We sent a new code."
    return redirect("signup-code")


@never_cache
def preparing(request):
    """"Preparing your school", until it is there; then onto the school, signed in."""
    signup = _confirmed(request)
    if signup is None:
        return redirect("signup-code" if request.session.get(SIGNUP_EMAIL) else "signup")
    if signup.school_id is not None:
        return _into_school(request, signup)
    return render(request, "signup/preparing.html", _context(request, school_name=signup.school_name))


@never_cache
def preparing_status(request):
    """What "Preparing your school" asks every two seconds: is the school there yet?

    Says yes or no and nothing else; the page then opens `preparing` again,
    which takes the person in."""
    signup = _confirmed(request)
    if signup is None:
        return JsonResponse({"ready": False, "lost": True})
    return JsonResponse({"ready": signup.school_id is not None})


@never_cache
def created(request):
    """"You have already created <school>": this browser's school, with a button in."""
    signup = _confirmed(request)
    if signup is None:
        return redirect("signup")
    if signup.school_id is None:
        return redirect("signup-preparing")
    return render(
        request,
        "signup/created.html",
        _context(request, school_name=signup.school.name, school_host=school_host(signup.school)),
    )


# -- The one-time link onto the new school's own host -----------------------------


@never_cache
def handoff(request, token):
    """`/welcome/<token>/` on the school's host: sign the new administrator in, open setup.

    The token works once and for `SIGNUP_HANDOFF_TTL` seconds, for this school
    only (`service.use_handoff`). A spent or stale link is harmless: somebody
    already signed in here as a member goes on to the steps, anybody else is
    shown the school's own sign-in."""
    from accounts.signin import belongs_at
    from schools.brand import classnode_href, for_request as brand_for
    from schools.sessions import begin_school_session, bind_to_school

    school = getattr(request, "school", None)
    if school is None:
        from django.http import Http404

        raise Http404("This link is for a school's own address.")
    user = service.use_handoff(token, school)
    if user is not None and belongs_at(user, school):
        begin_school_session(request)
        start_session(request, user, backend="accounts.backends.IdentifierBackend")
        bind_to_school(request, school)
        return redirect("start-here")
    if request.user.is_authenticated and belongs_at(request.user, school):
        return redirect("start-here")
    return render(
        request,
        "signup/handoff.html",
        {
            "brand": brand_for(request, door=True),
            "classnode_href": classnode_href(),
            "school_name": school.name,
            "sign_in_href": reverse("school-staff-sign-in"),
        },
        status=410,
    )


# -- A teacher's join page, on the school's own host ------------------------------


@never_cache
@require_http_methods(["GET", "POST"])
def join_page(request, code):
    """`/join/<code>/`: a teacher asks to join. Nobody gets in until the administrator approves.

    A link that is wrong, turned off, or another school's says one sentence and
    shows no form, whatever the code. The form is limited per address like the
    sign-up (`JOIN_ADDRESS`), with the same honeypot and Turnstile."""
    from schools.brand import classnode_href, for_request as brand_for

    from . import join

    school = getattr(request, "school", None)
    if school is None:
        return render(request, "signup/join.html", {"state": "elsewhere"}, status=404)
    link = join.link_for(code)
    context = {
        "brand": brand_for(request, door=True),
        "classnode_href": classnode_href(),
        "school_name": school.name,
        "turnstile_key": turnstile.site_key(),
        "form": {},
    }
    if link is None or link.school_id != school.pk:
        return render(request, "signup/join.html", {**context, "state": "dead"}, status=404)
    if request.method == "POST":
        form = {key: request.POST.get(key, "").strip() for key in ("full_name", "email", "phone", "subjects")}
        context["form"] = form
        if (request.POST.get(service.HONEYPOT) or "").strip():
            return render(request, "signup/join.html", {**context, "state": "asked"})
        address = throttling.client_address(request)
        wait = throttling.blocked_for(SignInScope.JOIN_ADDRESS, address)
        if wait is not None:
            context.update(error="Too many requests from here. Try again later.")
        elif turnstile.enabled() and not turnstile.passes(request.POST.get(turnstile.FIELD, ""), address):
            context.update(error="We could not check that you are a person. Tick the box and try again.")
        else:
            throttling.record_request(SignInScope.JOIN_ADDRESS, address)
            try:
                join.ask(link, request.POST)
            except join.Refused as refusal:
                context.update(error=refusal.message, error_field=refusal.field)
            else:
                return render(request, "signup/join.html", {**context, "state": "asked"})
        return render(request, "signup/join.html", {**context, "state": "form"}, status=400)
    return render(request, "signup/join.html", {**context, "state": "form"})


def funnel_page(request):
    """The platform's sign-up funnel (`signup.funnel`): how far new schools got.

    The portal only, and platform staff only, both asked before any table is
    read, as on the handover page: a school's host has no such page (404), and
    anybody else is told in one sentence that the page is not theirs (403).
    """
    from django.http import Http404

    from onboarding.handover import is_platform_staff
    from schools.hosts import portal_host

    from . import funnel

    template = "signup/funnel.html"
    if getattr(request, "school", None) is not None:
        raise Http404("This page is on the portal host.")
    if not is_platform_staff(request.user):
        state = "signed-out" if not request.user.is_authenticated else "not-yours"
        return render(request, template, {"state": state, "portal_host": portal_host()}, status=403)
    try:
        days = int(request.GET.get("days", funnel.WINDOWS[0]))
    except ValueError:
        days = funnel.WINDOWS[0]
    if days not in funnel.WINDOWS:
        days = funnel.WINDOWS[0]
    return render(request, template, {
        "state": "funnel",
        "funnel": funnel.funnel(days),
        "windows": sorted(funnel.WINDOWS),
        "stage_count": len(funnel.STAGES),
    })
