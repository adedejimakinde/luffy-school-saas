"""The six-digit code that confirms a sign-up's email.

Kept as a keyed hash, never as the code: an HMAC of the sign-up's id and the
code under the project's secret, so a copy of the table is no list of codes
and one sign-up's hash says nothing about another's.
"""

import hashlib
import hmac
import secrets

from django.conf import settings


def new_code() -> str:
    return f"{secrets.randbelow(10**6):06d}"


def hash_of(signup_id: int, code: str) -> str:
    message = f"signup:{signup_id}:{code}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()


def clean(typed: str) -> str:
    """What was typed, as six digits: spaces and dashes a phone adds are dropped."""
    return "".join(ch for ch in (typed or "") if ch.isdigit())


def matches(signup, typed: str) -> bool:
    code = clean(typed)
    if len(code) != 6 or not signup.code_hash:
        return False
    return hmac.compare_digest(signup.code_hash, hash_of(signup.pk, code))


__all__ = ["clean", "hash_of", "matches", "new_code"]
