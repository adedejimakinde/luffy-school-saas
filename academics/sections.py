"""Switching a school's sections, and what each person sees of them. `docs/sections.md`.

`schools.sections` says what a section is and reads what a school chose. This module does
the two things that need the school's own tables:

- **changes a section**: `switch_as()`, the administrator's alone, and `change_as()` for a
  section's own settings;
- **answers what this request looks at**: `view_for(request)`, which every page's class list
  and subject list is narrowed by.

A school that runs only junior and senior secondary gets `View.plain`: no filter, no switcher
and no query, so every page there is what it was.
"""

from dataclasses import dataclass
from typing import Optional

from django.db import transaction

from accounts.models import LIVE_STATUSES, STAFF_ROLES, Membership, Role
from audit import log
from schools import sections as vocabulary
from schools.models import School
from schools.sections import ALL, NURSERY, PRIMARY, SECONDARY, SECTIONS, group_of, sections_in

from .models import ClassGroup, ClassPlacement, ClassTeacher, SectionChoice, Term
from .services import SETUP_ROLES, AcademicsError

#: Who may switch a section on or off: the administrator, who is the proprietor.
SWITCHING_ROLES = frozenset({Role.ADMIN.value})

#: Who may read the School sections page and change a section's own settings.
SETTING_ROLES = SETUP_ROLES

#: Who is offered "All sections".
ALL_SECTIONS_ROLES = frozenset({Role.ADMIN.value, Role.PRINCIPAL.value})

#: Roles that see every section the school runs. Anyone else sees where they teach.
EVERY_SECTION_ROLES = STAFF_ROLES - {Role.TEACHER.value}


class SectionError(AcademicsError):
    """A section could not be changed as asked. The message is for the person."""


class NotAllowedToSwitch(SectionError):
    pass


class PupilsStillThere(SectionError):
    """The section has pupils in current classes, and nobody has confirmed that number."""

    def __init__(self, section, count):
        self.section, self.count = section, count
        word = vocabulary.child_word(group_of(section), count)
        super().__init__(
            f"{vocabulary.LABELS[section]} still has {count} {word} in current classes. "
            f"Switching it off hides them and deletes nothing."
        )


# -- changing a section --------------------------------------------------------------------


def _roles(actor, school) -> set:
    return set(actor.roles_at(school)) if getattr(actor, "is_authenticated", False) else set()


def can_switch(actor, school) -> bool:
    return bool(_roles(actor, school) & SWITCHING_ROLES)


def can_change(actor, school) -> bool:
    return bool(_roles(actor, school) & SETTING_ROLES)


def children_in(section: str) -> int:
    """How many children are in this section's classes this term."""
    placed = ClassPlacement.objects.filter(
        term__is_current=True, class_group__section=section, class_group__is_active=True
    ).values("student_membership_id")
    return Membership.objects.filter(pk__in=placed, role=Role.STUDENT, status__in=LIVE_STATUSES).count()


def _save(school, locked, **fields):
    """Write the shared row, and the copy the caller is holding."""
    for name, value in fields.items():
        setattr(locked, name, value)
        setattr(school, name, value)
    locked.save(update_fields=list(fields))


def _forget_home(school):
    from home import facts

    transaction.on_commit(lambda: facts.forget(school))


