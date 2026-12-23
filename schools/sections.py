"""The sections a school runs, and what each one is. `docs/sections.md`.

The vocabulary, and what a school has chosen, read off its `School` row: every page
already holds that row, so nothing here costs a query. Plain functions; what is done
about a section (switching it, who sees it) is `academics.sections`.

A **section** is one of four and is what a school switches on. A **group** is one of
three, Nursery, Primary and Secondary, and is what a person looks at: junior and senior
secondary share teachers, subjects and pages, so they are one group.
"""

import re
from dataclasses import dataclass

NURSERY = "nursery"
PRIMARY = "primary"
JUNIOR = "junior"
SENIOR = "senior"
SECONDARY = "secondary"

#: Every section, youngest first: the order children move through them.
SECTIONS = (NURSERY, PRIMARY, JUNIOR, SENIOR)
SECTION_CHOICES = (
    (NURSERY, "Nursery"),
    (PRIMARY, "Primary"),
    (JUNIOR, "Junior secondary"),
    (SENIOR, "Senior secondary"),
)
LABELS = dict(SECTION_CHOICES)

GROUPS = (NURSERY, PRIMARY, SECONDARY)
GROUP_CHOICES = ((NURSERY, "Nursery"), (PRIMARY, "Primary"), (SECONDARY, "Secondary"))
GROUP_LABELS = dict(GROUP_CHOICES)

#: The switcher's fourth choice, for the administrator and the principal.
ALL = "all"

#: What every school that existed before sections runs.
BEFORE = (JUNIOR, SENIOR)

#: One line under each section on the School sections page: what it adds.
ADDS = {
    NURSERY: "Creche to Nursery 2: registers, fees, parents and the timetable. Report cards are coming soon.",
    PRIMARY: "Primary 1 to 6: everything in Nursery, and scores and the Standard report card.",
    JUNIOR: "JSS 1 to JSS 3: subject teachers, state report cards, national CA and BECE sheets.",
    SENIOR: "SS 1 to SS 3: subject teachers, state report cards, WAEC sheets, WASSCE and UTME practice.",
}

# -- level numbers --------------------------------------------------------------------
#
# `ClassGroup.level` is where a class sits in the school's order. Secondary schools
# already use 0 and up, so primary and nursery sit below nought and nobody is renumbered.

_BASE = {NURSERY: -100, PRIMARY: -50, JUNIOR: 0, SENIOR: 3}
_YEARS = {PRIMARY: 6, JUNIOR: 3, SENIOR: 3}
#: A nursery list never grows into primary's numbers.
MAX_NURSERY_LEVELS = 12
NURSERY_LEVELS = ("Creche", "Pre-nursery", "Nursery 1", "Nursery 2")


@dataclass(frozen=True)
class Level:
    section: str
    number: int
    name: str
    #: Its place in the section, from 1.
    place: int
    on: bool = True


def group_of(section: str) -> str:
    return section if section in (NURSERY, PRIMARY) else SECONDARY


def group_of_level(number: int) -> str:
    """The group a level number belongs to: see the bases above."""
    if number >= 0:
        return SECONDARY
    return PRIMARY if number > _BASE[PRIMARY] else NURSERY


def sections_in(group: str) -> tuple:
    return tuple(s for s in SECTIONS if group_of(s) == group)


def running(school) -> tuple:
    """The sections switched on at `school`, youngest first."""
    on = getattr(school, "sections", None) or BEFORE
    return tuple(s for s in SECTIONS if s in on)


def groups(school) -> tuple:
    """The groups switched on, youngest first."""
    return tuple(g for g in GROUPS if any(group_of(s) == g for s in running(school)))


def names(school) -> str:
    """"Nursery, Primary and Junior secondary": what the school runs, in words."""
    labels = [LABELS[s] for s in running(school)]
    return " and ".join([", ".join(labels[:-1]), labels[-1]] if len(labels) > 1 else labels)


def only_secondary(school) -> bool:
    """A school with no nursery and no primary: every page is what it was before sections."""
    return groups(school) == (SECONDARY,)


