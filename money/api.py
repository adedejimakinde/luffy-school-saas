"""HTTP for the money reports: the overview, the debtor list, expenses, income and
expenses, and their files. `docs/money-reports.md` holds the rules.

**Two refusals, the fee book's.** Anybody who may not read (a teacher, a parent, a
student, the vice principal) gets one flat 404 before anything is looked up, on every
route here, receipts and files included. The principal reads and does not write, so they
are told so in a sentence (403).

**A file is made by a POST**, because making it writes the record of who took it, and a
link a browser fetched ahead of time must not.

Amounts leave as whole kobo and the page writes them out; a naira amount typed into a
form is turned into kobo by `fees.money`, which refuses rather than rounds.
"""

from datetime import date, datetime
from typing import List, Optional
from uuid import UUID

from django.http import Http404, HttpResponse
from django.utils import timezone
from ninja import Query, Router, Schema

from academics.models import ClassGroup
from accounts.session import session_auth
from fees.money import NotAnAmount, kobo_from_naira
from files import service as files
from files import views as file_views
from files.models import State

from . import debtors, expenses, exports, income, periods, printing
from .authority import may_approve, may_read, may_record
from .models import Expense, ExpenseCategory, ExpenseMethod, ExportKind, MoneySettings

router = Router(auth=session_auth)

_NOT_HERE = "No such page."
_MAY_NOT_RECORD = "Expenses are recorded and reversed by the bursar or an administrator."
#: How many classes the overview names.
MOST_OWING = 5


# -- shapes -------------------------------------------------------------------


class MessageOut(Schema):
    detail: str


class TermOut(Schema):
    term_id: int
    term: str
    is_current: bool


class ClassOut(Schema):
    key: str
    name: str


class OwingClassOut(Schema):
    key: str
    name: str
    students: int
    owed_kobo: int


class OverviewOut(Schema):
    """No child is named here: a proprietor may open it in front of other people."""

    term_id: Optional[int] = None
    term: Optional[str] = None
    days: str = ""
    received_kobo: int = 0
    spent_kobo: int = 0
    owed_kobo: int = 0
    owing: int = 0
    left_kobo: int = 0
    left: int = 0
    unplaced_kobo: int = 0
    unplaced: int = 0
    classes: List[OwingClassOut] = []
    waiting: int = 0
    waiting_kobo: int = 0
    may_record: bool = False
    may_approve: bool = False


class SumsOut(Schema):
    brought_forward_kobo: int
    billed_kobo: int
    discounts_kobo: int
    paid_kobo: int
    owed_kobo: int


class DebtorOut(SumsOut):
    student_membership_id: int
    student: str
    reference: str
    class_name: str
    guardian: str
    phone: str
    last_payment_on: Optional[date]


class SectionOut(Schema):
    key: str
    title: str
    totals: SumsOut
    rows: List[DebtorOut]


class WorkingOut(Schema):
    label: str
    kobo: int


class DebtorsOut(Schema):
    terms: List[TermOut]
    term_id: Optional[int] = None
    classes: List[ClassOut]
    sections: List[SectionOut] = []
    totals: Optional[SumsOut] = None
    working: List[WorkingOut] = []
    narrowed: bool = False


class DebtorsQuery(Schema):
    term_id: Optional[int] = None
    #: A class's id, "left", "none", or "" for the whole school.
    section: str = ""
    #: Naira, as typed.
    least: str = ""
    earlier_only: bool = False


class PeriodQuery(Schema):
    term_id: Optional[int] = None
    start: Optional[date] = None
    end: Optional[date] = None


class ColumnOut(Schema):
    label: str
    days: str
    payments_kobo: int
    payments_reversed_kobo: int
    refunds_kobo: int
    received_kobo: int
    spent_kobo: int
    left_kobo: int
    billed_kobo: int
    owed_kobo: int
    waiting: int
    waiting_kobo: int
    unmatched: int
    unmatched_kobo: int


class CategoryLineOut(Schema):
    name: str
    now_kobo: int
    previous_kobo: int = 0


