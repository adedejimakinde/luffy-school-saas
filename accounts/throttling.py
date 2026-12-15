"""How many times sign-in may be got wrong, and what happens then.

This codebase had no throttle of any kind before the sign-in endpoint existed,
and a login route is the wrong place to introduce the concept casually: it is
the one endpoint whose whole purpose is to accept guesses from people who are
not yet anybody. So the shape is stated here rather than left implicit at the
call site.

**Counted, not locked.** Reaching the limit closes the window for a few
minutes; it never disables an account. A lockout looks like the stronger
control and is in fact a weapon: the identifiers here are semi-public by
design — a school publishes staff email addresses, a parent's phone number is
on the enrolment form, a student's handle is printed on their report card — so
anyone who can read a school's website could hold a teacher out of the
gradebook for as long as they cared to keep typing. Against a ten-character
password floor (`AUTH_PASSWORD_VALIDATORS`) a few guesses per quarter-hour buys
an attacker nothing, and costs a teacher who has genuinely forgotten their
password a short wait rather than a call to an administrator who may not be in
the building.

**Failures, not attempts.** A successful sign-in is not counted at all, which
is what makes the per-address limit survive contact with a school. A staff room
reaches the internet through one NAT address, so counting every sign-in would
mean the fortieth teacher to arrive at 07:50 is refused for being the fortieth.
Only mistakes accumulate.

**Postgres, not the cache.** There is no `CACHES` entry in this project, so
Django's default is `LocMemCache` — per process. A cache-backed throttle would
therefore count separately in each worker, turning a limit of ten into ten
times however many processes are running, and nothing about it would look
wrong: the setting would read correctly, the tests would pass on a single
process, and the limit would simply not be the limit in production. The
database is the one shared thing this project already deploys.

The cost is a write per failed attempt, which is the cheapest possible traffic
to pay for, and a row per distinct key ever seen. Rows are reset in place
rather than accumulated, so the table is bounded by distinct keys rather than
by attempts; a sweep of long-idle rows is a maintenance job, not a correctness
one, and is left out deliberately rather than half-built.
"""

import hashlib
import math
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from .identifiers import canonical_username
from .models import SignInAttempts, SignInScope

#: Constraint that fires when two requests create the counter for one key at the
#: same instant. Named so the collision can be told apart from any other
#: integrity failure, on the same reasoning as
#: `gradebook.services._is_the_first_mark_colliding()`.
_COUNTER_COLLISION = "one_signin_counter_per_key"


#: "Forgot password"'s two scopes, which count requests over an hour
#: (`accounts.password_reset`), not wrong answers over a quarter of one.
_RESET_SCOPES = (SignInScope.RESET_ACCOUNT, SignInScope.RESET_ADDRESS)
#: Self sign-up's and the join link's, which count requests over an hour too.
_SIGNUP_SCOPES = (SignInScope.SIGNUP_ADDRESS, SignInScope.SIGNUP_EMAIL, SignInScope.JOIN_ADDRESS)


def _window(scope=None) -> timedelta:
    """The counting window, read per call so `override_settings` is honoured."""
    if scope in _RESET_SCOPES:
        return timedelta(seconds=settings.PASSWORD_RESET_THROTTLE_WINDOW)
    if scope in _SIGNUP_SCOPES:
        return timedelta(seconds=settings.SIGNUP_THROTTLE_WINDOW)
    if scope == SignInScope.CBT_LIVE:
        return timedelta(seconds=settings.CBT_LIVE_WINDOW)
    return timedelta(seconds=settings.SIGN_IN_THROTTLE_WINDOW)


