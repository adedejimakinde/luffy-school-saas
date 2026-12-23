"""The classes a parent chooses from: by year, not by arm. `docs/admissions.md`.

A school's `ClassGroup`s are arms ("JSS 1A", "JSS 1B"). A parent applies for the
year, "JSS 1", and the office chooses the arm when the child is accepted. The
year is the class's name with the arm taken off its end; a name with no number
in it ("Reception") is a year of its own. Worked out on every read, so there is
no second list of classes to keep in step.
"""

import re

from academics.models import ClassGroup

#: "JSS 1A", "JSS 1 A", "JSS 1-A", "Primary 4 Gold": the part up to the number, then the arm.
_ARM = re.compile(r"^(.*?\d+)(?:[\s\-/]*[A-Za-z]|[\s\-/]+\S.*)?$")


def year_of(class_name: str) -> str:
    name = " ".join(str(class_name or "").split())
    match = _ARM.match(name)
    return match.group(1) if match else name


def years() -> list:
    """The school's years, in its own order, from its active classes."""
    return list(dict.fromkeys(year_of(g.name) for g in ClassGroup.objects.filter(is_active=True)))


def open_years(chosen) -> list:
    """Those of `chosen` the school still teaches, in the school's order."""
    chosen = set(chosen or ())
    return [year for year in years() if year in chosen] if chosen else []


__all__ = ["open_years", "year_of", "years"]