class IncomeOut(Schema):
    terms: List[TermOut]
    term_id: Optional[int] = None
    label: str = income.LABEL
    now: Optional[ColumnOut] = None
    previous: Optional[ColumnOut] = None
    categories: List[CategoryLineOut] = []


class CategoryOut(Schema):
    category_id: int
    name: str
    is_salaries: bool


class ReceiptOut(Schema):
    #: "ready", "pending", or "failed" with why.
    state: str
    problem: str = ""
    is_pdf: bool = False


class ExpenseOut(Schema):
    expense_id: int
    spent_on: date
    category: str
    salary_month: Optional[date]
    description: str
    paid_to: str
    method: str
    amount_kobo: int
    recorded_by: str
    recorded_at: datetime
    #: "counted", "waiting", "reversed" or "reversal".
    status: str
    #: Does it count in the reports?
    counts: bool
    reverses: Optional[int] = None
    reason: str = ""
    reversed_reason: str = ""
    reversed_by: str = ""
    approved_by: str = ""
    receipt: Optional[ReceiptOut] = None
    may_reverse: bool = False
    may_approve: bool = False


class MethodOut(Schema):
    value: str
    label: str


class ExpensesOut(Schema):
    terms: List[TermOut]
    term_id: Optional[int] = None
    days: str = ""
    spent_kobo: int = 0
    rows: List[ExpenseOut] = []
    categories: List[CategoryOut] = []
    methods: List[MethodOut] = []
    may_record: bool = False
    may_approve: bool = False
    expenses_need_approval: bool = False


class ReasonIn(Schema):
    reason: str = ""


class NameIn(Schema):
    name: str = ""


class SettingIn(Schema):
    expenses_need_approval: bool


# -- who is asking, and about what --------------------------------------------


def _reader(request):
    """The school, for somebody who may read its money. The flat 404 for everybody else,
    before any read."""
    school = getattr(request, "school", None)
    if school is None or not may_read(request.user, school):
        raise Http404(_NOT_HERE)
    return school


def _terms_out(terms):
    # Newest first: the picker's order.
    return [TermOut(term_id=t.pk, term=str(t), is_current=t.is_current) for t in reversed(terms)]


def _term(terms, term_id):
    if term_id is None:
        return periods.current(terms)
    found = next((t for t in terms if t.pk == term_id), None)
    if found is None:
        raise Http404(_NOT_HERE)
    return found


class _Refused(Exception):
    """A question that cannot be answered as typed. A sentence for the person, 422."""


def _period(terms, asked) -> Optional[periods.Period]:
    if asked.start or asked.end:
        if not (asked.start and asked.end):
            raise _Refused("Give both dates: the first day and the last day.")
        if asked.end < asked.start:
            raise _Refused("The last day is before the first day.")
        return periods.Period(asked.start, asked.end)
    term = _term(terms, asked.term_id)
    return periods.of_term(terms, term) if term is not None else None


def _filters(asked) -> debtors.Filters:
    least = 0
    if asked.least.strip():
        try:
            least = kobo_from_naira(asked.least)
        except NotAnAmount as exc:
            raise _Refused(str(exc))
    if asked.section and asked.section not in (debtors.LEFT, debtors.UNPLACED):
        if not asked.section.isdecimal() or not ClassGroup.objects.filter(
            pk=int(asked.section), hidden_by_section=False
        ).exists():
            raise Http404(_NOT_HERE)
    return debtors.Filters(section=asked.section, least_kobo=least, earlier_only=asked.earlier_only)


# -- the overview -------------------------------------------------------------


