"""`/apply/`: the form a parent fills in on the school's own site. `docs/admissions.md`.

One of the website's own paths (`schools.paths.PUBLIC_SITE`), so nothing on the way
here reads a login, and nothing sent back sets a cookie. That is why there is no
CSRF cookie: the `Origin` header and a signed token stand in for it
(`docs/school-sites.md` §5.4). The token names this host, the form, the version of
the privacy notice on the page and a number of its own, so that a form sent twice
is one application and the consent kept is to the words that were shown.

The page is plain HTML. Its script (`static/apply/form-app.js`) makes a photo
smaller before it is sent and stops a second press; without it everything works.
"""

from django.core import signing
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_safe

from accounts.models import Relationship
from accounts.throttling import client_address
from schools.brand import classnode_href, for_request
from signup import turnstile

from . import forms, notice, services, uploads
from .models import Application, ApplicantSex, PrivacyNotice

SALT = "admissions.apply"
RECEIVED_SALT = "admissions.received"
#: Long enough to be interrupted while looking for a birth certificate.
TOKEN_SECONDS = 12 * 60 * 60
#: A box no person sees. Anything in it was put there by a script.
TRAP = "website"

EXPIRED = "This page was open for a long time, so it could not be sent. Check your answers and send it again."


def _school(request):
    school = getattr(request, "school", None)
    if school is None:
        raise Http404("Applications are made on a school's own address.")
    return school


def _page(request, school, state, *, status=200, **context):
    response = render(
        request,
        "admissions/apply.html",
        {
            "state": state,
            "school": school,
            "school_name": school.name,
            "door": True,
            "brand": for_request(request, door=True),
            "classnode_href": classnode_href(),
            **context,
        },
        status=status,
    )
    response["Referrer-Policy"] = "same-origin"
    return response


def _token(request, saved) -> str:
    return signing.dumps(
        {"host": request.get_host(), "notice": saved.pk, "nonce": services.new_nonce()}, salt=SALT
    )


def _read_token(request):
    """`(nonce, the notice shown)`, or `(None, None)` for a token that is old, forged or another host's."""
    try:
        held = signing.loads(request.POST.get("form", ""), salt=SALT, max_age=TOKEN_SECONDS)
    except signing.BadSignature:
        return None, None
    if held.get("host") != request.get_host():
        return None, None
    shown = PrivacyNotice.objects.filter(pk=held.get("notice")).first()
    return (held["nonce"], shown) if shown is not None else (None, None)


def _from_this_host(request) -> bool:
    origin = request.headers.get("Origin")
    return origin is None or origin == f"{request.scheme}://{request.get_host()}"


def _form(request, school, classes, *, typed=None, errors=None, problem="", status=200, token=None):
    """The form, blank or as it was typed. Files cannot be put back, and the page says so."""
    typed, errors, row = typed or {}, errors or {}, services.settings()
    boxes = {
        name: {"value": " ".join(str(typed.get(name) or "").split())[:300], "error": errors.get(name, "")}
        for name in (*forms.FIELDS, "consent", *(paper.field for paper in uploads.PAPERS))
    }
    return _page(
        request, school, "form",
        box=boxes,
        problem=problem or ("Some answers need another look. Each one is marked below." if errors else ""),
        sent_before=bool(typed),
        classes=classes,
        sexes=ApplicantSex.choices,
        states=forms.STATE_CHOICES,
        relationships=Relationship.choices,
        closes_on=row.closes_on,
        fee=services.naira(row.form_fee_kobo) if row.form_fee_kobo else "",
        form_token=token or _token(request, notice.current()),
        turnstile_key=turnstile.site_key(),
        today=timezone.localdate(),
        status=status,
    )


def _received(request, reference):
    token = signing.dumps({"host": request.get_host(), "reference": reference}, salt=RECEIVED_SALT)
    return redirect("apply-received", token=token)


@csrf_exempt
@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def apply_page(request):
    school = _school(request)
    classes = services.open_levels(school)
    if not classes:
        return _page(request, school, "closed", status=200 if request.method != "POST" else 409)
    if request.method != "POST":
        return _form(request, school, classes)

    if not _from_this_host(request):
        return _form(request, school, classes, typed=request.POST, problem=EXPIRED, status=403)
    if request.POST.get(TRAP):
        # Told it worked, so a script learns nothing. Nothing is kept.
        return _page(request, school, "received", reference="")
    nonce, shown = _read_token(request)
    if nonce is None:
        return _form(request, school, classes, typed=request.POST, problem=EXPIRED, status=400)
    already = services.by_nonce(nonce)
    if already is not None:
        return _received(request, already.reference)

    fields, errors = forms.read(request.POST, open_levels=classes)
    files, file_errors = uploads.check_all(request.FILES)
    errors.update(file_errors)
    # The same token goes back with the page: it is still the same one form.
    token = request.POST["form"]
    if errors:
        return _form(request, school, classes, typed=request.POST, errors=errors, status=400, token=token)
    address = client_address(request)
    if not turnstile.passes(request.POST.get(turnstile.FIELD, ""), address):
        return _form(
            request, school, classes, typed=request.POST, token=token, status=400,
            problem="We could not check that you are a person. Wait for the check above the button, then send it again.",
        )
    try:
        application, made = services.submit(
            school, fields, nonce=nonce, privacy_notice=shown, address=address, files=files
        )
    except services.Closed:
        return _page(request, school, "closed", status=409)
    except services.TooMany as exc:
        return _page(request, school, "too-many", status=429, sentence=str(exc))
    return _received(request, application.reference)


@never_cache
@require_safe
def received_page(request, token):
    """The reference, on its own address so that a refresh sends nothing again."""
    school = _school(request)
    try:
        held = signing.loads(token, salt=RECEIVED_SALT, max_age=TOKEN_SECONDS)
    except signing.BadSignature:
        raise Http404("No such page.")
    application = Application.objects.filter(reference=held.get("reference")).first()
    if application is None or held.get("host") != request.get_host():
        raise Http404("No such page.")
    return _page(
        request, school, "received",
        reference=application.reference,
        emailed=bool(application.guardian_email),
        not_kept=application.papers_not_kept,
    )


@never_cache
@require_safe
def privacy_page(request):
    school = _school(request)
    saved = notice.current()
    if saved is None:
        raise Http404("This school has not written its privacy notice.")
    return _page(request, school, "privacy", notice=saved)


__all__ = ["apply_page", "privacy_page", "received_page"]