def _limit(scope) -> int:
    """This scope's cap, read per call so `override_settings` is honoured.

    Named rather than defaulted, because a scope added later and forgotten here
    would silently inherit the identifier's cap — a limit that is wrong without
    ever looking wrong, which is the failure `_window()` above is written the
    same way to avoid.
    """
    if scope == SignInScope.ADDRESS:
        return settings.SIGN_IN_MAX_FAILURES_PER_ADDRESS
    if scope in (SignInScope.CHANNEL, SignInScope.BLOG_EMAIL):
        return settings.SIGN_IN_MAX_FAILURES_PER_CHANNEL
    if scope == SignInScope.CHECKER_NUMBER:
        return settings.CHECKER_MAX_FAILURES_PER_ADMISSION_NUMBER
    if scope == SignInScope.CHECKER_ADDRESS:
        return settings.CHECKER_MAX_FAILURES_PER_ADDRESS
    if scope == SignInScope.SIT_NUMBER:
        return settings.SIT_MAX_FAILURES_PER_ADMISSION_NUMBER
    if scope == SignInScope.SIT_ADDRESS:
        return settings.SIT_MAX_FAILURES_PER_ADDRESS
    if scope == SignInScope.RESET_ACCOUNT:
        return settings.PASSWORD_RESET_MAX_PER_ACCOUNT
    if scope == SignInScope.RESET_ADDRESS:
        return settings.PASSWORD_RESET_MAX_PER_ADDRESS
    if scope == SignInScope.SIGNUP_ADDRESS:
        return settings.SIGNUP_MAX_PER_ADDRESS
    if scope == SignInScope.SIGNUP_EMAIL:
        return settings.SIGNUP_MAX_PER_EMAIL
    if scope == SignInScope.JOIN_ADDRESS:
        return settings.JOIN_MAX_PER_ADDRESS
    if scope == SignInScope.CBT_LIVE:
        return settings.CBT_LIVE_MAX_PER_ACCOUNT
    return settings.SIGN_IN_MAX_FAILURES_PER_IDENTIFIER


def client_address(request) -> str:
    """The address to count against, and only as much of it as we can trust.

    `X-Forwarded-For` is written by whoever sent the request until a proxy we
    control overwrites it, so believing it by default would hand every client a
    way to opt out of the per-address limit by inventing an address per
    guess. `TRUSTED_PROXY_COUNT` says how many hops at the *right-hand* end of
    that header this deployment put there; the default of zero means the header
    is ignored entirely and `REMOTE_ADDR` — the only address the socket itself
    can vouch for — is used.

    Setting it too high is the dangerous direction: each extra hop hands one
    more entry back to the caller. It is a deployment fact, so it lives in
    settings rather than being guessed from the request.

    A request with no `REMOTE_ADDR` at all — which WSGI does not produce, but
    which is the one input that would matter — falls into a single shared
    bucket rather than skipping the limit. Fifty failures would then close that
    bucket for everybody, so the failure mode is a wait for all rather than a
    free pass for one; of the two, that is the one to be caught by.
    """
    hops = settings.TRUSTED_PROXY_COUNT
    remote_addr = request.META.get("REMOTE_ADDR") or ""
    if hops < 1:
        return remote_addr

    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if not forwarded:
        return remote_addr

    chain = [part.strip() for part in forwarded.split(",") if part.strip()]
    if not chain:
        return remote_addr
    # Count in from the right: the last entry was written by our own edge, the
    # one before it by the hop in front of that, and so on.
    return chain[-min(hops, len(chain))]


def key_for(scope, value: str) -> str:
    """The stored form of a throttle key.

    Identifiers are normalized first so that the three spellings of one phone
    number share a bucket — `matching_identifier()` resolves them to one
    account, so counting them as three would give an attacker three windows for
    one target — and then hashed, because what arrives here is not reliably an
    identifier. See `SignInAttempts`.

    The checker's admission number is hashed without `canonical_username()`,
    which would read it as a phone number or an email. Its caller has already
    put the school in front of it. So is a password reset's account key, which
    its caller has already made one key for one account
    (`accounts.password_reset._account_key`).
    """
    if scope in (
        SignInScope.ADDRESS,
        SignInScope.CHECKER_ADDRESS,
        SignInScope.RESET_ADDRESS,
        SignInScope.SIGNUP_ADDRESS,
        SignInScope.JOIN_ADDRESS,
    ):
        return value
    if scope in (SignInScope.CHECKER_NUMBER, SignInScope.RESET_ACCOUNT, SignInScope.CBT_LIVE):
        return hashlib.sha256((value or "").encode("utf-8")).hexdigest()
    normalized = canonical_username((value or "").strip()).casefold()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def blocked_for(scope, value: str):
    """Seconds until `value` may try again, or None if it may try now.

    Read without a lock. Two failures racing can leave the count one short of
    where a serial run would have put it, which lets a single extra guess
    through a window of several minutes — the wrong thing to buy a row lock on
    the path every honest sign-in also takes. The count itself is not lost:
    `record_failure()` does take the lock.
    """
    row = (
        SignInAttempts.objects.filter(scope=scope, key=key_for(scope, value))
        .only("failures", "window_started_at")
        .first()
    )
    if row is None or row.failures < _limit(scope):
        return None

    ends_at = row.window_started_at + _window(scope)
    remaining = (ends_at - timezone.now()).total_seconds()
    if remaining <= 0:
        # The window has run out; the count is stale and the next failure
        # resets it. Nothing to serve here.
        return None
    return max(1, math.ceil(remaining))


