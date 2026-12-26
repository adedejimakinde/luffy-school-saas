"""Who may do what with payroll. The one place that says. `docs/payroll.md`, "Who sees what".

The three switches are columns on the school's own row, which every request has read, so
these ask no question the roles did not. Roles come from `roles_at()`: this school's only,
only those in force, and a session opened with a parent's code holds none of them.
"""

from accounts.models import STAFF_ROLES, Role

ADMIN = Role.ADMIN.value


def _roles(actor, school) -> set:
    if school is None or not getattr(actor, "is_authenticated", False):
        return set()
    return set(actor.roles_at(school))


def reading_roles(school) -> set:
    """The roles that open the payroll pages at this school. The menu asks this too."""
    roles = {ADMIN}
    if school is not None and school.payroll_on:
        if school.payroll_bursar_prepares:
            roles.add(Role.BURSAR.value)
        if school.payroll_principal_views:
            roles.add(Role.PRINCIPAL.value)
    return roles


def preparing_roles(school) -> set:
    return reading_roles(school) - {Role.PRINCIPAL.value}


def may_read(actor, school) -> bool:
    return bool(_roles(actor, school) & reading_roles(school))


def may_prepare(actor, school) -> bool:
    """Start a draft, add an adjustment and take the files."""
    return bool(_roles(actor, school) & preparing_roles(school))


def may_run(actor, school) -> bool:
    """The administrator: switches, settings, staff records, pay, bank details, and approval."""
    return ADMIN in _roles(actor, school)


def is_staff(actor, school) -> bool:
    """Somebody who may have a payslip of their own here."""
    return bool(school is not None and school.payroll_on and _roles(actor, school) & STAFF_ROLES)


__all__ = ["is_staff", "may_prepare", "may_read", "may_run", "preparing_roles", "reading_roles"]