@transaction.atomic
def switch_as(actor, school, section: str, on: bool, *, confirmed: Optional[int] = None) -> bool:
    """Switch `section` on or off at `school`. True when it changed anything.

    Off deletes nothing. Its open classes are closed and marked `hidden_by_section`, and
    on opens exactly those again. With children in current classes it refuses until
    `confirmed` is the number there now (`PupilsStillThere`).
    """
    if not can_switch(actor, school):
        raise NotAllowedToSwitch(
            "Only the administrator, the school's proprietor, can switch a section on or off."
        )
    if section not in SECTIONS:
        raise SectionError("Choose one of the school's sections.")
    # One switch at a time, and read again under the lock: the row a page holds may be old.
    locked = School.objects.select_for_update().get(pk=school.pk)
    before = vocabulary.running(locked)
    if (section in before) == bool(on):
        return False
    label = vocabulary.LABELS[section]
    if on:
        after = tuple(s for s in SECTIONS if s in before or s == section)
        classes = ClassGroup.objects.filter(section=section, hidden_by_section=True)
        touched = classes.update(is_active=True, hidden_by_section=False)
        count = 0
    else:
        after = tuple(s for s in before if s != section)
        if not after:
            raise SectionError("Your school needs at least one section. Switch another one on first.")
        count = children_in(section)
        if count and confirmed != count:
            raise PupilsStillThere(section, count)
        classes = ClassGroup.objects.filter(section=section, is_active=True)
        touched = classes.update(is_active=False, hidden_by_section=True)
    # The entry says the school has run this section, whatever is on now (`vocabulary.as_before`).
    setup = dict(locked.section_setup or {})
    setup.setdefault(section, {})
    _save(school, locked, sections=list(after), section_setup=setup)
    log.record(
        actor, school,
        action="switched-on" if on else "switched-off", kind="section", item_name=label,
        summary=(
            f"Switched {label} on. {_classes(touched)} came back."
            if on
            else f"Switched {label} off. {_classes(touched)} hidden, with "
            f"{count} {vocabulary.child_word(group_of(section), count)}. Nothing was deleted."
        ),
        before={"sections": list(before)}, after={"sections": list(after)},
    )
    _forget_home(school)
    return True


def _classes(n) -> str:
    return "1 class" if n == 1 else f"{n} classes"


@transaction.atomic
def start_with(actor, school, wanted) -> tuple:
    """The sections setup step 1 was told. The first time, exactly those; later, any that
    are new are switched on by the administrator and none is switched off."""
    wanted = tuple(s for s in SECTIONS if s in wanted)
    if not wanted:
        raise SectionError("Tick at least one section.")
    if school.school_step_done_at is None and not ClassGroup.objects.exclude(section__in=wanted).exists():
        locked = School.objects.select_for_update().get(pk=school.pk)
        if vocabulary.running(locked) != wanted:
            before = list(vocabulary.running(locked))
            _save(school, locked, sections=list(wanted))
            log.record(
                actor, school, action="chose", kind="section",
                summary="Chose the school's sections: " + ", ".join(vocabulary.LABELS[s] for s in wanted) + ".",
                before={"sections": before}, after={"sections": list(wanted)},
            )
        return wanted
    for section in wanted:
        if section not in vocabulary.running(school):
            switch_as(actor, school, section, True)
    return wanted


@transaction.atomic
def change_as(actor, school, section: str, **wanted) -> bool:
    """Change a section's own settings: `class_teacher`, `basic`, `levels`.

    `levels` is nursery's list, `[{"name", "on"}]` in order. A level keeps its place, so the
    classes already in it keep their level; one is renamed or switched off, never removed.
    """
    if not can_change(actor, school):
        raise NotAllowedToSwitch("A section's settings are changed by the principal or the administrator.")
    if section not in SECTIONS:
        raise SectionError("Choose one of the school's sections.")
    locked = School.objects.select_for_update().get(pk=school.pk)
    setup = dict(locked.section_setup or {})
    was = dict(setup.get(section) or {})
    now = dict(was)
    if "class_teacher" in wanted:
        now["class_teacher"] = bool(wanted["class_teacher"])
    if "basic" in wanted and section == PRIMARY:
        now["basic"] = bool(wanted["basic"])
    if "levels" in wanted and section == NURSERY:
        now["levels"] = _nursery_list(vocabulary.nursery_levels(locked), wanted["levels"])
    if now == was:
        return False
    setup[section] = now
    _save(school, locked, section_setup=setup)
    log.record(
        actor, school, action="changed", kind="section", item_name=vocabulary.LABELS[section],
        summary=f"Changed the settings of {vocabulary.LABELS[section]}.", before=was, after=now,
    )
    return True


def _nursery_list(have, wanted) -> list:
    rows, seen = [], set()
    for row in wanted:
        name = " ".join(str(row.get("name") or "").split())
        if not name:
            if len(rows) < len(have):
                raise SectionError("Give every level a name. Switch off one you do not run.")
            continue
        if len(name) > 40:
            raise SectionError("Keep a level's name to 40 letters.")
        if name.casefold() in seen:
            raise SectionError(f"{name} is there twice.")
        seen.add(name.casefold())
        rows.append({"name": name, "on": bool(row.get("on"))})
    if len(rows) < len(have):
        raise SectionError("A level is switched off, not removed.")
    if len(rows) > vocabulary.MAX_NURSERY_LEVELS:
        raise SectionError(f"A nursery section has at most {vocabulary.MAX_NURSERY_LEVELS} levels.")
    if not any(row["on"] for row in rows):
        raise SectionError("Leave at least one level on.")
    return rows


