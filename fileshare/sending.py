"""Sending a share: who it goes to, worked out once and written down.

`send_as()` is the only way a share is made. In one transaction it asks who is sending
and to whom (`fileshare.access`), takes the sender's own checked uploads, and writes the
share, its files and **one row for every person on its list**. Nothing adds to that list
afterwards, so it is the answer to "who was this sent to" for good.

## Who is on the list

- **Staff**: active staff memberships here, now. Somebody invited who has not accepted
  cannot sign in, so they are not on it.
- **Parents**: the guardians linked to each child placed in the class this term, whose
  own parent access here is active. One who has been added and has not yet answered the
  school is not on it either; the sender is told how many children that leaves with
  nobody, because that is a list to print for.
- Never the sender.

A child is a pupil in nursery and primary and a student in secondary (`docs/sections.md`).
"""

from collections import Counter
from dataclasses import dataclass

from django.db import transaction

from academics.models import ClassPlacement
from accounts.models import LIVE_STATUSES, STAFF_ROLES, Guardianship, Membership, Role
from files import service, shared
from files.kinds import Kind
from files.models import State
from schools.sections import GROUPS, child_word, group_of

from . import access, emails, uploads
from .models import Audience, Share, ShareFile, ShareRecipient

MAX_FILES = 5
MAX_TITLE = 120
MAX_MESSAGE = 2000

#: The roles a share can be sent to, in the order the form lists them.
ROLE_WORDS = {
    Role.PRINCIPAL.value: "Principal",
    Role.VICE_PRINCIPAL_ACADEMIC.value: "Vice principals (academic)",
    Role.ADMIN.value: "Administrators",
    Role.TEACHER.value: "Teachers",
    Role.BURSAR.value: "Bursars",
}


class ShareRefused(Exception):
    """The share cannot be sent as asked. The sentence is for the sender."""


class NotAllowedToSend(ShareRefused):
    """This person may not send, or not to these people."""


@dataclass(frozen=True)
class Person:
    user_id: int
    name: str
    about: str


@dataclass(frozen=True)
class Sent:
    share: Share
    recipients: int
    #: The children with no parent who can sign in, in words ("2 pupils and 1 student"),
    #: and whether that is more than one. Empty for a staff share.
    children_without_a_parent: str = ""
    several_without: bool = False
    emails: int = 0
    without_email: int = 0
    #: Why no email went although one was asked for, or "".
    email_note: str = ""


def role_labels(roles) -> str:
    return ", ".join(Role(r).label for r in ROLE_WORDS if r in roles)


def staff_here(school) -> list:
    """`[Person]`: every active member of staff once, with their roles, by name."""
    rows = (
        Membership.objects.with_access()
        .filter(school=school, role__in=STAFF_ROLES, user__is_active=True)
        .select_related("user")
    )
    people = {}
    for row in rows:
        people.setdefault(row.user_id, (row.user.full_name or row.user.username, set()))[1].add(row.role)
    listed = [(Person(pk, name, role_labels(roles)), roles) for pk, (name, roles) in people.items()]
    return sorted(listed, key=lambda pair: (pair[0].name.lower(), pair[0].user_id))


def parents_of(school, class_ids, term):
    """`([Person], {section group: children with nobody})` for the children placed in these
    classes this term."""
    placed = {
        child: group_of(section)
        for child, section in ClassPlacement.objects.filter(class_group_id__in=class_ids, term=term).values_list(
            "student_membership_id", "class_group__section"
        )
    }
    children = {
        m.pk: m.user.full_name
        for m in Membership.objects.filter(
            pk__in=list(placed), school=school, role=Role.STUDENT, status__in=LIVE_STATUSES
        ).select_related("user")
    }
    links = list(
        Guardianship.objects.filter(student_id__in=children, student__school=school, guardian__is_active=True)
        .select_related("guardian")
    )
    can_sign_in = set(
        Membership.objects.with_access()
        .filter(school=school, role=Role.PARENT, user_id__in={link.guardian_id for link in links})
        .values_list("user_id", flat=True)
    )
    people, reached = {}, set()
    for link in links:
        if link.guardian_id not in can_sign_in:
            continue
        reached.add(link.student_id)
        name = link.guardian.full_name or link.guardian.username
        people.setdefault(link.guardian_id, (name, set()))[1].add(children[link.student_id])
    listed = [Person(pk, name, ", ".join(sorted(theirs))[:500]) for pk, (name, theirs) in people.items()]
    listed.sort(key=lambda person: (person.name.lower(), person.user_id))
    return listed, Counter(placed[child] for child in set(children) - reached)


def _in_words(names) -> str:
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + f" and {names[-1]}"


def _children_in_words(alone) -> str:
    """"2 pupils and 1 student", youngest first."""
    return _in_words(f"{alone[g]:,} {child_word(g, alone[g])}" for g in GROUPS if alone[g]) if alone else ""


