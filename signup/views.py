"""The sign-up doors, on the portal and only there: sign up, the code, preparing.

`docs/signup.md` has the whole flow. Each page works with no script at all:
plain forms that post back, and "Preparing your school" asks again by itself
with a meta refresh. The one script any of them loads is Cloudflare's, on the
sign-up form, and only when Turnstile's keys are set.
"""

from django.conf import settings
from django.contrib.auth import login as start_session
from django.http import HttpResponseRedirect
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from accounts import throttling
from accounts.models import SignInScope
from schools.hosts import school_host

from . import service, turnstile
from .models import SignUp

#: The session keys of a sign-up in progress: its row, and the address the
#: page says the code went to (also set for a honeypot, which has no row).
SIGNUP_ID = "signup.id"
SIGNUP_EMAIL = "signup.email"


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


@never_cache
@require_http_methods(["GET", "POST"])
def sign_up(request):
    closed = not settings.SIGNUP_OPEN
    form = {"full_name": "", "school_name": "", "email": "", "agree": ""}
    if request.method == "GET" and request.GET.get("again"):
        pending = _pending(request)
        if pending is not None and pending.verified_at is None:
            form = {"full_name": pending.full_name, "school_name": pending.school_name, "email": "", "agree": ""}
    error = error_field = None
    if request.method == "POST" and not closed:
        form = {key: request.POST.get(key, "").strip() for key in form}
        try:
            signup = service.start(request.POST, address=throttling.client_address(request))
        except service.Honeypot:
            request.session.pop(SIGNUP_ID, None)
            request.session[SIGNUP_EMAIL] = form["email"]
            return redirect("signup-code")
        except service.Refused as refusal:
            error, error_field = refusal.message, refusal.field
        else:
            request.session[SIGNUP_ID] = signup.pk
            request.session[SIGNUP_EMAIL] = signup.email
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
            turnstile_key=turnstile.site_key(),
        ),
        status=400 if error else 200,
    )


def _into_school(request, signup):
    """Sign the new administrator in on the portal and send them to their school's steps.

    The portal's session is good on every school's host (`schools.sessions`),
    so one sign-in here is enough."""
    start_session(request, signup.user, backend="accounts.backends.IdentifierBackend")
    host = school_host(signup.school)
    return HttpResponseRedirect(origin_of(request, host) + "/start/")


@never_cache
@require_http_methods(["GET", "POST"])
def code(request):
    email = request.session.get(SIGNUP_EMAIL)
    if not email:
        return redirect("signup")
    signup = _pending(request)
    if signup is not None and signup.verified_at is not None:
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
                if signup.school_id is None:
                    return redirect("signup-preparing")
                request.session.pop(SIGNUP_ID, None)
                request.session.pop(SIGNUP_EMAIL, None)
                return _into_school(request, signup)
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
        ),
        status=400 if error else 200,
    )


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
    signup = _pending(request)
    if signup is None or signup.verified_at is None:
        return redirect("signup")
    if signup.school_id is not None:
        request.session.pop(SIGNUP_ID, None)
        request.session.pop(SIGNUP_EMAIL, None)
        return _into_school(request, signup)
    return render(request, "signup/preparing.html", _context(request, school_name=signup.school_name))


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
