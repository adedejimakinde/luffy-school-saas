"""HTTP for admitting a child and putting them in a class.

Two acts, and they are deliberately not one route.

**Admission writes shared tables.** A `User` is the platform's, not a school's —
a child transferring next year keeps the same login — and a STUDENT
`Membership` is the row that ties them to this school. Both live in the public
schema.

**Placement writes a tenant table.** `ClassPlacement` is per schema and per
term, and a child enrolled in August who joins a class in September is the
ordinary case rather than an unfinished one.

## Two authorities, and they are not the same set

`enroll_student_as()` goes through `_require_grant_authority()` —
`MEMBERSHIP_GRANTING_ROLES`, which is **ADMIN alone**. A principal is
deliberately absent: handing out memberships is the office's act, and
`accounts/models.py` says to add principals there if that ever changes rather
than widening it here.

`place_student_as()` goes through `PLACEMENT_ROLES`, which is **principal and
admin**. So a principal may move a child between classes and may not admit one,
and this module must not flatten that into a single "is the office" check. Each
route asks the question its own service asks.

## The handle is the school's

`User.username` is globally unique and school-issued — "STM/2026/0042" is the
model's own example. This does not generate one: a scheme the school did not
choose is one it has to live with on every register and every card.

A handle already in use is refused **without saying where**. It is unique
across the platform, so "taken" would otherwise tell a St Mary's administrator
that somebody at Grace holds it — and which children exist at another school is
not theirs to learn from a form.
"""

from typing import List, Optional

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from ninja import Router, Schema

from academics import details, national
from academics import services as academics
from academics.models import ClassGroup, ClassPlacement, Term
from academics.sections import view_for
from accounts import bulk, guardian_contacts
from accounts import services as accounts_services
from accounts.models import (
    LIVE_STATUSES,
    ContactChannel,
    GuardianAccount,
    GuardianContact,
    Guardianship,
    Membership,
    Relationship,
    Role,
    User,
)
from accounts.session import session_auth
from messaging import codes as message_codes
from results.look import LookRefused

router = Router(auth=session_auth)


class MessageOut(Schema):
    detail: str


class EnrolledChildOut(Schema):
    """One child on the roll, and where they sit this term.

    `class_group_id` is null for a child admitted and not yet placed — a real
    state, and a different one from "placed in a group that no longer exists".
    """

    student_membership_id: int
    student: str
    username: str
    reference: str
    class_group_id: Optional[int] = None
    class_group: Optional[str] = None
    #: The state's learner's ID, blank where the office has recorded none.
    learner_id: str = ""


class ClassChoiceOut(Schema):
    class_group_id: int
    name: str
    #: The school's own order (`ClassGroup.level`): the picker groups a long
    #: list of classes by it.
    level: int = 0


class RollOut(Schema):
    """The roll, and the classes a child can be put in.

    `classes` is here rather than fetched from `/api/academics/setup/` because
    this screen already reads `ClassGroup` for the names on each row — serving
    it costs nothing more, and a second round trip to another router would
    couple this page to a route with its own, *narrower* authority.

    Only groups still taught are offered. An inactive group is kept because old
    placements name it, and putting a new child into one would be recording
    something the school has said it no longer does.
    """

    term_id: Optional[int]
    term: Optional[str]
    children: List[EnrolledChildOut]
    classes: List[ClassChoiceOut]
    may_admit: bool
    may_place: bool
    #: The principal: the page offers "Has left" only then (G-16).
    may_take_off: bool = False


class AdmitIn(Schema):
    full_name: str
    username: str
    reference: str = ""
    #: Optional: place them as they are admitted. Absent means admitted and
    #: unplaced, which is what August looks like at most schools.
    class_group_id: Optional[int] = None


class PlaceIn(Schema):
    class_group_id: int


class BulkIn(Schema):
    """The file's text, not a multipart upload.

    The page reads the file with `FileReader` and posts its contents, which
    keeps every request on this platform JSON and behind ninja's own CSRF
    check. A multipart route would be the one exception to that, for no gain
    on a file an office pastes or picks.
    """

    csv: str


def _school_of(request):
    school = getattr(request, "school", None)
    if school is None:
        raise Http404("No roll on this host.")
    return school


#: One sentence for each refusal, so "may you?" and "does that child exist?"
#: cannot be told apart by their wording.
_MAY_NOT_ADMIT = (
    "Children are admitted by an administrator of the school."
)
_MAY_NOT_PLACE = (
    "Children are put in classes by a principal or an administrator of the school."
)
_MAY_NOT_LINK = "Guardians are linked by an administrator of the school."
_NO_SUCH_CHILD = "There is no such child on this school's roll."
_NO_SUCH_LINK = "That guardian is not linked to this child."


def _first(exc) -> str:
    """One sentence out of a `ValidationError`, which carries a list.

    The first is the one about the field the caller got wrong; joining them all
    would put a paragraph in a toast. `academics/api.py._first_message()` makes
    the same choice for the same reason.
    """
    messages = getattr(exc, "messages", None) or [str(exc)]
    return messages[0]


def _current_term():
    return Term.objects.filter(is_current=True).first()


def _refuse_outsiders(request, school):
    """Authority **before either read** — the oracle rule this codebase keeps.

    Admitted on the *wider* of the two sets, because looking at the roll is
    neither admitting nor placing. What each write needs is asked again by its
    own route, against its own service's set, so a principal sees the roll and
    is refused an admission.
    """
    if not (
        accounts_services.can_grant_memberships(request.user, school)
        or academics.can_place_students(request.user, school)
    ):
        return 403, MessageOut(detail=_MAY_NOT_PLACE)
    return None


def _refuse_all_but_roll_readers(request, school):
    """The office, and the school's EMIS officer, who reads the roll and a child's
    details to keep their national numbers (`docs/national-ca.md`). Asked by the
    reads alone: every write here asks its own service's question again."""
    if national.is_emis_officer(request.user, school):
        return None
    return _refuse_outsiders(request, school)