@router.get("/overview/", response={200: OverviewOut, 404: MessageOut})
def overview(request):
    school = _reader(request)
    terms = periods.in_order()
    term = periods.current(terms)
    who = {"may_record": may_record(request.user, school), "may_approve": may_approve(request.user, school)}
    waiting = list(Expense.objects.waiting().order_by().values_list("amount_kobo", flat=True))
    who |= {"waiting": len(waiting), "waiting_kobo": sum(waiting)}
    if term is None:
        return OverviewOut(**who)
    period = periods.of_term(terms, term)
    column = income.money(period)
    owing = debtors.totals_by_section(school, term, terms)
    by_key = {s.key: s for s in owing.sections}
    classes = [s for s in owing.sections if s.key not in (debtors.LEFT, debtors.UNPLACED)]
    classes.sort(key=lambda s: -s.totals["owed_kobo"])

    def held(key):
        section = by_key.get(key)
        return (section.totals["owed_kobo"], len(section.rows)) if section else (0, 0)

    (left_kobo, left), (unplaced_kobo, unplaced) = held(debtors.LEFT), held(debtors.UNPLACED)
    return OverviewOut(
        term_id=term.pk, term=str(term), days=period.days,
        received_kobo=column.received_kobo, spent_kobo=column.spent_kobo,
        owed_kobo=owing.totals["owed_kobo"], owing=len(owing.rows),
        left_kobo=left_kobo, left=left, unplaced_kobo=unplaced_kobo, unplaced=unplaced,
        classes=[
            OwingClassOut(key=s.key, name=s.title, students=len(s.rows), owed_kobo=s.totals["owed_kobo"])
            for s in classes[:MOST_OWING]
        ],
        **who,
    )


# -- the debtor list ----------------------------------------------------------


@router.get("/debtors/", response={200: DebtorsOut, 404: MessageOut, 422: MessageOut})
def debtor_list(request, asked: Query[DebtorsQuery]):
    school = _reader(request)
    terms = periods.in_order()
    term = _term(terms, asked.term_id)
    classes = [ClassOut(key=str(g.pk), name=g.name) for g in ClassGroup.objects.filter(hidden_by_section=False).order_by("level", "name", "pk")]
    out = DebtorsOut(terms=_terms_out(terms), classes=classes)
    if term is None:
        return 200, out
    try:
        filters = _filters(asked)
    except _Refused as exc:
        return 422, MessageOut(detail=str(exc))
    found = debtors.build(school, term, filters, terms=terms)
    out.term_id = term.pk
    out.narrowed = bool(filters)
    out.sections = [
        SectionOut(key=s.key, title=s.title, totals=SumsOut(**s.totals), rows=[DebtorOut(**vars(d)) for d in s.rows])
        for s in found.sections
    ]
    out.totals = SumsOut(**found.totals)
    if found.working is not None:
        out.working = [
            WorkingOut(label=label, kobo=getattr(found.working, name)) for label, name in exports.WORKING_LINES
        ]
    return 200, out


def _narrowed(filters) -> str:
    """The filters in words, for the PDF's head and the export record."""
    from .amounts import naira

    words = []
    if filters.section == debtors.LEFT:
        words.append(debtors.LEFT_TITLE)
    elif filters.section == debtors.UNPLACED:
        words.append(debtors.UNPLACED_TITLE)
    elif filters.section:
        words.append(ClassGroup.objects.get(pk=int(filters.section)).name)
    if filters.least_kobo:
        words.append(f"owing {naira(filters.least_kobo)} or more")
    if filters.earlier_only:
        words.append("owing from earlier terms")
    return ", ".join(words)


def _file(content, name, content_type):
    response = HttpResponse(content, content_type=content_type)
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


_CSV = "text/csv; charset=utf-8"


def _csv(request, school, kind, covering, columns, rows, after, count=None):
    content = exports.take(
        request.user, kind=kind, format="csv", covering=covering, rows=len(rows) if count is None else count,
        make=lambda: exports.write_csv(columns, [*rows, *after]),
    )
    return _file(content, exports.filename(school, f"{ExportKind(kind).label} {covering}", "csv"), _CSV)


