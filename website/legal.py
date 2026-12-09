"""Which wording of the terms and the privacy notice somebody agreed to.

A version is the first 12 hex characters of the SHA-256 of the page's template,
`website/templates/website/terms.html` and `privacy.html`, as this build serves
it. It changes whenever the wording does, with nobody having to remember to
bump a number, and it names one exact text: hashing the template at any commit
finds the commit whose wording a version stands for.

Recorded with each sign-up when its box is ticked (`signup.service.start`) and
copied to the school's first administrator when the email is confirmed
(`User.agreed_terms_at`).
"""

import hashlib
from functools import lru_cache
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parent / "templates" / "website"

#: The page each version is for, and its template.
PAGES = {"terms": "terms.html", "privacy": "privacy.html"}


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:12]


@lru_cache(maxsize=None)
def version(page: str) -> str:
    """The version of `page` ("terms" or "privacy") this build serves."""
    return fingerprint((TEMPLATES / PAGES[page]).read_text())


__all__ = ["PAGES", "fingerprint", "version"]
