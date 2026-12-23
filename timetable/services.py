"""The rules for lessons, rooms and targets. `docs/timetable.md`.

Every write goes through here (or `bell`, `filling`, `publish`, which use this module),
so an import and a management command meet the same rules as the screen. The hard rules
are constraints in the database; this module's job for those is to turn the refusal into
a sentence that says what clashed with what.

**Every write locks the term's draft first** (`editing()`). The constraints are what stop
a clash. The lock is what makes the second of two people saving together wait and then
read a sentence, and what keeps a save apart from a change to the bell schedule.

**Who** is asked by the API: a management command has no actor.
"""

import contextlib
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from django.db import IntegrityError, connection, transaction

from academics.models import ClassGroup, Term
from accounts.models import STAFF_ROLES, Membership, Role
from accounts.staff import why_not_a_teacher_here
from gradebook.models import Subject, SubjectTeacher

from .models import (
    BellSlot,
    Lesson,
    LessonClass,
    PeriodTarget,
    Publication,
    Room,
    TimetableDraft,
    TimetableSettings,
    Weekday,
)

#: Who may read the published timetable: every member of staff.
READING_ROLES = frozenset(STAFF_ROLES)

#: Who edits the draft, fills it and publishes it. Decided 22 December 2026: everybody
#: who had it under T1 keeps it, and the principal gains it, because many schools have
#: no vice principal (academic).
EDITING_ROLES = frozenset(
    {Role.PRINCIPAL.value, Role.VICE_PRINCIPAL_ACADEMIC.value, Role.ADMIN.value}
)

#: Who has a week of their own to open: `/timetable/mine/`.
MY_TIMETABLE_ROLES = frozenset({Role.TEACHER.value})

ELECTIVE_NOTE = (
    "Elective groups are not tracked yet, so Classnode does not know which students take which subject."
)


class TimetableError(Exception):
    """Base for every refusal here. The message is a sentence for the person who asked."""


class Clash(TimetableError):
    """A teacher, a room or a class is taken in that period. The database refused it."""


class NotThisSchoolsTeacher(TimetableError):
    """The membership is not a live TEACHER membership of this school."""


class NotUsable(TimetableError):
    """A class, subject, room or period that cannot take a lesson."""


class DraftMoved(TimetableError):
    """Somebody changed the draft since this was drawn."""


class TimetableNotEmpty(TimetableError):
    """Copying last term fills an empty term and never writes over one."""


class NoEarlierTerm(TimetableError):
    """There is no term before this one to copy from."""


def constraint_of(exc):
    cause = getattr(exc, "__cause__", None)
    return getattr(getattr(cause, "diag", None), "constraint_name", None)


# -- who -------------------------------------------------------------------------


def _holds(actor, school, roles) -> bool:
    """Access-scoped: an invited or suspended login holds nothing (`roles_at()`)."""
    if not getattr(actor, "is_authenticated", False):
        return False
    return bool(set(actor.roles_at(school)) & roles)


def may_read(actor, school) -> bool:
    return _holds(actor, school, READING_ROLES)


def may_edit(actor, school) -> bool:
    return _holds(actor, school, EDITING_ROLES)


# -- the draft ---------------------------------------------------------------------


@contextlib.contextmanager
def editing(term, *, moves_on=True):
    """One change to a term's draft: the row locked, and its revision moved on.

    `moves_on=False` is for the periods-per-week targets, which are not in what is
    published, so changing one does not leave the live version behind.

    Yields the draft. A refusal inside rolls everything back, the revision with it.
    """
    with transaction.atomic():
        TimetableDraft.objects.get_or_create(term=term)
        draft = TimetableDraft.objects.select_for_update().get(term=term)
        yield draft
        if moves_on:
            draft.revision += 1
            draft.save(update_fields=["revision", "updated_at"])


def revision_of(term) -> int:
    return TimetableDraft.objects.filter(term=term).values_list("revision", flat=True).first() or 0


def settings_here() -> TimetableSettings:
    """This school's row, or an unsaved default. Never writes on a read."""
    return TimetableSettings.objects.filter(pk=1).first() or TimetableSettings(pk=1)