@router.get("/roll/", response={200: RollOut, 403: MessageOut})
def roll(request):
    """Every child enrolled here, and where they sit this term.

    Three queries, and **not one per child**: the memberships, this term's
    placements, and the groups those name. A screen that read a child's
    placement per row would be a query per row on the one page an office
    refreshes while admitting a class.

    Children with no placement are listed too. A child admitted in August and
    placed in September is the ordinary case, and a roll that hid them would
    make the office think the admission had failed.
    """
    school = _school_of(request)
    refused = _refuse_all_but_roll_readers(request, school)
    if refused is not None:
        return refused

    term = _current_term()
    memberships = list(
        Membership.objects.filter(school=school, role=Role.STUDENT)
        .live()
        .select_related("user")
    )
    groups = list(ClassGroup.objects.all())
    group_names = {g.pk: g.name for g in groups}
    placements = {}
    if term is not None:
        placements = dict(
            ClassPlacement.objects.filter(term=term).values_list(
                "student_membership_id", "class_group_id"
            )
        )

    hidden = {g.pk for g in groups if g.hidden_by_section}
    if hidden:
        # A section that is switched off keeps its pupils and shows none of them.
        memberships = [m for m in memberships if placements.get(m.pk) not in hidden]
    view = view_for(request)
    if not view.plain:
        # The classes they are looking at, and children with no class yet, who need one.
        shown = {g.pk for g in view.classes(ClassGroup.objects.all())}
        memberships = [m for m in memberships if placements.get(m.pk) is None or placements[m.pk] in shown]
        groups = [g for g in groups if g.pk in shown]
    recorded = details.details_for(m.pk for m in memberships)
    children = [
        EnrolledChildOut(
            student_membership_id=m.pk,
            student=m.display_name or m.user.full_name or m.user.username,
            username=m.user.username,
            reference=m.reference,
            class_group_id=placements.get(m.pk),
            class_group=group_names.get(placements.get(m.pk)),
            learner_id=recorded[m.pk].learner_id if m.pk in recorded else "",
        )
        for m in sorted(
            memberships,
            key=lambda m: (m.display_name or m.user.full_name or m.user.username),
        )
    ]
    return RollOut(
        term_id=term.pk if term else None,
        term=str(term) if term else None,
        children=children,
        classes=[
            ClassChoiceOut(class_group_id=g.pk, name=g.name, level=g.level)
            for g in groups
            if g.is_active
        ],
        may_admit=accounts_services.can_grant_memberships(request.user, school),
        may_place=academics.can_place_students(request.user, school),
        may_take_off=_may_take_off(request.user, school),
    )


def _may_take_off(user, school) -> bool:
    from academics import leaving

    return leaving.may_take_off_the_roll(user, school)


@router.post("/roll/", response={201: EnrolledChildOut, 403: MessageOut, 409: MessageOut, 422: MessageOut})
def admit(request, payload: AdmitIn):
    """Create a child's login and enrol them. Optionally place them too.

    **One transaction over all of it.** Admission is two writes to two shared
    tables, and placement is a third to a tenant one; a failure part-way
    through would leave an account belonging to no school, or a child enrolled
    into a class the request had already been refused. Either the child is
    admitted and placed as asked, or nothing happened.

    **409 for a handle already in use, and it does not say where.** The
    username is unique across the platform, so naming the school that holds it
    would tell an administrator at St Mary's which children exist at Grace.
    """
    school = _school_of(request)
    if not accounts_services.can_grant_memberships(request.user, school):
        return 403, MessageOut(detail=_MAY_NOT_ADMIT)

    term = _current_term()
    if payload.class_group_id is not None:
        if term is None:
            return 422, MessageOut(
                detail="No term is open, so there is no class to place a child in."
            )
        if not academics.can_place_students(request.user, school):
            return 403, MessageOut(detail=_MAY_NOT_PLACE)

    try:
        with transaction.atomic():
            user, membership = accounts_services.admit_student_as(
                request.user,
                school,
                payload.full_name,
                payload.username,
                reference=payload.reference,
            )
            group = None
            if payload.class_group_id is not None:
                group = get_object_or_404(ClassGroup, pk=payload.class_group_id)
                academics.place_student_as(
                    request.user, group, term, membership, by=request.user
                )
    except accounts_services.AdmissionNumberTaken as exc:
        # Another child here holds the number (G-14). Named: it is this
        # school's own roll, read by its own administrator.
        return 409, MessageOut(detail=str(exc))
    except ValidationError as exc:
        # `User.save()` checks the handle and raises this; the unique index
        # below is the backstop for the race two admissions can lose. Both are
        # a 409, and **the message is the model's own** — "already in use by
        # another account" names no school, which is the property that matters
        # here and one a sentence written at this layer could quietly lose.
        return 409, MessageOut(detail=_first(exc))
    except IntegrityError:
        # The same refusal arriving from Postgres, for the pair of admissions
        # that both passed the check above. Deliberately not a
        # lookup-then-create, which is a race with a check in front of it.
        return 409, MessageOut(
            detail=f"The handle {payload.username!r} is already in use."
        )
    except accounts_services.NotPermitted:
        return 403, MessageOut(detail=_MAY_NOT_ADMIT)
    except academics.NotAllowedToPlace:
        return 403, MessageOut(detail=_MAY_NOT_PLACE)
    except academics.AcademicsError as exc:
        return 422, MessageOut(detail=str(exc))
    except accounts_services.MembershipError as exc:
        return 422, MessageOut(detail=str(exc))

    return 201, EnrolledChildOut(
        student_membership_id=membership.pk,
        student=membership.display_name or user.full_name or user.username,
        username=user.username,
        reference=membership.reference,
        class_group_id=group.pk if group else None,
        class_group=group.name if group else None,
    )


@router.put(
    "/roll/{int:student_membership_id}/class/",
    response={200: EnrolledChildOut, 403: MessageOut, 422: MessageOut},
)
def place(request, student_membership_id: int, payload: PlaceIn):
    """Put a child in a class, or move them to another one.

    **Placing and moving are one route and two services.** `place_student()`
    refuses a child already placed this term — including into the very group
    they are in, because two administrators both believing they made the
    placement is a real disagreement — and `move_student()` is the one that
    expects an existing row. Which is which is a fact about the child, not
    about the caller's intent, so this asks `placement_of()` rather than making
    the screen declare it.
    """
    school = _school_of(request)
    if not academics.can_place_students(request.user, school):
        return 403, MessageOut(detail=_MAY_NOT_PLACE)

    term = _current_term()
    if term is None:
        return 422, MessageOut(detail="No term is open, so there is no class to join.")

    membership = get_object_or_404(
        Membership, pk=student_membership_id, school=school, role=Role.STUDENT
    )
    group = get_object_or_404(ClassGroup, pk=payload.class_group_id)

    try:
        if academics.placement_of(membership.pk, term) is None:
            academics.place_student_as(request.user, group, term, membership, by=request.user)
        else:
            academics.move_student_as(request.user, group, term, membership, by=request.user)
    except academics.NotAllowedToPlace:
        return 403, MessageOut(detail=_MAY_NOT_PLACE)
    except academics.AcademicsError as exc:
        return 422, MessageOut(detail=str(exc))

    return 200, EnrolledChildOut(
        student_membership_id=membership.pk,
        student=membership.display_name or membership.user.full_name or membership.user.username,
        username=membership.user.username,
        reference=membership.reference,
        class_group_id=group.pk,
        class_group=group.name,
    )


class AdmissionNumberIn(Schema):
    #: Blank takes the number away.
    reference: str = ""


