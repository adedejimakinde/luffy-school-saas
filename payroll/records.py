"""Writing a member of staff's record, and what each change leaves behind. `docs/payroll.md`.

Every write to `StaffRecord` and `PayItem` is here, and only an administrator makes one. Each
leaves a row in the audit trail that names what was changed and no figure or number. One that
touches pay, bank details, dates or the login also leaves a `PayChange`, which the
administrator is shown before approving and the person it is about is told of.
"""

import re
from dataclasses import dataclass, field
from datetime import date

from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.models import STAFF_ROLES, Membership
from audit import log
from fees.money import NotAnAmount, kobo_from_naira
from files import service as files
from files.kinds import Kind
from money.amounts import naira

from . import alerts, authority
from .models import Employment, PayChange, PayItem, StaffRecord
from .sealed import masked


class RecordRefused(Exception):
    """It cannot be saved as typed. The message is a sentence for the person."""


class NotAllowed(Exception):
    """This person may not do this. The message is a sentence for them."""


ONLY_ADMIN = "Only an administrator can add staff or change pay and bank details."
MOST_ITEMS = 20

#: `field: label`. What a `PayChange` says, and which of its groups it falls in.
BANK = {"bank_name": "Bank", "account_number": "Account number", "account_name": "Account name"}
PAY = {
    "basic_kobo": "Basic", "housing_kobo": "Housing", "transport_kobo": "Transport", "nhis_kobo": "NHIS",
    "nhf_opted_in": "Pays NHF", "rent_year_kobo": "Rent for the year", "rent_document_key": "Rent document",
    "rent_seen_by": "Rent document seen by", "rent_seen_on": "Rent document seen on",
    "starts_on": "Start date", "ends_on": "End date",
}
LOGIN = {"user_id": "Login that opens the payslips"}
OTHER = {
    "full_name": "Full name", "staff_number": "Staff number", "job": "Role", "employment": "Employment type",
    "tax_id": "Tax ID or NIN", "pfa": "Pension fund administrator", "rsa_pin": "RSA PIN",
    "nhf_number": "NHF number",
}
LABELS = {**OTHER, **BANK, **PAY, **LOGIN}
SEALED = {"account_number", "tax_id", "rsa_pin", "nhf_number"}


def _text(value, label, *, at_most, needed=False) -> str:
    text = " ".join(str(value or "").split())
    if needed and not text:
        raise RecordRefused(f"{label} is needed.")
    if len(text) > at_most:
        raise RecordRefused(f"{label}: keep it to {at_most} letters or fewer.")
    return text


def _amount(value, label) -> int:
    text = str(value or "").strip()
    if not text or re.fullmatch(r"₦?0+(\.0{1,2})?", text):
        return 0
    try:
        return kobo_from_naira(text)
    except NotAnAmount as exc:
        raise RecordRefused(f"{label}: {exc}")


def _day(value, label, *, needed=False):
    text = str(value or "").strip()
    if not text and not needed:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise RecordRefused(f"{label}: give the date.")


def _number(value, label, pattern, wanted) -> str:
    """An account number or ID with its spaces taken out. The refusal never repeats it."""
    text = re.sub(r"\s+", "", str(value or "")).upper()
    if text and not re.fullmatch(pattern, text):
        raise RecordRefused(f"{label}: {wanted}")
    return text


_NUMBERS = {
    "account_number": (r"\d{10}", "a Nigerian account number is 10 digits."),
    "tax_id": (r"[0-9A-Z][0-9A-Z/-]{7,19}", "enter the Tax ID as it is written, or the 11 digits of the NIN."),
    "rsa_pin": (r"PEN\d{12}", "an RSA PIN is PEN and 12 digits."),
    "nhf_number": (r"[0-9A-Z/-]{5,20}", "enter the NHF number as it is written."),
}


@dataclass
class _Wanted:
    fields: dict
    items: list = field(default_factory=list)


def _read_item(raw) -> dict:
    kind = raw.get("kind")
    if kind not in PayItem.Kind.values:
        raise RecordRefused("Say whether it is an allowance or a deduction.")
    name = _text(raw.get("name"), "The name of each allowance and deduction", at_most=60, needed=True)
    amount = _amount(raw.get("amount"), name)
    if not amount:
        raise RecordRefused(f"{name}: give the amount, or take it off the list.")
    last_month, months = None, None
    if kind == PayItem.Kind.DEDUCTION:
        if raw.get("last_month"):
            last_month = _day(f"{raw['last_month']}-01", f"{name}: last month")
        elif raw.get("months"):
            try:
                months = int(raw["months"])
            except (TypeError, ValueError):
                months = 0
            if not 1 <= months <= 600:
                raise RecordRefused(f"{name}: give the number of months, from 1 to 600.")
    return {"id": raw.get("id"), "kind": kind, "name": name, "amount_kobo": amount, "last_month": last_month,
            "months": months}