@router.post("/debtors/{file_format}/", response={200: None, 404: MessageOut, 422: MessageOut})
def debtor_file(request, file_format: str, asked: DebtorsQuery):
    school = _reader(request)
    terms = periods.in_order()
    term = _term(terms, asked.term_id)
    if term is None or file_format not in ("csv", "pdf"):
        raise Http404(_NOT_HERE)
    try:
        filters = _filters(asked)
    except _Refused as exc:
        return 422, MessageOut(detail=str(exc))
    found = debtors.build(school, term, filters, terms=terms)
    narrowed = _narrowed(filters)
    covering = f"{term}{f', {narrowed}' if narrowed else ''}"
    if file_format == "csv":
        columns, rows, after, count = exports.debtor_list(found)
        return _csv(request, school, ExportKind.DEBTORS, covering, columns, rows, after, count)
    content = exports.take(
        request.user, kind=ExportKind.DEBTORS, format="pdf", covering=covering, rows=len(found.rows),
        make=lambda: printing.render(found, school=school, narrowed=narrowed, today=timezone.localdate()),
    )
    return _file(content, exports.filename(school, f"Debtor list {covering}", "pdf"), "application/pdf")


# -- income and expenses ------------------------------------------------------


def _column_out(column) -> ColumnOut:
    names = [n for n in ColumnOut.model_fields if n not in ("label", "days")]
    return ColumnOut(
        label=column.period.label, days=column.period.days, **{n: getattr(column, n) for n in names}
    )


@router.get("/income/", response={200: IncomeOut, 404: MessageOut, 422: MessageOut})
def income_and_expenses(request, asked: Query[PeriodQuery]):
    school = _reader(request)
    terms = periods.in_order()
    try:
        period = _period(terms, asked)
    except _Refused as exc:
        return 422, MessageOut(detail=str(exc))
    out = IncomeOut(terms=_terms_out(terms))
    if period is None:
        return 200, out
    report = income.build(school, period, terms)
    out.term_id = period.term.pk if period.term is not None else None
    out.now = _column_out(report.now)
    out.previous = _column_out(report.previous) if report.previous is not None else None
    out.categories = [
        CategoryLineOut(
            name=k.name, now_kobo=report.now.spent.get(k.pk, 0),
            previous_kobo=report.previous.spent.get(k.pk, 0) if report.previous is not None else 0,
        )
        for k in report.categories
    ]
    return 200, out


@router.post("/files/{kind}/", response={200: None, 404: MessageOut, 422: MessageOut})
def period_file(request, kind: str, asked: PeriodQuery):
    """The CSV of payments, of expenses, or of the income and expenses report."""
    school = _reader(request)
    terms = periods.in_order()
    try:
        period = _period(terms, asked)
    except _Refused as exc:
        return 422, MessageOut(detail=str(exc))
    if period is None or kind not in (ExportKind.PAYMENTS, ExportKind.EXPENSES, ExportKind.INCOME):
        raise Http404(_NOT_HERE)
    if kind == ExportKind.PAYMENTS:
        table = exports.payments(school, period)
    elif kind == ExportKind.EXPENSES:
        table = exports.expenses(period)
    else:
        table = exports.income_report(income.build(school, period, terms))
    return _csv(request, school, kind, period.covering, *table)


# -- expenses -----------------------------------------------------------------


def _receipts(rows) -> dict:
    """`{key: ReceiptOut}` for the receipts named by `rows`, in one read."""
    out = {}
    for key, stored in files.find_many([e.receipt_key for e in rows if e.receipt_key]).items():
        state = "ready" if stored.state == State.READY else stored.state
        if stored.state == State.PENDING:
            files.nudge(stored)
        out[key] = ReceiptOut(state=state, problem=stored.error, is_pdf=stored.has("document.pdf"))
    return out


