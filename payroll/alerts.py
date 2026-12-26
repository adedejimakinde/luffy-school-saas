"""Telling somebody that their pay or bank details were changed. `docs/payroll.md`, "Change alerts".

Changing where a salary goes is the commonest payroll fraud, so the person it is about is told
by email, and on Home and their payslips page, whoever made the change. When the login on a
record is changed, it is the login that **was** there that is told.

Sent at any hour, as "your password was changed" is: a warning that waits for morning is a
warning late. Claimed before it is sent, so a job delivered twice sends one.
"""

import logging

from django.conf import settings
from django.db import models, transaction
from django.utils import timezone

from accounts.models import User
from messaging import kinds, providers
from schools import quiet
from schools.hosts import current_school_host

from .models import PayChange

logger = logging.getLogger(__name__)

Email = PayChange.Email


def _rows():
    """`PayChange` without the refusal to update: `email` is the one column that moves."""
    return models.QuerySet(PayChange)


def after_commit(school, change):
    if quiet.is_quiet(school) or change.tell_user_id is None:
        _answer(change.pk, Email.NOT_SENT)
        return
    transaction.on_commit(lambda: queue(school.schema_name, [change.pk]))


def queue(schema_name, ids):
    """One job an email. A broker that is down loses nothing: the cron asks again."""
    from .tasks import send_change_alert

    for pk in ids:
        try:
            send_change_alert.apply_async(args=[schema_name, pk], retry=False)
        except Exception:  # noqa: BLE001 - after the commit; the row stays waiting
            logger.exception("Could not queue pay change alert %s", pk)


def what_changed(change) -> str:
    """The sentence's subject, with no amount in it and the account by its last four."""
    if change.added:
        what = "record"
    elif change.bank and change.pay:
        what = "bank details and pay"
    elif change.bank:
        what = "bank details"
    elif change.pay:
        what = "pay details"
    else:
        what = "payslip login"
    return what


def _new_account(change) -> str:
    line = next((d for d in change.details if d["label"] == "Account number"), None)
    ends = line["now"][-4:] if line and line["now"][-4:].isdigit() else ""
    return f" The account number now ends in {ends}." if ends else ""


def _answer(pk, state):
    _rows().filter(pk=pk).update(email=state)
    return state


def send_one(school, change_id):
    """Send one alert if it is still waiting. Returns its state, or None if not this job's."""
    if not _rows().filter(pk=change_id, email=Email.WAITING).update(email=Email.CLAIMED):
        return None
    change = PayChange.objects.get(pk=change_id)
    user = User.objects.filter(pk=change.tell_user_id, is_active=True).first() if change.tell_user_id else None
    if user is None or not user.email or quiet.is_quiet(school):
        return _answer(change_id, Email.NOT_SENT)
    contact = school.contact_email or ""
    scheme = "http" if settings.DEBUG else "https"
    params = {
        "school": school.name,
        "changed": what_changed(change),
        "verb": "was" if change.added or change.login and not (change.bank or change.pay) else "were",
        "account": _new_account(change),
        "when": timezone.localtime(change.at).strftime("%d %B %Y at %H:%M"),
        "who": f"your school ({contact})" if contact else "your school office",
        "link": f"{scheme}://{current_school_host()}/payslips/",
    }
    outbound = providers.Outbound(
        channel_type="email", address=user.email, kind=str(kinds.Kind.PAY_DETAILS_CHANGED), params={},
        text=kinds.render(kinds.Kind.PAY_DETAILS_CHANGED, channel_type="email", **params),
        reference=f"pay-change-{school.schema_name}-{change_id}", reply_to=contact,
    )
    try:
        provider = providers.provider_for("email")
        provider.check_configured()
        provider.send(outbound)
    except (providers.NotConfigured, providers.Refused, providers.Unavailable):
        logger.exception("Pay change alert %s was not sent", change_id)
        return _answer(change_id, Email.NOT_SENT)
    return _answer(change_id, Email.SENT)


__all__ = ["after_commit", "queue", "send_one", "what_changed"]