def _is_the_counter_colliding(exc) -> bool:
    """Did two requests create this key's row together, or did something else fail?

    Postgres names the constraint that refused the row, so this is asked of the
    failure itself rather than inferred from whether a row is there now — the
    inference is wrong in both directions under concurrency. A cause carrying no
    diagnostics is treated as "not a collision", so an unrecognised failure is
    raised rather than swallowed into a retry.
    """
    diag = getattr(getattr(exc, "__cause__", None), "diag", None)
    return getattr(diag, "constraint_name", None) == _COUNTER_COLLISION


def _locked_counter(scope, key: str) -> SignInAttempts:
    """This key's row, locked for update, created if it is not there yet."""
    row = SignInAttempts.objects.select_for_update().filter(scope=scope, key=key).first()
    if row is not None:
        return row
    try:
        # Its own atomic block: an IntegrityError leaves the enclosing
        # transaction unusable, and the enclosing transaction is the one that
        # still has to record the failure.
        with transaction.atomic():
            return SignInAttempts.objects.create(scope=scope, key=key)
    except IntegrityError as exc:
        if not _is_the_counter_colliding(exc):
            raise
        # Somebody else created it between the select and the insert. Theirs is
        # as good as ours; take the lock on it.
        return SignInAttempts.objects.select_for_update().get(scope=scope, key=key)


def record_failure(scope, value: str) -> None:
    """Count one wrong answer against `value`, starting a window if none is open.

    Locked, because two wrong answers arriving together would otherwise both
    read the same count and both write count+1 — losing one, which is the whole
    of the limit if it happens at the boundary.
    """
    with transaction.atomic():
        row = _locked_counter(scope, key_for(scope, value))
        now = timezone.now()
        if now - row.window_started_at >= _window(scope):
            row.window_started_at = now
            row.failures = 0
        row.failures += 1
        row.save(update_fields=["failures", "window_started_at"])


def record_request(scope, value: str) -> None:
    """Count one request against `value`: the same counter, for a scope that counts asking.

    "Forgot password" counts every request for a link, not wrong answers
    (`SignInScope.RESET_ACCOUNT`). The arithmetic is `record_failure()`'s, and
    `blocked_for()` reads it the same way; the name is what differs, so a call
    site does not read as though asking for a link were a mistake.
    """
    record_failure(scope, value)


def take(scope, value: str):
    """Count one request against `value` and say whether it is over the limit: the
    seconds to wait if so, else None. **One statement**, for a route asked every few
    seconds (`cbt.live`): an upsert that starts a fresh window when the old one has run
    out and hands back the count, so the read and the write cannot race.

    `record_request()` then `blocked_for()` would be four statements and a row lock on a
    path that is asked four times a minute per open page. The table is the public
    schema's, named in full, so a school's `search_path` cannot point it elsewhere.
    """
    now = timezone.now()
    window = _window(scope)
    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO public.accounts_signinattempts AS counter (scope, key, failures, window_started_at)
            VALUES (%s, %s, 1, %s)
            ON CONFLICT (scope, key) DO UPDATE SET
                failures = CASE WHEN counter.window_started_at <= %s THEN 1 ELSE counter.failures + 1 END,
                window_started_at = CASE WHEN counter.window_started_at <= %s THEN EXCLUDED.window_started_at
                                         ELSE counter.window_started_at END
            RETURNING failures, window_started_at
            """,
            [scope, key_for(scope, value), now, now - window, now - window],
        )
        count, started = cursor.fetchone()
    if count <= _limit(scope):
        return None
    return max(1, math.ceil((started + window - now).total_seconds()))


def clear(scope, value: str) -> None:
    """Forget the failures counted against `value`.

    Called for the identifier on a successful sign-in, so that a teacher who
    mistypes twice in the morning is not one mistake from a wait in the
    afternoon.

    Deliberately **not** called for the address. Clearing that on success would
    hand an attacker a reset button: sign in to an account they own, and the
    count of everything they just tried against everybody else's goes to zero.
    """
    SignInAttempts.objects.filter(scope=scope, key=key_for(scope, value)).delete()