def _read(data, was: StaffRecord, school) -> _Wanted:
    get = data.get
    fields = {
        "full_name": _text(get("full_name"), "Full name", at_most=255, needed=True),
        "staff_number": _text(get("staff_number"), "Staff number", at_most=32, needed=True),
        "job": _text(get("job"), "Role", at_most=80, needed=True),
        "employment": get("employment"),
        "starts_on": _day(get("starts_on"), "Start date", needed=True),
        "ends_on": _day(get("ends_on"), "End date"),
        "bank_name": _text(get("bank_name"), "Bank", at_most=80),
        "account_name": _text(get("account_name"), "Account name", at_most=255),
        "pfa": _text(get("pfa"), "Pension fund administrator", at_most=120),
        "basic_kobo": _amount(get("basic"), "Basic"),
        "housing_kobo": _amount(get("housing"), "Housing"),
        "transport_kobo": _amount(get("transport"), "Transport"),
        "nhis_kobo": _amount(get("nhis"), "NHIS"),
        "nhf_opted_in": bool(get("nhf_opted_in")),
        "rent_year_kobo": _amount(get("rent_year"), "Rent for the year"),
        "rent_seen_by": _text(get("rent_seen_by"), "Rent document seen by", at_most=255),
        "rent_seen_on": _day(get("rent_seen_on"), "The day the rent document was seen"),
        "user_id": _login(get("user_id"), was, school),
    }
    if fields["employment"] not in Employment.values:
        raise RecordRefused("Choose full time, part time or contract.")
    if fields["ends_on"] and fields["ends_on"] < fields["starts_on"]:
        raise RecordRefused("The end date is before the start date.")
    if bool(fields["rent_seen_by"]) != bool(fields["rent_seen_on"]):
        raise RecordRefused("For the rent document, give both who saw it and the day they saw it.")
    # A private number left blank stays as it is: the form shows it masked and never sends it
    # back. Taking one off is asked for by name.
    cleared = set(get("clear") or ())
    for name, (pattern, wanted) in _NUMBERS.items():
        typed = _number(get(name), LABELS[name], pattern, wanted)
        fields[name] = typed or ("" if name in cleared else getattr(was, name))
    items = [_read_item(raw) for raw in (get("items") or [])]
    if len(items) > MOST_ITEMS:
        raise RecordRefused(f"One person can have {MOST_ITEMS} allowances and deductions at most.")
    return _Wanted(fields, items)


def staff_logins(school) -> dict:
    """`{user id: name}` of everybody who can sign in as staff at this school."""
    return dict(
        Membership.objects.with_access().filter(school=school, role__in=STAFF_ROLES, user__is_active=True)
        .order_by("user__full_name").values_list("user_id", "user__full_name")
    )


def _login(value, was, school):
    if value in (None, ""):
        return None
    try:
        user_id = int(value)
    except (TypeError, ValueError):
        raise RecordRefused("Choose the login from the list.")
    if user_id != was.user_id and user_id not in staff_logins(school):
        raise RecordRefused("That login is not a member of staff at this school.")
    return user_id


def _said(name, value, logins) -> str:
    """A value as a person reads it, private numbers masked. Never one of them whole."""
    if name in SEALED:
        return masked(value) or "None"
    if name == "user_id":
        return logins.get(value, "A login no longer here") if value else "None"
    if name == "rent_document_key":
        return "On file" if value else "None"
    if name.endswith("_kobo"):
        return naira(value)
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, date):
        return f"{value.day} {value:%b %Y}"
    return str(value) if value not in (None, "") else "None"


def _item_said(item) -> str:
    until = ""
    if item["last_month"]:
        until = f", last month {item['last_month']:%B %Y}"
    elif item["months"]:
        until = f", for {item['months']} months"
    return f"{naira(item['amount_kobo'])}{until}"


def _items_now(record) -> dict:
    return {
        i.pk: {"id": i.pk, "kind": i.kind, "name": i.name, "amount_kobo": i.amount_kobo,
               "last_month": i.last_month, "months": i.months}
        for i in record.items.all()
    } if record.pk else {}