def set_daily_maximum(value: int) -> TimetableSettings:
    if not 1 <= value <= 20:
        raise NotUsable("A teacher's daily maximum is between 1 and 20 periods.")
    row, _ = TimetableSettings.objects.update_or_create(pk=1, defaults={"daily_maximum": value})
    return row


# -- names ---------------------------------------------------------------------------


def and_list(words, joiner="and") -> str:
    words = [str(w) for w in words]
    if len(words) < 2:
        return "".join(words)
    return f"{', '.join(words[:-1])} {joiner} {words[-1]}"


def periods_named(first, last) -> str:
    return f"period {first}" if first == last else f"periods {first} and {last}"


def teacher_names(membership_ids, school) -> dict:
    """`{membership_id: name}` for TEACHER memberships at this school, scoped in the
    query, so a bare id from another school names nobody."""
    return {
        row["pk"]: row["display_name"] or row["user__full_name"] or ""
        for row in Membership.objects.filter(
            pk__in=set(membership_ids), school=school, role=Role.TEACHER.value
        ).values("pk", "display_name", "user__full_name")
    }


def _teachers_of_this_schema(ids=None):
    """Live TEACHER memberships of the school whose schema this is."""
    rows = Membership.objects.filter(
        role=Role.TEACHER.value, school__schema_name=connection.schema_name
    ).live()
    return rows if ids is None else rows.filter(pk__in=ids)


def live_teachers() -> dict:
    """`{membership_id: name}` for everybody who may be given a lesson here."""
    return {
        row["pk"]: row["display_name"] or row["user__full_name"] or ""
        for row in _teachers_of_this_schema().values("pk", "display_name", "user__full_name")
    }


# -- reading the draft -----------------------------------------------------------------


@dataclass(frozen=True)
class View:
    """One lesson as the pages, the warnings and the printed sheets read it.

    The same shape for a draft's lesson, a published one and one an auto-fill proposes.
    """

    weekday: int
    first_period: int
    last_period: int
    subject: str
    code: str
    teacher_id: int
    teacher: str
    class_ids: tuple
    classes: tuple
    room: str = ""
    is_split: bool = False
    lesson_id: int = None
    subject_id: int = None
    room_id: int = None
    by_fill: bool = False

    @property
    def length(self) -> int:
        return self.last_period - self.first_period + 1


def draft_lessons(term, school) -> list:
    """Every lesson of the term's draft as `View`s, in the order of the week."""
    lessons = list(
        Lesson.objects.filter(term=term).select_related("subject", "room").prefetch_related("bookings__class_group")
    )
    names = teacher_names({lesson.teacher_membership_id for lesson in lessons}, school)
    views = []
    for lesson in lessons:
        groups = sorted((b.class_group for b in lesson.bookings.all()), key=lambda g: (g.level, g.name))
        views.append(
            View(
                weekday=lesson.weekday, first_period=lesson.first_period, last_period=lesson.last_period,
                subject=lesson.subject.name, code=lesson.subject.code,
                teacher_id=lesson.teacher_membership_id, teacher=names.get(lesson.teacher_membership_id, ""),
                class_ids=tuple(g.pk for g in groups), classes=tuple(g.name for g in groups),
                room=lesson.room.name if lesson.room else "", is_split=lesson.is_split,
                lesson_id=lesson.pk, subject_id=lesson.subject_id, room_id=lesson.room_id,
                by_fill=lesson.fill_id is not None,
            )
        )
    return views


# -- placing a lesson --------------------------------------------------------------------


def _overlapping(term, weekday, first, last, but_not=None):
    rows = Lesson.objects.filter(
        term=term, weekday=weekday, first_period__lte=last, last_period__gte=first
    )
    return rows.exclude(pk=but_not) if but_not else rows


