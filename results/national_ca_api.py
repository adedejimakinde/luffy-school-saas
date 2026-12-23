"""HTTP for the national CA upload page. `results.national_ca` holds every rule.

Host, then authority, then what was asked about: the order every route in this
codebase keeps. The file is made by a POST, not a GET, because making it writes
a line to the setup log, and a link a browser fetched ahead of time must not.
Nothing here carries a NIN but the file itself.
"""

from typing import List, Optional, Union

from django.http import Http404, HttpResponse
from ninja import Router, Schema

from academics import national
from academics.models import ClassGroup, ClassPlacement, Term, TermName
from accounts.session import session_auth
from schools.sections import SECONDARY, runs_secondary

from . import national_ca
from .models import ResultSheet

router = Router(auth=session_auth)


class MessageOut(Schema):
    detail: str


class TermOut(Schema):
    term_id: int
    session: str
    name: str
    label: str
    is_current: bool


class ClassOut(Schema):
    class_group_id: int
    name: str


class DoorOut(Schema):
    terms: List[TermOut]
    classes: List[ClassOut]
    may_mark_uploaded: bool
    may_reopen: bool
    #: The school's NSIN, centre numbers and EMIS officer (`academics.national`);
    #: `staff` is filled only for those who may change them.
    numbers: dict
    may_keep_numbers: bool


class ItemOut(Schema):
    text: str
    href: str = ""


class ProblemOut(Schema):
    key: str
    title: str
    items: List[ItemOut] = []
    fix_label: str = ""
    fix_href: str = ""


class UploadOut(Schema):
    at: str
    by: str


class ReopenOut(Schema):
    at: str
    by: str
    reason: str


class ClassStatusOut(Schema):
    class_group_id: int
    name: str
    #: Where the class's results are in the approval chain, in words.
    state: str
    approved: bool
    children: int
    uploaded: Optional[UploadOut] = None
    reopened: Optional[ReopenOut] = None


class CheckOut(Schema):
    term: str
    problems: List[ProblemOut]
    classes: List[ClassStatusOut]


class WhichIn(Schema):
    term_id: int
    #: None is every class still taught.
    class_group_id: Optional[int] = None


class ExportIn(WhichIn):
    format: str = "xlsx"


class ReopenIn(Schema):
    term_id: int
    class_group_id: int
    reason: str = ""


class PriorIn(Schema):
    session: str
    term_name: str
    subject_id: Optional[int] = None
    subject_name: str = ""
    #: As typed: the service reads the number and says so in words if it is not one.
    ca_total: Union[int, str]
    ca_maximum: Union[int, str]
    previous_school_name: str
    previous_school_nsin: str = ""
    teacher_name: str = ""
    #: "jss1" to "ss3": the class they were in there that year (`docs/ca-ledger.md`).
    class_year: str = ""


class PriorRowOut(Schema):
    prior_id: int
    session: str
    term: str
    subject: str
    #: As typed: the service reads the number and says so in words if it is not one.
    ca_total: Union[int, str]
    ca_maximum: Union[int, str]
    previous_school_name: str
    previous_school_nsin: str
    teacher_name: str
    #: "SS 1", or "" on a row that does not say.
    class_year: str
    recorded_by: str
    recorded_on: str
    #: A later row for the same session, term and subject is the one the file carries.
    replaced: bool


class SubjectOut(Schema):
    subject_id: int
    name: str


class PriorOut(Schema):
    student_membership_id: int
    rows: List[PriorRowOut]
    may_add: bool
    subjects: List[SubjectOut]


def _school_of(request):
    school = getattr(request, "school", None)
    if school is None:
        raise Http404("No national CA upload on this host.")
    return school


def _gate(request):
    school = _school_of(request)
    if not national_ca.may_use(request.user, school):
        return school, (403, MessageOut(detail=national_ca.MAY_NOT_USE))
    if not runs_secondary(school):
        return school, (403, MessageOut(detail=national_ca.NOT_SECONDARY))
    return school, None


def _term(term_id):
    return Term.objects.filter(pk=term_id).first()


_STATES = national_ca.STATE_WORDS


@router.get("/national-ca/", response={200: DoorOut, 403: MessageOut})
def door(request):
    school, refused = _gate(request)
    if refused:
        return refused
    keeps = national.may_keep_school_numbers(request.user, school)
    return 200, DoorOut(
        terms=[
            TermOut(term_id=t.pk, session=t.session, name=t.name, label=TermName(t.name).label, is_current=t.is_current)
            for t in national_ca.terms_offered()
        ],
        classes=[ClassOut(class_group_id=g.pk, name=g.name) for g in national_ca.classes_for()],
        may_mark_uploaded=national_ca.may_mark_uploaded(request.user, school),
        may_reopen=national_ca.may_reopen(request.user, school),
        numbers=national.numbers_payload(school, with_staff=keeps),
        may_keep_numbers=keeps,
    )


def _when(value) -> str:
    return national_ca.localdate_text(value)


def _check(term, class_group_id):
    classes = national_ca.classes_for(class_group_id)
    problems = national_ca.readiness(term, classes)
    statuses = national_ca.status_of(term, classes)
    sheets = {s.class_group_id: s.state for s in ResultSheet.objects.filter(term=term, class_group__in=classes).order_by()}
    counts = {}
    for class_id in ClassPlacement.objects.filter(term=term, class_group__in=classes).values_list("class_group_id", flat=True):
        counts[class_id] = counts.get(class_id, 0) + 1
    rows = []
    for c in classes:
        state = sheets.get(c.pk, "draft")
        status = statuses.get(c.pk) or {}
        upload, reopen = status.get("upload"), status.get("reopen")
        rows.append(
            ClassStatusOut(
                class_group_id=c.pk, name=c.name, state=_STATES.get(state, state),
                approved=state in national_ca.APPROVED, children=counts.get(c.pk, 0),
                uploaded=UploadOut(at=_when(upload.at), by=upload.marked_by_name) if upload else None,
                reopened=ReopenOut(at=_when(reopen.at), by=reopen.by_name, reason=reopen.reason) if reopen else None,
            )
        )
    return CheckOut(
        term=str(term),
        problems=[ProblemOut(**p.__dict__) for p in problems],
        classes=rows,
    )


