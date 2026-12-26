"""The school's choices about payroll, made by an administrator and recorded each time."""

from datetime import date

from django.db import transaction
from django.utils import timezone

from audit import log
from schools.models import School

from . import authority, rates
from .models import PayrollSettings
from .records import NotAllowed, RecordRefused

ONLY_ADMIN = "Only an administrator can switch payroll or change its settings."

#: The three on the school's own row: `(turned on, turned off)`, for the audit trail.
SWITCHES = {
    "payroll_on": ("Switched payroll on.", "Switched payroll off. Its records are kept."),
    "payroll_bursar_prepares": ("The bursar can now prepare payroll.", "The bursar can no longer prepare payroll."),
    "payroll_principal_views": ("The principal can now view payroll.", "The principal can no longer view payroll."),
}
FLAGS = {
    "pension_applies": "Pension applies",
    "nhf_applies": "NHF applies",
    "itf_applies": "ITF applies",
}


def switch_as(actor, school, name, on: bool):
    if not authority.may_run(actor, school):
        raise NotAllowed(ONLY_ADMIN)
    if name not in SWITCHES:
        raise RecordRefused("There is no such setting.")
    with transaction.atomic():
        row = School.objects.select_for_update().only("pk", name).get(pk=school.pk)
        if getattr(row, name) != on:
            School.objects.filter(pk=school.pk).update(**{name: on})
            log.record(actor, school, action="switched-on" if on else "switched-off", kind="payroll-setting",
                       item_name=name, summary=SWITCHES[name][0 if on else 1])
    setattr(school, name, on)


def _percent(typed, label, least) -> int:
    from decimal import Decimal, InvalidOperation

    try:
        value = Decimal(str(typed).strip().rstrip("%")) * 100
        if not value.is_finite():
            raise InvalidOperation
    except InvalidOperation:
        raise RecordRefused(f"{label}: give a percentage, like 10 or 8.5.")
    if value != int(value) or value > 10000:
        raise RecordRefused(f"{label}: give a percentage up to 100, with two decimal places at most.")
    if value < least:
        raise RecordRefused(f"{label} cannot be below {least / 100:g}%, the least the Pension Reform Act allows.")
    return int(value)


def save_as(actor, school, data) -> PayrollSettings:
    """The figures' settings and the privacy notice. Only what is sent is changed."""
    if not authority.may_run(actor, school):
        raise NotAllowed(ONLY_ADMIN)
    law = rates.for_month(max(timezone.localdate(), date(2026, 1, 1)))
    with transaction.atomic():
        PayrollSettings.objects.get_or_create(pk=1)
        row = PayrollSettings.objects.select_for_update().get(pk=1)
        said = []

        def put(name, value, words):
            if getattr(row, name) != value:
                setattr(row, name, value)
                said.append(words)

        for name, label in FLAGS.items():
            if data.get(name) is not None:
                on = bool(data[name])
                put(name, on, f"{label}: {'yes' if on else 'no'}")
        for name, label, least in (
            ("pension_employer_rate", "The school's pension share", law.least_employer),
            ("pension_employee_rate", "The staff pension share", law.least_employee),
        ):
            if data.get(name) is not None:
                value = _percent(data[name], label, least)
                put(name, value, f"{label}: {value / 100:g}%")
        if data.get("privacy_notice") is not None:
            text = str(data["privacy_notice"]).strip()
            if not text or len(text) > 6000:
                raise RecordRefused("The privacy notice needs some words, and 6,000 letters at most.")
            put("privacy_notice", text, "the staff privacy notice")
        if said:
            row.save()
            log.record(actor, school, action="changed", kind="payroll-setting",
                       summary=f"Changed the payroll settings. {'; '.join(said)}.")
    return row


__all__ = ["save_as", "switch_as"]