def _clash_sentence(term, weekday, first, last, groups, teacher, room, is_split, but_not) -> str:
    """Everything the lesson ran into, in plain words. A second read after the refusal,
    so if the other lesson has gone in between, the refusal stands and is vaguer."""
    day = Weekday(weekday).label
    others = list(
        _overlapping(term, weekday, first, last, but_not)
        .select_related("subject", "room").prefetch_related("bookings__class_group")
    )
    names = {t["pk"]: t["display_name"] or t["user__full_name"] for t in _teachers_of_this_schema(
        {o.teacher_membership_id for o in others}
    ).values("pk", "display_name", "user__full_name")}
    said = []
    for other in others:
        theirs = [b.class_group for b in other.bookings.all()]
        when = f"on {day}, {periods_named(other.first_period, other.last_period)}"
        if other.teacher_membership_id == teacher.pk:
            said.append(
                f"{teacher.name} is already teaching {other.subject} to {and_list(theirs)} {when}."
            )
        if room is not None and other.room_id == room.pk:
            said.append(f"{room} is already taken by {and_list(theirs)} for {other.subject} {when}.")
        # Asked for as a split, this would have marked the other one a split too.
        if not is_split:
            for group in groups:
                if group in theirs:
                    who = names.get(other.teacher_membership_id)
                    said.append(
                        f"{group} already has {other.subject}{f' with {who}' if who else ''} {when}. "
                        "If the class divides between the two, mark this as an elective split."
                    )
    return " ".join(said) or "Something else was placed in that period just now. Look again and choose."


def _require_teacher(membership):
    reason = why_not_a_teacher_here(membership, subject="a timetabled lesson", holder="timetable")
    if reason:
        raise NotThisSchoolsTeacher(reason)
    if not membership.is_live:
        raise NotThisSchoolsTeacher(f"{membership.name} no longer teaches here, so cannot be timetabled.")


def runs_on(term_or_slots, weekday=None) -> dict:
    """`{weekday: ({numbers}, {numbers whose next period follows with no break})}`."""
    slots = (
        BellSlot.objects.filter(term=term_or_slots).order_by("weekday", "starts_at")
        if isinstance(term_or_slots, Term) else term_or_slots
    )
    days = defaultdict(list)
    for slot in slots:
        days[slot.weekday].append(slot)
    return {
        day: (
            {s.number for s in row if s.number},
            {a.number for a, b in zip(row, row[1:]) if a.number and b.number},
        )
        for day, row in days.items()
    }


def _require_periods(term, weekday, first, double):
    numbers, follows = runs_on(term).get(weekday, (set(), set()))
    day = Weekday(weekday).label
    if first not in numbers:
        raise NotUsable(f"{day} has no period {first} on this term's bell schedule.")
    if double and first not in follows:
        raise NotUsable(
            f"A double cannot start in period {first} on {day}: "
            + ("a break follows it." if first + 1 in numbers else "it is the last period of the day.")
        )


@dataclass(frozen=True)
class Wanted:
    """A lesson as somebody asks for it."""

    weekday: int
    first_period: int
    class_groups: tuple
    subject: Subject
    teacher: Membership
    double: bool = False
    room: Room = None
    is_split: bool = False


def _check(term, wanted):
    if wanted.weekday not in Weekday.values:
        raise NotUsable("Choose a day from Monday to Friday.")
    if not wanted.class_groups:
        raise NotUsable("Choose at least one class.")
    _require_teacher(wanted.teacher)
    for thing in (*wanted.class_groups, wanted.subject, *([wanted.room] if wanted.room else [])):
        if not thing.is_active:
            raise NotUsable(f"{thing} is no longer in use at the school, so no lesson can be put there.")
    for group in wanted.class_groups:
        if not wanted.subject.taken_by(group):
            raise NotUsable(f"{group.name} does not take this {wanted.subject.name}.")
    _require_periods(term, wanted.weekday, wanted.first_period, wanted.double)


def _write(term, wanted, lesson, by, fill=None):
    """The rows, inside `editing()`. `IntegrityError` becomes a `Clash`."""
    first, last = wanted.first_period, wanted.first_period + (1 if wanted.double else 0)
    when = {"weekday": wanted.weekday, "first_period": first, "last_period": last, "is_split": wanted.is_split}
    try:
        with transaction.atomic():
            if wanted.is_split:
                # Marking one side of a split marks the other: the person saying the
                # class divides is saying it of both subjects.
                _overlapping(term, wanted.weekday, first, last, lesson and lesson.pk).filter(
                    is_split=False, bookings__class_group__in=wanted.class_groups
                ).update(is_split=True)
            values = {
                **when, "subject": wanted.subject, "teacher_membership_id": wanted.teacher.pk,
                "room": wanted.room, "set_by_id": getattr(by, "pk", by), "fill": fill,
            }
            if lesson is None:
                lesson = Lesson.objects.create(term=term, **values)
            else:
                # The old bookings go first, or moving the lesson would ask whether its
                # old classes are free in its new place.
                lesson.bookings.all().delete()
                for name, value in values.items():
                    setattr(lesson, name, value)
                lesson.save()
            LessonClass.objects.bulk_create(
                LessonClass(lesson=lesson, class_group=group, term=term, **when) for group in wanted.class_groups
            )
    except IntegrityError as exc:
        if constraint_of(exc) in {
            "a_teacher_has_one_lesson_at_a_time",
            "a_room_has_one_lesson_at_a_time",
            "a_class_has_one_lesson_at_a_time",
        }:
            raise Clash(
                _clash_sentence(
                    term, wanted.weekday, first, last, wanted.class_groups, wanted.teacher, wanted.room,
                    wanted.is_split, lesson and lesson.pk,
                )
            ) from exc
        raise
    return lesson