@transaction.atomic
def add_class_as(actor, school, section: str, number: int, arm: str = ""):
    """Add one class by its level, in a section the school runs: "Primary 3A"."""
    from .services import create_class_group_as

    if section not in vocabulary.running(school):
        raise SectionError(f"{vocabulary.LABELS.get(section, 'That section')} is switched off.")
    level = next((lv for lv in vocabulary.levels(school, section) if lv.number == number and lv.on), None)
    if level is None:
        raise SectionError("Choose one of this section's levels.")
    arm = " ".join((arm or "").split())
    # "Primary 3" and "A" is "Primary 3A"; "Creche" and "Blue" is "Creche Blue".
    joined = f"{level.name}{arm.upper()}" if len(arm) == 1 and level.name[-1].isdigit() else f"{level.name} {arm}"
    name = joined.strip()
    if ClassGroup.objects.filter(name__iexact=name).exists():
        raise SectionError(f"{name} is already a class. Give this one another arm.")
    group = create_class_group_as(actor, name, school=school, level=level.number, section=section)
    log.record(
        actor, school, action="created", kind="class", item=group,
        summary=f"Added the class {group.name}.", after={"name": group.name, "section": section},
    )
    _forget_home(school)
    return group


# -- what one person sees ------------------------------------------------------------------


@dataclass(frozen=True)
class View:
    """What this person looks at now. Ask it; never the school's sections directly."""

    #: Junior and senior secondary and nothing else, as every school was: nothing is
    #: filtered and nothing is drawn.
    plain: bool = True
    #: The sections switched on here.
    running: tuple = vocabulary.BEFORE
    #: The groups this person may look at here, youngest first.
    groups: tuple = (SECONDARY,)
    #: The one they are looking at, or "all".
    chosen: str = SECONDARY
    #: Whether "All sections" is offered.
    may_all: bool = False
    #: Does the school run more than one group, whoever is looking?
    several: bool = False
    #: The classes a teacher has here this term. None for somebody who sees every class.
    own: Optional[frozenset] = None

    @property
    def choices(self) -> tuple:
        """The switcher's `(key, label)`; empty when there is nothing to switch between."""
        if self.plain or len(self.groups) < 2:
            return ()
        shown = tuple((g, vocabulary.GROUP_LABELS[g]) for g in self.groups)
        return shown + (((ALL, "All sections"),) if self.may_all else ())

    @property
    def names_one(self) -> bool:
        """Somebody who works in one section of a school with several is told which."""
        return self.several and not self.choices

    @property
    def label(self) -> str:
        return "All sections" if self.chosen == ALL else vocabulary.GROUP_LABELS.get(self.chosen, "")

    @property
    def looking_at(self) -> tuple:
        """The groups the chosen view covers."""
        return self.groups if self.chosen == ALL else (self.chosen,)

    @property
    def shows_secondary(self) -> bool:
        return SECONDARY in self.looking_at

    @property
    def mixed(self) -> bool:
        """More than one group in one list, so each row has to say which it is."""
        return not self.plain and len(self.looking_at) > 1

    def _in(self, queryset, wanted):
        from django.db.models import Q

        clause = Q(section__in=[s for s in self.running if group_of(s) in wanted])
        if self.own is not None:
            # Within nursery and primary a teacher sees their own classes; secondary is as today.
            clause &= Q(section__in=sections_in(SECONDARY)) | Q(pk__in=self.own)
        return queryset.filter(clause)

    def classes(self, queryset):
        """A list of classes, narrowed to what they are looking at."""
        return queryset if self.plain else self._in(queryset, self.looking_at)

    def reported(self, queryset):
        """The same, for the pages about marks and report cards: nursery has none yet."""
        return queryset if self.plain else self.classes(queryset).exclude(section=NURSERY)

    def shown_ids(self) -> Optional[frozenset]:
        """The ids of the classes they are looking at; None where nothing is filtered."""
        if self.plain:
            return None
        return frozenset(self.classes(ClassGroup.objects.filter(is_active=True)).values_list("pk", flat=True))

    def sees(self, class_group) -> bool:
        """May this person look at this class at all, whatever is chosen?"""
        if self.plain:
            return True
        group = group_of(class_group.section)
        if group not in self.groups or class_group.section not in self.running:
            return False
        return self.own is None or group == SECONDARY or class_group.pk in self.own

    def headed(self, term, class_group=None) -> Optional[str]:
        """The term as a page's head says it, with the section before it where a school runs
        more than secondary: "Primary · First term 2026/2027". Marks and Register show it, so
        nobody enters scores in the wrong place."""
        if term is None:
            return None
        if self.plain or (self.groups == (SECONDARY,) and not self.several):
            return str(term)
        section = (
            vocabulary.GROUP_LABELS[group_of(class_group.section)] if class_group is not None else self.label
        )
        return f"{section} · {term}" if section else str(term)

    def subjects(self, queryset):
        return queryset if self.plain else queryset.filter(section__in=self.looking_at)

    def subject_name(self, subject) -> str:
        """"Mathematics", or "Mathematics (Primary)" where a list holds more than one group."""
        if not self.mixed:
            return subject.name
        return f"{subject.name} ({vocabulary.GROUP_LABELS[subject.section]})"


