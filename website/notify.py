"""Telling Classnode a school asked for a demo: the inbox the homepage names
(`settings.DEMO_REQUEST_INBOX`, hello@classnode.co) and every platform staff
login with an address."""

import logging
import smtplib

from django.conf import settings
from django.core.mail import EmailMessage

from accounts.models import User

from .models import QuoteRequest

logger = logging.getLogger(__name__)

#: As `schools.delivery.EmailChannel.NETWORK_BACKENDS`: the one backend that
#: needs `EMAIL_HOST` to point somewhere before it can send anything.
_NETWORK_BACKENDS = ("django.core.mail.backends.smtp.EmailBackend",)


def staff_addresses():
    """The demo inbox and every active platform staff login with an email address."""
    found = set(
        User.objects.filter(is_platform_staff=True, is_active=True, email__isnull=False)
        .exclude(email="")
        .values_list("email", flat=True)
    )
    inbox = getattr(settings, "DEMO_REQUEST_INBOX", "")
    if inbox:
        found.add(inbox)
    return sorted(found)


def demo_requested(request_id):
    """Email one demo request to the inbox and platform staff. Run after the row has committed.

    Never raises: the request is saved, and the admin lists it whether or not
    this arrives. A send that fails is logged with its cause, for the reason
    `schools.delivery.EmailChannel.send()` gives for catching only `OSError`
    and `SMTPException`.
    """
    from .models import DemoRequest

    demo = DemoRequest.objects.filter(pk=request_id).first()
    if demo is None:
        return
    to = staff_addresses()
    if not to:
        logger.warning("Demo request %s saved; no inbox and no platform staff address to send it to.", demo.pk)
        return
    if settings.EMAIL_BACKEND in _NETWORK_BACKENDS and not getattr(settings, "EMAIL_HOST", ""):
        logger.warning("Demo request %s saved; no EMAIL_HOST to send it with.", demo.pk)
        return
    lines = [
        f"Name: {demo.name}",
        f"School: {demo.school}",
        f"Phone: {demo.phone}",
        f"Email: {demo.email or 'not given'}",
        f"Students: {demo.students}",
        f"Sent: {demo.created_at:%Y-%m-%d %H:%M} UTC",
    ]
    message = EmailMessage(
        subject=f"Demo request: {demo.school}",
        body="\n".join(lines) + "\n",
        from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None),
        to=to,
        reply_to=[demo.email] if demo.email else None,
    )
    try:
        message.send(fail_silently=False)
    except (OSError, smtplib.SMTPException):
        logger.exception("Demo request %s saved; emailing platform staff failed.", demo.pk)


POWER_LABELS = dict(QuoteRequest.POWER_CHOICES)


def quote_requested(request_id):
    """Email one CBT centre quote request to the inbox and platform staff, after its row has committed.

    The same recipients and the same rule as `demo_requested`: never raises, the row is
    saved and the admin lists it whether or not this arrives. A reply goes to nobody in
    particular, because the form asks for a phone or WhatsApp number and no email.
    """

    quote = QuoteRequest.objects.filter(pk=request_id).first()
    if quote is None:
        return
    to = staff_addresses()
    if not to:
        logger.warning("Quote request %s saved; no inbox and no platform staff address to send it to.", quote.pk)
        return
    if settings.EMAIL_BACKEND in _NETWORK_BACKENDS and not getattr(settings, "EMAIL_HOST", ""):
        logger.warning("Quote request %s saved; no EMAIL_HOST to send it with.", quote.pk)
        return
    lines = [
        f"School: {quote.school}",
        f"Town: {quote.town}",
        f"State: {quote.state}",
        f"Seats wanted: {quote.seats}",
        f"Power now: {POWER_LABELS.get(quote.power, quote.power)}",
        f"Contact: {quote.name}",
        f"Phone or WhatsApp: {quote.phone}",
        f"Note: {quote.note or 'none'}",
        f"Sent: {quote.created_at:%Y-%m-%d %H:%M} UTC",
    ]
    message = EmailMessage(
        subject=f"CBT centre quote request: {quote.school}, {quote.town}",
        body="\n".join(lines) + "\n",
        from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None),
        to=to,
    )
    try:
        message.send(fail_silently=False)
    except (OSError, smtplib.SMTPException):
        logger.exception("Quote request %s saved; emailing platform staff failed.", quote.pk)
