"""A school signing itself up: the form, the emailed code, and the school it gets.

## The order a sign-up is checked in

1. **The honeypot.** A filled hidden field is a script. It gets the same page
   an honest sign-up gets and nothing is saved or sent (`Honeypot`).
2. **The limits**, before anything else is looked at: sign-ups per network
   address and per email in `SIGNUP_THROTTLE_WINDOW` (`accounts.throttling`).
3. **Turnstile**, when its keys are set (`signup.turnstile`).
4. **The fields**, then the request is counted against both limits. The last
   is the box "I agree to the terms and the privacy policy" (`AGREE`): without
   the tick nothing is saved and nothing is sent. With it, the time and the
   version of each page agreed to are kept with the sign-up
   (`website.legal.version`) and copied to the new login on confirming.
5. **One pending school per email.** A second sign-up with an email that is
   still waiting for its code replaces the first's details and sends a new code,
   within the resend rules. The constraint `one_pending_signup_per_email` holds
   it in the database as well.
6. **An email that already made a school here**, sent by the same browser
   that confirmed it or with that login's own password, is told so: "You have
   already created <school>", and a button takes them in (`AlreadyCreated`).
   Either is proof the page is talking to the person who made it.
7. **Any other email that already has an account** is not told so on the page,
   which would tell anybody whether an address is on Classnode. The page goes
   on to "Check your email" as always, and the email says to sign in instead.

## Nothing exists until the code is typed

Before then a sign-up is one `SignUp` row: no user, no membership, no school.
`confirm()` makes all three in one transaction, taking a ready school from the
pool (`signup.pool.claim()`). With the pool empty the sign-up is confirmed and
waits on "Preparing your school" while a job makes one (`prepare()`).

## Confirming is quick; the school's address is reached by a one-time link

`confirm()` checks the code and, in one short transaction, makes the login and
claims a ready school: a few row writes, no DDL, no email (every email and the
refill go to the Celery worker after commit). The browser then stays on the
portal ("Preparing your school") until the school is there, and moves to the
school's own address through a one-time link (`issue_handoff()`, `use_handoff()`)
that signs the administrator in there. The sign-up stays in the portal's
session the whole way, so a refresh, a second tap or a second sign-up from the
same browser comes back to the same screen.

## Unconfirmed sign-ups are emptied after a week

`remove_unconfirmed()` blanks every personal field of a sign-up never confirmed
in `SIGNUP_KEEP_UNCONFIRMED_DAYS` and stamps `removed_at`. The row stays, so the
platform funnel can still count it as signed up.
"""

import hashlib
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import F
from django.db.models.functions import Lower
from django.utils import timezone

from accounts import throttling
from accounts.models import MembershipStatus, Role, SignInScope, User
from accounts.services import grant_membership
from schools.sections import SECTIONS

from website import legal

from . import addresses, codes, pool, turnstile
from .models import HeardFrom, SignUp
from .models import Role as SignUpRole

logger = logging.getLogger(__name__)

#: The honeypot's field name. Looks like a field a form filler wants to fill.
HONEYPOT = "website"
#: The box "I agree to the terms and the privacy policy". Ticked, it sends "1".
AGREE = "agree"
NOT_AGREED = "Tick this box to agree to the terms and privacy policy."
NO_PHONE = "Enter your phone number."
BAD_PHONE = "Enter a phone number like 0803 412 7781."
NO_ROLE = "Choose your role."
#: Where the browser first came from (`signup.views`): kept on the sign-up as is.
SOURCE_FIELDS = ("utm_source", "utm_medium", "utm_campaign", "referrer")


class Refused(Exception):
    """A sign-up or a code that cannot go ahead, with the sentence to show."""

    def __init__(self, message, *, field=None):
        super().__init__(message)
        self.message = message
        self.field = field


class Honeypot(Exception):
    """The hidden field was filled. Show the honest page and do nothing."""


class AlreadyCreated(Exception):
    """This person already confirmed a sign-up with this email: `signup` is it."""

    def __init__(self, signup):
        super().__init__(signup.pk)
        self.signup = signup