@router.put(
    "/roll/{int:student_membership_id}/admission-number/",
    response={200: EnrolledChildOut, 403: MessageOut, 404: MessageOut, 409: MessageOut},
)
def set_admission_number(request, student_membership_id: int, payload: AdmissionNumberIn):
    """Change a child's admission number, or take it away. Audit finding G-14.

    The administrator's act, as admitting is: the number is part of the
    membership. **409 when another child at this school holds it**, compared
    without case and whatever that child's status, in a sentence naming them;
    the database's index refuses the same pair if two edits race.

    Authority before the child is looked up, and the child is looked up with
    `school=`: an id from another school is the same 404 as no child at all.
    """
    school = _school_of(request)
    if not accounts_services.can_grant_memberships(request.user, school):
        return 403, MessageOut(detail=_MAY_NOT_ADMIT)
    child = (
        Membership.objects.select_related("user")
        .filter(pk=student_membership_id, school=school, role=Role.STUDENT)
        .first()
    )
    if child is None:
        return 404, MessageOut(detail=_NO_SUCH_CHILD)
    try:
        accounts_services.set_admission_number_as(request.user, child, payload.reference)
    except accounts_services.AdmissionNumberTaken as exc:
        return 409, MessageOut(detail=str(exc))
    except accounts_services.NotPermitted:
        return 403, MessageOut(detail=_MAY_NOT_ADMIT)
    term = _current_term()
    placement = academics.placement_of(child.pk, term) if term else None
    return 200, EnrolledChildOut(
        student_membership_id=child.pk,
        student=child.display_name or child.user.full_name or child.user.username,
        username=child.user.username,
        reference=child.reference,
        class_group_id=placement.class_group_id if placement else None,
        class_group=placement.class_group.name if placement else None,
    )


class LeaveIn(Schema):
    reason: str
    #: ISO date; absent is today.
    left_on: Optional[str] = None


class DepartureOut(Schema):
    student_membership_id: int
    student: str
    left_on: str
    reason: str
    decided_by: str
    #: Each class and term they were taken out of, as it was named then.
    classes_left: str
    recorded_at: str


def _departure_out(row) -> DepartureOut:
    decided = User.objects.filter(pk=row.decided_by_id).values_list("full_name", flat=True).first()
    return DepartureOut(
        student_membership_id=row.student_membership_id,
        student=row.student_name,
        left_on=row.left_on.isoformat(),
        reason=row.reason,
        decided_by=decided or "",
        classes_left=row.classes_left,
        recorded_at=row.created_at.isoformat(),
    )


_MAY_NOT_TAKE_OFF = "A child is taken off the roll by the principal of the school."


@router.post(
    "/roll/{int:student_membership_id}/leave/",
    response={200: DepartureOut, 403: MessageOut, 404: MessageOut, 422: MessageOut},
)
def leave(request, student_membership_id: int, payload: LeaveIn):
    """Take a child off the roll mid-session, on the principal's decision. G-16.

    `academics.leaving.take_off_the_roll_as()` is the contract: the reason is
    required, the child comes out of every class of a term they had not
    finished (unless its card went home), their enrolment ends, their family
    keeps reading what went home, and a `Departure` row records it all. Refused,
    with nothing written, while a class they would leave has results with a
    signatory.

    Authority before the child is looked up, and the child with `school=`: an
    id from another school is the same 404 as no child at all.
    """
    from academics import leaving

    school = _school_of(request)
    if not leaving.may_take_off_the_roll(request.user, school):
        return 403, MessageOut(detail=_MAY_NOT_TAKE_OFF)
    child = (
        Membership.objects.select_related("user", "school")
        .filter(pk=student_membership_id, school=school, role=Role.STUDENT)
        .first()
    )
    if child is None:
        return 404, MessageOut(detail=_NO_SUCH_CHILD)
    try:
        departure = leaving.take_off_the_roll_as(
            request.user, child, reason=payload.reason, left_on=payload.left_on
        )
    except leaving.NotThePrincipal:
        return 403, MessageOut(detail=_MAY_NOT_TAKE_OFF)
    except academics.AcademicsError as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, _departure_out(departure)


@router.get("/roll/departures/", response={200: List[DepartureOut], 403: MessageOut})
def departures(request):
    """Every child taken off the roll here, newest first: the record of G-16's act.

    For whoever may see the roll (`_refuse_outsiders()`). One school's schema, so
    another school's departures are not in the table this reads.
    """
    from academics.models import Departure

    school = _school_of(request)
    refused = _refuse_outsiders(request, school)
    if refused is not None:
        return refused
    return 200, [_departure_out(row) for row in Departure.objects.all()[:200]]


# ---------------------------------------------------------------------------
# Admitting a class from a spreadsheet.
# ---------------------------------------------------------------------------


class RowProblemOut(Schema):
    """One thing wrong with one row, and where to find it.

    `line` is the line in **their file** — the header is 1, so the first child
    is 2. "Row 14" is something an office can find; "the third error" is not.
    """

    line: int
    column: str
    detail: str


class GuardianLinkOut(Schema):
    """One child linked to one guardian, by the line that asked for it.

    `guardian_contact` is the contact **as it was read** — `+2348031234567`
    for a row that said `0803 123 4567` — so an office can see a misread
    number rather than discover it when the code never arrives.

    `status` is `"pending verification"` for every new link, and `"live"` only
    for a guardian this school has already confirmed (#135): a guardian
    verified at another school waits here like anybody new, so the report
    says nothing about who is verified elsewhere.
    """

    line: int
    guardian_contact: str
    status: str


class NoEmailOut(Schema):
    """A child whose guardian has no email at this school, by the line that made them.

    Absence alerts and payment receipts are email only, so this is who will not get them.
    """

    line: int
    full_name: str
    class_group: str
    reference: str
    guardian_name: str
    guardian_contact: str
    why: str


class BulkReportOut(Schema):
    """What a file did, or what is wrong with it.

    `admitted` is 0 whenever `problems` is non-empty, and that is the whole
    contract: **a file half-applies or it does not apply.** An office cannot
    tell which children landed without reading the roll against the
    spreadsheet by hand.

    `generated` is `line -> handle` for every child whose school left the
    column blank. Reported because a child cannot be handed a login nobody
    wrote down.

    `guardian_links` is every link made, by line, with its status. D9:
    a link is INVITED until the guardian answers this school, so an import that
    said nothing would leave the office believing it had finished.
    `guardians_pending` counts the ones that are not live.
    """

    #: Children admitted: the file's `new` rows (G-15).
    admitted: int
    #: Children already on the roll that the file filled something in for.
    updated: int = 0
    #: Children already on the roll with nothing to fill: a file sent twice.
    skipped: int = 0
    problems: List[RowProblemOut]
    generated: dict
    guardian_links: List[GuardianLinkOut]
    guardians_pending: int
    #: Children who will get no alert or receipt, for want of a guardian email (`NoEmail`).
    no_email: List[NoEmailOut] = []


def _may_import(request, school):
    """Both authorities, asked **before the file is read** (the oracle rule).

    A bulk import places every child, so it needs both, and an administrator
    holds both. The preview and the template ask the same question, because
    what they show is this school's classes and what its roll would become.
    """
    if not accounts_services.can_grant_memberships(request.user, school):
        return 403, MessageOut(detail=_MAY_NOT_ADMIT)
    if not academics.can_place_students(request.user, school):
        return 403, MessageOut(detail=_MAY_NOT_PLACE)
    return None


def _report_out(report) -> BulkReportOut:
    return BulkReportOut(
        admitted=report.count(bulk.NEW) if report.ok else 0,
        updated=report.count(bulk.UPDATED) if report.ok else 0,
        skipped=report.count(bulk.SKIPPED) if report.ok else 0,
        problems=[
            RowProblemOut(line=p.line, column=p.column, detail=p.detail)
            for p in report.problems
        ],
        generated={str(line): handle for line, handle in report.generated.items()},
        guardian_links=[
            GuardianLinkOut(
                line=link.line, guardian_contact=link.guardian_contact, status=link.status
            )
            for link in report.guardian_links
        ],
        guardians_pending=sum(
            1 for link in report.guardian_links if link.status == guardian_contacts.PENDING
        ),
        no_email=[
            NoEmailOut(
                line=n.line, full_name=n.full_name, class_group=n.class_group,
                reference=n.reference, guardian_name=n.guardian_name,
                guardian_contact=n.guardian_contact, why=n.why,
            )
            for n in report.no_email
        ],
    )