def _write_items(record, wanted, now) -> list:
    """Make the allowances and deductions what was asked for. Returns the lines of the change."""
    lines, kept = [], set()
    for item in wanted:
        was = now.get(item["id"]) if isinstance(item["id"], int) else None
        if was is not None and was["kind"] != item["kind"]:
            raise RecordRefused(f"{item['name']}: take it off and add it again to change what it is.")
        fields = {k: item[k] for k in ("kind", "name", "amount_kobo", "last_month", "months")}
        if was is None:
            PayItem.objects.create(staff=record, **fields)
            lines.append({"label": item["name"], "was": "None", "now": _item_said(item)})
            continue
        kept.add(item["id"])
        if any(was[k] != v for k, v in fields.items()):
            PayItem.objects.filter(pk=item["id"], staff=record).update(**fields)
            label = item["name"] if was["name"] == item["name"] else f"{was['name']}, now {item['name']}"
            lines.append({"label": label, "was": _item_said(was), "now": _item_said(item)})
    for pk, was in now.items():
        if pk not in kept:
            PayItem.objects.filter(pk=pk, staff=record).delete()
            lines.append({"label": was["name"], "was": _item_said(was), "now": "Taken off"})
    return lines


def _note(actor, school, record, *, added, changed, item_lines, was_login, details):
    """The `PayChange` and the audit row, in the caller's transaction."""
    bank = bool(changed & BANK.keys())
    pay = bool(changed & PAY.keys() or item_lines)
    login = bool(changed & LOGIN.keys())
    if added or bank or pay or login:
        change = PayChange.objects.create(
            staff=record, added=added, bank=bank, pay=pay, login=login, details=details,
            tell_user_id=was_login or record.user_id, by_id=actor.pk, by_name=log.name_of(actor)[:255],
        )
        alerts.after_commit(school, change)
    names = [LABELS[f] for f in LABELS if f in changed] + [line["label"] for line in item_lines]
    log.record(
        actor, school, action="added" if added else "changed", kind="payroll-staff", item=record,
        summary=f"Added {record.full_name} to payroll." if added
        else f"Changed {record.full_name}'s payroll record: {', '.join(names)}.",
        after={"changed": names},
    )


def save_as(actor, school, data, record_id=None) -> StaffRecord:
    """Add a member of staff, or make their record what the form says."""
    if not authority.may_run(actor, school):
        raise NotAllowed(ONLY_ADMIN)
    try:
        with transaction.atomic():
            if record_id is None:
                record = StaffRecord()
            else:
                record = StaffRecord.objects.select_for_update().get(pk=record_id)
            added = record.pk is None
            wanted = _read(data, record, school)
            items_now = _items_now(record)
            before = {f: getattr(record, f) for f in wanted.fields}
            changed = {f for f, v in wanted.fields.items() if before[f] != v}
            if added:
                changed = {f for f in changed if wanted.fields[f] not in (None, "", 0, False)}
            logins = {}
            if "user_id" in changed:
                logins = staff_logins(school)
            for name, value in wanted.fields.items():
                setattr(record, name, value)
            if added or changed:
                record.save()
            lines = _write_items(record, wanted.items, items_now)
            if not (added or changed or lines):
                return record
            details = [
                {"label": LABELS[f], "was": _said(f, before[f], logins), "now": _said(f, wanted.fields[f], logins)}
                for f in {**BANK, **PAY, **LOGIN} if f in changed
            ] + lines
            _note(actor, school, record, added=added, changed=changed, item_lines=lines,
                  was_login=before["user_id"], details=details)
            return record
    except IntegrityError as exc:
        if "a_staff_number_is_one_persons" in str(exc):
            raise RecordRefused("Another member of staff has that staff number.")
        if "a_login_has_one_staff_record" in str(exc):
            raise RecordRefused("That login is already on another staff record.")
        raise


def rent_document_as(actor, school, record_id, upload) -> StaffRecord:
    """Keep a photo or PDF of the rent receipt or tenancy agreement."""
    if not authority.may_run(actor, school):
        raise NotAllowed(ONLY_ADMIN)
    if upload is None:
        raise RecordRefused("Choose a photo or a PDF of the rent document.")
    upload.seek(0)
    is_pdf = upload.read(5) == b"%PDF-"
    upload.seek(0)
    with transaction.atomic():
        record = StaffRecord.objects.select_for_update().get(pk=record_id)
        stored = files.accept(Kind.RENT_PDF if is_pdf else Kind.RENT_PHOTO, upload, by=actor)
        was = _said("rent_document_key", record.rent_document_key, {})
        record.rent_document_key = stored.key
        record.save(update_fields=["rent_document_key"])
        _note(actor, school, record, added=False, changed={"rent_document_key"}, item_lines=[],
              was_login=record.user_id,
              details=[{"label": LABELS["rent_document_key"], "was": was, "now": "A new one on file"}])
    return record


def read_notice(user) -> None:
    """This person has read the privacy notice shown with their first payslip."""
    StaffRecord.objects.filter(user_id=user.pk, notice_read_at__isnull=True).update(notice_read_at=timezone.now())


__all__ = [
    "NotAllowed", "ONLY_ADMIN", "RecordRefused", "read_notice", "rent_document_as", "save_as", "staff_logins",
]
