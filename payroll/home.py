"""What Home says to a member of staff about their own pay, and nothing about anybody else's."""

from datetime import timedelta

from django.utils import timezone

from . import authority
from .alerts import what_changed
from .models import PayChange, PayrollLine

#: How long a change to somebody's pay or bank details stays on their Home.
SHOWN_FOR = timedelta(days=30)


def card_for(user, school):
    """`{"month", "change"}` for their newest payslip and newest change, or None. Reads nothing
    where payroll is off."""
    if not authority.is_staff(user, school):
        return None
    line = PayrollLine.objects.filter(staff__user_id=user.pk).select_related("run").order_by("-run__month").first()
    change = PayChange.objects.filter(
        staff__user_id=user.pk, added=False, at__gte=timezone.now() - SHOWN_FOR
    ).first()
    if line is None and change is None:
        return None
    return {
        "month": line.run.month if line else None,
        "change": change,
        "what": what_changed(change) if change else "",
        "verb": "was" if change and change.login and not (change.bank or change.pay) else "were",
    }


__all__ = ["card_for"]
