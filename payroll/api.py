"""HTTP for payroll and for a member of staff's own payslips. `docs/payroll.md` holds the rules.

**Two refusals, the money reports'.** Whoever may not read payroll here gets one flat 404 on
every route, before anything is looked up. Somebody who may read and tries to do more is told
so in a sentence (403).

**Opening is recorded too.** The staff list, a record, a run and somebody's payslip each leave
a row in the audit trail when the office opens them, in the transaction that reads them.

**A number leaves here masked.** `_masked()` is the only way one is put in an answer; the whole
ones are in the files (`payroll.exports`), each made by a POST and recorded.
"""

from datetime import date
from typing import List, Optional

from django.db import transaction
from django.http import Http404, HttpResponse
from django.utils import timezone
from ninja import Router, Schema

from accounts.session import session_auth
from audit import log
from audit.models import Change
from files import service as files
from files import views as file_views
from files.models import State
from money.amounts import plain

from . import authority, choices, exports, notice, records, runs, slips
from .models import Adjustment, PayChange, PayrollLine, PayrollRun, PayrollSettings, RunState, StaffRecord
from .records import NotAllowed, RecordRefused
from .sealed import masked

router = Router(auth=session_auth)

_NOT_HERE = "No such page."
#: How many of the trail's rows the payroll page shows.
TRAIL_SHOWN = 30


class MessageOut(Schema):
    detail: str


#: Every write's refusals, so that no route forgets one.
_REFUSALS = {403: MessageOut, 404: MessageOut, 422: MessageOut}


def _answer(work):
    """`work()`, or the sentence that says why not."""
    try:
        return work()
    except NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    except runs.FiguresMoved as exc:
        return 409, MessageOut(detail=str(exc))
    except (RecordRefused, files.UploadRefused) as exc:
        return 422, MessageOut(detail=str(exc))


def _reader(request):
    school = getattr(request, "school", None)
    if school is None or not authority.may_read(request.user, school):
        raise Http404(_NOT_HERE)
    return school


def _running(request):
    """The school, for a reader, once payroll is on. Off, there is nothing here to read."""
    school = _reader(request)
    if not school.payroll_on:
        raise Http404(_NOT_HERE)
    return school


def _found(rows, pk):
    row = rows.filter(pk=pk).first()
    if row is None:
        raise Http404(_NOT_HERE)
    return row


def _file(content, name, content_type):
    response = HttpResponse(content, content_type=content_type)
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


# -- shapes --------------------------------------------------------------------


class RunRow(Schema):
    run_id: int
    month: date
    locked: bool
    staff: Optional[int] = None
    net_kobo: Optional[int] = None
    approved_by: str = ""
    approved_at: Optional[str] = None


class SettingsOut(Schema):
    pension_applies: bool
    pension_employer_rate: int
    pension_employee_rate: int
    nhf_applies: bool
    itf_applies: bool
    privacy_notice: str
    #: Still the starter text, which the page marks "have this checked".
    notice_is_starter: bool


class TrailRow(Schema):
    at: str
    who: str
    summary: str


class OverviewOut(Schema):
    on: bool
    may_run: bool
    may_prepare: bool
    bursar_prepares: bool = False
    principal_views: bool = False
    staff: int = 0
    runs: List[RunRow] = []
    months: List[date] = []
    settings: Optional[SettingsOut] = None
    trail: List[TrailRow] = []


class SwitchIn(Schema):
    name: str
    on: bool


class SettingsIn(Schema):
    pension_applies: Optional[bool] = None
    pension_employer_rate: Optional[str] = None
    pension_employee_rate: Optional[str] = None
    nhf_applies: Optional[bool] = None
    itf_applies: Optional[bool] = None
    privacy_notice: Optional[str] = None


class StaffRow(Schema):
    staff_id: int
    full_name: str
    staff_number: str
    job: str
    employment: str
    pay_kobo: int
    account: str
    ends_on: Optional[date] = None
    left: bool = False


class StaffListOut(Schema):
    rows: List[StaffRow]
    may_run: bool
    may_prepare: bool


class ItemOut(Schema):
    id: int
    kind: str
    name: str
    amount: str
    last_month: str = ""
    months: Optional[int] = None


class LoginOut(Schema):
    user_id: int
    name: str


class ChangeOut(Schema):
    staff_id: int
    staff: str
    added: bool
    details: List[dict]
    by: str
    at: str
    #: "Emailed", "Not emailed" and so on; "" when it is the person's own page.
    told: str = ""


