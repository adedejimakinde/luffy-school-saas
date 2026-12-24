"""HTTP for the CA ledger page. `results.ca_ledger` and `results.ca_sheets` hold every rule.

Host, then authority, then what was asked about, as `national_ca_api` keeps it. The
file is made by a POST, because making it writes a line to the setup log.
"""

from typing import List, Optional

from django.http import Http404, HttpResponse
from ninja import Router, Schema

from academics.models import Term
from accounts.session import session_auth
from schools.sections import runs_secondary

from . import ca_ledger, ca_sheets
from .models import CaExam
from .national_ca import NOT_SECONDARY, NationalCaRefused, localdate_text
from .national_ca_api import MessageOut, ProblemOut, ReopenOut, UploadOut

router = Router(auth=session_auth)


class ClassOut(Schema):
    class_group_id: int
    name: str
    #: The sheet it is on: "waec" or "neco".
    exam: str


class DoorOut(Schema):
    sessions: List[str]
    current_session: str
    classes: List[ClassOut]
    may_submit: bool
    may_reopen: bool


class SubjectOut(Schema):
    subject_id: int
    name: str
    #: How many of the class are on it.
    students: int
    submitted: Optional[UploadOut] = None
    reopened: Optional[ReopenOut] = None
    #: Submitted and not reopened.
    locked: bool
    #: It may be marked as submitted now: never yet, reopened, or a newer term is on it.
    may_submit: bool


class RepeatOut(Schema):
    student_membership_id: int
    name: str
    year: str
    label: str
    sessions: List[str]
    used: str
    chosen_by: str = ""
    reason: str = ""


class CheckOut(Schema):
    title: str
    class_name: str
    session: str
    students: int
    left: List[str]
    problems: List[ProblemOut]
    subjects: List[SubjectOut]
    repeats: List[RepeatOut]


class SheetOut(Schema):
    title: str
    subject: str
    headings: List[str]
    rows: List[List[str]]
    notes: List[str]


class WhichIn(Schema):
    exam: str
    session: str
    class_group_id: int
    jss3_terms: int = 0


class ExportIn(WhichIn):
    format: str = "xlsx"
    subject_id: Optional[int] = None


class SubjectIn(WhichIn):
    subject_id: int


class ReopenIn(SubjectIn):
    reason: str = ""


class ChoiceIn(WhichIn):
    student_membership_id: int
    year: str
    use_session: str
    reason: str = ""


ANSWERS = {403: MessageOut, 422: MessageOut}


def _answer(request, work):
    """`(status, body)` of `work(school)`, with every refusal as a sentence."""
    school = getattr(request, "school", None)
    if school is None:
        raise Http404("No CA ledger on this host.")
    if not ca_ledger.may_use(request.user, school):
        return 403, MessageOut(detail=ca_ledger.MAY_NOT_USE)
    if not runs_secondary(school):
        return 403, MessageOut(detail=NOT_SECONDARY)
    try:
        return 200, work(school)
    except ca_ledger.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    except NationalCaRefused as exc:
        return 422, MessageOut(detail=str(exc))


@router.get("/ca-ledger/", response={200: DoorOut, 403: MessageOut})
def door(request):
    def work(school):
        sessions = ca_ledger.sessions_offered()
        current = Term.objects.filter(is_current=True).values_list("session", flat=True).first()
        senior = ca_ledger.SHEET_YEARS[CaExam.WAEC.value]
        return DoorOut(
            sessions=sessions, current_session=current or (sessions[0] if sessions else ""),
            classes=[
                ClassOut(class_group_id=g.pk, name=g.name, exam=CaExam.WAEC if year in senior else CaExam.NECO)
                for g, year in ca_ledger.classes_offered()
            ],
            may_submit=ca_ledger.may_mark_uploaded(request.user, school),
            may_reopen=ca_ledger.may_reopen(request.user, school),
        )

    return _answer(request, work)


def _built(which, subject_id=None):
    group = ca_ledger.class_for(which.exam, which.class_group_id)
    return ca_ledger.build(which.exam, group, which.session, jss3_terms=which.jss3_terms, subject_id=subject_id)


