"""The email that says a file is waiting, and the reminder. Never the file.

It names the school, says a file was shared, and links to the page, which needs a
sign-in. No title and no message goes in it: what a school typed is not sent out in
an email (`messaging.kinds`, `docs/messaging.md` D3), and an inbox is read by more
people than a signed-in page is.

**Who has an address.** Staff: the email on their account. A parent: an email they
have verified themselves (`notices.recipients.channel_for`, D4), never one the school
typed. Asked when the share is sent, to say how many will go, and again as each goes.

**Between 20:00 and 07:00 an email waits for 07:00** (`notices.hours`, D7), and the
cron command that releases held notices releases these (`release_held_notices`).

**Once each.** A worker claims the row before it sends, so a job delivered twice sends
once; one that dies in between leaves an email unsent, not sent twice (D5).
"""

import logging

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from accounts.models import Membership, User
from messaging import kinds, providers
from notices import hours, recipients
from schools import quiet
from schools.hosts import current_school_host

from . import access
from .models import Audience, EmailState, ShareEmail

logger = logging.getLogger(__name__)


def addresses(user_ids, audience, school) -> dict:
    """`{user id: address}` for those who have one, and could still open this kind of share."""
    here = {}
    for user_id, role in (
        Membership.objects.with_access()
        .filter(school=school, user_id__in=user_ids, user__is_active=True)
        .values_list("user_id", "role")
    ):
        here.setdefault(user_id, set()).add(role)
    may_open = [pk for pk, roles in here.items() if audience in access.audiences_open_to(roles)]
    found = {}
    for user in User.objects.filter(pk__in=may_open):
        if audience == Audience.PARENTS:
            contact = recipients.channel_for(user, only={"email"})
            address = contact.value if contact is not None else ""
        else:
            address = user.email or ""
        if address:
            found[user.pk] = address
    return found


def _write(school, share, people, reminder=None):
    """`(how many will go, how many have no email)`: the rows, and their jobs once this commits."""
    found = addresses([p.user_id for p in people], share.audience, school)
    with_one = [p for p in people if p.user_id in found]
    when = hours.send_after(timezone.now())
    rows = ShareEmail.objects.bulk_create(
        ShareEmail(recipient=p, reminder=reminder, send_after=when) for p in with_one
    )
    ids = [row.pk for row in rows]
    if ids and when <= timezone.now():
        transaction.on_commit(lambda: queue(school.schema_name, ids))
    return len(with_one), len(people) - len(with_one)


def first_emails(share, school):
    """`(going, without an email, note)` for a share just written."""
    if quiet.is_quiet(school):
        return 0, 0, quiet.SWITCHED_OFF
    return (*_write(school, share, list(share.recipients.all())), "")


def reminders(reminder, school, people):
    """Queue one email to each of `people` who has an address. Same answer as `_write`."""
    return _write(school, reminder.share, people, reminder)


def queue(schema_name, ids):
    """One job an email. A broker that is down loses nothing: the cron asks again."""
    from .tasks import send_share_email

    for pk in ids:
        try:
            send_share_email.apply_async(args=[schema_name, pk], retry=False)
        except Exception:  # noqa: BLE001 - after the commit; the row stays waiting
            logger.exception("Could not queue share email %s", pk)


def link_for(audience) -> str:
    scheme = "http" if settings.DEBUG else "https"
    page = "/shared/family/" if audience == Audience.PARENTS else "/shared/"
    return f"{scheme}://{current_school_host()}{page}"


def _answer(pk, state, note=""):
    ShareEmail.objects.filter(pk=pk).update(state=state, note=note[:200], answered_at=timezone.now())
    return state


def send_one(school, email_id):
    """Send one waiting email, if it is still wanted. Returns its state, or None if not this job's."""
    email = (
        ShareEmail.objects.select_related("recipient__share", "reminder")
        .filter(pk=email_id, state=EmailState.WAITING)
        .first()
    )
    now = timezone.now()
    if email is None or email.send_after > now or hours.send_after(now) > now:
        return None
    if not ShareEmail.objects.filter(pk=email_id, state=EmailState.WAITING).update(state=EmailState.CLAIMED):
        return None

    recipient, share = email.recipient, email.recipient.share
    if quiet.is_quiet(school):
        return _answer(email_id, EmailState.SKIPPED, "school sends nothing")
    if hasattr(share, "withdrawal"):
        return _answer(email_id, EmailState.SKIPPED, "withdrawn")
    if recipient.openings.exists():
        return _answer(email_id, EmailState.SKIPPED, "opened already")
    address = addresses([recipient.user_id], share.audience, school).get(recipient.user_id, "")
    if not address:
        return _answer(email_id, EmailState.SKIPPED, "no address now")

    kind = kinds.Kind.FILE_REMINDER if email.reminder_id else kinds.Kind.FILE_SHARED
    outbound = providers.Outbound(
        channel_type="email",
        address=address,
        kind=kind,
        params={},
        text=kinds.render(kind, channel_type="email", school=school.name, link=link_for(share.audience)),
        reference=f"share-{school.schema_name}-{email_id}",
        reply_to=school.contact_email or "",
    )
    provider = providers.provider_for("email")
    try:
        provider.check_configured()
        provider.send(outbound)
    except providers.NotConfigured:
        logger.error("No email provider: share email %s was not sent", email_id)
        return _answer(email_id, EmailState.NOT_SENT, "no provider")
    except providers.Refused:
        return _answer(email_id, EmailState.NOT_SENT, "refused")
    except providers.Unavailable:
        logger.exception("The email provider is unavailable: share email %s", email_id)
        return _answer(email_id, EmailState.NOT_SENT, "unavailable")
    return _answer(email_id, EmailState.ACCEPTED)


__all__ = ["addresses", "first_emails", "link_for", "queue", "reminders", "send_one"]
