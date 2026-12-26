"""The pay change emails, off the request, and any a broker that was down never took."""

from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from schools.tasks import TenantTask

from . import alerts
from .models import PayChange


@shared_task(base=TenantTask)
def send_change_alert(schema_name, change_id):
    """Claim, then send. Run twice, it sends once (`payroll.alerts.send_one`)."""
    from files.service import school_here

    return alerts.send_one(school_here(), change_id)


def release_waiting_alerts(now=None) -> int:
    """Queue every alert still waiting after five minutes. Returns how many."""
    from django_tenants.utils import get_public_schema_name, tenant_context

    from schools.models import School

    before, queued = (now or timezone.now()) - timedelta(minutes=5), 0
    for school in School.objects.filter(payroll_on=True).exclude(schema_name=get_public_schema_name()):
        with tenant_context(school):
            ids = list(PayChange.objects.filter(email=PayChange.Email.WAITING, at__lt=before).values_list("pk", flat=True))
        if ids:
            alerts.queue(school.schema_name, ids)
            queued += len(ids)
    return queued


__all__ = ["release_waiting_alerts", "send_change_alert"]