def _settle_splits(term, places):
    """A lesson left alone by the other half of its split is an ordinary lesson again."""
    for weekday, first, last in set(places):
        for lesson in _overlapping(term, weekday, first, last).filter(is_split=True).prefetch_related("bookings"):
            groups = [b.class_group_id for b in lesson.bookings.all()]
            beside = _overlapping(term, weekday, lesson.first_period, lesson.last_period, lesson.pk)
            if not beside.filter(bookings__class_group__in=groups).exists():
                Lesson.objects.filter(pk=lesson.pk).update(is_split=False)


def place_lesson(term, wanted, *, by=None) -> Lesson:
    """Put a new lesson in the draft. `Clash` if a hard rule refuses it."""
    with editing(term):
        _check(term, wanted)
        return _write(term, wanted, None, by)


def change_lesson(term, lesson_id, wanted, *, by=None) -> Lesson:
    """Change or move a lesson. It is the person's now, whoever or whatever placed it."""
    with editing(term):
        lesson = Lesson.objects.filter(pk=lesson_id, term=term).first()
        if lesson is None:
            raise DraftMoved("That lesson has gone from the draft. Somebody else may have removed it.")
        _check(term, wanted)
        was = (lesson.weekday, lesson.first_period, lesson.last_period)
        lesson = _write(term, wanted, lesson, by)
        if was != (lesson.weekday, lesson.first_period, lesson.last_period) or not wanted.is_split:
            _settle_splits(term, [was])
        return lesson


def remove_lessons(term, lessons):
    """Take lessons out of the draft, inside `editing()`."""
    lessons = list(lessons)
    places = [(x.weekday, x.first_period, x.last_period) for x in lessons if x.is_split]
    Lesson.objects.filter(pk__in=[x.pk for x in lessons]).delete()
    _settle_splits(term, places)


def clear_lesson(term, lesson_id) -> bool:
    """Take one lesson out of the draft. True if it was there."""
    with editing(term):
        found = list(Lesson.objects.filter(pk=lesson_id, term=term))
        remove_lessons(term, found)
        return bool(found)


# -- rooms ----------------------------------------------------------------------------------


def _room_name(name) -> str:
    name = " ".join(str(name).split())
    if not name or len(name) > 40:
        raise NotUsable("A room needs a name of up to 40 letters.")
    return name


def save_room(name, *, room=None, is_active=True) -> Room:
    room = room or Room()
    room.name, room.is_active = _room_name(name), is_active
    try:
        with transaction.atomic():
            room.save()
    except IntegrityError as exc:
        if constraint_of(exc) == "one_room_of_each_name":
            raise NotUsable(f"There is already a room called {room.name}.") from exc
        raise
    return room


# -- targets ----------------------------------------------------------------------------------


def set_targets(term, class_group, periods: dict):
    """The periods a week this class should have, by subject id. Nought removes one."""
    if any(not 0 <= n <= 20 for n in periods.values()):
        raise NotUsable("Periods a week are between 0 and 20.")
    known = {s.pk for s in Subject.objects.filter(pk__in=periods, is_active=True) if s.taken_by(class_group)}
    if known != set(periods):
        raise NotUsable("Choose the school's own subjects.")
    with editing(term, moves_on=False):
        PeriodTarget.objects.filter(term=term, class_group=class_group, subject_id__in=periods).delete()
        PeriodTarget.objects.bulk_create(
            PeriodTarget(term=term, class_group=class_group, subject_id=pk, periods=n)
            for pk, n in periods.items() if n
        )