def _expenses_out(rows, user, school) -> List[ExpenseOut]:
    ids = [e.pk for e in rows]
    counted = set(Expense.objects.counted().filter(pk__in=ids).values_list("pk", flat=True))
    reversals = {e.reverses_id: e for e in Expense.objects.filter(reverses_id__in=ids)}
    receipts = _receipts(rows)
    recorder, approver = may_record(user, school), may_approve(user, school)
    out = []
    for e in rows:
        undone = reversals.get(e.pk)
        approval = getattr(e, "approval", None)
        waiting = e.reverses_id is None and undone is None and e.needs_approval and approval is None
        status = "reversal" if e.reverses_id else "reversed" if undone else "waiting" if waiting else "counted"
        out.append(ExpenseOut(
            expense_id=e.pk, spent_on=e.spent_on, category=e.category.name, salary_month=e.salary_month,
            description=e.description, paid_to=e.paid_to, method=e.get_method_display(),
            amount_kobo=e.amount_kobo, recorded_by=e.recorded_by_name, recorded_at=e.recorded_at,
            status=status, counts=e.pk in counted, reverses=e.reverses_id, reason=e.reason,
            reversed_reason=undone.reason if undone else "", reversed_by=undone.recorded_by_name if undone else "",
            approved_by=approval.approved_by_name if approval else "",
            receipt=receipts.get(e.receipt_key) or (ReceiptOut(state="failed") if e.receipt_key else None),
            may_reverse=recorder and e.reverses_id is None and undone is None,
            may_approve=approver and waiting and e.recorded_by_id != user.pk,
        ))
    return out


def _one(request, school, expense) -> ExpenseOut:
    row = Expense.objects.select_related("category", "approval").get(pk=expense.pk)
    return _expenses_out([row], request.user, school)[0]


@router.get("/expenses/", response={200: ExpensesOut, 404: MessageOut, 422: MessageOut})
def expense_list(request, asked: Query[PeriodQuery], waiting: bool = False):
    """A period's expenses, newest first; or, with `waiting`, every one still to be
    approved, whatever its date."""
    school = _reader(request)
    terms = periods.in_order()
    try:
        period = _period(terms, asked)
    except _Refused as exc:
        return 422, MessageOut(detail=str(exc))
    out = ExpensesOut(
        terms=_terms_out(terms),
        categories=[
            CategoryOut(category_id=c.pk, name=c.name, is_salaries=c.is_salaries)
            for c in ExpenseCategory.objects.all()
        ],
        methods=[MethodOut(value=value, label=label) for value, label in ExpenseMethod.choices],
        may_record=may_record(request.user, school),
        may_approve=may_approve(request.user, school),
        expenses_need_approval=MoneySettings.here().expenses_need_approval,
    )
    rows = Expense.objects.select_related("category", "approval")
    if waiting:
        rows = rows.waiting()
    elif period is not None:
        rows = rows.filter(**period.on("spent_on"))
        out.term_id = period.term.pk if period.term is not None else None
        out.days = period.days
    out.rows = _expenses_out(list(rows), request.user, school)
    out.spent_kobo = sum(e.amount_kobo for e in out.rows if e.counts)
    return 200, out


def _day(text, what) -> date:
    try:
        return date.fromisoformat(str(text or "").strip())
    except ValueError:
        raise _Refused(f"Give the {what}.")


def _month(text) -> Optional[date]:
    text = str(text or "").strip()
    return _day(f"{text}-01", "month these salaries are for") if text else None


@router.post(
    "/expenses/",
    response={200: ExpenseOut, 201: ExpenseOut, 403: MessageOut, 404: MessageOut, 409: MessageOut, 422: MessageOut},
)
def record_expense(request):
    """Record an expense from the form, with its receipt if it has one: 201, or 200 when
    this form had already recorded it.

    The form is read by hand, after the authority check, so somebody with no part in the
    school's money gets the 404 and never a list of the fields.
    """
    school = _reader(request)
    if not may_record(request.user, school):
        return 403, MessageOut(detail=_MAY_NOT_RECORD)
    data = request.POST
    try:
        try:
            form_key = UUID(data.get("form_key", ""))
        except ValueError:
            raise _Refused("Reload the page and enter the expense again.")
        category = None
        if data.get("category_id", "").isdigit():
            category = ExpenseCategory.objects.filter(pk=int(data["category_id"])).first()
        if category is None:
            raise _Refused("Choose what kind of expense this is.")
        expense, recorded = expenses.record(
            request.user,
            spent_on=_day(data.get("spent_on"), "date the money was spent"),
            category=category,
            description=data.get("description", ""),
            amount_kobo=kobo_from_naira(data.get("amount", "")),
            paid_to=data.get("paid_to", ""),
            method=data.get("method", ""),
            form_key=form_key,
            salary_month=_month(data.get("salary_month")) if category.is_salaries else None,
            receipt=request.FILES.get("receipt"),
        )
    except expenses.FormAlreadyUsed as exc:
        return 409, MessageOut(detail=str(exc))
    except (_Refused, NotAnAmount, expenses.ExpenseRefused, files.UploadRefused) as exc:
        return 422, MessageOut(detail=str(exc))
    return 201 if recorded else 200, _one(request, school, expense)