def as_before(school) -> bool:
    """Junior and senior, and never anything else: what every school ran before sections.

    A school that once ran nursery or primary keeps their classes and subjects, so its lists
    are still filtered after it switches them off (`academics.sections.switch_as` leaves an
    entry in `section_setup` for each section it switches).
    """
    ran = getattr(school, "section_setup", None) or {}
    return running(school) == BEFORE and NURSERY not in ran and PRIMARY not in ran


def runs_secondary(school) -> bool:
    return SECONDARY in groups(school)


# -- a section's own settings ----------------------------------------------------------


def setup_of(school, section: str) -> dict:
    return (getattr(school, "section_setup", None) or {}).get(section) or {}


def class_teacher_enters(school, section: str) -> bool:
    """"Class teacher enters every subject": on for nursery and primary until changed."""
    return bool(setup_of(school, section).get("class_teacher", section in (NURSERY, PRIMARY)))


def shown_as_basic(school) -> bool:
    return bool(setup_of(school, PRIMARY).get("basic"))


def nursery_levels(school) -> list:
    """`[(name, on)]` in the school's own order. A level keeps its place for good."""
    saved = setup_of(school, NURSERY).get("levels")
    if not saved:
        return [(name, True) for name in NURSERY_LEVELS]
    return [(row["name"], bool(row.get("on", True))) for row in saved]


def levels(school, section: str) -> list:
    """Every level of a section, on and off."""
    base = _BASE[section]
    if section == NURSERY:
        return [Level(section, base + i, name, i, on) for i, (name, on) in enumerate(nursery_levels(school), 1)]
    word = {PRIMARY: "Basic" if shown_as_basic(school) else "Primary", JUNIOR: "JSS", SENIOR: "SS"}[section]
    return [Level(section, base + i, f"{word} {i}", i) for i in range(1, _YEARS[section] + 1)]


def levels_offered(school) -> list:
    """The levels a school offers: those switched on, in the sections it runs.

    The one list for setup and for any page that asks which class a child is for,
    such as an application for admission.
    """
    return [level for section in running(school) for level in levels(school, section) if level.on]


def level_name(school, section: str, number: int) -> str:
    return next((lv.name for lv in levels(school, section) if lv.number == number), "")


_SENIOR = re.compile(r"^\s*(S\.?\s*S\.?|senior)", re.IGNORECASE)
_JUNIOR = re.compile(r"^\s*(J\.?\s*S\.?|junior|basic\s*[789]\b)", re.IGNORECASE)


def secondary_section(name: str, level: int = 0) -> str:
    """Junior or senior, for a secondary class known by its name and number.

    What the migration used for the classes schools already had, and what a class added
    by name gets. The name decides; failing that the numbers setup has always used (JSS 1
    to 3 are 1 to 3, SS 1 to 3 are 4 to 6).
    """
    if _JUNIOR.match(name or ""):
        return JUNIOR
    if _SENIOR.match(name or ""):
        return SENIOR
    return SENIOR if 4 <= (level or 0) <= 6 else JUNIOR


# -- words ------------------------------------------------------------------------------


def child_word(group: str, count: int = 1) -> str:
    """"pupil" in nursery and primary, "student" in secondary."""
    word = "student" if group == SECONDARY else "pupil"
    return word if count == 1 else f"{word}s"


__all__ = [
    "ADDS", "ALL", "BEFORE", "GROUPS", "GROUP_CHOICES", "GROUP_LABELS", "JUNIOR", "LABELS", "Level",
    "MAX_NURSERY_LEVELS", "NURSERY", "PRIMARY", "SECONDARY", "SECTIONS", "SECTION_CHOICES", "SENIOR",
    "as_before", "child_word", "class_teacher_enters", "group_of", "group_of_level", "groups", "level_name", "levels", "levels_offered", "names",
    "nursery_levels", "only_secondary", "running", "runs_secondary", "secondary_section", "sections_in",
    "setup_of", "shown_as_basic",
]
