"""Putting a pupil on a bus, moving them and taking them off, and what each does to the bill.

`docs/transport.md`, "The fee" and "Moving or removing a pupil", is the contract:

- A pupil's first place in a term charges the route's fee for the whole term, once.
- A move ends one place and starts another. The new fee is its own charge, and the old
  charge stays unless the bursar credits some or all of it, with a reason.
- **Nothing here changes a ledger row or writes one directly.** A charge goes through
  `fees.services.charge()` and a credit through `fees.services.discount_once()`.

`preview_as()` and the two writes read the same `Plan`, so the figures a bursar is shown are
the ones the save works from; and a save whose total is no longer the one they were shown is
refused (`TheTotalMoved`), with nothing written.

The place, its charge, its credit and the audit row are one transaction. The pupil's own row
is locked first, so two saves for one pupil are taken one after the other.
"""

from dataclasses import dataclass
from datetime import date
from typing import Optional

from django.db import connection, transaction
from django.utils import timezone

from academics.models import Term
from accounts.models import Membership, Role
from audit import log
from fees import services as fees
from fees.models import FeeLedgerEntry

from . import access
from .models import FeeKind, Rider, RiderCharge, RiderCredit, Stop
from .refusals import NotAllowed, TheTotalMoved, TransportError

#: The longest reason, so that it fits the ledger's own line with the route's name before it.
MAX_REASON = 150

NO_TERM = "Your school has no current term yet. Ask your administrator to set one."


# -- the weeks -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Weeks:
    total: int
    gone: int

    @property
    def left(self) -> int:
        return self.total - self.gone

    def share(self, full_kobo: int) -> int:
        """`full_kobo` for the weeks left, to the nearest whole naira."""
        return (2 * full_kobo * self.left + 100 * self.total) // (200 * self.total) * 100