def targets_of(term) -> dict:
    """`{(class id, subject id): periods}` for the term."""
    return {
        (row.class_group_id, row.subject_id): row.periods for row in PeriodTarget.objects.filter(term=term)
    }


def placed_periods(views) -> Counter:
    """`{(class id, subject id): periods placed}`. A double is two."""
    placed = Counter()
    for view in views:
        for class_id in view.class_ids:
            placed[(class_id, view.subject_id)] += view.length
    return placed


# -- warnings -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Warning:
    kind: str
    text: str
    lesson_ids: tuple = field(default=())
    class_ids: tuple = field(default=())
    teacher_id: int = None


def _count(n, word) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def warnings_for(term, views) -> list:
    """What is unusual about these lessons. Nothing here blocks anything."""
    found = []
    maximum = settings_here().daily_maximum
    live = live_teachers()
    pairs = set(
        SubjectTeacher.objects.filter(term=term).values_list("class_group_id", "subject_id", "teacher_membership_id")
    )

    days = defaultdict(list)
    twice = defaultdict(list)
    for view in views:
        days[(view.teacher_id, view.weekday)].append(view)
        for class_id, name in zip(view.class_ids, view.classes):
            twice[(class_id, name, view.subject_id, view.weekday)].append(view)

    for (teacher_id, weekday), some in days.items():
        total = sum(v.length for v in some)
        if total > maximum:
            found.append(Warning(
                "daily-maximum",
                f"{some[0].teacher} has {_count(total, 'period')} on {Weekday(weekday).label}. "
                f"The school's daily maximum is {maximum}.",
                tuple(v.lesson_id for v in some if v.lesson_id), (), teacher_id,
            ))
    for (class_id, name, _subject, weekday), some in twice.items():
        if len(some) > 1:
            found.append(Warning(
                "twice-a-day", f"{name} has {some[0].subject} {len(some)} times on {Weekday(weekday).label}.",
                tuple(v.lesson_id for v in some if v.lesson_id), (class_id,), some[0].teacher_id,
            ))

    if views and not pairs:
        found.append(Warning(
            "nobody-assigned",
            "Who teaches what has not been filled in for this term, so teachers cannot be checked against it.",
        ))
    for view in views:
        if view.teacher_id not in live:
            found.append(Warning(
                "teacher-left", f"{view.teacher or 'The teacher'} no longer teaches here.",
                (view.lesson_id,) if view.lesson_id else (), view.class_ids, view.teacher_id,
            ))
        elif pairs:
            missing = [
                (pk, name) for pk, name in zip(view.class_ids, view.classes)
                if (pk, view.subject_id, view.teacher_id) not in pairs
            ]
            if missing:
                found.append(Warning(
                    "not-assigned",
                    f"{view.teacher} is not down to teach {view.subject} to "
                    f"{and_list(name for _, name in missing)} on Who teaches what.",
                    (view.lesson_id,) if view.lesson_id else (), tuple(pk for pk, _ in missing), view.teacher_id,
                ))

    placed, targets = placed_periods(views), targets_of(term)
    if targets:
        groups = dict(ClassGroup.objects.filter(is_active=True).values_list("pk", "name"))
        subjects = dict(Subject.objects.values_list("pk", "name"))
        for (class_id, subject_id), wanted in sorted(targets.items()):
            got = placed[(class_id, subject_id)]
            if got != wanted and class_id in groups:
                found.append(Warning(
                    "over-target" if got > wanted else "under-target",
                    f"{groups[class_id]} has {_count(got, 'period')} of {subjects[subject_id]}. The target is {wanted}.",
                    (), (class_id,),
                ))
    return found


# -- copying last term ----------------------------------------------------------------------------


def previous_term(term):
    """The term that started most recently before this one, across sessions."""
    return Term.objects.filter(starts_on__lt=term.starts_on).order_by("-starts_on", "-pk").first()


@dataclass
class Copied:
    """What `copy_last_term()` did, in the terms the screen reports it."""

    from_term: Term
    copied: int = 0
    #: Lessons left behind, and why, so the office knows which gaps to fill.
    skipped_class: int = 0
    skipped_subject: int = 0
    skipped_teacher: int = 0
    skipped_period: int = 0


