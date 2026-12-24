"""Reading and running a share once it is sent: receive, open, watch, remind, withdraw.

**Opening asks everything again, every time.** `open_file_as()` starts from the
`ShareFile` in this school's schema, and answers only if the share is not withdrawn,
the person is on its list, and they still hold the kind of role it was sent to them in.
Every other answer is None, and the route makes them all the same 404.

A file is counted as opened when the server agrees to send it. The row is written before
a byte goes, so a file that was sent is never one that nobody is recorded as opening.
"""

from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone

from academics.models import ClassGroup
from academics.sections import PLAIN
from files import service
from files.models import State
from notices import hours
from schools import quiet
from schools.sections import sections_in

from . import access, emails
from .models import Audience, EmailState, FileOpening, Share, ShareEmail, ShareFile, ShareRecipient, ShareReminder, ShareWithdrawal
from .sending import ShareRefused

#: How many shares a list shows at a time.
PAGE = 50


# -- receiving ------------------------------------------------------------------------


def _received(user, school):
    """This person's rows on lists they may still read, newest share first."""
    return (
        ShareRecipient.objects.filter(
            user_id=user.pk,
            share__withdrawal__isnull=True,
            share__audience__in=access.audiences_open_to(access.roles_of(user, school)),
        )
        .select_related("share")
        .order_by("-share__sent_at", "-share_id")
    )


def received_by(user, school, offset=0):
    """`([ShareRecipient], more)`, each with `share.files` and its own `opened_files`."""
    rows = list(
        _received(user, school).prefetch_related("share__files", "openings")[offset: offset + PAGE + 1]
    )
    return rows[:PAGE], len(rows) > PAGE


def unread_by(user, school) -> int:
    return _received(user, school).filter(openings__isnull=True).count()


def recipient_of(user, school, share_id):
    return _received(user, school).filter(share_id=share_id).first()


def open_file_as(user, school, key):
    """`(ShareFile, StoredFile, ShareRecipient)` if this person may have this file now, else None.

    Reads only. The route records the opening with `record_opening()` once it has a
    file to send.
    """
    file = ShareFile.objects.filter(file_key=key).first()
    if file is None:
        return None
    recipient = recipient_of(user, school, file.share_id)
    if recipient is None:
        return None
    stored = service.find(file.file_key)
    if stored is None or stored.state != State.READY:
        return None
    return file, stored, recipient


def record_opening(file, recipient):
    return FileOpening.objects.create(file=file, recipient=recipient)


# -- watching -------------------------------------------------------------------------


def _managed(actor, school):
    shares = Share.objects.select_related("withdrawal").annotate(
        on_the_list=Count("recipients", distinct=True),
        have_opened=Count("recipients", filter=Q(recipients__openings__isnull=False), distinct=True),
    ).order_by("-sent_at", "-id")  # said here: a query that counts drops the model's own ordering
    if access.sees_every_share(actor, school):
        return shares
    if access.is_staff(actor, school):
        return shares.filter(sender_id=actor.pk)
    return shares.none()


def _to_classes_in(groups, view):
    """Shares sent to a class in one of these section groups, as far as they run here."""
    sections = [s for g in groups for s in sections_in(g) if s in view.running]
    clause = Q(pk__in=[])
    for pk in ClassGroup.objects.filter(section__in=sections).values_list("pk", flat=True):
        clause |= Q(sent_to__contains=[pk])
    return Q(audience=Audience.PARENTS) & clause


def _in_view(shares, view):
    """`shares` without those for the parents of classes in a section not being looked at.

    One sent to staff is in no section, so it is always listed. So is one that no choice on
    the switcher would list, such as one to a class whose section is off: its sender must
    still be able to find it and withdraw it.
    """
    elsewhere = [g for g in view.groups if g not in view.looking_at]
    if view.plain or not elsewhere:
        return shares
    return shares.filter(~_to_classes_in(elsewhere, view) | _to_classes_in(view.looking_at, view))


def sent_by(actor, school, offset=0, view=PLAIN):
    """`([Share], more)`: this person's own, or for the principal everybody's, in the
    section they are looking at (`academics.sections.View`)."""
    rows = list(_in_view(_managed(actor, school), view)[offset: offset + PAGE + 1])
    return rows[:PAGE], len(rows) > PAGE


def managed_share(actor, school, share_id):
    """A share this person may watch and withdraw, or None."""
    return _managed(actor, school).filter(pk=share_id).first()


def _goes_on(now=None):
    """The Lagos day a reminder pressed now goes out on: tomorrow, for one pressed at night.

    The day it *goes*, not the day it is pressed. Counted by the press, one at 22:00 and
    one at 08:00 would both be allowed and both reach people the same morning.
    """
    return hours.day_of(hours.send_after(now or timezone.now()))


def why_not_remind(share) -> str:
    """Why this share cannot be reminded about now, or "". What the page shows, and what the press asks."""
    if hasattr(share, "withdrawal"):
        return "This was withdrawn, so there is nothing to remind anybody about."
    if ShareEmail.objects.filter(recipient__share=share, reminder=None, state=EmailState.WAITING).exists():
        return "The first email about this has not gone out yet. Emails go between 07:00 and 20:00."
    if share.reminders.filter(day=_goes_on()).exists():
        return ONCE_A_DAY
    if not share.recipients.filter(openings__isnull=True).exists():
        return "Everybody has opened this."
    return ""


def not_opened(share):
    return list(share.recipients.filter(openings__isnull=True))


# -- reminding ------------------------------------------------------------------------


def remind_as(actor, school, share) -> ShareReminder:
    """Email everybody who has not opened `share`. Once a day for each share."""
    if not access.may_manage(actor, school, share):
        raise ShareRefused("Only the sender and the principal can send a reminder.")
    quiet.refuse_if_quiet(school)
    why_not = why_not_remind(share)
    if why_not:
        raise ShareRefused(why_not)
    people = not_opened(share)
    found = emails.addresses([p.user_id for p in people], share.audience, school)
    going = sum(1 for p in people if p.user_id in found)
    if not going:
        raise ShareRefused("Nobody who has not opened this has an email address on Classnode, so there is nobody to email.")
    try:
        with transaction.atomic():
            reminder = ShareReminder.objects.create(
                share=share,
                day=_goes_on(),
                reminded_by_id=actor.pk,
                reminded_by_name=actor.full_name or actor.username,
                emails=going,
                without_email=len(people) - going,
            )
            emails.reminders(reminder, school, people)
    except IntegrityError:
        # Two presses at once: the constraint let one through.
        raise ShareRefused(ONCE_A_DAY)
    return reminder


ONCE_A_DAY = "A reminder can go once a day, and one has already gone or is waiting to go. You can send another tomorrow."


# -- withdrawing -----------------------------------------------------------------------


def withdraw_as(actor, school, share) -> ShareWithdrawal:
    """Take a share back. Pressed twice, the first one stands."""
    if not access.may_manage(actor, school, share):
        raise ShareRefused("Only the sender and the principal can withdraw this.")
    try:
        with transaction.atomic():
            return ShareWithdrawal.objects.create(
                share=share, withdrawn_by_id=actor.pk, withdrawn_by_name=actor.full_name or actor.username
            )
    except IntegrityError:
        return ShareWithdrawal.objects.get(share=share)


__all__ = [
    "ONCE_A_DAY",
    "PAGE",
    "managed_share",
    "not_opened",
    "open_file_as",
    "received_by",
    "recipient_of",
    "record_opening",
    "remind_as",
    "sent_by",
    "unread_by",
    "why_not_remind",
    "withdraw_as",
]
