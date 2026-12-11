"""The sign-up's background work: its emails, the pool, and telling Classnode.

Platform tasks, so plain `shared_task`s on the shared schema, never `TenantTask`
(`docs/background.md`). Each is queued after its row has committed, and a
failure to queue never fails the page (`publish()`).
"""

import logging
import smtplib

from celery import shared_task
from django.conf import settings
from django.core.mail import EmailMessage
from django.db import connection

logger = logging.getLogger(__name__)

_NETWORK_BACKENDS = ("django.core.mail.backends.smtp.EmailBackend",)


def publish(task, args):
    """Queue `task`. A broker that is down is logged, and the page still answers."""
    try:
        task.apply_async(args=args, retry=False)
    except Exception:  # noqa: BLE001, the request has committed and answered already
        logger.exception("Could not queue %s %s", task.name, args)


def _send(outbound):
    from messaging import providers
    from messaging.models import Outcome

    provider = providers.provider_for("email")
    try:
        provider.check_configured()
        provider.send(outbound)
    except providers.NotConfigured:
        logger.error("No email provider: %s was not sent", outbound.reference)
        return str(Outcome.NOT_CONFIGURED)
    except providers.Refused:
        return str(Outcome.REFUSED)
    except providers.Unavailable:
        logger.exception("The email provider is unavailable: %s", outbound.reference)
        return str(Outcome.UNAVAILABLE)
    return str(Outcome.ACCEPTED)


def _email(kind, address, reference, **params):
    from messaging import kinds, providers

    outbound = providers.Outbound(
        channel_type="email",
        address=address,
        kind=str(kind),
        params=params,
        text=kinds.render(kind, channel_type="email", **params),
        reference=reference,
    )
    return _send(outbound)


@shared_task
def send_code(signup_id, sealed):
    """Email a sign-up its code. The code crosses the broker sealed (`messaging.seal`)."""
    from django.utils import timezone

    from messaging.kinds import Kind
    from messaging.seal import open_sealed

    from .models import SignUp

    connection.set_schema_to_public()
    signup = SignUp.objects.filter(pk=signup_id, verified_at__isnull=True, removed_at__isnull=True).first()
    if signup is None or signup.code_expires_at is None:
        return None
    left = int((signup.code_expires_at - timezone.now()).total_seconds())
    code = open_sealed(sealed, ttl_seconds=left)
    if code is None:
        return None
    return _email(
        Kind.SIGNUP_CODE,
        signup.email,
        f"signup-code-{signup.pk}-{signup.codes_sent}",
        code=code,
        school=signup.school_name,
        minutes=max(1, round(settings.SIGNUP_CODE_TTL / 60)),
    )


@shared_task
def send_existing(signup_id):
    """Tell an email that already has an account to sign in instead of signing up.

    Where this email already made a school by signing up, the address to sign
    in at is that school's own, not the portal's."""
    from messaging.kinds import Kind
    from schools.hosts import portal_host, school_host

    from . import service
    from .models import SignUp

    connection.set_schema_to_public()
    signup = SignUp.objects.filter(pk=signup_id, existing_account=True, removed_at__isnull=True).first()
    if signup is None or not signup.email:
        return None
    made = service.confirmed_for(signup.email)
    host = (school_host(made.school) if made is not None and made.school_id else "") or portal_host()
    return _email(
        Kind.SIGNUP_EXISTING,
        signup.email,
        f"signup-existing-{signup.pk}-{signup.codes_sent}",
        host=host,
        support=settings.SIGNUP_INBOX or "hello@classnode.co",
    )


@shared_task
def send_join_approved(request_id):
    """Tell an approved teacher they can sign in, at their school's own address."""
    from messaging.kinds import Kind
    from schools.hosts import school_host

    from .models import JoinDecision, JoinRequest

    connection.set_schema_to_public()
    request = JoinRequest.objects.select_related("school").filter(
        pk=request_id, decision=JoinDecision.APPROVED
    ).first()
    if request is None:
        return None
    return _email(
        Kind.JOIN_APPROVED,
        request.email,
        f"join-approved-{request.pk}",
        school=request.school.name,
        host=school_host(request.school),
    )


@shared_task
def refill_pool():
    """Make ready schools until the pool is full again. One filler at a time (`pool.fill`)."""
    from . import pool

    connection.set_schema_to_public()
    return pool.fill()


@shared_task
def prepare_school(signup_id):
    """Make the school for a confirmed sign-up that found the pool empty, then tell Classnode."""
    from . import service

    connection.set_schema_to_public()
    school = service.prepare(signup_id)
    if school is not None:
        tell_classnode(signup_id)
        publish(refill_pool, [])
    return school.pk if school is not None else None


def where_from(signup):
    """How a sign-up found Classnode, as (label, value) lines: for hello@ and the handover page.

    Every line is there, blank answers too, so nobody wonders whether a line
    was left out or never asked."""
    return [
        ("How they heard", signup.get_heard_from_display() or "Not said"),
        ("Referral code", signup.referral_code or "None"),
        ("utm_source", signup.utm_source or "None"),
        ("utm_medium", signup.utm_medium or "None"),
        ("utm_campaign", signup.utm_campaign or "None"),
        ("Came from", signup.referrer or "Not known"),
    ]


def inbox_addresses():
    """Where a new school is announced: the sign-up inbox and every platform staff login."""
    from website.notify import staff_addresses

    found = set(staff_addresses())
    if settings.SIGNUP_INBOX:
        found.add(settings.SIGNUP_INBOX)
    return sorted(found)


@shared_task
def tell_classnode(signup_id):
    """Email hello@ about a new school. Never raises: the school exists either way."""
    from .models import SignUp

    connection.set_schema_to_public()
    signup = SignUp.objects.select_related("school").filter(pk=signup_id, school__isnull=False).first()
    if signup is None:
        return None
    to = inbox_addresses()
    if not to:
        logger.warning("New school %s: no inbox to tell.", signup.school_id)
        return None
    if settings.EMAIL_BACKEND in _NETWORK_BACKENDS and not getattr(settings, "EMAIL_HOST", ""):
        logger.warning("New school %s: no EMAIL_HOST to send with.", signup.school_id)
        return None
    from schools.hosts import school_host

    school = signup.school
    lines = [
        f"School: {school.name}",
        f"Address: {school_host(school)}",
        f"Signed up by: {signup.full_name}",
        f"Role: {signup.get_role_display() or 'Not given'}",
        f"Email: {signup.email}",
        f"Phone: {signup.phone or 'Not given'}",
        f"Signed up: {signup.created_at:%Y-%m-%d %H:%M} UTC",
        f"Confirmed: {signup.verified_at:%Y-%m-%d %H:%M} UTC",
        "",
        *(f"{label}: {value}" for label, value in where_from(signup)),
        "",
        "It is on the handover checklist: /platform/handover/",
    ]
    message = EmailMessage(
        subject=f"New school signed up: {school.name}",
        body="\n".join(lines) + "\n",
        from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None),
        to=to,
        reply_to=[signup.email] if signup.email else None,
    )
    try:
        message.send(fail_silently=False)
    except (OSError, smtplib.SMTPException):
        logger.exception("New school %s: emailing hello@ failed.", school.pk)
        return None
    return len(to)
