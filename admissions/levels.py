"""The levels a parent chooses from, and the section each one is in. `docs/admissions.md`.

A parent applies for a level, "Primary 3" or "JSS 1", and the office chooses the arm when
the child is accepted. Which levels there are, and what each is called, is
`schools.sections.levels_offered()`'s answer and nobody else's: those of the sections the
school has switched on, in its own words. A level is kept by its number, so a school that
renames one, or shows Primary as Basic, does not lose what it had chosen.
"""

from schools import sections


def offered(school) -> list:
    """Every level a child may be admitted to now, youngest first."""
    return sections.levels_offered(school)


def among(school, numbers) -> list:
    """Those of `numbers` the school offers now, youngest first."""
    numbers = set(numbers or ())
    return [level for level in offered(school) if level.number in numbers] if numbers else []


def find(school, number):
    """The level with this number, whether or not its section is on. None if there is none."""
    return next(
        (lv for section in sections.SECTIONS for lv in sections.levels(school, section) if lv.number == number), None
    )


def visible(school, applications):
    """Without the applications to a section that is switched off. They are kept, not deleted,
    and are back when it is on again (`docs/sections.md`, "Switching sections on and off")."""
    return applications.filter(section__in=sections.running(school))


def child_word(application) -> str:
    """"pupil" for a nursery or primary place, "student" for a secondary one."""
    return sections.child_word(sections.group_of(application.section))


def likeliest_first(groups, application) -> list:
    """The section's classes with the offered level's own arms first: by name, then by level."""

    def squashed(name):
        return "".join(str(name or "").split()).casefold()

    wanted = squashed(application.offered_class)
    return sorted(
        groups,
        key=lambda g: (not (wanted and squashed(g.name).startswith(wanted)), g.level != application.offered_level),
    )


__all__ = ["among", "child_word", "find", "likeliest_first", "offered", "visible"]
