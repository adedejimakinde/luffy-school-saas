"""Who may post, mark and read, and whose child is whose. The one place that says.

Staff are asked of `actor.roles_at(school)`, which is this school's roles only and only
the ones in force, and of the Subject teachers page for the term of the post, on every
request: a teacher taken off a subject loses it at once, and the one who takes over has it.

- **Writes and reads**: a teacher, for the arms and subjects they teach that term
  (`gradebook.assignments.given_pairs`), and in nursery and primary, where the class
  teacher enters every subject (`docs/sections.md`), for every subject of their own arm.
- **Reads everything, writes nothing**: the principal, the vice principal (academic) and
  the administrator. The principal may also send marks to CA (`homework.ca`), as in CBT.
- **Nothing**: the bursar.

A pupil or a parent never comes through here for a staff answer. What they may read is
`post_for_child()`: a post of the arm that child is placed in, for the term of the post.
"""

from dataclasses import dataclass

from academics.models import ClassGroup, ClassPlacement, Term
from accounts.models import Role
from gradebook.assignments import class_teacher_sections, form_classes, given_pairs
from gradebook.models import Subject
from schools.sections import NURSERY, PRIMARY, SECTIONS, running

from .models import Post

READS_ALL_ROLES = frozenset(
    {Role.PRINCIPAL.value, Role.VICE_PRINCIPAL_ACADEMIC.value, Role.ADMIN.value}
)
STAFF_ROLES_HERE = READS_ALL_ROLES | {Role.TEACHER.value}

NOT_YOURS = "Notes and assignments are for the school's teachers, principal, vice principal (academic) and administrator."
NOT_YOUR_CLASS = "You can post only to classes and subjects you teach this term. Your principal sets that on Who teaches what."
NOTHING_TO_POST_TO = (
    "To post a note or an assignment, you need a class and subject you teach this term. "
    "Your principal sets that on Who teaches what."
)
NO_TERM = "Your school has no current term yet. Ask your administrator to set one."


def roles_of(actor, school) -> set:
    if school is None or not getattr(actor, "is_authenticated", False):
        return set()
    return set(actor.roles_at(school))


def current_term():
    return Term.objects.filter(is_current=True).first()


@dataclass(frozen=True)
class Reach:
    """What one member of staff has here in one term."""

    reads_all: bool = False
    #: `(subject id, class id)` they were given.
    pairs: frozenset = frozenset()
    #: Nursery and primary arms they are class teacher of, every subject.
    arms: frozenset = frozenset()

    def teaches(self, subject_id, class_group_id) -> bool:
        return class_group_id in self.arms or (subject_id, class_group_id) in self.pairs

    def reads(self, subject_id, class_group_id) -> bool:
        return self.reads_all or self.teaches(subject_id, class_group_id)

    @property
    def classes(self) -> frozenset:
        return self.arms | frozenset(c for _, c in self.pairs)


def reach(actor, school, term) -> Reach:
    roles = roles_of(actor, school)
    reads_all = bool(roles & READS_ALL_ROLES)
    if Role.TEACHER.value not in roles or term is None:
        return Reach(reads_all=reads_all)
    pairs = frozenset(given_pairs(actor, school, term))
    # Nursery and primary only. Where a school has its class teachers enter every
    # secondary subject too, that is about marks on the marking sheet, not this.
    by_class_teacher = class_teacher_sections(school) & {NURSERY, PRIMARY}
    arms = frozenset()
    if by_class_teacher:
        arms = frozenset(
            ClassGroup.objects.filter(pk__in=form_classes(actor, school, term), section__in=by_class_teacher)
            .values_list("pk", flat=True)
        )
    return Reach(reads_all=reads_all, pairs=pairs, arms=arms)


def is_staff_here(actor, school) -> bool:
    return bool(roles_of(actor, school) & STAFF_ROLES_HERE)


def open_classes(school):
    """The open arms of the sections that are on, youngest section first."""
    groups = ClassGroup.objects.filter(is_active=True, section__in=running(school))
    return sorted(groups, key=lambda group: SECTIONS.index(group.section))


@dataclass(frozen=True)
class Arm:
    """One arm somebody may post to, with the subjects they may post under."""

    group: ClassGroup
    subjects: tuple

    @property
    def nursery(self) -> bool:
        return self.group.section == NURSERY


def arms_to_post_to(school, here: Reach) -> list:
    groups = [g for g in open_classes(school) if g.pk in here.classes]
    if not groups:
        return []
    subjects = list(Subject.objects.filter(is_active=True))
    out = []
    for group in groups:
        theirs = tuple(
            s for s in subjects
            if (s.pk, group.pk) in here.pairs or (group.pk in here.arms and s.taken_by(group))
        )
        # A nursery arm may have no subjects at all, and its own teacher still posts to it.
        if theirs or (group.section == NURSERY and group.pk in here.arms):
            out.append(Arm(group, theirs))
    return out


# -- one post, for one person --------------------------------------------------------------


def post_for_staff(actor, school, post_id):
    """`(post, reach in its term)` if this member of staff may read it, else None."""
    if not is_staff_here(actor, school):
        return None
    post = Post.objects.as_it_is().select_related("term", "class_group").filter(pk=post_id).first()
    if post is None:
        return None
    here = reach(actor, school, post.term)
    return (post, here) if here.reads(post.subject_id, post.class_group_id) else None


def newest_class(here: Reach, term, class_ids):
    """The class with the newest post up that this person reads, or None. Teachers have several."""
    recent = Post.objects.filter(term=term, class_group_id__in=class_ids, removal__isnull=True)
    # Enough to find one of theirs past other subjects' posts to the same classes.
    rows = recent.order_by("-id").values_list("subject_id", "class_group_id")[:200]
    return next((group for subject, group in rows if here.reads(subject, group)), None)


def placement_in(student_id, term):
    return ClassPlacement.objects.filter(student_membership_id=student_id, term=term).first()


def posts_for_child(student_id, term):
    """The posts up now for the arm this child is in this term."""
    placed = placement_in(student_id, term) if term is not None else None
    if placed is None:
        return Post.objects.none()
    return Post.objects.as_it_is().filter(
        term=term, class_group_id=placed.class_group_id, removal__isnull=True
    )


def post_for_child(student_id, term, post_id):
    return posts_for_child(student_id, term).filter(pk=post_id).first()


__all__ = [
    "Arm",
    "NOTHING_TO_POST_TO",
    "NOT_YOURS",
    "NOT_YOUR_CLASS",
    "NO_TERM",
    "READS_ALL_ROLES",
    "Reach",
    "STAFF_ROLES_HERE",
    "arms_to_post_to",
    "current_term",
    "is_staff_here",
    "newest_class",
    "open_classes",
    "placement_in",
    "post_for_child",
    "post_for_staff",
    "posts_for_child",
    "reach",
    "roles_of",
]
