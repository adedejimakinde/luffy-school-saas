"""Emails about shares, off the request, and the ones held overnight."""

from celery import shared_task
from django.utils import timezone

from schools.tasks import TenantTask

from . import emails
from .models import EmailState, ShareEmail


@shared_task(base=TenantTask)
def send_share_email(schema_name, email_id):
    """Claim, then send. Run twice, it sends once (`fileshare.emails.send_one`)."""
    from files.service import school_here

    return emails.send_one(school_here(), email_id)


def release_held_emails(now=None) -> int:
    """Queue every school's share emails whose time has come. Returns how many."""
    from django_tenants.utils import get_public_schema_name, tenant_context

    from schools.models import School

    now = now or timezone.now()
    queued = 0
    for school in School.objects.exclude(schema_name=get_public_schema_name()):
        with tenant_context(school):
            ids = list(
                ShareEmail.objects.filter(state=EmailState.WAITING, send_after__lte=now).values_list("pk", flat=True)
            )
        if ids:
            emails.queue(school.schema_name, ids)
            queued += len(ids)
    return queued


__all__ = ["release_held_emails", "send_share_email"]
