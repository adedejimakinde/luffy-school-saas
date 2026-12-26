"""Account numbers and IDs, encrypted at rest. `docs/payroll.md`, "Data protection".

Fernet (AES in CBC mode with an HMAC), as `messaging.seal` uses for a code on the queue.
The key is only in the server's environment: `settings.PAYROLL_KEY`, or one derived from
`SECRET_KEY` until that is set. New values are always written under the first; reading tries
both, so a school that began before the key was added loses nothing.

`SealedField` holds the value whole in Python and the token in the database, so no query can
search by it. A value that cannot be opened raises: writing a blank over a number nobody can
read any more would destroy it.
"""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.db import models

_LABEL = b"classnode.payroll.numbers.v1\x00"


class CannotBeOpened(Exception):
    """A stored number does not open under this server's keys. PAYROLL_KEY has changed or is missing."""


def _key(secret: str) -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(_LABEL + secret.encode("utf-8")).digest()))


def _box() -> MultiFernet:
    return MultiFernet([_key(s) for s in (settings.PAYROLL_KEY, settings.SECRET_KEY) if s])


def seal(value: str) -> str:
    return _box().encrypt(value.encode("utf-8")).decode("ascii") if value else ""


def unseal(token: str) -> str:
    if not token:
        return ""
    try:
        return _box().decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken:
        raise CannotBeOpened("A payroll number cannot be opened with this server's PAYROLL_KEY.") from None


def masked(value: str) -> str:
    """`•••• 6789`. Nothing for nothing, and never a short number whole."""
    if not value:
        return ""
    return f"•••• {value[-4:]}" if len(value) > 6 else "••••"


class SealedField(models.TextField):
    """Text that is whole in Python and a Fernet token in the database."""

    def get_prep_value(self, value):
        return seal(super().get_prep_value(value) or "")

    def from_db_value(self, value, expression, connection):
        return unseal(value or "")

    def get_lookup(self, name):
        raise TypeError("A sealed number cannot be searched for: the same number is stored differently every time.")


__all__ = ["CannotBeOpened", "SealedField", "masked", "seal", "unseal"]
