"""Who may send, to whom, and who may open or watch a share. The one place that says.

Asked of `actor.roles_at(school)`, which is this school's roles only and only the ones
in force, so a principal at another school has nothing here, and a session opened with
a guardian's code is a parent's and nothing more, whatever else that person does.

- **Anyone**: the principal, the vice principal (academic) and the administrator.
- **Staff, and the parents of the classes they teach this term**: a teacher, by
  `/subject-teachers/` (`gradebook.assignments.given_pairs`), and in nursery and primary,
  where the class teacher enters every subject (`docs/sections.md`), by being the
  class's own teacher.
- **Nobody**: a bursar, a parent, a student.
"""

from academics.models import ClassGroup, Term
from accounts.models import STAFF_ROLES, Role
from gradebook.assignments import class_teacher_sections, given_pairs, scope_of
from schools.sections import NURSERY, PRIMARY, SECTIONS, running

from .models import Audience

ANYONE_ROLES = frozenset(
    {Role.PRINCIPAL.value, Role.VICE_PRINCIPAL_ACADEMIC.value, Role.ADMIN.value}
)
SENDING_ROLES = ANYONE_ROLES | {Role.TEACHER.value}

MAY_NOT_SEND = "Files are shared by the school's teachers, principal, vice principal (academic) and administrator."
NOT_YOUR_CLASS = (
    "You can send only to the parents of classes you teach this term. "
    "Ask your principal or administrator to send to the others."
)
NO_CLASS = (
    "To send to parents, you need a class you teach this term. "
    "Your principal or administrator sets that."
)


def roles_of(actor, school) -> set:
    if school is None or not getattr(actor, "is_authenticated", False):
        return set()
    return set(actor.roles_at(school))


def is_staff(actor, school) -> bool:
    return bool(roles_of(actor, school) & STAFF_ROLES)


def is_here(actor, school) -> bool:
    """Somebody a file could have been shared with: staff or a parent. Not a student."""
    return bool(roles_of(actor, school) & (STAFF_ROLES | {Role.PARENT.value}))


def may_send(actor, school) -> bool:
    return bool(roles_of(actor, school) & SENDING_ROLES)


def may_send_to_anyone(actor, school) -> bool:
    return bool(roles_of(actor, school) & ANYONE_ROLES)


def current_term():
    return Term.objects.filter(is_current=True).first()


def classes_for(actor, school) -> list:
    """The classes whose parents this person may send to, youngest section first.

    Only classes in a section that is switched on. This is who may send, so the section
    being looked at is not asked: that narrows only what the page offers.
    """
    roles = roles_of(actor, school)
    groups = ClassGroup.objects.filter(is_active=True, section__in=running(school))
    if not roles & ANYONE_ROLES:
        if Role.TEACHER.value not in roles:
            return []
        groups = groups.filter(pk__in=_taught_by(actor, school, current_term()))
    return sorted(groups, key=lambda group: SECTIONS.index(group.section))


def _taught_by(actor, school, term) -> set:
    """The classes a teacher teaches in `term`, for sending to their parents.

    Nursery and primary only for the class teacher: where a school has its class teachers
    enter every secondary subject too, that is about marks, and who may write to those
    parents is still the Subject teachers page.
    """
    taught = {class_id for _, class_id in given_pairs(actor, school, term)}
    by_class_teacher = class_teacher_sections(school) & {NURSERY, PRIMARY}
    if by_class_teacher:
        keeps = scope_of(actor, school, term).form
        taught |= set(ClassGroup.objects.filter(pk__in=keeps, section__in=by_class_teacher).values_list("pk", flat=True))
    return taught


def sees_every_share(actor, school) -> bool:
    """The principal sees, and can withdraw, what anybody at the school has sent."""
    return Role.PRINCIPAL.value in roles_of(actor, school)


def may_manage(actor, school, share) -> bool:
    """May this person see who opened `share`, remind, and withdraw it?

    Its sender, while they are still staff here, and the principal.
    """
    if sees_every_share(actor, school):
        return True
    return share.sender_id == actor.pk and is_staff(actor, school)


def audiences_open_to(roles) -> frozenset:
    """The kinds of share somebody with these roles may be reading.

    A share sent to somebody as staff is not open to them once they are only a
    parent here, and the other way about.
    """
    roles = set(roles)
    open_to = set()
    if roles & STAFF_ROLES:
        open_to |= {Audience.ALL_STAFF.value, Audience.ROLES.value, Audience.STAFF.value}
    if Role.PARENT.value in roles:
        open_to.add(Audience.PARENTS.value)
    return frozenset(open_to)


__all__ = [
    "ANYONE_ROLES",
    "MAY_NOT_SEND",
    "NOT_YOUR_CLASS",
    "NO_CLASS",
    "SENDING_ROLES",
    "audiences_open_to",
    "classes_for",
    "current_term",
    "is_here",
    "is_staff",
    "may_manage",
    "may_send",
    "may_send_to_anyone",
    "roles_of",
    "sees_every_share",
]
