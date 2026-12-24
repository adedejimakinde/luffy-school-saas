"""Children already at this school who may be the applicant, or their family. `docs/admissions.md`.

Two reasons a child is shown: the applicant's **own name** with the same date of
birth (or with none on record, which cannot rule the child out), and the
guardian's **phone or email** already standing for a guardian of the child. Only
this school's students are read, ended ones included, because a child who left
and applies again is the same child.

**What a school may learn from a contact is what it typed itself** (#135): a
guardian matches by what this school entered on its own link, or by their
account's contact once they are live here. A number known only at another school
matches nothing and is not mentioned.
"""

import unicodedata
from dataclasses import dataclass, field

from django.db.models import Q

from academics.models import ClassPlacement, StudentDetails, Term
from accounts.models import LIVE_STATUSES, Guardianship, Membership, MembershipStatus, Role

SAME_CHILD = "same-child"
SAME_NAME = "same-name"
SAME_GUARDIAN = "same-guardian"


@dataclass
class Possible:
    membership_id: int
    name: str
    admission_number: str
    class_name: str
    on_the_roll: bool
    #: `SAME_CHILD`, `SAME_NAME` (no date of birth on record) or `SAME_GUARDIAN`, strongest first.
    reasons: list = field(default_factory=list)


def _words(name) -> frozenset:
    """A name to compare: its words in any order, without case or accents."""
    plain = unicodedata.normalize("NFKD", str(name or ""))
    plain = "".join(c if c.isalnum() else " " for c in plain if not unicodedata.combining(c))
    return frozenset(plain.casefold().split())


def _same_name(one, other) -> bool:
    """Equal, or one is the other with a middle name left out ("Ada Obi", "Ada Ngozi Obi")."""
    one, other = _words(one), _words(other)
    return len(one) > 1 and len(other) > 1 and (one <= other or other <= one)


def _same_contact(school, application):
    """Students here one of whose guardians answers to the phone or the email typed."""
    contacts = [c for c in (application.guardian_phone, application.guardian_email) if c]
    entered = Q(entered_contact__in=contacts)
    theirs = Q(guardian__phone=application.guardian_phone) | Q(
        guardian__guardian_account__contacts__value__in=contacts,
        guardian__guardian_account__contacts__verified_at__isnull=False,
        guardian__guardian_account__contacts__revoked_at__isnull=True,
    )
    if application.guardian_email:
        theirs |= Q(guardian__email__iexact=application.guardian_email)
    live_here = Membership.objects.filter(
        school=school, role=Role.PARENT, status=MembershipStatus.ACTIVE
    ).values("user_id")
    return set(
        Guardianship.objects.filter(student__school=school, student__role=Role.STUDENT)
        .filter(entered | (theirs & Q(guardian_id__in=live_here)))
        .order_by()
        .values_list("student_id", flat=True)
    )


def possible(school, application) -> list:
    """Every child here who may be this one or a brother or sister, likeliest first."""
    roll = {
        pk: (display or full or username, reference, status)
        for pk, display, full, username, reference, status in Membership.objects.filter(
            school=school, role=Role.STUDENT
        )
        .order_by()
        .values_list("pk", "display_name", "user__full_name", "user__username", "reference", "status")
    }
    details = {
        pk: (born, certificate)
        for pk, born, certificate in StudentDetails.objects.values_list(
            "student_membership_id", "date_of_birth", "name_as_on_birth_certificate"
        )
    }
    reasons = {}
    for pk, (name, _, _) in roll.items():
        born, certificate = details.get(pk, (None, ""))
        if not (_same_name(name, application.child_name) or _same_name(certificate, application.child_name)):
            continue
        if born == application.date_of_birth:
            reasons.setdefault(pk, []).append(SAME_CHILD)
        elif born is None:
            reasons.setdefault(pk, []).append(SAME_NAME)
    for pk in _same_contact(school, application):
        reasons.setdefault(pk, []).append(SAME_GUARDIAN)
    if not reasons:
        return []

    term = Term.objects.filter(is_current=True).first()
    classes = dict(
        ClassPlacement.objects.filter(term=term, student_membership_id__in=reasons)
        .values_list("student_membership_id", "class_group__name")
    ) if term is not None else {}
    order = {SAME_CHILD: 0, SAME_NAME: 1, SAME_GUARDIAN: 2}
    found = [
        Possible(
            membership_id=pk,
            name=roll[pk][0],
            admission_number=roll[pk][1] or "",
            class_name=classes.get(pk, ""),
            on_the_roll=roll[pk][2] in LIVE_STATUSES,
            reasons=why,
        )
        for pk, why in reasons.items()
    ]
    return sorted(found, key=lambda p: (order[p.reasons[0]], p.name.casefold(), p.membership_id))


__all__ = ["Possible", "SAME_CHILD", "SAME_GUARDIAN", "SAME_NAME", "possible"]
