"""Who may send, to whom, and who may open or watch a share. The one place that says.

Asked of `actor.roles_at(school)`, which is this school's roles only and only the ones
in force, so a principal at another school has nothing here, and a session opened with
a guardian's code is a parent's and nothing more, whatever else that person does.

- **Anyone**: the principal, the vice principal (academic) and the administrator.
- **Staff, and the parents of the classes they teach this term**: a teacher, by
  `/subject-teachers/` (`gradebook.assignments.pairs_of`).
- **Nobody**: a bursar, a parent, a student.
"""

from academics.models import ClassGroup, Term
from accounts.models import STAFF_ROLES, Role
from gradebook.assignments import pairs_of

from .models import Audience

ANYONE_ROLES = frozenset(
    {Role.PRINCIPAL.value, Role.VICE_PRINCIPAL_ACADEMIC.value, Role.ADMIN.value}
)
SENDING_ROLES = ANYONE_ROLES | {Role.TEACHER.value}

MAY_NOT_SEND = "Files are shared by the school's teachers, principal, vice principal (academic) and administrator."
NOT_YOUR_CLASS = (
    "You can send only to the parents of classes you teach on the Subject teachers page. "
    "Ask your principal or administrator to send to the others."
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


def current_term():
    return Term.objects.filter(is_current=True).first()


def classes_for(actor, school) -> list:
    """The classes whose parents this person may send to, in the school's order."""
    roles = roles_of(actor, school)
    groups = ClassGroup.objects.filter(is_active=True)
    if roles & ANYONE_ROLES:
        return list(groups)
    if Role.TEACHER.value in roles:
        taught = {class_id for _, class_id in pairs_of(actor, school, current_term())}
        return list(groups.filter(pk__in=taught))
    return []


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
    "SENDING_ROLES",
    "audiences_open_to",
    "classes_for",
    "current_term",
    "is_here",
    "is_staff",
    "may_manage",
    "may_send",
    "roles_of",
    "sees_every_share",
]
