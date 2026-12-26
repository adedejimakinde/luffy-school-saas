"""A month's payroll: the draft, the adjustments, and approving it. `docs/payroll.md`.

A draft stores no figures. `build()` works them out from the records each time, so what is on
the screen is what the records say now, and `mark` is the fingerprint of it. `approve_as()`
is handed the mark of the figures the administrator was looking at, works them out again
under locks, and refuses when the two differ. In one transaction it then writes the lines,
stamps the adjustments and locks the run.
"""

import calendar
import hashlib
import json
from dataclasses import dataclass, field
from datetime import date

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from audit import log
from fees.money import NotAnAmount, kobo_from_naira
from money.amounts import naira

from . import authority, figures, rates
from .models import (
    Adjustment, Employment, PayChange, PayItem, PayrollLine, PayrollRun, PayrollSettings, RunState, StaffRecord,
)
from .records import NotAllowed, RecordRefused

MAY_NOT_PREPARE = "Payroll is prepared by an administrator, or by the bursar if the school allows it."
ONLY_ADMIN = "Only an administrator can approve payroll."


class RunRefused(RecordRefused):
    """It cannot be done as asked. The message is a sentence for the person."""


class FiguresMoved(RunRefused):
    """The figures are not the ones that were on the screen."""


def next_month(month: date) -> date:
    return date(month.year + month.month // 12, month.month % 12 + 1, 1)


def month_end(month: date) -> date:
    return month.replace(day=calendar.monthrange(month.year, month.month)[1])


def rules_for(month: date, settings=None) -> figures.Rules:
    settings = settings or PayrollSettings.here()
    law = rates.for_month(month)
    return figures.Rules(
        rates=law, pension=settings.pension_applies,
        # The minimum holds whatever was saved before the law last changed.
        employer=max(settings.pension_employer_rate, law.least_employer),
        employee=max(settings.pension_employee_rate, law.least_employee),
        nhf=settings.nhf_applies, itf=settings.itf_applies,
    )


# -- working it out ------------------------------------------------------------


@dataclass
class Person:
    staff: StaffRecord
    figures: dict
    warnings: list = field(default_factory=list)


@dataclass
class Draft:
    run: PayrollRun
    rules: figures.Rules
    people: list
    #: Employed this month, with no pay set, so not in the run.
    left_out: list
    changes: list
    mark: str = ""

    @property
    def lines(self):
        return [p.figures for p in self.people]

    @property
    def totals(self) -> dict:
        return {**figures.totals(self.lines), **figures.employer_charges(self.lines, self.rules), "staff": len(self.people)}

    @property
    def below_nothing(self) -> list:
        return [p for p in self.people if p.figures["net_kobo"] < 0]


def _times_taken(items) -> dict:
    """`{item id: how many locked runs took it}`, for deductions that end after a number of months."""
    counted = {i.pk for i in items if i.months}
    if not counted:
        return {}
    taken = dict.fromkeys(counted, 0)
    for line in PayrollLine.objects.filter(staff_id__in={i.staff_id for i in items if i.months}).values_list("figures", flat=True):
        for d in line["deductions"]:
            if d["item"] in taken:
                taken[d["item"]] += 1
    return taken


def _still_due(item, month, taken) -> bool:
    if item.last_month and item.last_month < month:
        return False
    return not (item.months and taken.get(item.pk, 0) >= item.months)


def _pay(staff, items, once, employed) -> figures.Pay:
    if not employed:
        return figures.Pay(once=once)
    lines = {
        kind: tuple(figures.Item(i.name, i.amount_kobo, i.pk) for i in items if i.kind == kind)
        for kind in PayItem.Kind.values
    }
    return figures.Pay(
        basic=staff.basic_kobo, housing=staff.housing_kobo, transport=staff.transport_kobo,
        allowances=lines[PayItem.Kind.ALLOWANCE], deductions=lines[PayItem.Kind.DEDUCTION],
        nhis=staff.nhis_kobo, nhf=staff.nhf_opted_in, rent_year=staff.rent_year_kobo, rent_proved=staff.rent_proved,
        once=once,
    )


def _day(day) -> str:
    return f"{day.day} {day:%B %Y}"


def _part_month(staff, month, regular, adjusted):
    """The warning for somebody who joined or left inside the month, with a suggested deduction
    by calendar days. Nothing is taken off until somebody chooses to."""
    end = month_end(month)
    started, left = staff.starts_on > month, bool(staff.ends_on and staff.ends_on < end)
    if not (started or left):
        return None
    first = max(staff.starts_on, month)
    last = min(staff.ends_on or end, end)
    days, here = end.day, (last - first).days + 1
    said = " and ".join(
        ([f"started on {_day(staff.starts_on)}"] if started else []) + ([f"left on {_day(staff.ends_on)}"] if left else [])
    )
    warning = {"key": "part-month", "text": f"{staff.full_name} {said}. "}
    if adjusted:
        warning["text"] += "An adjustment for the part month is in this run."
        return warning
    warning["text"] += (
        f"The full month's pay is used. By calendar days they were here for {here} of {days}, so a deduction "
        f"would be {naira(figures.rounded(regular * (days - here), days))}. Use it, change it or leave it."
    )
    warning["suggested_kobo"] = figures.rounded(regular * (days - here), days)
    warning["name"] = f"Part month: {here} of {days} days"
    warning["reason"] = said[0].upper() + said[1:]
    return warning


def _warnings(staff, worked, month, rules, before, adjusted, employed) -> list:
    out = []

    def warn(key, text):
        out.append({"key": key, "text": text})

    if worked["net_kobo"] < 0:
        warn("below-nothing", f"{staff.full_name}'s deductions are more than their pay. Put this right before approving.")
    if employed:
        part = _part_month(staff, month, worked["regular_kobo"], adjusted)
        if part:
            out.append(part)
        if staff.employment == Employment.FULL_TIME and worked["regular_kobo"] < rules.rates.minimum_wage_kobo:
            warn("minimum-wage", f"{staff.full_name} is full time on less than the minimum wage of "
                                 f"{naira(rules.rates.minimum_wage_kobo)} a month.")
    if not (staff.account_number and staff.bank_name):
        warn("no-bank", f"{staff.full_name} has no bank account here, so the bank file leaves them out.")
    if worked["paye_kobo"] and not staff.tax_id:
        warn("no-tax-id", f"{staff.full_name} pays tax and has no Tax ID or NIN here.")
    if worked["pension_employee_kobo"] and not (staff.rsa_pin and staff.pfa):
        warn("no-rsa", f"{staff.full_name} pays pension and has no RSA PIN or fund administrator here.")
    if worked["nhf_kobo"] and not staff.nhf_number:
        warn("no-nhf", f"{staff.full_name} pays NHF and has no NHF number here.")
    if worked["tax"]["not_given_back_kobo"]:
        warn("tax-back", f"{staff.full_name}'s adjustment would give back {naira(worked['tax']['not_given_back_kobo'])} more tax "
                         "than this month takes. PAYE stops at nothing. Ask your tax adviser how to claim the rest.")
    if before is None:
        warn("first-time", f"{staff.full_name} is being paid here for the first time.")
    return out


def build(run: PayrollRun, *, lock=False) -> Draft:
    """The draft as the records stand now."""
    month, end = run.month, month_end(run.month)
    rules = rules_for(month)
    waiting = Adjustment.objects.filter(run__isnull=True).filter(Q(part_month__isnull=True) | Q(part_month=month))
    records = StaffRecord.objects.all()
    if lock:
        waiting, records = waiting.select_for_update(), records.select_for_update()
    by_staff = {}
    for a in waiting:
        by_staff.setdefault(a.staff_id, []).append(a)
    here = list(
        records.filter(
            Q(starts_on__lte=end) & (Q(ends_on__isnull=True) | Q(ends_on__gte=month)) | Q(pk__in=by_staff)
        )
    )
    items = list(PayItem.objects.filter(staff__in=here))
    taken = _times_taken(items)
    mine = {}
    for item in items:
        if _still_due(item, month, taken):
            mine.setdefault(item.staff_id, []).append(item)
    paid_before = set(PayrollLine.objects.values_list("staff_id", flat=True).distinct())

    people, left_out = [], []
    for staff in here:
        employed = staff.starts_on <= end and (staff.ends_on is None or staff.ends_on >= month)
        adjustments = by_staff.get(staff.pk, [])
        once = tuple(figures.Once(a.name, a.amount_kobo, a.taxable, a.reason, a.pk) for a in adjustments)
        worked = figures.work_out(_pay(staff, mine.get(staff.pk, []), once, employed), rules)
        if not worked["regular_kobo"] and not once:
            left_out.append(staff)
            continue
        adjusted = any(a.part_month == month for a in adjustments)
        before = staff.pk if staff.pk in paid_before else None
        people.append(Person(staff, worked, _warnings(staff, worked, month, rules, before, adjusted, employed)))

    last = PayrollRun.objects.filter(state=RunState.LOCKED).order_by("-month").first()
    changes = list(PayChange.objects.filter(pk__gt=last.changes_to if last else 0).select_related("staff"))
    draft = Draft(run, rules, people, left_out, changes)
    draft.mark = _mark(draft)
    return draft


def _mark(draft) -> str:
    """A fingerprint of everything on the screen. A bank account is in it by its `PayChange`,
    never by its number, which a hash this small a secret could be guessed out of."""
    said = {
        "month": draft.run.month.isoformat(),
        "lines": [[p.staff.pk, p.staff.full_name, p.figures] for p in draft.people],
        "left_out": [s.pk for s in draft.left_out],
        "totals": draft.totals,
        "changes": max((c.pk for c in draft.changes), default=0),
    }
    return hashlib.sha256(json.dumps(said, sort_keys=True).encode()).hexdigest()


# -- preparing -----------------------------------------------------------------


def _require(allowed, actor, school, sentence):
    if not allowed(actor, school):
        raise NotAllowed(sentence)


def months_to_run(today=None) -> list:
    """The months a draft may be started for, newest first."""
    this = (today or timezone.localdate()).replace(day=1)
    last = PayrollRun.objects.filter(state=RunState.LOCKED).order_by("-month").first()
    month, out = next_month(last.month) if last else date(2026, 1, 1), []
    while month <= this:
        out.append(month)
        month = next_month(month)
    return out[::-1][:12]


def prepare_as(actor, school, month: date) -> PayrollRun:
    _require(authority.may_prepare, actor, school, MAY_NOT_PREPARE)
    month = month.replace(day=1)
    open_ = PayrollRun.objects.filter(state=RunState.DRAFT).first()
    if open_ is not None:
        raise RunRefused(f"{open_} is still a draft. Approve it or discard it first.")
    if month > timezone.localdate():
        raise RunRefused("That month has not started yet.")
    last = PayrollRun.objects.filter(state=RunState.LOCKED).order_by("-month").first()
    if last is not None and month <= last.month:
        raise RunRefused(
            f"Payroll is approved up to {last.month:%B %Y}. Put a mistake right with an adjustment in the next run."
        )
    try:
        rates.for_month(month)
        with transaction.atomic():
            run = PayrollRun.objects.create(
                month=month, prepared_by_id=actor.pk, prepared_by_name=log.name_of(actor)[:255]
            )
            log.record(actor, school, action="prepared", kind="payroll-run", item=run,
                       summary=f"Started the draft payroll for {month:%B %Y}.")
    except rates.NoRates as exc:
        raise RunRefused(str(exc))
    except IntegrityError:
        raise RunRefused("Somebody has just started a draft. Open the page again to see it.")
    return run


def _draft(run_id, *, lock=False) -> PayrollRun:
    rows = PayrollRun.objects.select_for_update() if lock else PayrollRun.objects
    run = rows.filter(pk=run_id).first()
    if run is None:
        raise RunRefused("There is no such payroll run.")
    if run.is_locked:
        raise RunRefused(f"{run} is approved and locked. Put a mistake right with an adjustment in the next run.")
    return run


@transaction.atomic
def discard_as(actor, school, run_id):
    """Throw a draft away. It holds no figures, and adjustments wait for the next one."""
    _require(authority.may_prepare, actor, school, MAY_NOT_PREPARE)
    run = _draft(run_id, lock=True)
    log.record(actor, school, action="discarded", kind="payroll-run", item=run,
               summary=f"Discarded the draft payroll for {run.month:%B %Y}.")
    run.delete()


# -- adjustments ---------------------------------------------------------------


def _words(value, sentence, at_most):
    text = " ".join(str(value or "").split())
    if not text:
        raise RunRefused(sentence)
    if len(text) > at_most:
        raise RunRefused(f"Keep it to {at_most} letters or fewer.")
    return text


@transaction.atomic
def adjust_as(actor, school, staff_id, *, name, amount, takes_away, reason, taxable=True, part_month=None) -> Adjustment:
    """A one-time amount for the next run, with its reason."""
    _require(authority.may_prepare, actor, school, MAY_NOT_PREPARE)
    staff = StaffRecord.objects.select_for_update().filter(pk=staff_id).first()
    if staff is None:
        raise RunRefused("Choose who it is for.")
    name = _words(name, "Give the adjustment a name, as it should read on the payslip.", 60)
    reason = _words(reason, "Say why. The reason is kept with it.", 255)
    try:
        kobo = kobo_from_naira(amount)
    except NotAnAmount as exc:
        raise RunRefused(str(exc))
    if part_month and Adjustment.objects.filter(staff=staff, part_month=part_month).exists():
        raise RunRefused("There is already an adjustment for that part month.")
    row = Adjustment.objects.create(
        staff=staff, name=name, amount_kobo=-kobo if takes_away else kobo, taxable=bool(taxable), reason=reason,
        part_month=part_month, added_by_id=actor.pk, added_by_name=log.name_of(actor)[:255],
    )
    log.record(actor, school, action="added", kind="payroll-adjustment", item=staff,
               summary=f"Added an adjustment for {staff.full_name} to the next payroll: {name}. Reason: {reason}")
    return row


@transaction.atomic
def take_off_as(actor, school, adjustment_id):
    _require(authority.may_prepare, actor, school, MAY_NOT_PREPARE)
    row = Adjustment.objects.select_for_update().select_related("staff").filter(pk=adjustment_id).first()
    if row is None or row.run_id is not None:
        raise RunRefused("That adjustment is not waiting any more.")
    log.record(actor, school, action="removed", kind="payroll-adjustment", item=row.staff,
               summary=f"Took off an adjustment for {row.staff.full_name}: {row.name}.")
    row.delete()


# -- approving -----------------------------------------------------------------

#: Copied to the line as they are that day.
FROZEN = ("full_name", "staff_number", "job", "bank_name", "account_name", "account_number", "tax_id", "pfa",
          "rsa_pin", "nhf_number")


@transaction.atomic
def approve_as(actor, school, run_id, mark) -> PayrollRun:
    """Write the lines, stamp the adjustments and lock the run, together or not at all."""
    _require(authority.may_run, actor, school, ONLY_ADMIN)
    run = _draft(run_id, lock=True)
    draft = build(run, lock=True)
    if draft.mark != mark:
        raise FiguresMoved("Something has changed since you opened this page. Look at the new figures, then approve.")
    if not draft.people:
        raise RunRefused("There is nobody to pay in this run.")
    if draft.below_nothing:
        raise RunRefused(f"{draft.below_nothing[0].staff.full_name}'s deductions are more than their pay. Put that right first.")
    PayrollLine.objects.bulk_create(
        PayrollLine(run=run, staff=p.staff, figures=p.figures, net_kobo=p.figures["net_kobo"],
                    **{name: getattr(p.staff, name) for name in FROZEN})
        for p in draft.people
    )
    used = [a["adjustment"] for p in draft.people for a in p.figures["adjustments"]]
    Adjustment.objects.filter(pk__in=used).update(run=run)
    run.state = RunState.LOCKED
    run.approved_by_id, run.approved_by_name = actor.pk, log.name_of(actor)[:255]
    run.approved_at = timezone.now()
    run.totals = draft.totals
    before = PayrollRun.objects.filter(state=RunState.LOCKED).order_by("-month").first()
    run.changes_to = max([c.pk for c in draft.changes] + [before.changes_to if before else 0])
    run.save()
    log.record(actor, school, action="approved", kind="payroll-run", item=run,
               summary=f"Approved and locked the payroll for {run.month:%B %Y}, {len(draft.people)} staff. "
                       "Payslips are open to staff.")
    return run


__all__ = [
    "Draft", "FiguresMoved", "RunRefused", "adjust_as", "approve_as", "build", "discard_as", "month_end",
    "months_to_run", "next_month", "prepare_as", "rules_for", "take_off_as",
]
