"""Cloudflare Turnstile: is the sign-up or the join request from a person?

Asked of Cloudflare from the server, with the token its box put in the form
(`siteverify`). Off when `settings.TURNSTILE_SECRET_KEY` is blank, which is
development and the test suite; `signup.checks` says so at start-up anywhere
else. When it is on and Cloudflare cannot be reached, the answer is no: the
page asks to try again, rather than letting through what it was set up to stop.
"""

import json
import logging
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings

logger = logging.getLogger(__name__)

#: The form field Cloudflare's box fills in.
FIELD = "cf-turnstile-response"


def enabled() -> bool:
    return bool(settings.TURNSTILE_SECRET_KEY and settings.TURNSTILE_SITE_KEY)


def site_key() -> str:
    return settings.TURNSTILE_SITE_KEY if enabled() else ""


def passes(token: str, address: str = "") -> bool:
    if not enabled():
        return True
    if not token:
        return False
    data = urllib.parse.urlencode(
        {"secret": settings.TURNSTILE_SECRET_KEY, "response": token, "remoteip": address}
    ).encode()
    request = urllib.request.Request(settings.TURNSTILE_VERIFY_URL, data=data, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=8) as response:  # noqa: S310, a fixed https URL
            answer = json.loads(response.read().decode("utf-8"))
    except (OSError, urllib.error.URLError, ValueError):
        logger.exception("Turnstile could not be asked; the request is refused")
        return False
    return bool(answer.get("success"))


__all__ = ["FIELD", "enabled", "passes", "site_key"]
