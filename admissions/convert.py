"""Accepting: an applicant becomes a student, once. `docs/admissions.md`, "Accepting".

**One transaction, and one student.** The application's row is locked first, so
of two presses (or two people) the second waits and then finds the student the
first one made, and is handed that student. The roll's own lock is taken next,
the one the student import takes, so a file being imported cannot add the same
child between the duplicate check and the write. And whatever wrote the row,
`an_accepted_application_has_its_student` refuses an Accepted application with
no student and a student on any other status.

**Nothing here is a second way to add a student.** The login, the membership,
the guardian link and the class place are each made by the service the roll and
the import use, with its own checks, for an administrator alone.
"""

import logging
from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.db import transaction

from academics import details
from academics import services as academics
from accounts import bulk, guardian_contacts
from accounts import services as accounts
from accounts.models import LIVE_STATUSES, ContactChannel, Membership, Role, User
from audit import log
from schools.sections import LABELS

from .access import MAY_NOT_ACCEPT, may_accept
from .duplicates import possible
from .levels import child_word
from .models import Status
from .services import AdmissionsError, NotAllowed, WrongStatus, locked, write_event
from .uploads import PHOTO, stored_for

logger = logging.getLogger(__name__)


class PossibleDuplicates(AdmissionsError):
    """Children the administrator has not said are different. Nothing was written."""

    def __init__(self, children, word):
        super().__init__(
            "This child, or their parent, may already be on your roll. Check each one, then say they are "
            f"different children or choose the existing {word}."
        )
        self.children = children


@dataclass
class Accepted:
    application: object
    membership: object
    #: False when this press made nobody: it was accepted already, or an existing student was chosen.
    created: bool
    #: True when the application had its student before this press.
    already: bool = False
    #: Sentences the page shows: what was left as it was, and what is still to do.
    notes: list = field(default_factory=list)


def accept_as(
    actor, school, application_id, *, class_group, term, reference="", existing_student_id=None,
    different_from=(), note="",
) -> Accepted:
    """Make the applicant a student (or link the existing one), place them, link their guardian.

    `different_from` is the ids of the possible duplicates the administrator was
    shown and says are other children. One that is not among them stops it all.
    """
    if not may_accept(actor, school):
        raise NotAllowed(MAY_NOT_ACCEPT)
    try:
        with transaction.atomic():
            result = _accept(
                actor, school, application_id, class_group, term, reference, existing_student_id,
                frozenset(different_from), note,
            )
    except ValidationError as exc:
        raise AdmissionsError(" ".join(exc.messages))
    except (accounts.MembershipError, guardian_contacts.GuardianContactError, details.DetailsRefused,
            academics.AcademicsError) as exc:
        raise AdmissionsError(str(exc))
    if not result.already:
        _copy_photo(actor, school, result)
    return result


def _student_here(school, membership_id):
    return (
        Membership.objects.select_related("user", "school")
        .filter(pk=membership_id, school=school, role=Role.STUDENT)
        .first()
    )


def _accept(actor, school, application_id, class_group, term, reference, existing_id, different, note):
    application = locked(school, application_id)
    word = child_word(application)
    if application.student_membership_id is not None:
        membership = _student_here(school, application.student_membership_id)
        return Accepted(application, membership, created=False, already=True,
                        notes=[f"This applicant was accepted already. No second {word} was made."])
    if application.status != Status.OFFERED:
        raise WrongStatus("Make an offer before you accept this applicant.")
    if class_group.section != application.section:
        raise AdmissionsError(f"Choose a class in {LABELS[application.section]}, where the place was offered.")
    if not class_group.is_active:
        raise AdmissionsError(f"{class_group} is no longer taught. Choose another class.")

    bulk._lock_the_roll(school)
    notes = []
    if existing_id is not None:
        membership = _existing(actor, school, application, existing_id, notes)
        created = False
    else:
        unseen = [child for child in possible(school, application) if child.membership_id not in different]
        if unseen:
            raise PossibleDuplicates(possible(school, application), word)
        membership = _new_student(actor, school, application, reference)
        created = True

    _link_guardian(actor, school, membership, application)
    placed = academics.placement_of(membership.pk, term)
    if placed is None:
        placed = academics.place_student_as(actor, class_group, term, membership, by=actor)
    elif placed.class_group_id != class_group.pk:
        notes.append(f"They were already in {placed.class_group} for {term}, and stay there.")

    application.status = Status.ACCEPTED
    application.student_membership_id = membership.pk
    application.save()
    number = f", admission number {membership.reference}" if membership.reference else ""
    summary = (
        f"Accepted: added to the roll in {placed.class_group} for {term}{number}."
        if created
        else f"Accepted: linked to {_name(membership)}, already a {word} here, in {placed.class_group} for {term}."
    )
    write_event(actor, school, application, from_status=Status.OFFERED, summary=summary, note=note)
    log.record(
        actor, school, action="accepted", kind="applicant", item=application, item_name=_name(membership),
        summary=f"{application.reference}: {summary}", after={"student": membership.pk, "new": created},
    )
    return Accepted(application, membership, created=created, notes=notes)


def _name(membership) -> str:
    return membership.display_name or membership.user.full_name or membership.user.username


