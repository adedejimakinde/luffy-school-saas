"""A child's national numbers, the school's, and who may see a NIN.

`docs/national-ca.md`. From the 2026/2027 session each term's CA goes up to the
exam bodies' portals, linked to NEDI, and every record names the learner by
their NLIN and the school by its NSIN. This module keeps those numbers:

- on the child (`StudentDetails.nin`, `.nlin`): optional, unique at the school;
- on the school (`NationalSettings`): its NSIN, its WAEC and NECO centre
  numbers, and the member of staff named EMIS officer.

## A NIN is private

A child's National Identification Number is read in full by three people: the
principal, the administrator and the EMIS officer (`may_see_nin()`). Everybody
else is given nothing, not a mask: a mask says one exists. It goes into no URL
(writes are JSON bodies), no log line, no error message (a refusal says "that
NIN", never the number), no email, no report card, and no file this platform
makes except the national CA file (`results.national_ca`). The audit log records
that a NIN was changed, never what it was or became.

The NLIN is the number the portals ask for and is not private in that way: it
is shown wherever the child's details are.

## The EMIS officer is a person, not a role

One member of staff, named on the setup page by the principal or the
administrator, as `cbt`'s exam officer is named by the principal: a membership
keeps one role per school. Naming somebody else ends the first one's access at
once, and the setup log says who named whom and when.
"""

from typing import Optional

from django.db import IntegrityError, transaction

from accounts.models import ACCESS_STATUSES, STAFF_ROLES, Membership, Role

from .models import NationalSettings, StudentDetails

#: Who reads a child's NIN in full, by role. The EMIS officer too, by naming.
NIN_ROLES = frozenset({Role.PRINCIPAL.value, Role.ADMIN.value})

NIN_LENGTH = StudentDetails._meta.get_field("nin").max_length
MAX_NLIN = StudentDetails._meta.get_field("nlin").max_length
MAX_NSIN = NationalSettings._meta.get_field("nsin").max_length
MAX_CENTRE = NationalSettings._meta.get_field("waec_centre_number").max_length

MAY_NOT_KEEP_IDS = (
    "A child's NIN and NLIN are kept by the principal, an administrator or the school's EMIS officer."
)
MAY_NOT_KEEP_NUMBERS = "The school's national numbers are kept by the principal or an administrator."


class NationalIdRefused(Exception):
    """What was sent cannot be recorded. The message is for the person, and names no NIN."""


class NotAllowed(Exception):
    pass


#: "Leave this field as it is", for a write that sets one of the two.
KEEP = object()


# -- who ---------------------------------------------------------------------


def settings_row() -> NationalSettings:
    """The school's row, or an unsaved blank one. No write."""
    return NationalSettings.objects.filter(pk=1).first() or NationalSettings(pk=1)


def emis_officer_id() -> Optional[int]:
    return NationalSettings.objects.filter(pk=1).values_list("emis_officer_membership_id", flat=True).first()


def is_emis_officer(actor, school) -> bool:
    """Is this login the school's EMIS officer, with access here now?"""
    if not getattr(actor, "is_authenticated", False) or school is None:
        return False
    # One statement: the school's naming is read inside it, never as a second query.
    named = NationalSettings.objects.filter(pk=1).values("emis_officer_membership_id")
    return Membership.objects.filter(
        pk__in=named, user_id=actor.pk, school=school, status__in=ACCESS_STATUSES, role__in=STAFF_ROLES
    ).exists()


#: The links an EMIS officer holds by naming (`menu.py`'s `also`).
EMIS_LINKS = frozenset({"national-ca", "roll"})


def menu_keys(roles, actor, school) -> frozenset:
    """The National CA page and the roll, for the EMIS officer whose roles would not
    show them. Asks the database only for staff that do not already hold them by role."""
    roles = set(roles)
    if not roles & set(STAFF_ROLES) or roles & NIN_ROLES:
        return frozenset()
    return EMIS_LINKS if is_emis_officer(actor, school) else frozenset()


def may_see_nin(actor, school) -> bool:
    """The principal, an administrator or the EMIS officer. Nobody else, ever."""
    if not getattr(actor, "is_authenticated", False) or school is None:
        return False
    if set(actor.roles_at(school)) & NIN_ROLES:
        return True
    return is_emis_officer(actor, school)


#: Who keeps a child's NIN and NLIN: the same three.
may_keep_ids = may_see_nin


def may_keep_school_numbers(actor, school) -> bool:
    from .services import can_set_up

    return can_set_up(actor, school)


