"""The teacher join link: one per school, turned off at will, every teacher approved.

## One live link

A school has at most one link that works (`one_live_join_link_per_school`).
Turning it off stamps `turned_off_at` and the link stops at once; making a new
one gives a new code, so a link posted in last year's WhatsApp group stays
dead.

## Asking is not joining

Anybody with the link may ask to join: name, email, phone, the subjects they
teach and a password. That is a `JoinRequest` and nothing more: no user, no
membership. The password is kept as a hash until the administrator decides.

**Approving** makes (or finds) the account and gives it an ACTIVE teacher
membership at this school only, then emails the teacher that they can sign in.
**Declining** keeps the row, without the password. Only the school's
administrator decides (`accounts.models.MEMBERSHIP_GRANTING_ROLES`), and only
for their own school's requests.

## An email that already has an account

The request still waits for approval; approving adds the teacher membership
to that account and leaves its password alone. Nothing on the join page says
whether an email has an account.
"""

import secrets

from django.contrib.auth.hashers import make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models.functions import Lower
from django.utils import timezone

from accounts.models import MembershipStatus, Role, User
from accounts.services import can_grant_memberships, grant_membership

from .models import JoinDecision, JoinLink, JoinRequest

#: Letters and digits a person reads off a phone without confusing: no 0/O, 1/I/L.
_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
_LENGTH = 6


class NotAllowed(Exception):
    """Only the school's administrator manages the link and decides requests."""


class Refused(Exception):
    def __init__(self, message, *, field=None):
        super().__init__(message)
        self.message = message
        self.field = field


def _new_code():
    return "".join(secrets.choice(_ALPHABET) for _ in range(_LENGTH))


def _require(actor, school):
    if not can_grant_memberships(actor, school):
        raise NotAllowed("Only your school administrator can do this.")


def live_link(school):
    return JoinLink.objects.filter(school=school, turned_off_at__isnull=True).first()


def link_for(code):
    """The live link with this code, whatever school it is, or None."""
    code = (code or "").strip().upper()
    if not code:
        return None
    return JoinLink.objects.select_related("school").filter(code=code, turned_off_at__isnull=True).first()


@transaction.atomic
def make_link_as(actor, school):
    """The school's live link, made if it has none. Never a second one."""
    _require(actor, school)
    link = live_link(school)
    if link is not None:
        return link
    for _ in range(10):
        try:
            with transaction.atomic():
                return JoinLink.objects.create(school=school, code=_new_code(), created_by=actor)
        except IntegrityError:
            link = live_link(school)
            if link is not None:
                return link
    raise RuntimeError("Could not find a free join code.")


@transaction.atomic
def turn_off_as(actor, school):
    _require(actor, school)
    return JoinLink.objects.filter(school=school, turned_off_at__isnull=True).update(
        turned_off_at=timezone.now(), turned_off_by=actor
    )


def _forget_facts(school):
    """The dashboard's "waiting for you" count is read from cached facts."""
    from home.facts import forget

    transaction.on_commit(lambda: forget(school))


def waiting(school):
    return JoinRequest.objects.filter(school=school, decided_at__isnull=True).order_by("created_at", "pk")


def _clean(data):
    full_name = " ".join((data.get("full_name") or "").split())
    email = (data.get("email") or "").strip().lower()
    phone = " ".join((data.get("phone") or "").split())[:32]
    subjects = " ".join((data.get("subjects") or "").split())[:200]
    password = data.get("password") or ""
    if not full_name:
        raise Refused("Enter your full name.", field="full_name")
    if len(full_name) > 200:
        raise Refused("That name is too long.", field="full_name")
    try:
        validate_email(email)
    except DjangoValidationError:
        raise Refused("Enter an email address like name@email.com.", field="email") from None
    try:
        validate_password(password, User(username=email, email=email, full_name=full_name))
    except DjangoValidationError as exc:
        raise Refused(" ".join(exc.messages), field="password") from None
    return full_name, email, phone, subjects, password


def ask(link, data):
    """A teacher asks to join through `link`. Returns the `JoinRequest`.

    A second ask with an email already waiting at this school replaces the
    first's details, so a teacher who mistyped their phone can simply ask again."""
    full_name, email, phone, subjects, password = _clean(data)
    with transaction.atomic():
        existing = (
            JoinRequest.objects.select_for_update()
            .annotate(lower=Lower("email"))
            .filter(school=link.school, lower=email, decided_at__isnull=True)
            .first()
        )
        request = existing or JoinRequest(school=link.school, email=email)
        request.link = link
        request.full_name = full_name
        request.phone = phone
        request.subjects = subjects
        request.password = make_password(password)
        try:
            with transaction.atomic():
                request.save()
        except IntegrityError:
            raise Refused("You have already asked to join. Your school will approve you soon.") from None
        _forget_facts(link.school)
    return request


def _decidable(actor, school, request_id):
    _require(actor, school)
    request = JoinRequest.objects.select_for_update().filter(pk=request_id, school=school).first()
    if request is None:
        raise Refused("That request is not waiting any more.")
    if request.decided_at is not None:
        raise Refused("That request has been decided already.")
    return request


@transaction.atomic
def approve_as(actor, school, request_id):
    """Give the teacher an active teacher membership here. Returns the `JoinRequest`."""
    from . import tasks

    request = _decidable(actor, school, request_id)
    matches = list(User.objects.matching_identifier(request.email).distinct())
    if len(matches) > 1:
        raise Refused("That email matches more than one account. Invite this teacher from Staff instead.")
    if matches:
        user = matches[0]
        if not user.is_active:
            raise Refused("That teacher's account has been turned off. Ask Classnode to turn it back on.")
    else:
        user = User.objects.create_user(request.email, None, email=request.email, full_name=request.full_name)
        # The phone they typed is shown to the administrator and not kept on the
        # account: an unchecked number is not a sign-in handle.
        user.password = request.password
        user.save(update_fields=["password"])
    grant_membership(user, school, Role.TEACHER, status=MembershipStatus.ACTIVE)
    request.user = user
    request.decision = JoinDecision.APPROVED
    request.decided_at = timezone.now()
    request.decided_by = actor
    request.password = ""
    request.save()
    request_id = request.pk
    transaction.on_commit(lambda: tasks.publish(tasks.send_join_approved, [request_id]))
    _forget_facts(school)
    return request


@transaction.atomic
def decline_as(actor, school, request_id):
    request = _decidable(actor, school, request_id)
    request.decision = JoinDecision.DECLINED
    request.decided_at = timezone.now()
    request.decided_by = actor
    request.password = ""
    request.save()
    _forget_facts(school)
    return request


__all__ = [
    "NotAllowed",
    "Refused",
    "approve_as",
    "ask",
    "decline_as",
    "link_for",
    "live_link",
    "make_link_as",
    "turn_off_as",
    "waiting",
]