PLAIN = View()


def classes_taught(actor, school) -> dict:
    """`{class id: section}` this person teaches this term: as class teacher, or by a subject."""
    from gradebook.models import SubjectTeacher

    ids = list(
        Membership.objects.with_access()
        .filter(user=actor, school=school, role=Role.TEACHER)
        .values_list("pk", flat=True)
    )
    term = Term.objects.filter(is_current=True).first() if ids else None
    if term is None:
        return {}
    form = ClassTeacher.objects.filter(term=term, teacher_membership_id__in=ids).values("class_group_id")
    given = SubjectTeacher.objects.filter(term=term, teacher_membership_id__in=ids).values("class_group_id")
    from django.db.models import Q

    return dict(
        ClassGroup.objects.filter(Q(pk__in=form) | Q(pk__in=given), is_active=True).values_list("pk", "section")
    )


def view_of(actor, school, roles) -> View:
    """`view_for()` without a request. Reads nothing for a school with secondary only."""
    roles = set(roles)
    if school is None or not roles & STAFF_ROLES or vocabulary.as_before(school):
        return PLAIN
    here = vocabulary.groups(school)
    several = len(here) > 1
    own = None
    if not roles & EVERY_SECTION_ROLES and here != (SECONDARY,):
        taught = classes_taught(actor, school)
        own = frozenset(taught)
        theirs = {group_of(section) for section in taught.values()}
        # Nothing on record yet: secondary, as before the term's first assignment.
        here = tuple(g for g in here if g in theirs) or ((SECONDARY,) if SECONDARY in here else here[:1])
    may_all = len(here) > 1 and bool(roles & ALL_SECTIONS_ROLES)
    chosen = SECONDARY if SECONDARY in here else here[0]
    if len(here) > 1:
        saved = SectionChoice.objects.filter(user_id=actor.pk).values_list("choice", flat=True).first()
        if saved in here or (saved == ALL and may_all):
            chosen = saved
    return View(plain=False, running=vocabulary.running(school), groups=here, chosen=chosen, may_all=may_all, several=several, own=own)


def view_for(request) -> View:
    """What the caller is looking at, worked out once per request."""
    view = getattr(request, "_section_view", None)
    if view is None:
        view = request._section_view = view_of(
            request.user, getattr(request, "school", None), getattr(request, "school_roles", ()) or ()
        )
    return view


def choose(request, choice: str) -> bool:
    """Remember what this person chose. False for a choice they are not offered."""
    if choice not in {key for key, _ in view_for(request).choices}:
        return False
    SectionChoice.objects.update_or_create(user_id=request.user.pk, defaults={"choice": choice})
    del request._section_view
    return True


__all__ = [
    "ALL_SECTIONS_ROLES", "NotAllowedToSwitch", "PLAIN", "PupilsStillThere", "SETTING_ROLES",
    "SWITCHING_ROLES", "SectionError", "View", "add_class_as", "can_change", "can_switch", "change_as",
    "children_in", "choose", "classes_taught", "start_with", "switch_as", "view_for", "view_of",
]