def numbers_payload(school, *, with_staff: bool) -> dict:
    """The NSIN, the centre numbers and the EMIS officer, as the National CA page shows
    them. `with_staff` adds the staff the officer may be chosen from, for those who keep
    them (`may_keep_school_numbers()`)."""
    row = settings_row()
    payload = {
        "nsin": row.nsin,
        "waec_centre_number": row.waec_centre_number,
        "neco_centre_number": row.neco_centre_number,
        "emis_officer": row.emis_officer_membership_id,
        "staff": [],
    }
    if with_staff:
        payload["staff"] = [{"membership_id": pk, "label": label} for pk, label in staff_choices(school)]
    return payload


# -- reading what was typed ----------------------------------------------------


def read_nin(value) -> str:
    """Eleven digits, or blank. Spaces between the digits are allowed and dropped.

    A number from a spreadsheet cell may arrive as `12345678901.0`; that is the
    same eleven digits. The refusal never repeats what was typed.
    """
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = "".join(str(value).split())
    if not text:
        return ""
    if len(text) != NIN_LENGTH or not text.isdigit():
        raise NationalIdRefused(
            f"A NIN is exactly {NIN_LENGTH} digits, with no letters. Check the number and type it again."
        )
    return text


def read_nlin(value) -> str:
    """As typed, trimmed, one space between words. Its format is not published yet."""
    text = " ".join(str(value if value is not None else "").split())
    if len(text) > MAX_NLIN:
        raise NationalIdRefused(f"An NLIN is at most {MAX_NLIN} characters.")
    return text


def nin_holder(nin: str, *, besides: Optional[int] = None) -> Optional[int]:
    """The membership id of the child here who holds this NIN, if any."""
    if not nin:
        return None
    holders = StudentDetails.objects.filter(nin=nin)
    if besides is not None:
        holders = holders.exclude(student_membership_id=besides)
    return holders.values_list("student_membership_id", flat=True).first()


def nlin_holder(nlin: str, *, besides: Optional[int] = None) -> Optional[int]:
    if not nlin:
        return None
    holders = StudentDetails.objects.filter(nlin__iexact=nlin)
    if besides is not None:
        holders = holders.exclude(student_membership_id=besides)
    return holders.values_list("student_membership_id", flat=True).first()


NIN_TAKEN = "That NIN is already recorded for another child at this school. Each child has their own."
NLIN_TAKEN = "That NLIN is already recorded for another child at this school. Each child has their own."


# -- writing -----------------------------------------------------------------


def record_ids(membership_id: int, *, nin=KEEP, nlin=KEEP, by=None) -> StudentDetails:
    """Write a child's NIN and NLIN, either or both. No authority asked: callers ask.

    Blank clears. Another child's number is refused by the holder lookups first,
    and by the constraints if two writes race; neither refusal names the number.
    """
    fields = []
    if nin is not KEEP:
        nin = read_nin(nin)
        if nin_holder(nin, besides=membership_id) is not None:
            raise NationalIdRefused(NIN_TAKEN)
    if nlin is not KEEP:
        nlin = read_nlin(nlin)
        if nlin_holder(nlin, besides=membership_id) is not None:
            raise NationalIdRefused(NLIN_TAKEN)
    try:
        with transaction.atomic():
            row, _ = StudentDetails.objects.select_for_update().get_or_create(student_membership_id=membership_id)
            if nin is not KEEP:
                row.nin = nin
                fields.append("nin")
            if nlin is not KEEP:
                row.nlin = nlin
                fields.append("nlin")
            row.updated_by_id = getattr(by, "pk", None)
            row.save(update_fields=fields + ["updated_by_id", "updated_at"])
    except IntegrityError as exc:
        # The constraint's own message carries the value, so it is read for the
        # constraint's name only and not passed on (`from None`).
        cause = getattr(exc, "__cause__", None)
        name = getattr(getattr(cause, "diag", None), "constraint_name", "") or ""
        raise NationalIdRefused(NLIN_TAKEN if name == "one_child_per_nlin_per_school" else NIN_TAKEN) from None
    return row


def set_ids_as(actor, school, membership, *, nin=KEEP, nlin=KEEP) -> StudentDetails:
    if not may_keep_ids(actor, school):
        raise NotAllowed(MAY_NOT_KEEP_IDS)
    if membership.school_id != school.pk or membership.role != Role.STUDENT:
        raise NationalIdRefused("That is not a child on this school's roll.")
    return record_ids(membership.pk, nin=nin, nlin=nlin, by=actor)


# -- reading -----------------------------------------------------------------


