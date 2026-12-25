"""How a pupil signs in at home: the admission number and the exam PIN on this term's slip.

`docs/assignments.md`, "How a pupil signs in at home". It is not an account session: it
opens `/assignments/mine/` for one pupil and nothing else.

**Three limits on wrong PINs.** Per phone and per network, as at `/sit/`
(`cbt.sitting.guarded`), and per pupil here (`HomeSignIn`): somebody guessing one pupil's
PIN from many networks is stopped by the third, which counts for the pupil wherever the
tries came from. Five wrong pauses it for 15 minutes; twenty in 24 hours locks it until the
school prints a new PIN.

**Nothing here is read by `/sit/`.** The phone's and the network's counters are kept under
names of their own (`home:`), and the pupil's is a table only this module reads, so nobody
can keep a pupil out of an exam from home. A phone already signed in stays signed in.

**Every refusal is one sentence**, for a number nobody has, a wrong PIN, a pause and a lock.
"""

import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from accounts.models import Membership, Role
from cbt import pins, signin_log, sitting
from cbt.models import ExamPin

from .access import current_term
from .models import HomeSignIn, PupilSession

PAUSE_AFTER = 5
PAUSE_FOR = timedelta(minutes=15)
LOCK_AFTER = 20
A_DAY = timedelta(hours=24)

NOT_OPENED = (
    "That admission number and PIN do not open here. Check both against this term's exam slip. "
    "After several wrong tries, wait 15 minutes. If it still does not open, ask your school for a new slip."
)
WAIT = "Too many wrong tries on this phone. Wait a few minutes and try again."


class NotOpened(Exception):
    def __init__(self):
        super().__init__(NOT_OPENED)


class MustWait(Exception):
    """This phone or this network has tried too often. Nothing to do with the number typed."""

    def __init__(self, retry_after: int):
        super().__init__(WAIT)
        self.retry_after = retry_after


def _digest(token: str) -> str:
    return hashlib.sha256(f"classnode.home-session:{token}".encode()).hexdigest()


def sign_in(school, *, admission_number, pin, device, address, now=None):
    """`(pupil, token)` for the right number and PIN. Raises `NotOpened` or `MustWait`."""
    if school is None or connection.schema_name != school.schema_name:
        raise NotOpened()
    now = now or timezone.now()
    try:
        # Names of their own, so tries at home and tries at `/sit/` are never added together.
        keys = sitting.guarded(school, f"home:{device}", f"home:{address}")
    except sitting.TooManyAttempts as exc:
        raise MustWait(exc.retry_after)
    student, live = _prove(school, admission_number, pin, now)
    if student is None:
        sitting.count_a_wrong_try(*keys)
        raise NotOpened()
    token = secrets.token_urlsafe(32)
    PupilSession.objects.create(
        token_digest=_digest(token), student_membership_id=student.pk, pin=live, started_at=now,
        expires_at=now + timedelta(days=settings.HOMEWORK_SIGNED_IN_DAYS),
    )
    return student, token


@transaction.atomic
def _prove(school, admission_number, pin, now):
    """`(pupil, their live PIN)`, or `(None, None)`, counting a wrong try against the pupil
    the number names. The count is committed whatever the answer."""
    term = current_term()
    named = signin_log.one_student(school, admission_number)
    live = (
        ExamPin.objects.filter(student_membership_id=named.pk, term=term, cancelled_at__isnull=True).first()
        if named is not None and term is not None
        else None
    )
    if live is None:
        return None, None
    HomeSignIn.objects.get_or_create(pin=live)
    tried = HomeSignIn.objects.select_for_update().get(pin=live)
    if tried.locked_at or (tried.paused_until and now < tried.paused_until):
        # The PIN is not looked at, so a right one is told nothing a wrong one is not.
        return None, None
    student = pins.check(school, term, admission_number, pin)
    if student is not None and student.pk == named.pk:
        if tried.in_a_row:
            tried.in_a_row = 0
            tried.save(update_fields=["in_a_row"])
        return named, live
    since = (now - A_DAY).timestamp()
    tried.tries = [at for at in tried.tries if at > since] + [now.timestamp()]
    tried.in_a_row += 1
    if len(tried.tries) >= LOCK_AFTER:
        tried.locked_at = now
    elif tried.in_a_row >= PAUSE_AFTER:
        tried.paused_until, tried.in_a_row = now + PAUSE_FOR, 0
    tried.save()
    return None, None


def _live(token, now):
    if not token:
        return None
    return (
        PupilSession.objects.select_related("pin")
        .filter(
            token_digest=_digest(token), ended_at__isnull=True, expires_at__gt=now,
            pin__cancelled_at__isnull=True, pin__term__is_current=True,
        )
        .first()
    )


def pupil_of(school, token, now=None):
    """The pupil this cookie is for, or None: signed out, run out, a new slip printed, a new
    term, or no longer at the school."""
    if school is None or connection.schema_name != school.schema_name:
        return None
    session = _live(token, now or timezone.now())
    if session is None:
        return None
    return (
        Membership.objects.with_access()
        .filter(school=school, role=Role.STUDENT, pk=session.student_membership_id, user__is_active=True)
        .select_related("user")
        .first()
    )


def sign_out(token, now=None) -> None:
    if token:
        PupilSession.objects.filter(token_digest=_digest(token), ended_at__isnull=True).update(
            ended_at=now or timezone.now()
        )


__all__ = [
    "LOCK_AFTER",
    "MustWait",
    "NOT_OPENED",
    "NotOpened",
    "PAUSE_AFTER",
    "PAUSE_FOR",
    "WAIT",
    "pupil_of",
    "sign_in",
    "sign_out",
]
