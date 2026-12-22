"""Publishing a draft, and reading what was published. `docs/timetable.md`.

A version is a copy: the bell schedule, the classes and every name as they read when it
was published (`docs/operating-rules.md` rule 2), so a rename or a later edit reaches
nobody until the school publishes again. The database refuses any change to one.

**Staff only** marks the version T1's lessons became. Nobody chose to show it to a
family, so a family is shown none until the school publishes one itself.
"""

from academics.models import ClassGroup, ClassPlacement, Term
from accounts.models import Membership, Role

from . import bell
from .models import BellSlot, Publication, PublishedLesson
from .services import (
    DraftMoved,
    NotUsable,
    View,
    draft_lessons,
    editing,
    has_unpublished_changes,
)


def publish(term, school, revision, *, by=None) -> Publication:
    """Make the draft the live timetable. `revision` is the draft the person was looking at."""
    from audit.log import name_of

    with editing(term) as draft:
        if draft.revision != revision:
            raise DraftMoved("Somebody has changed the draft since this page was drawn. Look again, then publish.")
        views = draft_lessons(term, school)
        if not views:
            raise NotUsable("There are no lessons in the draft to publish.")
        if not has_unpublished_changes(term):
            raise NotUsable("Nothing has changed since the last version was published.")
        newest = Publication.objects.filter(term=term).order_by("-number").first()
        # `editing()` moves the revision on as this ends: the version is of that draft.
        version = Publication.objects.create(
            term=term, number=(newest.number if newest else 0) + 1,
            bell=bell.week_of(term),
            classes=[{"id": g.pk, "name": g.name} for g in ClassGroup.objects.filter(is_active=True)],
            lesson_count=len(views), draft_revision=draft.revision + 1,
            by_id=getattr(by, "pk", None), by_name=name_of(by)[:255] if by else "",
        )
        PublishedLesson.objects.bulk_create(
            PublishedLesson(
                publication=version, weekday=v.weekday, first_period=v.first_period, last_period=v.last_period,
                subject_name=v.subject, subject_code=v.code, teacher_membership_id=v.teacher_id,
                teacher_name=v.teacher, room_name=v.room, is_split=v.is_split,
                class_ids=list(v.class_ids), class_names=list(v.classes),
            )
            for v in views
        )
        return version


def live(term, *, for_family=False):
    """The newest version, or None. A family is never given a staff-only one."""
    versions = Publication.objects.filter(term=term)
    if for_family:
        versions = versions.filter(staff_only=False)
    return versions.order_by("-number").first()


def lessons_of(publication, **only) -> list:
    """A version's lessons as `View`s, narrowed by `only` in the query."""
    return [
        View(
            weekday=row.weekday, first_period=row.first_period, last_period=row.last_period,
            subject=row.subject_name, code=row.subject_code, teacher_id=row.teacher_membership_id,
            teacher=row.teacher_name, class_ids=tuple(row.class_ids), classes=tuple(row.class_names),
            room=row.room_name, is_split=row.is_split,
        )
        for row in PublishedLesson.objects.filter(publication=publication, **only)
    ]


def current_term():
    return Term.objects.filter(is_current=True).first()


def children_of(actor, school) -> list:
    """`[(child, class group)]`: this login's own children here, placed this term."""
    term = current_term()
    if term is None:
        return []
    children = list(
        Membership.objects.filter(school=school, role=Role.STUDENT, guardianships__guardian=actor)
        .live().select_related("user").distinct().order_by("user__full_name", "pk")
    )
    placed = {
        p.student_membership_id: p.class_group
        for p in ClassPlacement.objects.filter(
            term=term, student_membership_id__in=[c.pk for c in children]
        ).select_related("class_group")
    }
    return [(child, placed.get(child.pk)) for child in children]


def family_has_one(actor, school) -> bool:
    """Is there a class timetable for this parent to open? Whether to show the link."""
    groups = [group.pk for _child, group in children_of(actor, school) if group is not None]
    version = live(current_term(), for_family=True) if groups else None
    return version is not None and any(
        PublishedLesson.objects.filter(publication=version, class_ids__contains=[pk]).exists() for pk in groups
    )


def draft_bell_exists(term) -> bool:
    return BellSlot.objects.filter(term=term).exists()


__all__ = ["children_of", "current_term", "draft_bell_exists", "family_has_one", "lessons_of", "live", "publish"]