def _the_list(actor, school, audience, classes, roles, staff):
    """`([Person], children with nobody, label, sent_to)` for what was asked, or a refusal."""
    if audience == Audience.PARENTS:
        allowed = {group.pk: group for group in access.classes_for(actor, school)}
        wanted = sorted(set(classes))
        if not wanted:
            raise ShareRefused("Choose at least one class.")
        if not set(wanted) <= set(allowed):
            raise (
                ShareRefused("One of those classes is not open any more. Choose again.")
                if access.may_send_to_anyone(actor, school)
                else NotAllowedToSend(access.NOT_YOUR_CLASS)
            )
        term = access.current_term()
        if term is None:
            raise ShareRefused("Your school has no current term, so nobody is in a class yet. Ask your administrator to set one.")
        people, alone = parents_of(school, wanted, term)
        names = [group.name for pk, group in allowed.items() if pk in wanted]
        return people, alone, f"Parents of {_in_words(names)}", wanted

    everybody = staff_here(school)
    if audience == Audience.ALL_STAFF:
        return [person for person, _ in everybody], None, "All staff", []
    if audience == Audience.ROLES:
        wanted = [r for r in ROLE_WORDS if r in set(roles)]
        if not wanted or set(roles) - set(ROLE_WORDS):
            raise ShareRefused("Choose at least one role.")
        chosen = [person for person, theirs in everybody if theirs & set(wanted)]
        return chosen, None, _in_words(ROLE_WORDS[r] for r in wanted), wanted
    if audience == Audience.STAFF:
        wanted = set(staff)
        chosen = [person for person, _ in everybody if person.user_id in wanted]
        if not wanted:
            raise ShareRefused("Choose at least one member of staff.")
        if len(chosen) != len(wanted):
            raise ShareRefused("Somebody you chose is not on your school's staff any more. Choose again.")
        label = chosen[0].name if len(chosen) == 1 else f"{len(chosen)} chosen staff"
        return chosen, None, label, []
    raise ShareRefused("Choose who to send it to.")


def _the_files(actor, files):
    """`[(StoredFile, name)]`, locked, in the order given. Only this person's own, ready and unsent."""
    if not 1 <= len(files) <= MAX_FILES:
        raise ShareRefused(f"A share has one to {MAX_FILES} files.")
    keys = [key for key, _ in files]
    if len(set(keys)) != len(keys):
        raise ShareRefused("The same file is in the list twice.")
    rows = {
        row.key: row
        for row in service.kept(Kind.SHARED_FILE).select_for_update().filter(key__in=keys, uploaded_by_id=actor.pk)
    }
    taken = set(ShareFile.objects.filter(file_key__in=keys).values_list("file_key", flat=True))
    chosen = []
    for key, name in files:
        row = rows.get(key)
        if row is None or key in taken:
            raise ShareRefused("One of those files is not here any more. Remove it and add it again.")
        if row.state == State.PENDING:
            raise ShareRefused("A file is still being checked. Wait a moment and send again.")
        if row.state != State.READY:
            raise ShareRefused(row.error or "One of those files could not be used. Remove it and send again.")
        chosen.append((row, name))
    return chosen


def _one_name_each(chosen):
    """The names files are saved under, with a number on a repeat: "Form (2).pdf"."""
    names, used = [], set()
    for row, name in chosen:
        kind = shared.type_of(row)
        safe = uploads.safe_name(name, kind)
        stem, n = safe[: -len(kind) - 1], 2
        while safe.lower() in used:
            safe, n = f"{stem} ({n}).{kind}", n + 1
        used.add(safe.lower())
        names.append((safe, kind))
    return names


def send_as(actor, school, *, title, audience, files, message="", classes=(), roles=(), staff=(), by_email=False) -> Sent:
    """Send one share. Raises `NotAllowedToSend` or `ShareRefused`, with nothing written."""
    if not access.may_send(actor, school):
        raise NotAllowedToSend(access.MAY_NOT_SEND)
    title = " ".join((title or "").split())
    message = (message or "").replace("\r\n", "\n").strip()
    if not title:
        raise ShareRefused("Give it a title, so people know what it is.")
    if len(title) > MAX_TITLE:
        raise ShareRefused(f"The title can be at most {MAX_TITLE} characters.")
    if len(message) > MAX_MESSAGE:
        raise ShareRefused(f"The message can be at most {MAX_MESSAGE:,} characters.")
    if "\x00" in title + message:
        raise ShareRefused("The title or message has a character that cannot be kept.")

    with transaction.atomic():
        people, alone, label, sent_to = _the_list(actor, school, audience, classes, roles, staff)
        people = [person for person in people if person.user_id != actor.pk]
        if not people:
            raise ShareRefused(
                "No parent in that class can sign in to Classnode yet, so nobody would get this."
                if audience == Audience.PARENTS
                else "There is nobody else to send this to."
            )
        chosen = _the_files(actor, files)
        share = Share.objects.create(
            title=title,
            message=message,
            audience=audience,
            audience_label=label if len(label) <= 300 else f"Parents of {len(sent_to)} classes",
            sent_to=list(sent_to),
            by_email=bool(by_email),
            sender_id=actor.pk,
            sender_name=actor.full_name or actor.username,
        )
        ShareFile.objects.bulk_create(
            ShareFile(share=share, position=at, name=name, file_key=row.key, file_type=kind, bytes=row.bytes)
            for at, ((row, _), (name, kind)) in enumerate(zip(chosen, _one_name_each(chosen)), start=1)
        )
        ShareRecipient.objects.bulk_create(
            ShareRecipient(share=share, user_id=p.user_id, name=p.name, about=p.about) for p in people
        )
        going, without, note = emails.first_emails(share, school) if by_email else (0, 0, "")
    return Sent(
        share, len(people), _children_in_words(alone), bool(alone) and sum(alone.values()) > 1, going, without, note
    )


__all__ = [
    "MAX_FILES",
    "MAX_MESSAGE",
    "MAX_TITLE",
    "NotAllowedToSend",
    "Person",
    "ROLE_WORDS",
    "Sent",
    "ShareRefused",
    "parents_of",
    "role_labels",
    "send_as",
    "staff_here",
]
