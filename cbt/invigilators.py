"""Invigilators: named for one test by the principal or an exam officer, and removed.
`docs/cbt.md`, "Live invigilation".

Any member of staff of **this** school who can act here may be named, for one test. Each
act writes one `InvigilatorGrant` row with who did it, as which role, and when, in a table
a trigger keeps append-only; the latest row for a (test, membership) is where it stands
(`access.invigilated_tests()`), so the log is the state (operating rule 4), and a removal
is read on the invigilator's very next request.

Two taps at once cannot both name, or both remove: each locks the test's row first, then
reads where it stands.
"""

from dataclasses import dataclass
from typing import List

from django.db import transaction

from accounts.models import STAFF_ROLES, Membership, Role

from . import access
from .banks import NotYours, Refused, name_of
from .models import InvigilatorGrant, Test
from .sittings import NotAllowed, _iso, _test

_REFUSAL = "Invigilators are named by the principal or an exam officer."


def _by_role(actor, school) -> str:
    return "principal" if Role.PRINCIPAL.value in set(actor.roles_at(school)) else "exam officer"


def _member_name(m) -> str:
    return m.display_name or m.user.full_name or m.user.username


def _current(test) -> dict:
    """membership id -> its latest `named` row, for this test."""
    latest = (
        InvigilatorGrant.objects.filter(test=test)
        .order_by("membership_id", "-id")
        .distinct("membership_id")
    )
    return {g.membership_id: g for g in latest if g.kind == InvigilatorGrant.Kind.NAMED}


@dataclass
class Board:
    """A test's invigilators now, the staff who could be named, and every act, oldest first."""

    test: Test
    current: List[dict]
    staff: List[dict]
    history: List[dict]


def board_as(actor, school, test_id) -> Board:
    test = _test(actor, school, test_id, lambda a, s, t: access.names_invigilators(a, s), _REFUSAL)
    return _board(school, test)


def _board(school, test) -> Board:
    current = _current(test)
    staff = (
        Membership.objects.with_access()
        .filter(school=school, role__in=STAFF_ROLES)
        .select_related("user")
        .order_by("user__full_name", "pk")
    )
    roles = dict(Role.choices)
    return Board(
        test=test,
        current=[
            {"membership_id": g.membership_id, "name": g.membership_name, "role": roles.get(g.role, g.role),
             "by": g.by_name, "at": _iso(g.at)}
            for g in sorted(current.values(), key=lambda g: (g.membership_name.casefold(), g.membership_id))
        ],
        staff=[
            {"membership_id": m.pk, "name": _member_name(m), "role": roles.get(m.role, m.role)}
            for m in staff
            if m.pk not in current
        ],
        history=[
            {"what": "Named" if g.kind == InvigilatorGrant.Kind.NAMED else "Removed", "name": g.membership_name,
             "by": g.by_name, "by_role": g.by_role, "at": _iso(g.at)}
            for g in InvigilatorGrant.objects.filter(test=test).order_by("at", "id")
        ],
    )


def name_as(actor, school, test_id, membership_id) -> Board:
    """Name this member of staff invigilator of this test. The principal's or an exam officer's."""
    with transaction.atomic():
        test = _test(actor, school, test_id, lambda a, s, t: access.names_invigilators(a, s), _REFUSAL, lock=True)
        try:
            membership_id = int(membership_id)
        except (TypeError, ValueError):
            raise Refused("Choose a member of staff.")
        member = (
            Membership.objects.with_access()
            .filter(pk=membership_id, school=school, role__in=STAFF_ROLES)
            .select_related("user")
            .first()
        )
        if member is None:
            raise Refused("Only a member of staff of this school can be named invigilator.")
        if membership_id in _current(test):
            raise Refused(f"{_member_name(member)} is already an invigilator of this test.")
        InvigilatorGrant.objects.create(
            test=test, membership_id=member.pk, kind=InvigilatorGrant.Kind.NAMED, membership_name=_member_name(member),
            role=member.role, by_id=actor.pk, by_name=name_of(actor), by_role=_by_role(actor, school),
        )
    return _board(school, test)


def remove_as(actor, school, test_id, membership_id) -> Board:
    """Remove an invigilator of this test, at once. Works for somebody who has since left,
    so that a grant is never stranded."""
    with transaction.atomic():
        test = _test(actor, school, test_id, lambda a, s, t: access.names_invigilators(a, s), _REFUSAL, lock=True)
        named = _current(test).get(int(membership_id))
        if named is None:
            raise Refused("That person is not an invigilator of this test.")
        InvigilatorGrant.objects.create(
            test=test, membership_id=named.membership_id, kind=InvigilatorGrant.Kind.REMOVED,
            membership_name=named.membership_name, role=named.role, by_id=actor.pk, by_name=name_of(actor),
            by_role=_by_role(actor, school),
        )
    return _board(school, test)


__all__ = ["Board", "NotAllowed", "NotYours", "board_as", "name_as", "remove_as"]
