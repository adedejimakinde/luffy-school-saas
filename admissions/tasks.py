"""The two emails a parent may be sent: "we have it", and the entrance test. `docs/admissions.md`.

Queued once the change is kept, run in the school's own schema, and never sent
for a demonstration school (`schools.quiet`). Both name the level applied for, which is
one of the school's own. The confirmation repeats nothing
that was typed into the public form, so the form cannot be used to send
somebody's own words to a stranger. The test's email names the child, because a
member of staff has read the application by then.
"""

import logging
import smtplib

from celery import shared_task
from django.conf import settings
from django.core.mail import EmailMessage

from schools.quiet import is_quiet
from schools.tasks import TenantTask, school_for

from .models import Application, Status

logger = logging.getLogger(__name__)

#: As `schoolsite.notify`: the one backend that needs `EMAIL_HOST` before it can send.
_NETWORK_BACKENDS = ("django.core.mail.backends.smtp.EmailBackend",)


def publish(task, args):
    """Queue `task`. A broker that is down is logged, and the page still answers."""
    try:
        task.apply_async(args=args, retry=False)
    except Exception:  # noqa: BLE001, the change is kept and answered already
        logger.exception("Could not queue %s %s", task.name, args)


def _reach(school) -> str:
    ways = [w for w in ((school.phone or "").strip(), (school.contact_email or "").strip()) if w]
    return " or ".join(ways) if ways else "the school office"


def _send(school, application, subject, lines) -> str:
    if is_quiet(school):
        return "quiet"
    if not application.guardian_email:
        return "no-address"
    if settings.EMAIL_BACKEND in _NETWORK_BACKENDS and not getattr(settings, "EMAIL_HOST", ""):
        logger.warning("Application %s: no EMAIL_HOST to send its email with.", application.pk)
        return "not-configured"
    message = EmailMessage(
        subject=subject,
        body="\n".join(lines) + "\n",
        from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None),
        to=[application.guardian_email],
        reply_to=[school.contact_email] if school.contact_email else None,
    )
    try:
        message.send(fail_silently=False)
    except (OSError, smtplib.SMTPException):
        logger.exception("Application %s: its email could not be sent.", application.pk)
        return "failed"
    return "sent"


@shared_task(base=TenantTask)
def send_confirmation(schema_name, application_id):
    school = school_for(schema_name)
    application = Application.objects.filter(pk=application_id).first()
    if application is None:
        return "gone"
    return _send(school, application, f"{school.name}: we have your application {application.reference}", [
        f"{school.name} has received your application.",
        "",
        f"Class: {application.class_applied_for}",
        "",
        f"Your reference is {application.reference}. Keep it, and give it whenever you contact the school.",
        "",
        "The school will look at the application and get in touch with you.",
        "",
        f"If you did not send an application, or have a question, contact {_reach(school)}.",
    ])


@shared_task(base=TenantTask)
def send_test_invitation(schema_name, application_id):
    school = school_for(schema_name)
    application = Application.objects.filter(pk=application_id).first()
    # Read when it is sent: an application withdrawn, or a test moved, in between says so here.
    if application is None or application.status != Status.INVITED or application.test_on is None:
        return "gone"
    return _send(school, application, f"{school.name}: entrance test for {application.child_name}", [
        f"{application.child_name} is invited to the entrance test at {school.name}.",
        "",
        f"Class: {application.class_applied_for}",
        f"Date: {application.test_on.strftime('%A %-d %B %Y')}",
        f"Time: {application.test_at.strftime('%-I:%M %p').lower()}",
        f"Venue: {application.test_venue}",
        f"Reference: {application.reference}",
        "",
        f"If you cannot come on that day, contact {_reach(school)}.",
    ])


__all__ = ["publish", "send_confirmation", "send_test_invitation"]