def ids_for(membership_ids, *, show_nin: bool) -> dict:
    """`{membership id: {"nin": str or None, "nlin": str, "has_nin": bool}}`, one query.

    `nin` is the number only with `show_nin` (the caller asked `may_see_nin()`);
    otherwise it is None and so is `has_nin`, so nothing about it is said.
    """
    rows = StudentDetails.objects.filter(student_membership_id__in=list(membership_ids)).values_list(
        "student_membership_id", "nin", "nlin"
    )
    out = {}
    for membership_id, nin, nlin in rows:
        out[membership_id] = {
            "nin": nin if show_nin else None,
            "has_nin": bool(nin) if show_nin else None,
            "nlin": nlin,
        }
    return out


# -- the school's own numbers ------------------------------------------------------


def staff_choices(school) -> list:
    """`[(membership id, "Name (Role)")]`: who may be named EMIS officer, by name."""
    rows = (
        Membership.objects.filter(school=school, role__in=STAFF_ROLES, status__in=ACCESS_STATUSES)
        .select_related("user")
        .order_by("user__full_name", "pk")
    )
    return [(m.pk, f"{m.name} ({Role(m.role).label})") for m in rows]


def _text(value, longest, what) -> str:
    text = " ".join(str(value or "").split())
    if len(text) > longest:
        raise NationalIdRefused(f"The {what} is at most {longest} characters.")
    return text


def set_school_numbers_as(actor, school, *, nsin="", waec_centre_number="", neco_centre_number="", emis_officer=None):
    """The school's NSIN, centre numbers and EMIS officer. Blank clears each.

    `emis_officer` is a staff membership id here with access now, or None for
    nobody. Every change goes to the setup log with what it was and became.
    """
    from audit import log

    if not may_keep_school_numbers(actor, school):
        raise NotAllowed(MAY_NOT_KEEP_NUMBERS)
    nsin = _text(nsin, MAX_NSIN, "NSIN")
    waec = _text(waec_centre_number, MAX_CENTRE, "WAEC centre number")
    neco = _text(neco_centre_number, MAX_CENTRE, "NECO centre number")
    officer = None
    if emis_officer not in (None, "", 0):
        try:
            officer_id = int(emis_officer)
        except (TypeError, ValueError):
            raise NationalIdRefused("Choose the EMIS officer from the list of staff.")
        officer = (
            Membership.objects.filter(
                pk=officer_id, school=school, role__in=STAFF_ROLES, status__in=ACCESS_STATUSES
            )
            .select_related("user")
            .first()
        )
        if officer is None:
            raise NationalIdRefused("The EMIS officer has to be a member of staff with access to this school.")

    with transaction.atomic():
        row, _ = NationalSettings.objects.select_for_update().get_or_create(pk=1)
        before = {
            "nsin": row.nsin,
            "waec_centre_number": row.waec_centre_number,
            "neco_centre_number": row.neco_centre_number,
            "emis_officer_membership_id": row.emis_officer_membership_id,
        }
        row.nsin, row.waec_centre_number, row.neco_centre_number = nsin, waec, neco
        row.emis_officer_membership_id = officer.pk if officer else None
        row.updated_by_id = actor.pk
        row.save()
        after = {
            "nsin": row.nsin,
            "waec_centre_number": row.waec_centre_number,
            "neco_centre_number": row.neco_centre_number,
            "emis_officer_membership_id": row.emis_officer_membership_id,
        }
        if before != after:
            changed = []
            if before["nsin"] != after["nsin"]:
                changed.append("the NSIN")
            if before["waec_centre_number"] != after["waec_centre_number"]:
                changed.append("the WAEC centre number")
            if before["neco_centre_number"] != after["neco_centre_number"]:
                changed.append("the NECO centre number")
            if before["emis_officer_membership_id"] != after["emis_officer_membership_id"]:
                changed.append(f"the EMIS officer ({officer.name if officer else 'nobody'})")
            log.record(
                actor, school,
                action="saved", kind="national-numbers", item_name=school.name,
                summary=("Changed " + ", ".join(changed) + ".")[:500],
                before=before, after=after,
            )
    return row


__all__ = [
    "EMIS_LINKS",
    "KEEP",
    "MAY_NOT_KEEP_IDS",
    "MAY_NOT_KEEP_NUMBERS",
    "NIN_ROLES",
    "NationalIdRefused",
    "NotAllowed",
    "emis_officer_id",
    "ids_for",
    "is_emis_officer",
    "may_keep_ids",
    "may_keep_school_numbers",
    "may_see_nin",
    "menu_keys",
    "nin_holder",
    "nlin_holder",
    "numbers_payload",
    "read_nin",
    "read_nlin",
    "record_ids",
    "set_ids_as",
    "set_school_numbers_as",
    "settings_row",
    "staff_choices",
]