@router.get("/national-ca/check/", response={200: CheckOut, 403: MessageOut, 404: MessageOut, 422: MessageOut})
def check(request, term_id: int, class_group_id: Optional[int] = None):
    """What stands between this term's CA and a clean upload, and where each class is. Writes nothing."""
    school, refused = _gate(request)
    if refused:
        return refused
    term = _term(term_id)
    if term is None:
        return 404, MessageOut(detail="That term is not one of this school's.")
    try:
        return 200, _check(term, class_group_id)
    except national_ca.NationalCaRefused as exc:
        return 422, MessageOut(detail=str(exc))


@router.post("/national-ca/export/", response={200: None, 403: MessageOut, 404: MessageOut, 422: MessageOut})
def export(request, payload: ExportIn):
    """The file, from approved scores only. Written to the setup log."""
    school, refused = _gate(request)
    if refused:
        return refused
    term = _term(payload.term_id)
    if term is None:
        return 404, MessageOut(detail="That term is not one of this school's.")
    try:
        content, filename, _ = national_ca.export_as(
            request.user, school, term, payload.class_group_id, payload.format
        )
    except national_ca.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    except national_ca.NationalCaRefused as exc:
        return 422, MessageOut(detail=str(exc))
    kind = (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        if payload.format == national_ca.XLSX
        else "text/csv; charset=utf-8"
    )
    response = HttpResponse(content, content_type=kind)
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def _class_and_term(payload):
    term = _term(payload.term_id)
    group = ClassGroup.objects.filter(pk=payload.class_group_id).first() if payload.class_group_id else None
    return term, group


@router.post("/national-ca/uploaded/", response={200: CheckOut, 403: MessageOut, 404: MessageOut, 422: MessageOut})
def mark_uploaded(request, payload: WhichIn):
    """The class's CA for the term went up: write it down and lock what it covered."""
    school, refused = _gate(request)
    if refused:
        return refused
    term, group = _class_and_term(payload)
    if term is None or group is None:
        return 404, MessageOut(detail="Choose one class and one term of this school's.")
    try:
        national_ca.mark_uploaded_as(request.user, school, group, term)
    except national_ca.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    except national_ca.NationalCaRefused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, _check(term, group.pk)


@router.post("/national-ca/reopen/", response={200: CheckOut, 403: MessageOut, 404: MessageOut, 422: MessageOut})
def reopen(request, payload: ReopenIn):
    """The principal lets an uploaded class's CA change again, with a reason."""
    school, refused = _gate(request)
    if refused:
        return refused
    term, group = _class_and_term(payload)
    if term is None or group is None:
        return 404, MessageOut(detail="Choose one class and one term of this school's.")
    try:
        national_ca.reopen_as(request.user, school, group, term, payload.reason)
    except national_ca.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    except national_ca.NationalCaRefused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, _check(term, group.pk)


# -- CA from a previous school, on a child's record ------------------------------------


def _child(school, student_membership_id):
    from academics.details import student_here

    return student_here(school, student_membership_id)


def _prior_out(request, school, child) -> PriorOut:
    from gradebook.models import Subject

    return PriorOut(
        student_membership_id=child.pk,
        rows=[
            PriorRowOut(
                prior_id=r.pk, session=r.session, term=TermName(r.term_name).label, subject=r.subject_name,
                ca_total=r.ca_total, ca_maximum=r.ca_maximum, previous_school_name=r.previous_school_name,
                previous_school_nsin=r.previous_school_nsin, teacher_name=r.teacher_name,
                class_year=r.get_class_year_display() if r.class_year else "",
                recorded_by=r.recorded_by_name, recorded_on=_when(r.at), replaced=r.replaced,
            )
            for r in national_ca.prior_ca_for(child.pk)
        ],
        may_add=national_ca.may_add_prior_ca(request.user, school),
        subjects=[SubjectOut(subject_id=s.pk, name=s.name) for s in Subject.objects.filter(is_active=True, section=SECONDARY)],
    )


@router.get(
    "/national-ca/students/{int:student_membership_id}/prior-ca/",
    response={200: PriorOut, 403: MessageOut, 404: MessageOut},
)
def prior_ca(request, student_membership_id: int):
    school, refused = _gate(request)
    if refused:
        return refused
    child = _child(school, student_membership_id)
    if child is None:
        return 404, MessageOut(detail="There is no such child on this school's roll.")
    return 200, _prior_out(request, school, child)


@router.post(
    "/national-ca/students/{int:student_membership_id}/prior-ca/",
    response={200: PriorOut, 403: MessageOut, 404: MessageOut, 422: MessageOut},
)
def add_prior_ca(request, student_membership_id: int, payload: PriorIn):
    school, refused = _gate(request)
    if refused:
        return refused
    if not national_ca.may_add_prior_ca(request.user, school):
        return 403, MessageOut(detail=national_ca.MAY_NOT_ADD_PRIOR)
    child = _child(school, student_membership_id)
    if child is None:
        return 404, MessageOut(detail="There is no such child on this school's roll.")
    try:
        national_ca.add_prior_ca_as(request.user, school, child, **payload.dict())
    except national_ca.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    except national_ca.NationalCaRefused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, _prior_out(request, school, child)
