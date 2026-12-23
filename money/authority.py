"""Who may read the money reports, who records an expense, and who approves one.

Decided with the owner (`docs/money-reports.md`, "Who sees what"):

- the **bursar**, the **administrator** (the proprietor signs in as one; there is no
  proprietor role) and the **principal** read every report, export and receipt;
- the bursar and the administrator record and reverse expenses, the two who write in
  the fee book (`fees.authority.WRITING_ROLES`);
- the administrator approves, and never an expense they recorded themselves, which
  `money.expenses` and the database each refuse;
- the **vice principal (academic)** reads the fee book and nothing here: spending and
  salary totals are for fewer people. A teacher, a parent and a student read nothing.

Scoped through `roles_at()`, so an invited or suspended login holds no authority, and
Classnode's own staff are not admitted, as in the fee book.
"""

from accounts.models import Role
from fees.authority import WRITING_ROLES

RECORDING_ROLES = WRITING_ROLES
READING_ROLES = RECORDING_ROLES | {Role.PRINCIPAL.value}
APPROVING_ROLES = frozenset({Role.ADMIN.value})


def _holds(actor, school, roles) -> bool:
    if school is None or not getattr(actor, "is_authenticated", False):
        return False
    return bool(set(actor.roles_at(school)) & roles)


def may_read(actor, school) -> bool:
    return _holds(actor, school, READING_ROLES)


def may_record(actor, school) -> bool:
    return _holds(actor, school, RECORDING_ROLES)


def may_approve(actor, school) -> bool:
    """May this login approve expenses at all, and turn the approval setting on or off?
    Whether they may approve *this* one is `money.expenses.approve()`'s question."""
    return _holds(actor, school, APPROVING_ROLES)


__all__ = ["APPROVING_ROLES", "READING_ROLES", "RECORDING_ROLES", "may_approve", "may_read", "may_record"]