def _new_student(actor, school, application, reference):
    from accounts import admission_numbers

    reference = admission_numbers.clean(reference)
    username = bulk._generated_username(school, reference, bulk._handles_in_use(school, []))
    _, membership = accounts.admit_student_as(actor, school, application.child_name, username, reference=reference)
    details.record(
        membership.pk,
        sex=application.sex,
        date_of_birth=application.date_of_birth,
        state_of_origin=application.state_of_origin,
        lga_of_origin=application.lga_of_origin,
        name_as_on_birth_certificate=application.child_name,
        by=actor,
    )
    return membership


def _existing(actor, school, application, membership_id, notes):
    """The student already here. Blanks are filled; nothing already recorded is changed."""
    membership = _student_here(school, membership_id)
    if membership is None:
        raise AdmissionsError(f"That {child_word(application)} is not at this school.")
    if membership.status not in LIVE_STATUSES:
        membership = accounts.enroll_student_as(actor, membership.user, school, reference=membership.reference)
        notes.append(f"{_name(membership)} had left, and is on the roll again.")
    row = details.details_for([membership.pk]).get(membership.pk)

    def kept(name):
        return getattr(row, name, None) or ""

    details.record(
        membership.pk,
        learner_id=kept("learner_id"),
        sex=kept("sex") or application.sex,
        date_of_birth=kept("date_of_birth") or application.date_of_birth,
        state_of_origin=None if kept("state_of_origin") else application.state_of_origin,
        lga_of_origin=None if kept("lga_of_origin") or kept("state_of_origin") else application.lga_of_origin,
        name_as_on_birth_certificate=(
            None if kept("name_as_on_birth_certificate") else application.child_name
        ),
        by=actor,
    )
    notes.append(f"Details already recorded for this {child_word(application)} were not changed.")
    return membership


# -- the guardian ------------------------------------------------------------------


def _known_guardian(contact, name):
    """Somebody who already signs in with `contact`, or proved it is theirs. None if nobody.

    The account's own phone or email first, as `link_by_contact_as` looks. Then a
    verified contact, which may be on no account's columns: a mother whose email
    was added later. A handset two verified guardians share is the one whose name
    was typed, or nobody.
    """
    if not contact:
        return None
    accounts_ = list(User.objects.matching_identifier(contact)[:2])
    if len(accounts_) > 1:
        raise guardian_contacts.AmbiguousContact(
            "The parent's phone number or email matches more than one account. Ask Classnode for help."
        )
    if accounts_:
        return accounts_[0]
    verified = [account.user for account in guardian_contacts.resolve_guardians(contact).select_related("user")]
    if len(verified) > 1:
        from .duplicates import _same_name

        verified = [user for user in verified if _same_name(user.full_name, name)]
    return verified[0] if len(verified) == 1 else None


def _link_guardian(actor, school, student, application):
    """Link the parent by the existing rules (`guardian_contacts`), and never make one twice.

    By phone, then by email. What the page says about the link is the same
    whether the person was found or made: that a contact belongs to a parent at
    another school is not this school's to know (#135).
    """
    name, phone, email = application.guardian_name, application.guardian_phone, application.guardian_email
    guardian = _known_guardian(phone, name)
    contact = phone
    if guardian is None:
        guardian = _known_guardian(email, name)
        contact = email if guardian is not None else phone
    if guardian is None:
        link = guardian_contacts.link_by_contact_as(
            actor, student, name, phone, relationship=application.relationship
        )
        guardian = link.guardian
    else:
        accounts.link_guardian_as(
            actor, guardian, student, relationship=application.relationship,
            entered_name=name, entered_contact=contact,
        )
    # Each channel is recorded only where they have none of its kind, and never
    # one that is another account's own: changing a parent's contact is not this.
    account = guardian_contacts.guardian_account_for(guardian)
    for channel, value in ((ContactChannel.PHONE, phone), (ContactChannel.EMAIL, email)):
        if not value or account.live_contact(channel) is not None:
            continue
        if User.objects.matching_identifier(value).exclude(pk=guardian.pk).exists():
            continue
        guardian_contacts.record_contact_as(actor, guardian, channel, value)


# -- the photo ---------------------------------------------------------------------


def _copy_photo(actor, school, result):
    """The applicant's passport photo becomes the student's, if they have none.

    After the student is kept, and never a reason to lose them: a photo that
    cannot be copied is a sentence on the page.
    """
    from files import service

    slot = details.photo_slot(result.membership.pk)
    photo = service.current(stored_slot := stored_for(result.application, PHOTO))
    if photo is None:
        if service.status_of(stored_slot)["processing"]:
            result.notes.append("The passport photo is still being checked. Add it from the roll later.")
        return
    if service.latest(slot) is not None or details.photo_of(result.membership.pk):
        return
    try:
        details.set_photo_as(actor, school, result.membership, service.read(photo, "master.jpg"))
    except (details.DetailsRefused, FileNotFoundError, OSError):
        logger.exception("The photo of application %s could not be copied to the student.", result.application.pk)
        result.notes.append("The passport photo could not be copied. Add it from the roll.")


__all__ = ["Accepted", "PossibleDuplicates", "accept_as"]