class StaffOut(Schema):
    """One record, as the form is filled in. Private numbers masked, amounts as typed."""

    staff_id: Optional[int] = None
    may_edit: bool
    full_name: str = ""
    staff_number: str = ""
    job: str = ""
    employment: str = "full_time"
    starts_on: Optional[date] = None
    ends_on: Optional[date] = None
    user_id: Optional[int] = None
    bank_name: str = ""
    account_name: str = ""
    account_number: str = ""
    tax_id: str = ""
    pfa: str = ""
    rsa_pin: str = ""
    nhf_number: str = ""
    basic: str = ""
    housing: str = ""
    transport: str = ""
    nhis: str = ""
    nhf_opted_in: bool = False
    rent_year: str = ""
    rent_document: str = ""
    rent_problem: str = ""
    rent_seen_by: str = ""
    rent_seen_on: Optional[date] = None
    items: List[ItemOut] = []
    changes: List[ChangeOut] = []
    logins: List[LoginOut] = []
    nhf_applies: bool = False


class ItemIn(Schema):
    id: Optional[int] = None
    kind: str = ""
    name: str = ""
    amount: str = ""
    last_month: str = ""
    months: str = ""


class StaffIn(Schema):
    full_name: str = ""
    staff_number: str = ""
    job: str = ""
    employment: str = ""
    starts_on: str = ""
    ends_on: str = ""
    user_id: str = ""
    bank_name: str = ""
    account_name: str = ""
    account_number: str = ""
    tax_id: str = ""
    pfa: str = ""
    rsa_pin: str = ""
    nhf_number: str = ""
    basic: str = ""
    housing: str = ""
    transport: str = ""
    nhis: str = ""
    nhf_opted_in: bool = False
    rent_year: str = ""
    rent_seen_by: str = ""
    rent_seen_on: str = ""
    items: List[ItemIn] = []
    #: Private numbers to take off. A blank box leaves one as it is.
    clear: List[str] = []


class WarningOut(Schema):
    key: str
    text: str
    suggested: str = ""
    name: str = ""
    reason: str = ""


class PersonOut(Schema):
    staff_id: int
    line_id: Optional[int] = None
    full_name: str
    staff_number: str
    account: str
    figures: dict
    tax: List[dict]
    warnings: List[WarningOut] = []


class FileOut(Schema):
    kind: str
    label: str
    pfa: str = ""


class AdjustmentOut(Schema):
    adjustment_id: int
    staff_id: int
    staff: str
    name: str
    kobo: int
    taxable: bool
    reason: str
    by: str


class StaffChoice(Schema):
    staff_id: int
    name: str


class RunOut(Schema):
    run_id: int
    month: date
    locked: bool
    prepared_by: str
    approved_by: str = ""
    approved_at: Optional[str] = None
    may_run: bool
    may_prepare: bool
    people: List[PersonOut]
    left_out: List[str] = []
    totals: dict
    cost_kobo: int
    changes: List[ChangeOut] = []
    adjustments: List[AdjustmentOut] = []
    #: On a locked run, the adjustments already waiting for the next one.
    waiting: List[AdjustmentOut] = []
    #: Everybody an adjustment may be for, somebody who has left included.
    staff: List[StaffChoice] = []
    files: List[FileOut] = []
    not_in_bank_file: List[str] = []
    source: str = ""
    mark: str = ""


class MonthIn(Schema):
    month: str = ""


class MarkIn(Schema):
    mark: str = ""


class AdjustmentIn(Schema):
    staff_id: Optional[int] = None
    name: str = ""
    amount: str = ""
    takes_away: bool = False
    taxable: bool = True
    reason: str = ""
    part_month: str = ""


class FileIn(Schema):
    pfa: str = ""


class SlipOut(Schema):
    line_id: int
    month: date
    school: str
    full_name: str
    staff_number: str
    job: str
    account: str
    earnings: List[dict]
    deductions: List[dict]
    untaxed: List[dict]
    tax: List[dict]
    exempt: bool
    minimum_wage_kobo: int
    gross_kobo: int
    deducted_kobo: int
    net_kobo: int
    employer_pension_kobo: int
    employer_rate: str


class MyRow(Schema):
    line_id: int
    month: date
    net_kobo: int


class MineOut(Schema):
    rows: List[MyRow]
    notice: str = ""
    #: True until this person has said they read it, once they have a payslip.
    show_notice: bool = False
    changes: List[ChangeOut] = []


