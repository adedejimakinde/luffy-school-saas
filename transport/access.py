"""Who may do what in school transport. The one place that says.

- **Changes everything, money included**: the bursar and the administrator, who are the two
  who write in the fee book (`fees.authority.WRITING_ROLES`), because putting a pupil on a
  bus writes in it.
- **Reads routes, buses, riders and lists, and no amount**: the principal.
- **One bus's list and boarding check**: the member of staff a bus names as its attendant,
  while that membership is active. A naming and not a role, as an exam officer is.
- **Their own children's route**: a parent (`transport.family`).

Everybody else, and everybody while the school has transport off, gets one flat 404.
"""

from accounts.models import STAFF_ROLES, Membership, Role
from fees.authority import WRITING_ROLES

from .models import Bus

CHANGING_ROLES = WRITING_ROLES
READING_ROLES = CHANGING_ROLES | {Role.PRINCIPAL.value}
#: Who switches it on and off: the administrator alone.
SWITCHING_ROLES = frozenset({Role.ADMIN.value})

MAY_NOT_CHANGE = "Routes, buses and riders are changed by the bursar or an administrator."


def is_on(school) -> bool:
    return bool(school is not None and school.transport_on)


def roles_of(actor, school) -> set:
    if school is None or not getattr(actor, "is_authenticated", False):
        return set()
    return set(actor.roles_at(school))


def may_change(actor, school) -> bool:
    return is_on(school) and bool(roles_of(actor, school) & CHANGING_ROLES)


def may_read(actor, school) -> bool:
    return is_on(school) and bool(roles_of(actor, school) & READING_ROLES)


def may_switch(actor, school) -> bool:
    return bool(roles_of(actor, school) & SWITCHING_ROLES)


def buses_of(actor, school):
    """The buses in use that name this login as their attendant, today."""
    if not is_on(school) or not roles_of(actor, school) & STAFF_ROLES:
        return Bus.objects.none()
    mine = Membership.objects.with_access().filter(user_id=actor.pk, school=school, role__in=STAFF_ROLES)
    return Bus.objects.filter(in_use=True, attendant_membership_id__in=list(mine.values_list("pk", flat=True)))


def buses_for(actor, school):
    """The buses whose list this login may open: every one, or the ones that name them."""
    if may_read(actor, school):
        return Bus.objects.filter(in_use=True)
    return buses_of(actor, school)


def may_tick(actor, school, bus) -> bool:
    """The attendant of this bus, the bursar or the administrator. The principal reads."""
    return may_change(actor, school) or buses_of(actor, school).filter(pk=bus.pk).exists()


__all__ = [
    "CHANGING_ROLES", "MAY_NOT_CHANGE", "READING_ROLES", "SWITCHING_ROLES", "buses_for", "buses_of", "is_on",
    "may_change", "may_read", "may_switch", "may_tick", "roles_of",
]
