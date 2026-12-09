"""Startup checks for the sign-up's settings.

Only the half-configured case is an error. No keys at all is allowed: the keys
are secrets kept off `deploy/production.env`, which the deployment check runs
under, and sign-up keeps its honeypot and limits without them (`docs/signup.md`).
"""

from django.conf import settings
from django.core.checks import Error, register


@register()
def turnstile_keys(app_configs, **kwargs):
    if bool(settings.TURNSTILE_SITE_KEY) != bool(settings.TURNSTILE_SECRET_KEY):
        return [
            Error(
                "Set both TURNSTILE_SITE_KEY and TURNSTILE_SECRET_KEY, or neither.",
                hint="With one key the box is drawn and never checked, or checked and never drawn.",
                id="signup.E001",
            )
        ]
    return []
