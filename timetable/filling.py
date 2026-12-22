""""Fill the rest": the draft read into `fill.solve()`, and its answer written back.

`preview()` saves nothing. `confirm()` takes the lessons the person was shown, with the
draft's revision, and refuses if the draft has moved on. Every lesson then goes through
the same constraints as one placed by hand. `undo()` takes the last fill back in one step.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field

from django.db import IntegrityError, transaction
from django.utils import timezone

from academics.models import ClassGroup
from gradebook.models import Subject, SubjectTeacher

from . import fill
from .models import AutoFill, Lesson, LessonClass, Weekday
from .services import (
    Clash,
    DraftMoved,
    NotUsable,
    View,
    and_list,
    constraint_of,
    draft_lessons,
    editing,
    live_teachers,
    placed_periods,
    remove_lessons,
    revision_of,
    runs_on,
    settings_here,
    targets_of,
)

MOVED = "Somebody has changed the draft since this preview. Nothing was saved. Fill the rest again."


@dataclass
class Preview:
    revision: int
    #: `View`s of the lessons it would place. Nothing is saved.
    placed: list = field(default_factory=list)
    #: `[(periods, sentence)]`.
    missed: list = field(default_factory=list)
    seconds: float = 0.0


def _choose_teachers(term, wanted, views, live):
    """`{(class, subject): teacher id or None}`: the one already placed, else the lighter load."""
    offered = defaultdict(list)
    for class_id, subject_id, teacher_id in (
        SubjectTeacher.objects.filter(term=term).order_by("id")
        .values_list("class_group_id", "subject_id", "teacher_membership_id")
    ):
        if teacher_id in live:
            offered[(class_id, subject_id)].append(teacher_id)
    load, placed_with = Counter(), {}
    for view in views:
        load[view.teacher_id] += view.length
        for class_id in view.class_ids:
            placed_with.setdefault((class_id, view.subject_id), set()).add(view.teacher_id)
    chosen = {}
    # The pairs with no choice first, so a choice is made knowing the loads it cannot change.
    for pair in sorted(wanted, key=lambda p: (len(offered[p]), p)):
        some = offered[pair]
        if some:
            already = [t for t in some if t in placed_with.get(pair, ())]
            chosen[pair] = min(already or some, key=lambda t: load[t])
            load[chosen[pair]] += wanted[pair]
        else:
            chosen[pair] = None
    return chosen


def _days(numbers, joiner="or") -> str:
    return and_list((Weekday(d).label for d in numbers), joiner)


def _why(missed, class_name, subject, teacher, total) -> str:
    """One sentence: what was not placed, and what stood in the way."""
    short = "" if missed.periods == total else f"{missed.periods} of {total} periods not placed. "
    head = f"{subject} {class_name}: {short}"
    if not missed.class_free:
        return f"{head}{class_name} has no free period left in the week."
    free_days = sorted({day for day, _ in missed.class_free})
    if missed.teacher_full_days == free_days:
        return f"{head}{teacher} has no free period left on {_days(free_days)}."
    slots = and_list(f"{Weekday(d).label} period {p}" for d, p in missed.class_free)
    return f"{head}{teacher} is teaching another class in every period {class_name} has free ({slots})."


def preview(term, school) -> Preview:
    """What "Fill the rest" would do now. Saves nothing."""
    revision = revision_of(term)
    days = {day: sorted(numbers) for day, (numbers, _) in runs_on(term).items() if numbers}
    if not days:
        raise NotUsable("Set the bell schedule for this term first.")
    targets = targets_of(term)
    if not targets:
        raise NotUsable("Set the periods per week for your classes first. That is what gets filled.")

    views = draft_lessons(term, school)
    placed = placed_periods(views)
    groups = {g.pk: g for g in ClassGroup.objects.filter(is_active=True)}
    subjects = {s.pk: s for s in Subject.objects.filter(is_active=True)}
    live = live_teachers()
    wanted = {
        pair: target - placed[pair] for pair, target in targets.items()
        if target > placed[pair] and pair[0] in groups and pair[1] in subjects
    }
    teachers = _choose_teachers(term, wanted, views, live)
    order = sorted(wanted, key=lambda p: (groups[p[0]].level, groups[p[0]].name, subjects[p[1]].name))

    answer = fill.solve(
        days,
        [
            fill.Taken(v.weekday, tuple(range(v.first_period, v.last_period + 1)), v.class_ids, v.subject_id, v.teacher_id)
            for v in views
        ],
        [fill.Want(c, s, teachers[(c, s)], wanted[(c, s)]) for c, s in order if teachers[(c, s)]],
        daily_maximum=settings_here().daily_maximum,
    )
    done = Preview(revision=revision, seconds=answer.seconds)
    for p in answer.placed:
        subject, group = subjects[p.subject_id], groups[p.class_id]
        done.placed.append(View(
            weekday=p.weekday, first_period=p.period, last_period=p.period, subject=subject.name, code=subject.code,
            teacher_id=p.teacher_id, teacher=live[p.teacher_id], class_ids=(group.pk,), classes=(group.name,),
            subject_id=subject.pk, by_fill=True,
        ))
    for c, s in order:
        if teachers[(c, s)] is None:
            done.missed.append((
                wanted[(c, s)],
                f"{subjects[s].name} {groups[c].name}: no teacher is down for it on Who teaches what.",
            ))
    for m in answer.missed:
        name, subject = groups[m.want.class_id].name, subjects[m.want.subject_id].name
        done.missed.append((m.periods, _why(m, name, subject, live[m.want.teacher_id], m.want.periods)))
    return done


@dataclass(frozen=True)
class Proposed:
    """One lesson of a preview, as the page sends it back."""

    weekday: int
    period: int
    class_group_id: int
    subject_id: int
    teacher_membership_id: int


def confirm(term, revision, proposed, *, by=None) -> AutoFill:
    """Save a preview, all of it or none of it."""
    from audit.log import name_of

    with editing(term) as draft:
        if draft.revision != revision:
            raise DraftMoved(MOVED)
        if not proposed:
            raise NotUsable("There is nothing to place.")
        week = runs_on(term)
        groups = set(ClassGroup.objects.filter(is_active=True).values_list("pk", flat=True))
        subjects = set(Subject.objects.filter(is_active=True).values_list("pk", flat=True))
        teachers = set(live_teachers())
        for p in proposed:
            if (
                p.class_group_id not in groups or p.subject_id not in subjects
                or p.teacher_membership_id not in teachers or p.period not in week.get(p.weekday, (set(),))[0]
            ):
                raise DraftMoved(MOVED)
        done = AutoFill.objects.create(
            term=term, by_id=getattr(by, "pk", None), by_name=name_of(by)[:255] if by else "", placed=len(proposed),
        )
        try:
            with transaction.atomic():
                lessons = Lesson.objects.bulk_create(
                    Lesson(
                        term=term, weekday=p.weekday, first_period=p.period, last_period=p.period,
                        subject_id=p.subject_id, teacher_membership_id=p.teacher_membership_id,
                        fill=done, set_by_id=getattr(by, "pk", None),
                    )
                    for p in proposed
                )
                LessonClass.objects.bulk_create(
                    LessonClass(
                        lesson=lesson, class_group_id=p.class_group_id, term=term, weekday=p.weekday,
                        first_period=p.period, last_period=p.period,
                    )
                    for lesson, p in zip(lessons, proposed)
                )
        except IntegrityError as exc:
            if constraint_of(exc) in {"a_teacher_has_one_lesson_at_a_time", "a_class_has_one_lesson_at_a_time"}:
                raise Clash(MOVED) from exc
            raise
        return done


def last_fill(term):
    """The fill `undo()` would take back, or None."""
    newest = AutoFill.objects.filter(term=term).order_by("-id").first()
    return newest if newest is not None and newest.undone_at is None else None


def undo(term) -> int:
    """Take back what the last fill placed. A lesson changed by hand since is kept."""
    with editing(term):
        done = last_fill(term)
        if done is None:
            raise NotUsable("There is no auto-fill to undo.")
        lessons = list(Lesson.objects.filter(term=term, fill=done))
        remove_lessons(term, lessons)
        done.undone_at = timezone.now()
        done.save(update_fields=["undone_at"])
        return len(lessons)


__all__ = ["Preview", "Proposed", "confirm", "last_fill", "preview", "undo"]