def weeks_of(term, day) -> Weeks:
    """A term's weeks are its days over seven, rounded up; the weeks gone are whole ones."""
    total = -(-((term.ends_on - term.starts_on).days + 1) // 7)
    gone = (day - term.starts_on).days // 7
    return Weeks(total=total, gone=max(0, min(gone, total)))


# -- what the bursar chose --------------------------------------------------------------------


KEEP, SUGGESTED, FULL, AMOUNT = "keep", "suggested", "full", "amount"


@dataclass(frozen=True)
class Choice:
    """For a credit: keep the charge, the suggestion, or an amount. For a charge: the full
    fee, the suggestion, or an amount."""

    kind: str
    amount_kobo: Optional[int] = None
    reason: str = ""


# -- what a save would do ---------------------------------------------------------------------


@dataclass(frozen=True)
class Plan:
    """Everything a save would do, worked out and not done."""

    student: Membership
    term: Term
    day: date
    weeks: Weeks
    balance_kobo: int
    #: The place that would end, if there is one, and what is left of its charge.
    current: Optional[Rider] = None
    charged_kobo: int = 0
    credit_suggested_kobo: int = 0
    #: The place that would start, if there is one.
    stop: Optional[Stop] = None
    morning: bool = False
    afternoon: bool = False
    fee_kobo: int = 0
    charge_suggested_kobo: int = 0
    #: "first", "again", "move", "stop", "same" or "end".
    act: str = "first"

    @property
    def writes_a_charge(self) -> bool:
        return self.act in ("first", "again", "move")

    @property
    def asks_charge(self) -> bool:
        return self.act in ("again", "move")

    @property
    def asks_credit(self) -> bool:
        return self.act in ("move", "end") and self.charged_kobo > 0

    def credit_of(self, choice) -> int:
        """The credit this choice gives, in kobo. Refuses one the form should not offer."""
        if not self.asks_credit:
            return 0
        if choice is None:
            raise TransportError("Choose whether to keep the old route's charge or give a credit.")
        if choice.kind == KEEP:
            return 0
        amount = self.credit_suggested_kobo if choice.kind == SUGGESTED else choice.amount_kobo
        if choice.kind not in (SUGGESTED, AMOUNT) or not amount or amount < 0:
            raise TransportError("Type the credit as an amount above zero, or keep the charge.")
        if amount > self.charged_kobo:
            raise TransportError("The credit cannot be more than the old route's charge.")
        return amount

    def charge_of(self, choice) -> int:
        """What the new place puts on the bill, in kobo."""
        if not self.writes_a_charge:
            return 0
        if not self.asks_charge:
            return self.fee_kobo
        if choice is None:
            raise TransportError("Choose what to charge for the new route.")
        if choice.kind == FULL:
            return self.fee_kobo
        amount = self.charge_suggested_kobo if choice.kind == SUGGESTED else choice.amount_kobo
        if choice.kind not in (SUGGESTED, AMOUNT) or not amount or amount < 0:
            raise TransportError("Type the charge as an amount above zero, or charge the full fee.")
        if amount > self.fee_kobo:
            raise TransportError("The charge cannot be more than the route's fee for the term.")
        return amount

    def total(self, credit=None, charge=None) -> int:
        return self.balance_kobo - self.credit_of(credit) + self.charge_of(charge)


def current_term() -> Term:
    term = Term.objects.filter(is_current=True).first()
    if term is None:
        raise TransportError(NO_TERM)
    return term


def _kind(morning, afternoon):
    return FeeKind.BOTH_WAYS if morning and afternoon else FeeKind.ONE_WAY


def _left_of(rider) -> int:
    """What a place put on the bill and nobody has undone: nothing, once it is reversed."""
    charge = RiderCharge.objects.select_related("entry").filter(rider=rider).first()
    if charge is None or FeeLedgerEntry.objects.filter(reverses_id=charge.entry_id).exists():
        return 0
    return charge.entry.amount_kobo


def _full_fee_of(rider) -> int:
    return RiderCharge.objects.filter(rider=rider).values_list("full_kobo", flat=True).first() or 0


def _in_term(term, day, what):
    if not term.starts_on <= day <= term.ends_on:
        raise TransportError(
            f"{what} must be in this term, {term.starts_on:%d %B %Y} to {term.ends_on:%d %B %Y}."
        )


def plan(student, *, day, stop=None, morning=False, afternoon=False) -> Plan:
    """What a save would do for `student` from `day`. With no `stop`, taking them off.

    The one reading of the rules. Writes nothing.
    """
    term = current_term()
    weeks = weeks_of(term, day)
    balance = FeeLedgerEntry.objects.for_student(student.pk).balance()
    places = list(
        Rider.objects.filter(student_membership_id=student.pk, term=term)
        .select_related("stop__route").order_by("pk")
    )
    current = next((p for p in places if p.ended_on is None), None)
    facts = {"student": student, "term": term, "day": day, "weeks": weeks, "balance_kobo": balance, "current": current}

    def ending() -> dict:
        charged = _left_of(current)
        return {"charged_kobo": charged,
                "credit_suggested_kobo": min(charged, weeks.share(_full_fee_of(current)))}

    if stop is None:
        if current is None:
            raise TransportError(f"{student.name} is not on a route this term.")
        _in_term(term, day, "The day they stop")
        if day < current.starts_on:
            raise TransportError(f"They started on {current.starts_on:%d %B %Y}. Choose that day or a later one.")
        return Plan(**facts, **ending(), act="end")

    if not (morning or afternoon):
        raise TransportError("Choose the morning, the afternoon or both.")
    if not (stop.in_use and stop.route.in_use):
        raise TransportError(f"{stop.name} is no longer in use. Choose another stop.")
    if not student.is_live:
        raise TransportError(f"{student.name} has left the school.")
    facts.update(stop=stop, morning=morning, afternoon=afternoon)

    same_ways = current is not None and (current.morning, current.afternoon) == (morning, afternoon)
    if same_ways and current.stop_id == stop.pk:
        return Plan(**facts, act="same")
    if same_ways and current.stop.route_id == stop.route_id:
        return Plan(**facts, act="stop")

    _in_term(term, day, "The first day")
    fee = stop.route.fee(_kind(morning, afternoon))
    facts.update(fee_kobo=fee, charge_suggested_kobo=weeks.share(fee))
    if current is not None:
        if day < current.starts_on:
            raise TransportError(f"They started on {current.starts_on:%d %B %Y}. Choose that day or a later one.")
        return Plan(**facts, **ending(), act="move")
    if places:
        last = max(p.ended_on for p in places)
        if day < last:
            raise TransportError(f"They rode until {last:%d %B %Y}. Choose that day or a later one.")
        return Plan(**facts, act="again")
    return Plan(**facts, act="first")


# -- the writes -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Saved:
    rider: Rider
    #: False when nothing was written: the same form again, or the place they already have.
    wrote: bool
    detail: str


def _writer(actor, school):
    if not access.may_change(actor, school):
        raise NotAllowed(access.MAY_NOT_CHANGE)


def _locked(school, student_id) -> Membership:
    """The pupil's own row at this school, held until the end of the transaction."""
    student = (
        Membership.objects.select_for_update(of=("self",), no_key=True).order_by().select_related("user")
        .filter(pk=student_id, school=school, role=Role.STUDENT).first()
    )
    if student is None or school.schema_name != connection.schema_name:
        raise TransportError("That pupil is not on this school's roll.")
    student.school = school
    return student


def _agreed(made: Plan, credit, charge, saw_total_kobo):
    total = made.total(credit, charge)
    if saw_total_kobo is not None and saw_total_kobo != total:
        raise TheTotalMoved(
            "What the family owes has changed since this form was opened. "
            "Nothing was saved. Look at the new total, then save again."
        )


def _reason(choice) -> str:
    reason = " ".join((choice.reason or "").split())
    if not reason:
        raise TransportError("Say why the credit is given. The family sees it on their account.")
    if len(reason) > MAX_REASON:
        raise TransportError(f"Keep the reason under {MAX_REASON} characters.")
    return reason


def _end(actor, made: Plan, credit, form_key):
    """End the current place on the day, and give the credit chosen, if one was."""
    old = made.current
    amount = made.credit_of(credit)
    reason = _reason(credit) if amount else ""
    old.ended_on, old.ended_by_id, old.end_form_key = made.day, actor.pk, form_key
    old.save(update_fields=["ended_on", "ended_by_id", "end_form_key"])
    if amount:
        entry, _ = fees.discount_once(
            made.student, made.term, amount, reason=f"School bus credit, {old.stop.route.name}: {reason}",
            form_key=form_key, recorded_by=actor,
        )
        RiderCredit.objects.create(rider=old, entry=entry)
    return amount


def _start(actor, made: Plan, charge, form_key) -> Rider:
    """Start the new place and put its charge on the bill, together."""
    amount = made.charge_of(charge)
    rider = Rider.objects.create(
        student_membership_id=made.student.pk, term=made.term, stop=made.stop, morning=made.morning,
        afternoon=made.afternoon, starts_on=made.day, form_key=form_key, created_by_id=actor.pk,
    )
    route = made.stop.route
    since = "" if amount == made.fee_kobo else f", from {made.day.day} {made.day:%B %Y}"
    entry = fees.charge(
        made.student, made.term, amount, narration=f"School bus: {route.name}, {rider.ways}{since}",
        recorded_by=actor,
    )
    RiderCharge.objects.create(rider=rider, entry=entry, kind=rider.kind, full_kobo=made.fee_kobo)
    return rider


def _where(rider) -> str:
    return f"{rider.stop.route.name}, {rider.stop.name}, {rider.ways}"


@transaction.atomic
def assign_as(actor, school, student_id, *, stop_id, morning, afternoon, day, form_key,
              credit: Choice = None, charge: Choice = None, saw_total_kobo=None) -> Saved:
    """Put a pupil on a route, or move them to this one. One form lands once.

    Saving the place they already have writes nothing, whichever form sent it.
    """
    _writer(actor, school)
    student = _locked(school, student_id)
    earlier = Rider.objects.select_related("stop__route").filter(form_key=form_key).first()
    if earlier is not None:
        if earlier.student_membership_id != student.pk:
            raise TransportError("This form was already used for another pupil. Reload the page and try again.")
        return Saved(earlier, False, f"{student.name} is on {earlier.stop.route.name}.")
    stop = Stop.objects.select_related("route").filter(pk=stop_id).first()
    if stop is None:
        raise TransportError("Choose a route and a stop.")
    made = plan(student, day=day, stop=stop, morning=morning, afternoon=afternoon)

    if made.act == "same":
        return Saved(made.current, False, f"{student.name} is already on {stop.route.name} at {stop.name}.")
    if made.act == "stop":
        rider, before = made.current, made.current.stop.name
        rider.stop = stop
        rider.save(update_fields=["stop"])
        log.record(actor, school, action="stop-changed", kind="transport-rider", item=rider, item_name=student.name,
                   summary=f"{student.name}: stop on {stop.route.name} changed from {before} to {stop.name}.",
                   before={"stop": before}, after={"stop": stop.name})
        return Saved(rider, True, f"{student.name}'s stop is now {stop.name}. Nothing was added to the bill.")

    _agreed(made, credit, charge, saw_total_kobo)
    before = None
    if made.act == "move":
        before = {"place": _where(made.current), "ended_on": made.day.isoformat()}
        _end(actor, made, credit, form_key)
    rider = _start(actor, made, charge, form_key)
    moved = made.act == "move"
    log.record(
        actor, school, action="moved" if moved else "assigned", kind="transport-rider", item=rider,
        item_name=student.name, before=before,
        after={"place": _where(rider), "starts_on": rider.starts_on.isoformat(), "ledger_entry": rider.charge.entry_id},
        summary=(f"{student.name} moved from {before['place']} to {_where(rider)}." if moved
                 else f"{student.name} put on {_where(rider)}."),
    )
    return Saved(rider, True, f"{student.name} is on {stop.route.name}, {rider.ways}. The bill is up to date.")


@transaction.atomic
def end_as(actor, school, rider_id, *, day, form_key, credit: Choice = None, saw_total_kobo=None) -> Saved:
    """Take a pupil off their route from `day`. Their charge stays; a credit is a choice."""
    _writer(actor, school)
    found = Rider.objects.filter(pk=rider_id).first()
    if found is None:
        raise TransportError("That pupil is not on a route.")
    student = _locked(school, found.student_membership_id)
    rider = Rider.objects.select_related("stop__route").get(pk=found.pk)
    if rider.end_form_key == form_key:
        return Saved(rider, False, f"{student.name} is off {rider.stop.route.name}.")
    if rider.ended_on is not None:
        raise TransportError(f"{student.name} was already taken off {rider.stop.route.name}.")
    made = plan(student, day=day)
    if made.current is None or made.current.pk != rider.pk:
        raise TransportError(f"{student.name}'s place on {rider.stop.route.name} was for another term.")
    _agreed(made, credit, None, saw_total_kobo)
    _end(actor, made, credit, form_key)
    log.record(
        actor, school, action="taken-off", kind="transport-rider", item=rider, item_name=student.name,
        summary=f"{student.name} taken off {_where(rider)}.",
        before={"place": _where(rider)}, after={"ended_on": day.isoformat()},
    )
    return Saved(made.current, True, f"{student.name} is off {rider.stop.route.name}.")


def preview_as(actor, school, student_id, *, day, stop_id=None, morning=False, afternoon=False) -> Plan:
    """The figures the form shows. Writes nothing, and holds nothing."""
    _writer(actor, school)
    student = Membership.objects.select_related("user", "school").filter(
        pk=student_id, school=school, role=Role.STUDENT
    ).first()
    if student is None:
        raise TransportError("That pupil is not on this school's roll.")
    stop = None
    if stop_id is not None:
        stop = Stop.objects.select_related("route").filter(pk=stop_id).first()
        if stop is None:
            raise TransportError("Choose a route and a stop.")
    return plan(student, day=day, stop=stop, morning=morning, afternoon=afternoon)


def start_day(term) -> date:
    """The day a form opens on: today, or the nearest day of the term to it."""
    return min(max(timezone.localdate(), term.starts_on), term.ends_on)


__all__ = [
    "AMOUNT", "Choice", "FULL", "KEEP", "NO_TERM", "Plan", "SUGGESTED", "Saved", "Weeks", "assign_as",
    "current_term", "end_as", "plan", "preview_as", "start_day", "weeks_of",
]