def _admit(request, school, source):
    try:
        report = bulk.admit(request.user, school, _current_term(), source)
    except bulk.BulkError as exc:
        return 422, MessageOut(detail=str(exc))
    except accounts_services.AdmissionNumberTaken as exc:
        # A number claimed between the check and the write. Nothing was
        # written: `admit()` holds the whole file in one transaction.
        return 422, MessageOut(detail=str(exc))
    except ValidationError as exc:
        return 422, MessageOut(detail=_first(exc))
    except guardian_contacts.GuardianContactError as exc:
        # A contact two accounts answer to, found at write time. Nothing was
        # written: `admit()` holds the whole file in one transaction.
        return 422, MessageOut(detail=str(exc))
    except details.DetailsRefused as exc:
        # A learner's ID claimed by another child between the check and the
        # write. Nothing was written, for the same reason.
        return 422, MessageOut(detail=str(exc))
    except academics.ResultsInTheChain as exc:
        # A class in the file has results submitted, checked or approved
        # (audit finding F-01). Nothing was written: one transaction.
        return 422, MessageOut(detail=str(exc))
    return 200, _report_out(report)


@router.post(
    "/roll/import/",
    response={200: BulkReportOut, 403: MessageOut, 422: MessageOut},
)
def bulk_admit(request, payload: BulkIn):
    """Admit a whole class from a CSV, or none of it.

    A 200 carrying `problems` is the ordinary refusal — the file was read, every
    row was judged, and nothing was written. It is not a 422, because the
    request was well formed and the *file* is what disagrees; the body is the
    answer rather than the error.

    A 422 is for a file that cannot be read as a file at all: no header, a
    missing required column, or no current term to place anybody in.
    """
    school = _school_of(request)
    refused = _may_import(request, school)
    if refused:
        return refused
    return _admit(request, school, payload.csv)


# -- the same, from a file: an Excel workbook or a CSV -----------------------
#
# Multipart, as the crest upload is: a workbook is binary, and base64 inside
# JSON would be a third larger on a metered connection for nothing. The CSRF
# check is ninja's own either way, because both routes sit behind
# `session_auth`.


class ImportDoorOut(Schema):
    """What the upload page needs before a file is chosen.

    `term` is null when no term is open, and then nothing can be imported:
    there is no class to place anybody in. `classes` are the names the file's
    class column must use, the same list the template's drop-down offers.
    """

    term: Optional[str]
    classes: List[str]


class PreviewRowOut(Schema):
    """One row of the file as it was read, and what is wrong with it."""

    line: int
    full_name: str
    class_group: str
    reference: str
    username: str
    guardian_name: str
    guardian_contact: str
    learner_id: str = ""
    sex: str = ""
    date_of_birth: str = ""
    state_of_origin: str = ""
    lga_of_origin: str = ""
    name_as_on_birth_certificate: str = ""
    problems: List[RowProblemOut]
    #: "new", "updated" or "skipped" for a row that passed; "" for one with problems.
    outcome: str = ""
    #: The child already on the roll this row is, for "updated" and "skipped".
    matched: str = ""
    #: What an "updated" row will fill in, in words.
    fills: List[str] = []
    #: What the row says that the roll says otherwise, kept as the roll has it.
    notes: List[str] = []


class PreviewOut(Schema):
    """`check()`'s verdict on every row. **Nothing has been written.**

    `admissible` is the whole file's verdict: true only when no row has a
    problem, because the file is admitted whole or not at all. `new`,
    `updated` and `skipped` count what the import would do with the rows that
    passed (G-15), so the office sees a file already in before it is sent again.
    """

    rows: List[PreviewRowOut]
    problem_rows: int
    admissible: bool
    new: int = 0
    updated: int = 0
    skipped: int = 0


def _upload(request):
    """The chosen file's bytes, or the sentence saying why there are none."""
    upload = request.FILES.get("file")
    if upload is None:
        return None, MessageOut(detail="Choose an Excel workbook (.xlsx) or a CSV file.")
    if upload.size > bulk.MAX_FILE_BYTES:
        return None, MessageOut(
            detail="That file is over 2 MB. A roll is far smaller: save only the students and try again."
        )
    return upload.read(), None


def _active_class_names():
    return list(
        ClassGroup.objects.filter(is_active=True).order_by("name").values_list("name", flat=True)
    )


@router.get("/roll/import/door/", response={200: ImportDoorOut, 403: MessageOut})
def import_door(request):
    school = _school_of(request)
    refused = _may_import(request, school)
    if refused:
        return refused
    term = _current_term()
    return 200, ImportDoorOut(term=str(term) if term else None, classes=_active_class_names())


@router.post(
    "/roll/import/check/",
    response={200: PreviewOut, 403: MessageOut, 422: MessageOut},
)
def import_check(request):
    """Read a file and judge every row. **Writes nothing.**

    The same `check()` the import runs first, so a file this passes is a file
    the import will take, unless the roll changes in between, and then the
    import says so row by row, as this does.
    """
    school = _school_of(request)
    refused = _may_import(request, school)
    if refused:
        return refused
    if _current_term() is None:
        return 422, MessageOut(
            detail="No term is open, so there is no class to place anybody in. "
            "Set the current term before importing a roll."
        )
    raw, problem = _upload(request)
    if problem:
        return 422, problem
    try:
        report = bulk.check(school, bulk.read_upload(raw), _current_term())
    except bulk.BulkError as exc:
        return 422, MessageOut(detail=str(exc))

    by_line = {}
    for p in report.problems:
        by_line.setdefault(p.line, []).append(
            RowProblemOut(line=p.line, column=p.column, detail=p.detail)
        )
    planned = {p.line: p for p in report.planned}
    rows = []
    for row in report.rows:
        plan = planned.get(row.line)
        rows.append(
            PreviewRowOut(
                line=row.line,
                problems=by_line.get(row.line, []),
                outcome=plan.outcome if plan else "",
                matched=bulk._name_of(plan.existing) if plan and plan.existing else "",
                fills=plan.fills if plan else [],
                notes=plan.notes if plan else [],
                **row.values,
            )
        )
    return 200, PreviewOut(
        rows=rows,
        problem_rows=len(by_line),
        admissible=report.ok,
        new=report.count(bulk.NEW),
        updated=report.count(bulk.UPDATED),
        skipped=report.count(bulk.SKIPPED),
    )


@router.post(
    "/roll/import/file/",
    response={200: BulkReportOut, 403: MessageOut, 422: MessageOut},
)
def import_file(request):
    """Admit a whole file, workbook or CSV, or none of it. As `bulk_admit()`."""
    school = _school_of(request)
    refused = _may_import(request, school)
    if refused:
        return refused
    raw, problem = _upload(request)
    if problem:
        return 422, problem
    try:
        source = bulk.read_upload(raw)
    except bulk.BulkError as exc:
        return 422, MessageOut(detail=str(exc))
    return _admit(request, school, source)