def _check(which):
    sheets = _built(which)
    status = ca_ledger.status_of(sheets)
    subjects = []
    for sheet in sheets.sheets:
        now = status.get(sheet.subject_id) or {}
        row, reopen = now.get("submission"), now.get("reopen")
        subjects.append(SubjectOut(
            subject_id=sheet.subject_id, name=sheet.subject_name, students=len(sheet.lines),
            submitted=UploadOut(at=localdate_text(row.at), by=row.marked_by_name) if row else None,
            reopened=ReopenOut(at=localdate_text(reopen.at), by=reopen.by_name, reason=reopen.reason) if reopen else None,
            locked=bool(now.get("in_force")), may_submit=not now.get("in_force") or bool(now.get("more")),
        ))
    return CheckOut(
        title=ca_sheets.PREPARED[sheets.exam], class_name=sheets.class_group.name, session=sheets.session,
        students=len(sheets.roster), left=[f"{name}, on {localdate_text(day)}" for name, day in sheets.left],
        problems=[ProblemOut(**p.__dict__) for p in ca_ledger.readiness(sheets)], subjects=subjects,
        repeats=[
            RepeatOut(
                student_membership_id=r.student_id, name=r.name, year=r.year, label=ca_ledger.year_label(r.year),
                sessions=r.sessions, used=r.used, chosen_by=r.choice.by_name if r.choice else "",
                reason=r.choice.reason if r.choice else "",
            )
            for r in ca_ledger.repeats(sheets)
        ],
    )


@router.get("/ca-ledger/check/", response={200: CheckOut, **ANSWERS})
def check(request, exam: str, session: str, class_group_id: int, jss3_terms: int = 0):
    """The readiness check, the class's subjects and its repeated years. Writes nothing."""
    which = WhichIn(exam=exam, session=session, class_group_id=class_group_id, jss3_terms=jss3_terms)
    return _answer(request, lambda school: _check(which))


@router.get("/ca-ledger/sheet/", response={200: SheetOut, **ANSWERS})
def sheet(request, exam: str, session: str, class_group_id: int, subject_id: int, jss3_terms: int = 0):
    """One subject's sheet, to read on the page before it is downloaded. Writes nothing."""
    from audit.log import name_of

    def work(school):
        which = WhichIn(exam=exam, session=session, class_group_id=class_group_id, jss3_terms=jss3_terms)
        sheets = _built(which, subject_id)
        some = ca_sheets.tables(sheets, ca_sheets.about(sheets, school, name_of(request.user)))
        if not some:
            raise ca_ledger.CaLedgerRefused("There is no approved CA in that subject for this class.")
        table = some[0]
        return SheetOut(
            title=table.title, subject=table.subject, headings=table.headings,
            rows=[[ca_sheets.cell_text(v, h) for v, h in zip(row, table.headings)] for row in table.rows],
            notes=[ca_sheets.NOTE, ca_sheets.BLANK_NOTE],
        )

    return _answer(request, work)


@router.post("/ca-ledger/export/", response={200: None, **ANSWERS})
def export(request, payload: ExportIn):
    """The sheets as one file. Written to the setup log."""

    def work(school):
        group = ca_ledger.class_for(payload.exam, payload.class_group_id)
        return ca_sheets.export_as(
            request.user, school, payload.exam, group, payload.session, payload.format,
            jss3_terms=payload.jss3_terms, subject_id=payload.subject_id,
        )

    status, body = _answer(request, work)
    if status != 200:
        return status, body
    content, filename = body
    response = HttpResponse(content, content_type=ca_sheets.CONTENT_TYPES[payload.format])
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@router.post("/ca-ledger/submitted/", response={200: CheckOut, **ANSWERS})
def mark_submitted(request, payload: SubjectIn):
    """One subject's sheet was submitted: write it down and lock what it carried."""

    def work(school):
        group = ca_ledger.class_for(payload.exam, payload.class_group_id)
        ca_ledger.submit_as(
            request.user, school, payload.exam, group, payload.session, payload.subject_id, jss3_terms=payload.jss3_terms
        )
        return _check(payload)

    return _answer(request, work)


@router.post("/ca-ledger/reopen/", response={200: CheckOut, **ANSWERS})
def reopen(request, payload: ReopenIn):
    """The principal lets a submitted sheet's CA change again, with a reason."""

    def work(school):
        group = ca_ledger.class_for(payload.exam, payload.class_group_id)
        ca_ledger.reopen_as(
            request.user, school, payload.exam, group, payload.session, payload.subject_id, payload.reason
        )
        return _check(payload)

    return _answer(request, work)


@router.post("/ca-ledger/session/", response={200: CheckOut, **ANSWERS})
def choose_session(request, payload: ChoiceIn):
    """Which session of a repeated year the sheets use, with a reason."""

    def work(school):
        ca_ledger.choose_session_as(
            request.user, school, payload.student_membership_id, payload.year, payload.use_session, payload.reason
        )
        return _check(payload)

    return _answer(request, work)