# -- answers -------------------------------------------------------------------


def _when(at) -> str:
    return timezone.localtime(at).strftime("%d %b %Y, %H:%M").lstrip("0") if at else ""


def _changes_out(rows, *, office=True) -> List[ChangeOut]:
    return [
        ChangeOut(staff_id=c.staff_id, staff=c.staff.full_name, added=c.added, details=c.details, by=c.by_name,
                  at=_when(c.at), told=c.get_email_display() if office else "")
        for c in rows
    ]


def _opened(request, school, summary, item=None):
    log.record(request.user, school, action="viewed", kind="payroll-view", item=item, summary=summary)


def _account(row) -> str:
    return f"{row.bank_name} {masked(row.account_number)}".strip() if row.account_number else ""


def _settings_out(row) -> SettingsOut:
    return SettingsOut(
        pension_applies=row.pension_applies, pension_employer_rate=row.pension_employer_rate,
        pension_employee_rate=row.pension_employee_rate, nhf_applies=row.nhf_applies, itf_applies=row.itf_applies,
        privacy_notice=notice.text_for(row), notice_is_starter=not row.privacy_notice,
    )


# -- the front page and the choices --------------------------------------------


@router.get("/overview/", response={200: OverviewOut, 404: MessageOut})
def overview(request):
    school, user = _reader(request), request.user
    out = OverviewOut(
        on=school.payroll_on, may_run=authority.may_run(user, school), may_prepare=authority.may_prepare(user, school),
        bursar_prepares=school.payroll_bursar_prepares, principal_views=school.payroll_principal_views,
    )
    if not school.payroll_on:
        return out
    with transaction.atomic():
        _opened(request, school, "Opened the payroll page.")
    out.staff = StaffRecord.objects.count()
    out.runs = [
        RunRow(run_id=r.pk, month=r.month, locked=r.is_locked, staff=r.totals.get("staff"),
               net_kobo=r.totals.get("net_kobo"), approved_by=r.approved_by_name, approved_at=_when(r.approved_at))
        for r in PayrollRun.objects.all()
    ]
    if out.may_prepare and not any(not r.locked for r in out.runs):
        out.months = runs.months_to_run()
    if out.may_run:
        out.settings = _settings_out(PayrollSettings.here())
        out.trail = [
            TrailRow(at=_when(c.at), who=c.by_name, summary=c.summary)
            for c in Change.objects.filter(kind__startswith="payroll-")[:TRAIL_SHOWN]
        ]
    return out


@router.post("/switch/", response={200: SwitchIn, **_REFUSALS})
def switch(request, payload: SwitchIn):
    school = _reader(request)

    def work():
        choices.switch_as(request.user, school, payload.name, payload.on)
        return 200, payload

    return _answer(work)


@router.post("/settings/", response={200: SettingsOut, **_REFUSALS})
def settings(request, payload: SettingsIn):
    school = _running(request)
    return _answer(lambda: (200, _settings_out(choices.save_as(request.user, school, payload.dict()))))


# -- staff records -------------------------------------------------------------


@router.get("/staff/", response={200: StaffListOut, 404: MessageOut})
def staff_list(request):
    school = _running(request)
    today = timezone.localdate()
    with transaction.atomic():
        people = list(StaffRecord.objects.prefetch_related("items"))
        _opened(request, school, f"Opened the payroll staff list, {len(people)} staff.")
    return StaffListOut(
        may_run=authority.may_run(request.user, school), may_prepare=authority.may_prepare(request.user, school),
        rows=[
            StaffRow(
                staff_id=s.pk, full_name=s.full_name, staff_number=s.staff_number, job=s.job,
                employment=s.get_employment_display(), account=_account(s), ends_on=s.ends_on,
                left=bool(s.ends_on and s.ends_on < today),
                pay_kobo=s.basic_kobo + s.housing_kobo + s.transport_kobo
                + sum(i.amount_kobo for i in s.items.all() if i.kind == "allowance"),
            )
            for s in people
        ],
    )


def _amount(kobo) -> str:
    return plain(kobo) if kobo else ""