@router.post(
    "/expenses/{int:expense_id}/reverse/",
    response={201: ExpenseOut, 403: MessageOut, 404: MessageOut, 422: MessageOut},
)
def reverse_expense(request, expense_id: int, payload: ReasonIn):
    school = _reader(request)
    if not may_record(request.user, school):
        return 403, MessageOut(detail=_MAY_NOT_RECORD)
    try:
        return 201, _one(request, school, expenses.reverse(request.user, expense_id, reason=payload.reason))
    except expenses.ExpenseRefused as exc:
        return 422, MessageOut(detail=str(exc))


@router.post(
    "/expenses/{int:expense_id}/approve/",
    response={201: ExpenseOut, 403: MessageOut, 404: MessageOut, 422: MessageOut},
)
def approve_expense(request, expense_id: int):
    school = _reader(request)
    try:
        approval = expenses.approve(request.user, school, expense_id)
    except expenses.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    except expenses.ExpenseRefused as exc:
        return 422, MessageOut(detail=str(exc))
    return 201, _one(request, school, approval.expense)


@router.get("/expenses/{int:expense_id}/receipt/", response={404: MessageOut})
def receipt(request, expense_id: int):
    """The receipt itself: a photo in the browser, or the PDF as a file."""
    _reader(request)
    expense = Expense.objects.filter(pk=expense_id).exclude(receipt_key="").first()
    stored = files.find(expense.receipt_key) if expense is not None else None
    if stored is None or stored.state != State.READY:
        raise Http404(_NOT_HERE)
    variant = "document.pdf" if stored.has("document.pdf") else "full.webp"
    return file_views.send(
        stored, variant, cache_control=file_views.PRIVATE, download_name=f"receipt-{expense.pk}.pdf"
    )


# -- the school's choices -----------------------------------------------------


@router.post("/categories/", response={201: CategoryOut, 403: MessageOut, 404: MessageOut, 422: MessageOut})
def add_category(request, payload: NameIn):
    school = _reader(request)
    if not may_record(request.user, school):
        return 403, MessageOut(detail=_MAY_NOT_RECORD)
    try:
        category = expenses.add_category(request.user, school, payload.name)
    except expenses.ExpenseRefused as exc:
        return 422, MessageOut(detail=str(exc))
    return 201, CategoryOut(category_id=category.pk, name=category.name, is_salaries=category.is_salaries)


@router.post(
    "/categories/{int:category_id}/",
    response={200: CategoryOut, 403: MessageOut, 404: MessageOut, 422: MessageOut},
)
def rename_category(request, category_id: int, payload: NameIn):
    school = _reader(request)
    if not may_record(request.user, school):
        return 403, MessageOut(detail=_MAY_NOT_RECORD)
    category = ExpenseCategory.objects.filter(pk=category_id).first()
    if category is None:
        raise Http404(_NOT_HERE)
    try:
        category = expenses.rename_category(request.user, school, category, payload.name)
    except expenses.ExpenseRefused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, CategoryOut(category_id=category.pk, name=category.name, is_salaries=category.is_salaries)


@router.post("/settings/", response={200: SettingIn, 403: MessageOut, 404: MessageOut})
def settings(request, payload: SettingIn):
    school = _reader(request)
    try:
        row = expenses.set_approval(request.user, school, payload.expenses_need_approval)
    except expenses.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    return 200, SettingIn(expenses_need_approval=row.expenses_need_approval)