@router.get("/roll/import/template/", response={403: MessageOut})
def import_template(request):
    """The workbook to fill in, with **this school's** classes in its drop-down."""
    school = _school_of(request)
    refused = _may_import(request, school)
    if refused:
        return refused
    response = HttpResponse(
        bulk.template_workbook(_active_class_names()),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = 'attachment; filename="students-template.xlsx"'
    response["Cache-Control"] = "private, no-store"
    return response


# ---------------------------------------------------------------------------
# A child's guardians: who they are here, and whether they can see the child.
# ---------------------------------------------------------------------------


class GuardianOut(Schema):
    """One guardian of one child, **as this school is entitled to see them**.

    `name` and `contact` are what this school typed when it made the link
    (`Guardianship.entered_name`). A contact can resolve to a guardian who is
    somebody else's parent, and until they have answered *this* school their
    stored name and channel are not this school's to read — the same rule
    `InvitationOut` keeps. Once they are live here, a link with nothing typed
    on it falls back to the name they hold.

    `status` is the link as the office reads it: `pending verification` until
    the guardian answers this school, then `live` — or `suspended`, which is a
    school's decision that no code reverses.

    `channel` is said only once they are live here: `verified`, or `dormant`
    after D9's 180 quiet days. Before that it is `not verified here` whatever
    their channel is elsewhere, because "verified" on a screen would tell an
    office that a number belongs to a parent at another school.
    """

    link_id: int
    name: str
    contact: str
    relationship: str
    status: str
    channel: str
    #: The channels this school may see, each with what it can do about them.
    #: Before the guardian is live here that is only what this school typed
    #: (#135); once live, each channel they hold, an email and a phone at most
    #: (#111).
    channels: List["ChannelOut"] = []


class ChannelOut(Schema):
    """One channel on the panel, and whether this school can send it a code.

    `state` is in the office's words and follows `GuardianOut.channel`'s rule:
    `not verified here` until the guardian is live here, whatever the channel is
    elsewhere. `last_message` is what happened to the last code **this school**
    sent it, from `messaging.codes.last_message()`, or empty.
    """

    channel_type: str
    value: str
    state: str
    last_message: str = ""
    may_send: bool = False


GuardianOut.model_rebuild()


class GuardiansOut(Schema):
    student_membership_id: int
    student: str
    guardians: List[GuardianOut]
    #: ADMIN alone links and unlinks; a principal reads the panel.
    may_link: bool
    relationships: List[str]


class LinkIn(Schema):
    full_name: str
    contact: str
    relationship: str = Relationship.GUARDIAN


class SendCodeIn(Schema):
    #: Which of a live guardian's channels. Ignored before they are live here,
    #: when the only channel this school may address is the one it typed.
    channel_type: Optional[str] = None


class ContactIn(Schema):
    contact: str


def _child_here(school, student_membership_id):
    """A child on this school's roll, or None.

    **`school=` is the whole of the isolation here.** `Membership` is a shared
    table, so no tenant schema stands behind this filter: without it, an
    administrator at Grace could address a St Mary's child by id and read — or
    link — their guardians.
    """
    return (
        Membership.objects.select_related("user")
        .filter(
            pk=student_membership_id,
            school=school,
            role=Role.STUDENT,
            status__in=LIVE_STATUSES,
        )
        .first()
    )


def _typed_contact(link):
    """The guardian's unrevoked channel whose value is what this school typed, or None."""
    if not link.entered_contact:
        return None
    return (
        GuardianContact.objects.filter(
            guardian__user=link.guardian,
            value=link.entered_contact,
            revoked_at__isnull=True,
        )
        .order_by("created_at", "id")
        .first()
    )


def _channels_out(link, school, live):
    """`ChannelOut` rows for this link, as this school may see them."""
    if not live:
        typed = _typed_contact(link)
        if typed is None:
            return []
        return [
            ChannelOut(
                channel_type=typed.channel_type,
                value=link.entered_contact,
                state="not verified here",
                last_message=message_codes.last_message(typed, school.pk),
                may_send=True,
            )
        ]
    account = GuardianAccount.objects.filter(user=link.guardian).first()
    rows = []
    for contact in account.live_contacts() if account is not None else []:
        dormant = contact.verified_at is not None and guardian_contacts.is_dormant(contact)
        if dormant:
            state = "dormant"
        elif contact.verified_at is not None:
            state = "verified"
        else:
            state = "not verified"
        rows.append(
            ChannelOut(
                channel_type=contact.channel_type,
                value=contact.value,
                state=state,
                last_message=message_codes.last_message(contact, school.pk),
                # A live, current channel needs nothing from the school: the
                # guardian asks for their own sign-in code.
                may_send=state != "verified",
            )
        )
    return rows


def _guardian_out(link, school) -> GuardianOut:
    status = guardian_contacts.link_status_at(link.guardian, school)
    live = status == guardian_contacts.LIVE
    channels = _channels_out(link, school, live)
    if not live:
        name, contact = link.entered_name, link.entered_contact
        channel = "not verified here" if contact else "no contact recorded here"
    else:
        name = link.entered_name or link.guardian.full_name
        # A read, not `guardian_account_for()`: that one creates the account,
        # and a GET that writes a row is a GET nobody can reason about.
        first = channels[0] if channels else None
        contact = link.entered_contact or (first.value if first else "")
        channel = first.state if first else "no contact recorded"
    return GuardianOut(
        link_id=link.pk,
        name=name,
        contact=contact,
        relationship=link.relationship,
        status=status,
        channel=channel,
        channels=channels,
    )


def _guardians_of(child, school, may_link) -> GuardiansOut:
    links = Guardianship.objects.filter(student=child).select_related("guardian").order_by("pk")
    return GuardiansOut(
        student_membership_id=child.pk,
        student=child.display_name or child.user.full_name or child.user.username,
        guardians=[_guardian_out(link, school) for link in links],
        may_link=may_link,
        relationships=list(Relationship.values),
    )


@router.get(
    "/roll/{int:student_membership_id}/guardians/",
    response={200: GuardiansOut, 403: MessageOut, 404: MessageOut},
)
def guardians(request, student_membership_id: int):
    """A child's guardians. Principal or administrator, asked **before** the
    child is looked up, so "may you?" and "is there such a child?" cannot be
    told apart by somebody with no part in the roll."""
    school = _school_of(request)
    refused = _refuse_outsiders(request, school)
    if refused is not None:
        return refused
    child = _child_here(school, student_membership_id)
    if child is None:
        return 404, MessageOut(detail=_NO_SUCH_CHILD)
    return 200, _guardians_of(
        child, school, accounts_services.can_grant_memberships(request.user, school)
    )


@router.post(
    "/roll/{int:student_membership_id}/guardians/",
    response={201: GuardiansOut, 403: MessageOut, 404: MessageOut, 422: MessageOut},
)
def link(request, student_membership_id: int, payload: LinkIn):
    """Link a guardian to a child by name and contact — D10's standalone action.

    Through `guardian_contacts.link_by_contact_as()`, the same code path the
    bulk import takes, so a guardian entered here and one entered in a file are
    one record with one channel. The link starts **pending verification** and
    stays so until the guardian answers this school (#135); `send_code()`
    below is how this school asks.

    Answers with the whole panel, because a link can change what the rest of
    it says — a sibling's guardian becoming this child's too.
    """
    school = _school_of(request)
    if not accounts_services.can_grant_memberships(request.user, school):
        return 403, MessageOut(detail=_MAY_NOT_LINK)
    child = _child_here(school, student_membership_id)
    if child is None:
        return 404, MessageOut(detail=_NO_SUCH_CHILD)

    name = payload.full_name.strip()
    if not name:
        return 422, MessageOut(detail="A guardian needs a name.")
    if payload.relationship not in Relationship.values:
        return 422, MessageOut(detail=f"{payload.relationship!r} is not a relationship.")

    try:
        with transaction.atomic():
            guardian_contacts.link_by_contact_as(
                request.user,
                child,
                name,
                payload.contact,
                relationship=payload.relationship,
            )
    except guardian_contacts.GuardianContactError as exc:
        return 422, MessageOut(detail=str(exc))
    except accounts_services.MembershipError as exc:
        return 422, MessageOut(detail=str(exc))
    except ValidationError as exc:
        return 422, MessageOut(detail=_first(exc))

    return 201, _guardians_of(child, school, True)


def _link_here(child, link_id):
    return (
        Guardianship.objects.select_related("guardian")
        .filter(pk=link_id, student=child)
        .first()
    )


_NOTHING_TYPED = (
    "This school has no phone number or email typed for this guardian, so there "
    "is nowhere to send a code. Remove the link and link them again with one."
)
_LIVE_ALREADY = (
    "They are live here already. They sign in with a code they ask for "
    "themselves, on the sign-in page."
)


@router.post(
    "/roll/{int:student_membership_id}/guardians/{int:link_id}/send-code/",
    response={200: GuardiansOut, 403: MessageOut, 404: MessageOut, 422: MessageOut, 429: MessageOut},
)
def send_code(request, student_membership_id: int, link_id: int, payload: SendCodeIn):
    """Send a guardian this school's code. ADMIN alone. `docs/messaging.md` D8.

    **Which code is the channel's own state, and the office is not asked.** An
    unverified channel gets a channel check (door one), a dormant phone a
    reactivation code (door three), and a proved channel whose guardian has not
    yet answered this school gets this school's own code (door four, #135).
    Answering any of them at the sign-in page turns the link live here.

    **Before the guardian is live here, the only channel addressable is the one
    this school typed**, and the answer does not say which door was used: the
    difference would tell an office whether a number belongs to a parent
    somewhere else, which #135 keeps from it.

    The code is sent after this commits (`messaging.codes`), so the panel that
    comes back says "waiting to be sent" rather than the outcome.
    """
    school = _school_of(request)
    if not accounts_services.can_grant_memberships(request.user, school):
        return 403, MessageOut(detail=_MAY_NOT_LINK)
    child = _child_here(school, student_membership_id)
    if child is None:
        return 404, MessageOut(detail=_NO_SUCH_CHILD)
    link = _link_here(child, link_id)
    if link is None:
        return 404, MessageOut(detail=_NO_SUCH_LINK)

    live = guardian_contacts.link_status_at(link.guardian, school) == guardian_contacts.LIVE
    if live:
        account = GuardianAccount.objects.filter(user=link.guardian).first()
        channel_type = payload.channel_type or ContactChannel.PHONE
        if channel_type not in ContactChannel.values:
            return 422, MessageOut(detail=f"{channel_type!r} is not a kind of contact.")
        contact = account.live_contact(channel_type) if account is not None else None
    else:
        contact = _typed_contact(link)
    if contact is None:
        return 422, MessageOut(detail=_NOTHING_TYPED)

    try:
        with transaction.atomic():
            if contact.verified_at is None:
                guardian_contacts.request_verification_as(request.user, contact, school=school)
            elif guardian_contacts.is_dormant(contact):
                guardian_contacts.request_reactivation_as(request.user, contact, school=school)
            elif not live:
                guardian_contacts.request_school_answer_as(request.user, contact, school=school)
            else:
                return 422, MessageOut(detail=_LIVE_ALREADY)
    except guardian_contacts.VerificationRateLimited as exc:
        minutes = max(1, round(exc.retry_after / 60))
        return 429, MessageOut(
            detail=f"Too many codes have gone out to this contact or from this school "
            f"just now. Try again in {minutes} minute{'s' if minutes != 1 else ''}."
        )
    except accounts_services.NotPermitted:
        return 403, MessageOut(detail=_MAY_NOT_LINK)
    except guardian_contacts.GuardianContactError as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, _guardians_of(child, school, True)


@router.post(
    "/roll/{int:student_membership_id}/guardians/{int:link_id}/contacts/",
    response={201: GuardiansOut, 403: MessageOut, 404: MessageOut, 422: MessageOut},
)
def add_contact(request, student_membership_id: int, link_id: int, payload: ContactIn):
    """Give a live guardian their other channel: an email beside a phone, or the reverse. #111.

    **Live here only.** Before the guardian has answered this school, what they
    hold is not this school's to know, and "they already have an email" would
    tell it. A second channel of a type they hold is refused: replacing one is
    D11's change flow, not this.
    """
    school = _school_of(request)
    if not accounts_services.can_grant_memberships(request.user, school):
        return 403, MessageOut(detail=_MAY_NOT_LINK)
    child = _child_here(school, student_membership_id)
    if child is None:
        return 404, MessageOut(detail=_NO_SUCH_CHILD)
    link = _link_here(child, link_id)
    if link is None:
        return 404, MessageOut(detail=_NO_SUCH_LINK)
    if guardian_contacts.link_status_at(link.guardian, school) != guardian_contacts.LIVE:
        return 422, MessageOut(
            detail="They have to answer this school before another contact can be added."
        )
    read = guardian_contacts.read_contact(payload.contact)
    if read is None:
        return 422, MessageOut(detail=f"{payload.contact!r} is neither a phone number nor an email address.")

    try:
        with transaction.atomic():
            guardian_contacts.record_contact_as(request.user, link.guardian, *read)
    except guardian_contacts.GuardianContactError as exc:
        return 422, MessageOut(detail=str(exc))
    except accounts_services.NotPermitted:
        return 403, MessageOut(detail=_MAY_NOT_LINK)
    except ValidationError as exc:
        return 422, MessageOut(detail=_first(exc))
    return 201, _guardians_of(child, school, True)


@router.post(
    "/roll/{int:student_membership_id}/guardians/{int:link_id}/remove/",
    response={200: GuardiansOut, 403: MessageOut, 404: MessageOut, 422: MessageOut},
)
def unlink(request, student_membership_id: int, link_id: int):
    """Remove one guardian from one child. ADMIN alone.

    D11 calls this "an authority decision … whoever the school designates", and
    `unlink_guardian_as()` designates the administrator. The page asks for a
    second click before it sends this; the route does not, because a confirm
    step is about a person's hand slipping, not about who they are.

    If that was the guardian's last child here, their PARENT membership here
    ends too (`unlink_guardian()`). A sibling's link is untouched.
    """
    school = _school_of(request)
    if not accounts_services.can_grant_memberships(request.user, school):
        return 403, MessageOut(detail=_MAY_NOT_LINK)
    child = _child_here(school, student_membership_id)
    if child is None:
        return 404, MessageOut(detail=_NO_SUCH_CHILD)
    link = (
        Guardianship.objects.select_related("guardian")
        .filter(pk=link_id, student=child)
        .first()
    )
    if link is None:
        return 404, MessageOut(detail=_NO_SUCH_LINK)

    try:
        with transaction.atomic():
            accounts_services.unlink_guardian_as(request.user, link.guardian, child)
    except accounts_services.MembershipError as exc:
        # `unlink_guardian_as()` refuses on its own authority too. Unreachable
        # past the check above, and mapped anyway so a refusal is never a 500.
        return 422, MessageOut(detail=str(exc))
    return 200, _guardians_of(child, school, True)


# ---------------------------------------------------------------------------
# A child's details: learner's ID, sex, date of birth and passport photo.
# `academics.details` holds the rules; the office keeps them, as it keeps the
# roll, so these routes are refused to anybody the roll is refused to.
# ---------------------------------------------------------------------------


class DetailsOut(Schema):
    student_membership_id: int
    student: str
    learner_id: str
    sex: str
    date_of_birth: Optional[str] = None
    state_of_origin: str = ""
    lga_of_origin: str = ""
    name_as_on_birth_certificate: str = ""
    has_photo: bool
    #: Changes whenever the photo does, for the page to put on the image's URL.
    photo_version: Optional[str] = None
    #: A new photo is being drawn by the media worker: ask again in a moment.
    photo_processing: bool = False
    #: Why the last photo uploaded could not be used, in a sentence; else "".
    photo_problem: str = ""
    #: What the photo check says of the photo kept, or that there is none.
    photo_flags: List[str] = []
    may_edit: bool


class DetailsIn(Schema):
    #: Blank clears each.
    learner_id: str = ""
    sex: str = ""
    date_of_birth: Optional[str] = None
    #: Left as they are when absent; blank clears.
    state_of_origin: Optional[str] = None
    lga_of_origin: Optional[str] = None
    name_as_on_birth_certificate: Optional[str] = None


def _details_out(request, school, child) -> DetailsOut:
    row = details.details_for([child.pk]).get(child.pk)
    status = details.photo_status(child.pk)
    has_photo = bool(row and row.has_photo) or status["ready"]
    if status["version"]:
        version = status["version"]
    else:
        version = str(int(row.updated_at.timestamp())) if has_photo and row else None
    return DetailsOut(
        student_membership_id=child.pk,
        student=child.display_name or child.user.full_name or child.user.username,
        learner_id=row.learner_id if row else "",
        sex=row.sex if row else "",
        date_of_birth=row.date_of_birth.isoformat() if row and row.date_of_birth else None,
        state_of_origin=row.state_of_origin if row else "",
        lga_of_origin=row.lga_of_origin if row else "",
        name_as_on_birth_certificate=row.name_as_on_birth_certificate if row else "",
        has_photo=has_photo,
        photo_version=version,
        photo_processing=status["processing"],
        photo_problem=status["problem"],
        photo_flags=details.photo_flags(child.pk, row),
        may_edit=details.can_edit_details(request.user, school),
    )


def _details_child(request, *, reading=False):
    """Host, then authority, then the child: the order every route here keeps.

    `reading` admits the EMIS officer too, for the reads; a write is the office's.
    """
    school = _school_of(request)
    refused = (_refuse_all_but_roll_readers if reading else _refuse_outsiders)(request, school)
    if refused is not None:
        return school, refused
    return school, None


@router.get(
    "/roll/{int:student_membership_id}/details/",
    response={200: DetailsOut, 403: MessageOut, 404: MessageOut},
)
def child_details(request, student_membership_id: int):
    school, refused = _details_child(request, reading=True)
    if refused:
        return refused
    child = details.student_here(school, student_membership_id)
    if child is None:
        return 404, MessageOut(detail=_NO_SUCH_CHILD)
    return 200, _details_out(request, school, child)


@router.put(
    "/roll/{int:student_membership_id}/details/",
    response={200: DetailsOut, 403: MessageOut, 404: MessageOut, 422: MessageOut},
)
def set_child_details(request, student_membership_id: int, payload: DetailsIn):
    school, refused = _details_child(request)
    if refused:
        return refused
    child = details.student_here(school, student_membership_id)
    if child is None:
        return 404, MessageOut(detail=_NO_SUCH_CHILD)
    try:
        details.set_details_as(
            request.user,
            school,
            child,
            learner_id=payload.learner_id,
            sex=payload.sex,
            date_of_birth=payload.date_of_birth,
            state_of_origin=payload.state_of_origin,
            lga_of_origin=payload.lga_of_origin,
            name_as_on_birth_certificate=payload.name_as_on_birth_certificate,
        )
    except details.NotAllowedToEditDetails as exc:
        return 403, MessageOut(detail=str(exc))
    except details.DetailsRefused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, _details_out(request, school, child)


@router.post(
    "/roll/{int:student_membership_id}/photo/",
    response={200: DetailsOut, 403: MessageOut, 404: MessageOut, 422: MessageOut},
)
def set_child_photo(request, student_membership_id: int):
    """A passport photo, as a multipart `photo` file: JPG, PNG, WebP or HEIC, at most 15 MB.

    Answers at once with `photo_processing`: the media worker draws it, and the
    page asks for the details again until it is ready (`files`)."""
    school, refused = _details_child(request)
    if refused:
        return refused
    child = details.student_here(school, student_membership_id)
    if child is None:
        return 404, MessageOut(detail=_NO_SUCH_CHILD)
    if not details.can_edit_details(request.user, school):
        return 403, MessageOut(detail=details.MAY_NOT_EDIT)
    upload = request.FILES.get("photo")
    if upload is None:
        return 422, MessageOut(detail="Choose a PNG or JPG file for the photo.")
    try:
        details.set_photo_as(request.user, school, child, upload)
    except details.NotAllowedToEditDetails as exc:
        return 403, MessageOut(detail=str(exc))
    except (details.DetailsRefused, LookRefused) as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, _details_out(request, school, child)


@router.delete(
    "/roll/{int:student_membership_id}/photo/",
    response={200: DetailsOut, 403: MessageOut, 404: MessageOut},
)
def clear_child_photo(request, student_membership_id: int):
    school, refused = _details_child(request)
    if refused:
        return refused
    child = details.student_here(school, student_membership_id)
    if child is None:
        return 404, MessageOut(detail=_NO_SUCH_CHILD)
    try:
        details.clear_photo_as(request.user, school, child)
    except details.NotAllowedToEditDetails as exc:
        return 403, MessageOut(detail=str(exc))
    return 200, _details_out(request, school, child)


@router.get(
    "/roll/{int:student_membership_id}/photo/",
    response={403: MessageOut, 404: MessageOut},
)
def child_photo(request, student_membership_id: int):
    """The child's photo, from this school's schema: WebP where the browser
    takes it, JPEG otherwise. `?size=small` is the half-size frame for a list."""
    school, refused = _details_child(request, reading=True)
    if refused:
        return refused
    child = details.student_here(school, student_membership_id)
    if child is None:
        return 404, MessageOut(detail=_NO_SUCH_CHILD)
    stored = details.photo_file(child.pk)
    if stored is not None:
        from files.views import send

        small = request.GET.get("size") == "small"
        webp = "image/webp" in request.headers.get("Accept", "")
        variant = "small.webp" if small and webp else ("card.webp" if webp else "card.jpg")
        response = send(stored, variant, cache_control="private, max-age=0, must-revalidate")
        response["Vary"] = "Accept"
        return response
    photo = details.photo_of(child.pk)
    if not photo:
        return 404, MessageOut(detail="No photo has been added for this child.")
    response = HttpResponse(photo, content_type="image/jpeg")
    response["Cache-Control"] = "private, max-age=0, must-revalidate"
    response["X-Content-Type-Options"] = "nosniff"
    return response


# ---------------------------------------------------------------------------
# A child's NIN and NLIN (`academics.national`, `docs/national-ca.md`).
#
# Their own route, beside the details and not inside them, so the NIN has one
# door: read in full by the principal, an administrator and the EMIS officer,
# and by nobody else. The roll is already refused to everybody else, and this
# asks again. Written in a JSON body, never in a URL.
# ---------------------------------------------------------------------------


class NationalIdsOut(Schema):
    student_membership_id: int
    nlin: str = ""
    #: The NIN in full, for those who may see it. Absent for anybody else.
    nin: Optional[str] = None
    may_edit: bool = False


class NationalIdsIn(Schema):
    #: Absent leaves each as it is; blank clears it.
    nin: Optional[str] = None
    nlin: Optional[str] = None


def _ids_out(request, school, child) -> NationalIdsOut:
    see = national.may_see_nin(request.user, school)
    row = national.ids_for([child.pk], show_nin=see).get(child.pk, {})
    return NationalIdsOut(
        student_membership_id=child.pk,
        nlin=row.get("nlin", ""),
        nin=(row.get("nin") or "") if see else None,
        may_edit=national.may_keep_ids(request.user, school),
    )


@router.get(
    "/roll/{int:student_membership_id}/national/",
    response={200: NationalIdsOut, 403: MessageOut, 404: MessageOut},
    exclude_none=True,
)
def child_national_ids(request, student_membership_id: int):
    school, refused = _details_child(request, reading=True)
    if refused:
        return refused
    if not national.may_see_nin(request.user, school):
        return 403, MessageOut(detail=national.MAY_NOT_KEEP_IDS)
    child = details.student_here(school, student_membership_id)
    if child is None:
        return 404, MessageOut(detail=_NO_SUCH_CHILD)
    return 200, _ids_out(request, school, child)


@router.put(
    "/roll/{int:student_membership_id}/national/",
    response={200: NationalIdsOut, 403: MessageOut, 404: MessageOut, 422: MessageOut},
    exclude_none=True,
)
def set_child_national_ids(request, student_membership_id: int, payload: NationalIdsIn):
    school, refused = _details_child(request, reading=True)
    if refused:
        return refused
    if not national.may_keep_ids(request.user, school):
        return 403, MessageOut(detail=national.MAY_NOT_KEEP_IDS)
    child = details.student_here(school, student_membership_id)
    if child is None:
        return 404, MessageOut(detail=_NO_SUCH_CHILD)
    try:
        national.set_ids_as(
            request.user, school, child,
            nin=national.KEEP if payload.nin is None else payload.nin,
            nlin=national.KEEP if payload.nlin is None else payload.nlin,
        )
    except national.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    except national.NationalIdRefused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, _ids_out(request, school, child)


# -- NIN and NLIN from a file, for children already on the roll ------------------


class IdRowOut(Schema):
    """One row of the file as it was read. The NIN is never sent back, only whether one was given."""

    line: int
    reference: str
    student: str = ""
    nin_given: bool = False
    nlin: str = ""
    outcome: str = ""
    fills: List[str] = []
    problems: List[RowProblemOut]


class IdReportOut(Schema):
    rows: List[IdRowOut]
    problem_rows: int
    #: True when every row passed, and so the file may be saved.
    fillable: bool
    updated: int = 0
    skipped: int = 0
    #: True once written. A check never writes.
    saved: bool = False


def _id_report_out(report, *, saved=False) -> IdReportOut:
    return IdReportOut(
        rows=[
            IdRowOut(
                line=r.line, reference=r.reference, student=r.student, nin_given=r.nin_given,
                nlin=r.nlin, outcome=r.outcome if report.ok else "", fills=r.fills,
                problems=[RowProblemOut(line=p.line, column=p.column, detail=p.detail) for p in r.problems],
            )
            for r in report.rows
        ],
        problem_rows=sum(1 for r in report.rows if r.problems),
        fillable=report.ok,
        updated=report.count(bulk.UPDATED) if report.ok else 0,
        skipped=report.count(bulk.SKIPPED) if report.ok else 0,
        saved=saved and report.ok,
    )


def _id_source(request):
    raw, problem = _upload(request)
    if problem:
        return None, (422, problem)
    try:
        return bulk.read_upload(raw, bulk.ID_REQUIRED), None
    except bulk.BulkError as exc:
        return None, (422, MessageOut(detail=str(exc)))


@router.post(
    "/roll/import/ids/check/",
    response={200: IdReportOut, 403: MessageOut, 422: MessageOut},
)
def import_ids_check(request):
    """Read a NIN and NLIN file and judge every row. **Writes nothing.**"""
    school = _school_of(request)
    refused = _may_import(request, school)
    if refused:
        return refused
    source, problem = _id_source(request)
    if problem:
        return problem
    try:
        return 200, _id_report_out(bulk.check_ids(school, source))
    except bulk.BulkError as exc:
        return 422, MessageOut(detail=str(exc))


@router.post(
    "/roll/import/ids/file/",
    response={200: IdReportOut, 403: MessageOut, 422: MessageOut},
)
def import_ids_file(request):
    """Fill in NIN and NLIN for the whole file, or for none of it."""
    school = _school_of(request)
    refused = _may_import(request, school)
    if refused:
        return refused
    source, problem = _id_source(request)
    if problem:
        return problem
    try:
        report = bulk.fill_ids(request.user, school, source)
    except bulk.BulkError as exc:
        return 422, MessageOut(detail=str(exc))
    except national.NationalIdRefused as exc:
        # A number claimed between the check and the write. Nothing was
        # written: `fill_ids()` holds the whole file in one transaction.
        return 422, MessageOut(detail=str(exc))
    return 200, _id_report_out(report, saved=True)


@router.get("/roll/import/ids/template/", response={403: MessageOut})
def import_ids_template(request):
    """The NIN and NLIN workbook: every child with an admission number, and never a NIN."""
    school = _school_of(request)
    refused = _may_import(request, school)
    if refused:
        return refused
    response = HttpResponse(
        bulk.ids_template_workbook(school),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = 'attachment; filename="nin-and-nlin.xlsx"'
    response["Cache-Control"] = "private, no-store"
    return response