def _staff_out(request, school, s) -> StaffOut:
    may_edit = authority.may_run(request.user, school)
    out = StaffOut(may_edit=may_edit, nhf_applies=PayrollSettings.here().nhf_applies)
    if may_edit:
        out.logins = [LoginOut(user_id=pk, name=name) for pk, name in records.staff_logins(school).items()]
    if s is None:
        return out
    out.staff_id = s.pk
    for name in ("full_name", "staff_number", "job", "employment", "starts_on", "ends_on", "user_id", "bank_name",
                 "account_name", "pfa", "nhf_opted_in", "rent_seen_by", "rent_seen_on"):
        setattr(out, name, getattr(s, name))
    for name in records.SEALED:
        setattr(out, name, masked(getattr(s, name)))
    for name in ("basic", "housing", "transport", "nhis", "rent_year"):
        setattr(out, name, _amount(getattr(s, f"{name}_kobo")))
    if s.rent_document_key:
        stored = files.find(s.rent_document_key)
        out.rent_document = stored.state if stored is not None else "failed"
        out.rent_problem = stored.error if stored is not None else ""
    out.items = [
        ItemOut(id=i.pk, kind=i.kind, name=i.name, amount=plain(i.amount_kobo), months=i.months,
                last_month=f"{i.last_month:%Y-%m}" if i.last_month else "")
        for i in s.items.all()
    ]
    out.changes = _changes_out(PayChange.objects.filter(staff=s).select_related("staff")[:20])
    return out


@router.get("/staff/new/", response={200: StaffOut, 403: MessageOut, 404: MessageOut})
def new_staff(request):
    """The empty form, with the logins it may be linked to."""
    school = _running(request)
    if not authority.may_run(request.user, school):
        return 403, MessageOut(detail=records.ONLY_ADMIN)
    return 200, _staff_out(request, school, None)


@router.post("/staff/", response={201: StaffOut, **_REFUSALS})
def add_staff(request, payload: StaffIn):
    school = _running(request)
    return _answer(lambda: (201, _staff_out(request, school, records.save_as(request.user, school, payload.dict()))))


@router.get("/staff/{int:staff_id}/", response={200: StaffOut, 404: MessageOut})
def one_staff(request, staff_id: int):
    school = _running(request)
    record = _found(StaffRecord.objects, staff_id)
    with transaction.atomic():
        _opened(request, school, f"Opened {record.full_name}'s payroll record.", record)
    return _staff_out(request, school, record)


@router.post("/staff/{int:staff_id}/", response={200: StaffOut, **_REFUSALS})
def save_staff(request, staff_id: int, payload: StaffIn):
    school = _running(request)
    _found(StaffRecord.objects, staff_id)
    return _answer(
        lambda: (200, _staff_out(request, school, records.save_as(request.user, school, payload.dict(), staff_id)))
    )


@router.post("/staff/{int:staff_id}/rent-document/", response={200: StaffOut, **_REFUSALS})
def rent_document(request, staff_id: int):
    school = _running(request)
    _found(StaffRecord.objects, staff_id)
    return _answer(lambda: (200, _staff_out(
        request, school, records.rent_document_as(request.user, school, staff_id, request.FILES.get("document"))
    )))


@router.get("/staff/{int:staff_id}/rent-document/", response={403: MessageOut, 404: MessageOut})
def see_rent_document(request, staff_id: int):
    school = _running(request)
    if not authority.may_run(request.user, school):
        return 403, MessageOut(detail=records.ONLY_ADMIN)
    record = _found(StaffRecord.objects.exclude(rent_document_key=""), staff_id)
    stored = files.find(record.rent_document_key)
    if stored is None or stored.state != State.READY:
        raise Http404(_NOT_HERE)
    with transaction.atomic():
        _opened(request, school, f"Opened {record.full_name}'s rent document.", record)
    variant = "document.pdf" if stored.has("document.pdf") else "full.webp"
    return file_views.send(stored, variant, cache_control=file_views.PRIVATE, download_name=f"rent-{record.pk}.pdf")


# -- runs ----------------------------------------------------------------------


@router.post("/runs/", response={201: RunRow, **_REFUSALS})
def prepare(request, payload: MonthIn):
    school = _running(request)

    def work():
        try:
            month = date.fromisoformat(f"{payload.month[:7]}-01")
        except ValueError:
            raise RecordRefused("Choose the month.")
        run = runs.prepare_as(request.user, school, month)
        return 201, RunRow(run_id=run.pk, month=run.month, locked=False)

    return _answer(work)