def copy_last_term(term, *, by=None) -> Copied:
    """Fill an empty term with the previous term's draft: lessons, targets, and the bell
    schedule if this term has none.

    **Only an empty term**: a copy that wrote over lessons somebody had already set would
    destroy work nobody asked to lose. **Only what still exists**: a lesson whose class or
    subject is no longer in use, whose teacher has left, or whose period this term's bell
    does not have is left behind and counted.
    """
    source = previous_term(term)
    if source is None:
        raise NoEarlierTerm("There is no earlier term to copy a timetable from.")
    with editing(term):
        if Lesson.objects.filter(term=term).exists():
            raise TimetableNotEmpty(
                f"{term} already has lessons. Copying only fills an empty term; clear it first if you "
                "mean to start again."
            )
        done = Copied(from_term=source)
        if not BellSlot.objects.filter(term=term).exists():
            BellSlot.objects.bulk_create(
                BellSlot(
                    term=term, weekday=s.weekday, kind=s.kind, number=s.number, label=s.label,
                    starts_at=s.starts_at, ends_at=s.ends_at,
                )
                for s in BellSlot.objects.filter(term=source)
            )
        if not PeriodTarget.objects.filter(term=term).exists():
            PeriodTarget.objects.bulk_create(
                PeriodTarget(term=term, class_group=t.class_group, subject=t.subject, periods=t.periods)
                for t in PeriodTarget.objects.filter(
                    term=source, class_group__is_active=True, subject__is_active=True
                ).select_related("class_group", "subject")
            )
        bell = runs_on(term)
        rows = list(
            Lesson.objects.filter(term=source).select_related("subject", "room")
            .prefetch_related("bookings__class_group")
        )
        teachers = set(
            _teachers_of_this_schema({r.teacher_membership_id for r in rows}).values_list("pk", flat=True)
        )
        for row in rows:
            groups = [b.class_group for b in row.bookings.all() if b.class_group.is_active]
            numbers, follows = bell.get(row.weekday, (set(), set()))
            if not groups:
                done.skipped_class += 1
            elif not row.subject.is_active:
                done.skipped_subject += 1
            elif row.teacher_membership_id not in teachers:
                done.skipped_teacher += 1
            elif row.first_period not in numbers or (row.length == 2 and row.first_period not in follows):
                done.skipped_period += 1
            else:
                when = {
                    "weekday": row.weekday, "first_period": row.first_period,
                    "last_period": row.last_period, "is_split": row.is_split,
                }
                lesson = Lesson.objects.create(
                    term=term, subject=row.subject, teacher_membership_id=row.teacher_membership_id,
                    room=row.room if row.room and row.room.is_active else None,
                    set_by_id=getattr(by, "pk", by), **when,
                )
                LessonClass.objects.bulk_create(
                    LessonClass(lesson=lesson, class_group=group, term=term, **when) for group in groups
                )
                done.copied += 1
    return done


def has_unpublished_changes(term) -> bool:
    """Is the draft ahead of the newest version, or is there no version yet?"""
    newest = Publication.objects.filter(term=term).order_by("-number").first()
    if newest is None:
        return Lesson.objects.filter(term=term).exists()
    return newest.staff_only or newest.draft_revision != revision_of(term)


__all__ = [
    "Clash",
    "Copied",
    "DraftMoved",
    "EDITING_ROLES",
    "ELECTIVE_NOTE",
    "MY_TIMETABLE_ROLES",
    "NoEarlierTerm",
    "NotThisSchoolsTeacher",
    "NotUsable",
    "READING_ROLES",
    "TimetableError",
    "TimetableNotEmpty",
    "View",
    "Wanted",
    "Warning",
    "change_lesson",
    "clear_lesson",
    "copy_last_term",
    "draft_lessons",
    "editing",
    "has_unpublished_changes",
    "may_edit",
    "may_read",
    "place_lesson",
    "placed_periods",
    "previous_term",
    "remove_lessons",
    "revision_of",
    "save_room",
    "set_daily_maximum",
    "set_targets",
    "settings_here",
    "targets_of",
    "teacher_names",
    "warnings_for",
]