def _minutes(seconds):
    return max(1, -(-int(seconds) // 60))


def _wait_message(seconds):
    minutes = _minutes(seconds)
    unit = "minute" if minutes == 1 else "minutes"
    return f"Too many sign-ups from here. Try again in {minutes} {unit}."


def pending_for(email):
    return (
        SignUp.objects.annotate(lower=Lower("email"))
        .filter(lower=email.lower(), verified_at__isnull=True, removed_at__isnull=True)
        .first()
    )


def confirmed_for(email):
    """The confirmed sign-up this email made, newest first, or None."""
    return (
        SignUp.objects.select_related("school", "user")
        .annotate(lower=Lower("email"))
        .filter(lower=email.lower(), verified_at__isnull=False, user__isnull=False)
        .order_by("-verified_at")
        .first()
    )


def clean_phone(value):
    """A typed phone number in E.164 (+234...), or `Refused` with the sentence to show.

    `accounts.identifiers.normalize_phone`, the one normalisation every phone
    number on the platform goes through: a number with no country code is read
    as Nigerian (`PHONE_DEFAULT_REGION`)."""
    from accounts.identifiers import normalize_phone

    value = " ".join((value or "").split())
    if not value:
        raise Refused(NO_PHONE, field="phone")
    if len(value) > 32:
        raise Refused(BAD_PHONE, field="phone")
    try:
        return normalize_phone(value)
    except DjangoValidationError:
        raise Refused(BAD_PHONE, field="phone") from None


def _choice(value, choices):
    """`value` if it is one of `choices`' values, else blank."""
    value = (value or "").strip()
    return value if value in choices.values else ""


def _extras(data):
    """The optional answers: where they heard of Classnode, and a referral code.

    An answer that is not one of the choices is dropped, not refused: the
    question is optional, and only a hand-made post can send one."""
    return {
        "heard_from": _choice(data.get("heard_from"), HeardFrom),
        "referral_code": " ".join((data.get("referral_code") or "").split()).upper()[:40],
    }


def _sections(data):
    """The sections ticked, youngest first. At least one: a school runs something."""
    ticked = data.getlist("sections") if hasattr(data, "getlist") else (data.get("sections") or [])
    chosen = [s for s in SECTIONS if s in ticked]
    if not chosen:
        raise Refused("Tick each section your school runs.", field="sections")
    return chosen


def _clean(data):
    full_name = " ".join((data.get("full_name") or "").split())
    school_name = " ".join((data.get("school_name") or "").split())
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    if not full_name:
        raise Refused("Enter your full name.", field="full_name")
    if len(full_name) > 200:
        raise Refused("That name is too long.", field="full_name")
    role = _choice(data.get("role"), SignUpRole)
    if not role:
        raise Refused(NO_ROLE, field="role")
    if not school_name:
        raise Refused("Enter your school's name.", field="school_name")
    if len(school_name) > 200:
        raise Refused("That school name is too long.", field="school_name")
    try:
        validate_email(email)
    except DjangoValidationError:
        raise Refused("Enter an email address like name@school.com.", field="email") from None
    phone = clean_phone(data.get("phone"))
    try:
        validate_password(password, User(username=email, email=email, full_name=full_name))
    except DjangoValidationError as exc:
        raise Refused(" ".join(exc.messages), field="password") from None
    # The browser asks for the tick too (`required`); this is the check that counts.
    if (data.get(AGREE) or "") != "1":
        raise Refused(NOT_AGREED, field=AGREE)
    return full_name, school_name, email, password, phone, role


def start(data, *, address, confirmed_here=None, source=None):
    """Check a sign-up form and send its code. Returns the `SignUp`.

    `confirmed_here` is the confirmed sign-up this browser's session holds, if
    any. `source` is where the browser first came from (`SOURCE_FIELDS`), kept
    on the sign-up as given. Raises `Honeypot`, `AlreadyCreated` or `Refused`.
    See the module for the order of checks."""
    if (data.get(HONEYPOT) or "").strip():
        raise Honeypot()
    email_guess = (data.get("email") or "").strip().lower()
    for scope, value in (
        (SignInScope.SIGNUP_ADDRESS, address),
        (SignInScope.SIGNUP_EMAIL, email_guess),
    ):
        if value:
            wait = throttling.blocked_for(scope, value)
            if wait is not None:
                raise Refused(_wait_message(wait))
    if turnstile.enabled() and not turnstile.passes(data.get(turnstile.FIELD, ""), address):
        raise Refused("We could not check that you are a person. Tick the box and try again.")

    full_name, school_name, email, password, phone, role = _clean(data)
    sections = _sections(data)
    extras = _extras(data)
    throttling.record_request(SignInScope.SIGNUP_ADDRESS, address)
    throttling.record_request(SignInScope.SIGNUP_EMAIL, email)

    done = confirmed_for(email)
    if done is not None and (
        (confirmed_here is not None and confirmed_here == done.pk) or done.user.check_password(password)
    ):
        raise AlreadyCreated(done)

    existing = User.objects.matching_identifier(email).exists()
    with transaction.atomic():
        signup = pending_for(email)
        if signup is None:
            signup = SignUp(email=email)
        signup.full_name = full_name
        signup.school_name = school_name
        signup.phone = phone
        signup.role = role
        signup.sections = sections
        signup.heard_from = extras["heard_from"]
        signup.referral_code = extras["referral_code"]
        for key in SOURCE_FIELDS:
            # The first visit's: a sign-up sent again keeps what it already had.
            if not getattr(signup, key):
                setattr(signup, key, ((source or {}).get(key) or "")[: SignUp._meta.get_field(key).max_length])
        signup.agreed_at = timezone.now()
        signup.terms_version = legal.version("terms")
        signup.privacy_version = legal.version("privacy")
        signup.existing_account = existing
        signup.password = "" if existing else make_password(password)
        try:
            with transaction.atomic():
                signup.save()
        except IntegrityError:
            # Another sign-up for this email committed between the look and the save.
            raise Refused("A sign-up for this email is already waiting. Check your email.") from None
        if signup.code_sent_at is None or _may_resend(signup) is None:
            send_code(signup)
    return signup


def _may_resend(signup):
    """None if a new code may be sent now, else the sentence saying why not."""
    if signup.codes_sent >= settings.SIGNUP_MAX_CODES:
        return "We have sent all the codes we can for this sign-up. Start again tomorrow."
    if signup.code_sent_at is not None:
        ready = signup.code_sent_at + timedelta(seconds=settings.SIGNUP_RESEND_AFTER)
        if timezone.now() < ready:
            seconds = (ready - timezone.now()).total_seconds()
            return f"Wait {int(seconds) + 1} seconds, then ask for a new code."
    return None


def send_code(signup):
    """Make a new code for `signup` and email it once the row has committed.

    An email that already has an account gets the "sign in instead" email and
    no code: there is nothing to confirm."""
    from messaging.seal import seal

    from . import tasks

    now = timezone.now()
    signup.code_sent_at = now
    signup.codes_sent += 1
    signup.wrong_codes = 0
    if signup.existing_account:
        signup.code_hash = ""
        signup.code_expires_at = None
        signup.save(update_fields=["code_sent_at", "codes_sent", "wrong_codes", "code_hash", "code_expires_at"])
        signup_id = signup.pk
        transaction.on_commit(lambda: tasks.publish(tasks.send_existing, [signup_id]))
        return
    raw = codes.new_code()
    signup.code_hash = codes.hash_of(signup.pk, raw)
    signup.code_expires_at = now + timedelta(seconds=settings.SIGNUP_CODE_TTL)
    signup.save(update_fields=["code_sent_at", "codes_sent", "wrong_codes", "code_hash", "code_expires_at"])
    sealed = seal(raw)
    signup_id = signup.pk
    transaction.on_commit(lambda: tasks.publish(tasks.send_code, [signup_id, sealed]))


def resend(signup):
    """Send a fresh code. Raises `Refused` with the reason when it is too soon or too many."""
    if signup.verified_at is not None or signup.removed_at is not None:
        raise Refused("This sign-up is finished. Start again.")
    reason = _may_resend(signup)
    if reason:
        raise Refused(reason)
    with transaction.atomic():
        send_code(signup)


WRONG = "That code is not right. Check the email we sent and try again."


def _code_refusal(signup, typed):
    if signup.removed_at is not None:
        return "This sign-up has expired. Start again."
    if signup.existing_account or not signup.code_hash:
        return WRONG
    if signup.wrong_codes >= settings.SIGNUP_CODE_MAX_WRONG:
        return "Too many wrong codes. Ask for a new code."
    if signup.code_expires_at is None or timezone.now() >= signup.code_expires_at:
        return "That code has run out. Ask for a new code."
    if not codes.matches(signup, typed):
        return WRONG
    return None


def confirm(signup_id, typed):
    """Check the typed code and, when it is right, set the school up.

    Returns the confirmed `SignUp`, its `school` set when the pool had one and
    None when the school is still being prepared. Raises `Refused` otherwise.

    Quick by design, because the person is waiting on it: a few row writes in
    one transaction (the login, a ready school's name and `Domain`, the
    membership). No schema is built or renamed here (a pooled school keeps its
    schema and gets a name and an address), no password is hashed (the hash
    from sign-up is copied), and no email is sent: the refill, the school made
    when the pool is empty and the note to hello@ are Celery jobs queued after
    commit. A second confirm of a confirmed sign-up returns it untouched, so a
    second tap or a refresh does nothing twice.

    A wrong code is counted in its own statement, outside any transaction the
    refusal would roll back."""
    from . import tasks

    signup = SignUp.objects.filter(pk=signup_id).first()
    if signup is None:
        raise Refused("This sign-up has expired. Start again.")
    if signup.verified_at is not None:
        return signup
    refusal = _code_refusal(signup, typed)
    if refusal:
        if refusal == WRONG:
            SignUp.objects.filter(pk=signup.pk).update(wrong_codes=F("wrong_codes") + 1)
        raise Refused(refusal)

    with transaction.atomic():
        signup = SignUp.objects.select_for_update().get(pk=signup_id)
        if signup.verified_at is not None:
            return signup
        # Looked at again under the lock: a resend in between changed the code.
        refusal = _code_refusal(signup, typed)
        if refusal:
            raise Refused(refusal)
        if User.objects.matching_identifier(signup.email).exists():
            raise Refused("This email already has a Classnode account. Sign in instead.")

        # The phone goes on the login too, so they can sign in with it, unless
        # another login already has it (a phone signs in one person only).
        phone = signup.phone or None
        if phone and User.objects.filter(phone=phone).exists():
            phone = None
        user = User.objects.create_user(
            signup.email, None, email=signup.email, full_name=signup.full_name, phone=phone
        )
        user.password = signup.password
        # What the person agreed to at sign-up goes with them: they are the
        # school's first administrator.
        user.agreed_terms_at = signup.agreed_at
        user.agreed_terms_version = signup.terms_version
        user.agreed_privacy_version = signup.privacy_version
        user.save(update_fields=["password", "agreed_terms_at", "agreed_terms_version", "agreed_privacy_version"])
        signup.user = user
        signup.password = ""
        signup.code_hash = ""
        signup.verified_at = timezone.now()
        school = pool.claim(name=signup.school_name, label=addresses.free_from_name(signup.school_name))
        if school is None:
            signup.preparing_since = signup.verified_at
        else:
            _hand_over(signup, school)
        signup.save()
        signup_id = signup.pk
        transaction.on_commit(lambda: tasks.publish(tasks.refill_pool, []))
        if school is None:
            transaction.on_commit(lambda: tasks.publish(tasks.prepare_school, [signup_id]))
        else:
            transaction.on_commit(lambda: tasks.publish(tasks.tell_classnode, [signup_id]))
    return signup


def _hand_over(signup, school):
    """Make the person who signed up the school's administrator."""
    signup.school = school
    school.contact_email = signup.email
    if signup.sections:
        school.sections = signup.sections
    school.save(update_fields=["contact_email", "sections"])
    grant_membership(signup.user, school, Role.ADMIN, status=MembershipStatus.ACTIVE)


def prepare(signup_id):
    """Make a school for a confirmed sign-up that found the pool empty. In a job only."""
    signup = SignUp.objects.filter(
        pk=signup_id, verified_at__isnull=False, school__isnull=True, user__isnull=False
    ).first()
    if signup is None:
        return None
    school = pool.make(name=signup.school_name, label=addresses.free_from_name(signup.school_name))
    with transaction.atomic():
        signup = SignUp.objects.select_for_update().get(pk=signup_id)
        if signup.school_id is not None:
            return signup.school
        _hand_over(signup, school)
        signup.save(update_fields=["school"])
    return school


def _digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue_handoff(signup):
    """A new one-time token that signs `signup`'s administrator in on its school's address.

    Only the hash is kept. Any earlier token stops working: one at a time."""
    token = secrets.token_urlsafe(32)
    SignUp.objects.filter(pk=signup.pk).update(
        handoff_hash=_digest(token),
        handoff_expires_at=timezone.now() + timedelta(seconds=settings.SIGNUP_HANDOFF_TTL),
    )
    return token


def use_handoff(token, school):
    """The login a handoff `token` for `school` signs in, or None. Works once, then never again.

    The token is spent in the same statement that finds it, so two requests
    racing with one token cannot both get the login."""
    if not token or school is None:
        return None
    with transaction.atomic():
        signup = (
            SignUp.objects.select_for_update()
            .filter(
                handoff_hash=_digest(token),
                handoff_expires_at__gt=timezone.now(),
                school=school,
                user__isnull=False,
            )
            .first()
        )
        if signup is None:
            return None
        SignUp.objects.filter(pk=signup.pk).update(handoff_hash="", handoff_expires_at=None)
    return User.objects.filter(pk=signup.user_id, is_active=True).first()


def waiting():
    """Confirmed sign-ups still without a school, oldest first."""
    return SignUp.objects.filter(verified_at__isnull=False, school__isnull=True).order_by("verified_at")


def remove_unconfirmed(now=None):
    """Empty every sign-up left unconfirmed past the keep window. Returns how many."""
    now = now or timezone.now()
    cutoff = now - timedelta(days=settings.SIGNUP_KEEP_UNCONFIRMED_DAYS)
    return SignUp.objects.filter(
        verified_at__isnull=True, removed_at__isnull=True, created_at__lt=cutoff
    ).update(
        email="",
        full_name="",
        school_name="",
        phone="",
        password="",
        code_hash="",
        code_expires_at=None,
        removed_at=now,
    )


__all__ = [
    "HONEYPOT",
    "SOURCE_FIELDS",
    "AlreadyCreated",
    "Honeypot",
    "Refused",
    "confirm",
    "clean_phone",
    "confirmed_for",
    "issue_handoff",
    "use_handoff",
    "pending_for",
    "prepare",
    "remove_unconfirmed",
    "resend",
    "send_code",
    "start",
    "waiting",
]