def _person(staff_id, line_id, about, worked, warnings=()) -> PersonOut:
    return PersonOut(
        staff_id=staff_id, line_id=line_id, full_name=about.full_name, staff_number=about.staff_number,
        account=_account(about), figures=worked, tax=slips.tax_rows(worked),
        warnings=[
            WarningOut(key=w["key"], text=w["text"], name=w.get("name", ""), reason=w.get("reason", ""),
                       suggested=plain(w["suggested_kobo"]) if w.get("suggested_kobo") else "")
            for w in warnings
        ],
    )


def _adjustments_out(rows) -> List[AdjustmentOut]:
    return [
        AdjustmentOut(adjustment_id=a.pk, staff_id=a.staff_id, staff=a.staff.full_name, name=a.name, kobo=a.amount_kobo,
                      taxable=a.taxable, reason=a.reason, by=a.added_by_name)
        for a in rows.select_related("staff")
    ]


def _run_out(request, school, run) -> RunOut:
    out = RunOut(
        run_id=run.pk, month=run.month, locked=run.is_locked, prepared_by=run.prepared_by_name,
        approved_by=run.approved_by_name, approved_at=_when(run.approved_at), people=[], totals={}, cost_kobo=0,
        may_run=authority.may_run(request.user, school), may_prepare=authority.may_prepare(request.user, school),
    )
    if run.is_locked:
        lines = list(PayrollLine.objects.filter(run=run))
        out.people = [_person(x.staff_id, x.pk, x, x.figures) for x in lines]
        out.totals = run.totals
        out.adjustments = _adjustments_out(Adjustment.objects.filter(run=run))
        before = PayrollRun.objects.filter(state=RunState.LOCKED, month__lt=run.month).order_by("-month").first()
        out.changes = _changes_out(
            PayChange.objects.filter(pk__gt=before.changes_to if before else 0, pk__lte=run.changes_to)
            .select_related("staff")
        )
        out.not_in_bank_file = [x.full_name for x in lines if not exports.in_bank_file(x)]
        if out.may_prepare:
            out.files = [FileOut(**f) for f in exports.offered(run, lines)]
    else:
        draft = runs.build(run)
        out.people = [_person(p.staff.pk, None, p.staff, p.figures, p.warnings) for p in draft.people]
        out.totals, out.mark = draft.totals, draft.mark
        out.left_out = [s.full_name for s in draft.left_out]
        out.changes = _changes_out(draft.changes)
        out.adjustments = _adjustments_out(Adjustment.objects.filter(run__isnull=True))
        out.source = draft.rules.rates.paye_source
    if out.may_prepare:
        out.staff = [StaffChoice(staff_id=pk, name=name) for pk, name in StaffRecord.objects.values_list("pk", "full_name")]
        if run.is_locked:
            out.waiting = _adjustments_out(Adjustment.objects.filter(run__isnull=True))
    out.cost_kobo = exports.cost_of(out.totals)
    return out


@router.get("/runs/{int:run_id}/", response={200: RunOut, 404: MessageOut})
def one_run(request, run_id: int):
    school = _running(request)
    run = _found(PayrollRun.objects, run_id)
    with transaction.atomic():
        _opened(request, school, f"Opened the payroll for {run.month:%B %Y}.", run)
    return _run_out(request, school, run)


@router.post("/runs/{int:run_id}/discard/", response={200: MessageOut, **_REFUSALS})
def discard(request, run_id: int):
    school = _running(request)

    def work():
        runs.discard_as(request.user, school, run_id)
        return 200, MessageOut(detail="The draft is discarded.")

    return _answer(work)


@router.post("/runs/{int:run_id}/approve/", response={200: RunOut, 409: MessageOut, **_REFUSALS})
def approve(request, run_id: int, payload: MarkIn):
    school = _running(request)
    return _answer(
        lambda: (200, _run_out(request, school, runs.approve_as(request.user, school, run_id, payload.mark)))
    )


@router.post("/adjustments/", response={201: MessageOut, **_REFUSALS})
def adjust(request, payload: AdjustmentIn):
    school = _running(request)

    def work():
        month = None
        if payload.part_month:
            try:
                month = date.fromisoformat(f"{payload.part_month[:7]}-01")
            except ValueError:
                raise RecordRefused("Choose the month.")
        runs.adjust_as(
            request.user, school, payload.staff_id, name=payload.name, amount=payload.amount,
            takes_away=payload.takes_away, reason=payload.reason, taxable=payload.taxable, part_month=month,
        )
        return 201, MessageOut(detail="The adjustment is in the next run.")

    return _answer(work)


