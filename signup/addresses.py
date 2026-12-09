"""A school's web address: the one label under the platform domain it answers on.

The rules are `schools.onboarding.check_host()`'s, which the platform's own
`create_school` goes through; this adds what a sign-up needs on top: a label
made from the school's name, and a refusal said as a sentence a proprietor can
act on rather than as an operator's error.
"""

import re
from typing import Optional

from django.conf import settings

from schools.demo_slugs import demo_schools_allowed, is_demo_name
from schools.models import Domain, School
from schools.onboarding import RESERVED, OnboardingError, check_host

#: Words a school's name often ends with that make an address longer and no clearer.
_LONGEST = 30


def from_name(name: str) -> str:
    """"Sunrise College, Abeokuta" is `sunrisecollege`: the name before its first
    comma, in lowercase letters and digits."""
    before = (name or "").split(",", 1)[0].lower()
    label = re.sub(r"[^a-z0-9]", "", before)[:_LONGEST]
    return label or "school"


def host_for(label: str) -> str:
    return f"{label}.{settings.PLATFORM_DOMAIN}"


def problem_with(label: str, *, school=None) -> Optional[str]:
    """Why `label` cannot be this school's address, or None when it can.

    `school` is the school asking, whose own address is not "taken"."""
    label = (label or "").strip().lower()
    if not label:
        return "Type the address you want, such as sunrisecollege."
    try:
        check_host(host_for(label))
    except OnboardingError:
        return "Use only small letters, numbers and hyphens, with no space or full stop."
    portal_label = (settings.PORTAL_HOST or "").split(".", 1)[0]
    if label in RESERVED or label == portal_label or label.startswith("pool-"):
        return "That address is kept for Classnode itself. Choose another."
    if not demo_schools_allowed() and is_demo_name(label):
        return "That address is kept for Classnode's demo. Choose another."
    others = School.objects.filter(slug=label)
    domains = Domain.objects.filter(domain=host_for(label))
    if school is not None:
        others = others.exclude(pk=school.pk)
        domains = domains.exclude(tenant_id=school.pk)
    if others.exists() or domains.exists():
        return "Another school already has that address. Choose another."
    return None


def free_from_name(name: str) -> str:
    """The first free address made from `name`: `sunrisecollege`, then `sunrisecollege2`..."""
    base = from_name(name)
    for n in range(1, 500):
        label = base if n == 1 else f"{base}{n}"
        if problem_with(label) is None:
            return label
    raise OnboardingError(f"No free address near {base!r}.")


__all__ = ["free_from_name", "from_name", "host_for", "problem_with"]
