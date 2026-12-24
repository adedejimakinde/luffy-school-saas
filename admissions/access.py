"""Who may see applicants and who may make one a student. `docs/admissions.md`.

The principal, the vice principal (academic) and the administrator see every
applicant and take one as far as an offer. **Accepting is the administrator's
alone**, by the rule that already guards adding a student on the roll
(`accounts.services.can_grant_memberships`): accepting adds a student, and each
student adds to the school's bill, so it must not be a way round that rule. The
privacy notice is saved by the principal or the administrator.

Asked of `actor.roles_at(school)`, which is this school's roles only. Every
route asks here; none keeps a copy.
"""

from academics.services import can_place_students
from accounts.models import Role
from accounts.services import can_grant_memberships

SEEING_ROLES = frozenset({Role.PRINCIPAL.value, Role.VICE_PRINCIPAL_ACADEMIC.value, Role.ADMIN.value})
NOTICE_ROLES = frozenset({Role.PRINCIPAL.value, Role.ADMIN.value})

MAY_NOT_SEE = (
    "Applicants are seen by the principal, the vice principal (academic) and the school's administrator."
)
MAY_NOT_ACCEPT = "Only the school's administrator can accept an applicant, because accepting adds a child to the roll."
MAY_NOT_SAVE_NOTICE = "The privacy notice is saved by the principal or the school's administrator."


def _roles(actor, school):
    if school is None or not getattr(actor, "is_authenticated", False):
        return frozenset()
    return frozenset(actor.roles_at(school))


def may_see(actor, school) -> bool:
    return bool(_roles(actor, school) & SEEING_ROLES)


def may_save_notice(actor, school) -> bool:
    return bool(_roles(actor, school) & NOTICE_ROLES)


def may_accept(actor, school) -> bool:
    """The roll's own two rules: adding a student, and placing one."""
    return may_see(actor, school) and can_grant_memberships(actor, school) and can_place_students(actor, school)


__all__ = [
    "MAY_NOT_ACCEPT",
    "MAY_NOT_SAVE_NOTICE",
    "MAY_NOT_SEE",
    "SEEING_ROLES",
    "may_accept",
    "may_save_notice",
    "may_see",
]