@router.post("/adjustments/{int:adjustment_id}/remove/", response={200: MessageOut, **_REFUSALS})
def take_off(request, adjustment_id: int):
    school = _running(request)

    def work():
        runs.take_off_as(request.user, school, adjustment_id)
        return 200, MessageOut(detail="The adjustment is taken off.")

    return _answer(work)


# -- files ---------------------------------------------------------------------


def _locked_run(run_id):
    return _found(PayrollRun.objects.filter(state=RunState.LOCKED), run_id)


@router.post("/runs/{int:run_id}/files/{kind}/", response={200: None, **_REFUSALS})
def run_file(request, run_id: int, kind: str, payload: FileIn):
    school = _running(request)
    if not authority.may_prepare(request.user, school):
        return 403, MessageOut(detail=runs.MAY_NOT_PREPARE)
    made = exports.take(request.user, school, _locked_run(run_id), kind, payload.pfa)
    if made is None:
        raise Http404(_NOT_HERE)
    return _file(made[1], made[0], "text/csv; charset=utf-8")


@router.get("/payslips/{int:line_id}/", response={200: SlipOut, 404: MessageOut})
def office_payslip(request, line_id: int):
    school = _running(request)
    line = _found(PayrollLine.objects.select_related("run"), line_id)
    with transaction.atomic():
        _opened(request, school, f"Opened {line.full_name}'s payslip for {line.run.month:%B %Y}.", line.staff)
    return _slip(line, school)


@router.post("/payslips/{int:line_id}/pdf/", response={200: None, **_REFUSALS})
def office_payslip_file(request, line_id: int):
    school = _running(request)
    if not authority.may_prepare(request.user, school):
        return 403, MessageOut(detail=runs.MAY_NOT_PREPARE)
    name, content = exports.take_payslip(request.user, school, _found(PayrollLine.objects.select_related("run", "staff"), line_id))
    return _file(content, name, "application/pdf")


# -- a member of staff's own ----------------------------------------------------


def _slip(line, school) -> SlipOut:
    f = line.figures
    deducted = slips.deductions(f)
    return SlipOut(
        line_id=line.pk, month=line.run.month, school=school.name, full_name=line.full_name,
        staff_number=line.staff_number, job=line.job, account=_account(line), earnings=slips.earnings(f),
        deductions=deducted, untaxed=slips.untaxed(f), tax=slips.tax_rows(f), exempt=f["tax"]["exempt"],
        minimum_wage_kobo=f["tax"]["minimum_wage_kobo"], gross_kobo=f["gross_kobo"],
        deducted_kobo=sum(d["kobo"] for d in deducted), net_kobo=f["net_kobo"],
        employer_pension_kobo=f["pension_employer_kobo"], employer_rate=slips.percent(f["pension_employer_rate"]),
    )


def _staff_here(request):
    school = getattr(request, "school", None)
    if not authority.is_staff(request.user, school):
        raise Http404(_NOT_HERE)
    return school


def _my_lines(request):
    """This login's own payslips, and nobody else's: the one filter every route below uses."""
    return PayrollLine.objects.filter(staff__user_id=request.user.pk).select_related("run", "staff")


@router.get("/mine/", response={200: MineOut, 404: MessageOut})
def mine(request):
    _staff_here(request)
    record = StaffRecord.objects.filter(user_id=request.user.pk).first()
    if record is None:
        return MineOut(rows=[])
    rows = [MyRow(line_id=x.pk, month=x.run.month, net_kobo=x.net_kobo) for x in _my_lines(request).order_by("-run__month")]
    return MineOut(
        rows=rows, notice=notice.text_for(PayrollSettings.here()),
        show_notice=bool(rows and record.notice_read_at is None),
        changes=_changes_out(PayChange.objects.filter(staff=record).select_related("staff")[:10], office=False),
    )


@router.post("/mine/notice-read/", response={200: MessageOut, 404: MessageOut})
def notice_read(request):
    _staff_here(request)
    records.read_notice(request.user)
    return MessageOut(detail="Thank you.")


@router.get("/mine/{int:line_id}/", response={200: SlipOut, 404: MessageOut})
def my_payslip(request, line_id: int):
    school = _staff_here(request)
    return _slip(_found(_my_lines(request), line_id), school)


@router.post("/mine/{int:line_id}/pdf/", response={200: None, 404: MessageOut})
def my_payslip_file(request, line_id: int):
    school = _staff_here(request)
    name, content = exports.take_payslip(request.user, school, _found(_my_lines(request), line_id))
    return _file(content, name, "application/pdf")
