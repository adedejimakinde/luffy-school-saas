"""An application's life up to an offer: sent, tested, offered, closed. `docs/admissions.md`.

**Every change of status goes through `_move()`**, which writes the
`ApplicationEvent` in the same transaction as the status, so there is no status
nobody is named for. Accepting is the one change that is not here: it makes a
student, and is `admissions.convert`'s.

Everything here runs in the school's own schema, on the school's host, and the
staff half asks `admissions.access` before it reads a row.
"""

import re
import secrets
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings as django_settings
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from audit import log
from fees.money import NotAnAmount, kobo_from_naira
from typography import keep_together

from . import levels, notice, uploads
from .access import MAY_NOT_SEE, may_see
from .models import (
    AdmissionSettings,
    Application,
    ApplicationEvent,
    FeeMethod,
    ReferenceCounter,
    Status,
)

ONLINE_FORM = "Online form"

#: What each status may become by hand. Accepted is reached only through `convert`.
#: A status in its own list may be corrected: a test moved to another day, a score
#: typed wrong, an offer for another class.
MOVES = {
    Status.NEW: {Status.INVITED, Status.SCORED, Status.OFFERED, Status.WITHDRAWN, Status.NOT_ADMITTED},
    Status.INVITED: {Status.INVITED, Status.SCORED, Status.OFFERED, Status.WITHDRAWN, Status.NOT_ADMITTED},
    Status.SCORED: {Status.SCORED, Status.OFFERED, Status.WITHDRAWN, Status.NOT_ADMITTED},
    Status.OFFERED: {Status.OFFERED, Status.DECLINED, Status.WITHDRAWN, Status.NOT_ADMITTED},
    Status.ACCEPTED: set(),
    Status.DECLINED: {Status.NEW},
    Status.WITHDRAWN: {Status.NEW},
    Status.NOT_ADMITTED: {Status.NEW},
}

#: The most lines of its own words a school may put on the letter: at the smallest size
#: they fit one page with a blank line between each (`admissions.letter`).
OFFER_LINES = 25

DEFAULT_OFFER_TEXT = (
    "We are pleased to offer your child a place at our school. To accept, please come to the school office "
    "before the resumption date with this letter."
)


class AdmissionsError(Exception):
    """Refused, with a sentence for whoever asked."""


class NotAllowed(AdmissionsError):
    """This login may not do that here."""


class NoSuchApplication(AdmissionsError):
    pass


class WrongStatus(AdmissionsError):
    """The application is not at a status this can be done from."""


class Closed(AdmissionsError):
    """The school is not taking applications, or not for that class."""


class TooMany(AdmissionsError):
    """The day's limit for a phone number or a network address is used up."""


# -- the settings ----------------------------------------------------------------


def settings() -> AdmissionSettings:
    return AdmissionSettings.objects.filter(pk=1).first() or AdmissionSettings(pk=1)


def open_levels(school, row=None, *, today=None) -> list:
    """The levels a parent may apply for right now, youngest first. Empty means closed.

    The one answer to "is the form open?": the page draws from it and `submit()`
    asks it again, so a form opened before the closing date is refused after it.
    """
    row = row or settings()
    today = today or timezone.localdate()
    if not row.is_on or (row.closes_on is not None and today > row.closes_on):
        return []
    if notice.current() is None:
        return []
    return levels.among(school, row.open_levels)


def default_letters(school) -> str:
    """"Crestfield Preparatory" is "CP"; a name of one word gives its first three letters."""
    found = re.findall(r"[A-Za-z]+", (school.name or "").split(",")[0].replace("'", ""))
    words = [w for w in found if w.lower() not in {"and", "of", "the", "for"}]
    letters = "".join(w[0] for w in words[:4]) if len(words) > 1 else "".join(words)[:3]
    return letters.upper() or "SCH"


def save_settings_as(actor, school, *, is_on, open_levels, closes_on, reference_letters, form_fee, offer_text):
    _require_seer(actor, school)
    letters = str(reference_letters or "").strip().upper()
    if letters and not re.fullmatch(r"[A-Z]{2,8}", letters):
        raise AdmissionsError("The letters for the reference are 2 to 8 letters, like CFC.")
    fee = None
    if str(form_fee or "").strip():
        try:
            fee = kobo_from_naira(form_fee)
        except NotAnAmount as exc:
            raise AdmissionsError(str(exc))
    offer_text = str(offer_text or "").replace("\r\n", "\n").strip()
    if len(offer_text) > 1500:
        raise AdmissionsError("The offer letter's text can be at most 1,500 characters, so that it stays on one page.")
    if len([line for line in offer_text.split("\n") if line.strip()]) > OFFER_LINES:
        raise AdmissionsError(f"The offer letter's text can be at most {OFFER_LINES} lines, so that it stays on one page.")
    chosen = [level.number for level in levels.among(school, open_levels)]
    if is_on:
        if notice.current() is None:
            raise AdmissionsError(
                "Save your school's privacy notice first. Parents agree to it when they apply, so online "
                "applications cannot be switched on without one."
            )
        if not chosen:
            raise AdmissionsError("Choose at least one class that is open for applications.")
        if closes_on is not None and closes_on < timezone.localdate():
            raise AdmissionsError("That closing date has passed. Choose a later one, or leave it blank.")
    with transaction.atomic():
        AdmissionSettings.objects.get_or_create(pk=1)
        row = AdmissionSettings.objects.select_for_update().get(pk=1)
        was_on = row.is_on
        # One the page does not offer now, because its section is off, is kept as it was.
        here = {level.number for level in levels.offered(school)}
        row.open_levels = sorted({*chosen, *(n for n in row.open_levels if n not in here)})
        row.is_on, row.closes_on = bool(is_on), closes_on
        row.reference_letters, row.form_fee_kobo, row.offer_text = letters, fee, offer_text
        row.save()
        word = "Changed the admissions settings."
        if was_on != row.is_on:
            word = f"Switched online applications {'on' if row.is_on else 'off'}."
        log.record(
            actor, school, action="saved", kind="admissions", item_name="Admissions settings", summary=word,
            after={"on": row.is_on, "classes": [level.name for level in levels.among(school, chosen)], "closes_on": closes_on.isoformat() if closes_on else None},
        )
    return row


# -- sending an application ------------------------------------------------------


def address_hash(address: str) -> str:
    """A network address as a limit needs it: the same each time, and not the address."""
    return salted_hmac("admissions.address", address, algorithm="sha256").hexdigest() if address else ""


def new_nonce() -> str:
    return secrets.token_hex(16)


def by_nonce(nonce):
    return Application.objects.filter(form_nonce=nonce).first()


def _refuse_over_the_limit(phone, hashed):
    """Counted from the saved rows, under the counter's lock, so two cannot both be the last allowed."""
    today = Application.objects.filter(submitted_at__gt=timezone.now() - timedelta(hours=24))
    if today.filter(guardian_phone=phone).count() >= django_settings.ADMISSIONS_MAX_PER_PHONE:
        raise TooMany("That phone number has sent several applications today.")
    if hashed and today.filter(address_hash=hashed).count() >= django_settings.ADMISSIONS_MAX_PER_ADDRESS:
        raise TooMany("Many applications have come from your network today.")


def submit(school, fields, *, nonce, privacy_notice, address="", files=None) -> tuple:
    """Keep one application. Returns `(application, made)`; `made` is False for a form already sent.

    The year's counter row is locked first, so submissions at one school go one
    at a time: the limit, the reference and the check for a form sent twice are
    each asked of what the one before it wrote.
    """
    now = timezone.now()
    row = settings()
    level = next((lv for lv in open_levels(school, row) if lv.number == fields["level"]), None)
    if level is None:
        raise Closed("Applications for that class are closed.")
    year = timezone.localdate().year
    hashed = address_hash(address)
    with transaction.atomic():
        ReferenceCounter.objects.bulk_create([ReferenceCounter(year=year)], ignore_conflicts=True)
        counter = ReferenceCounter.objects.select_for_update().get(year=year)
        sent = by_nonce(nonce)
        if sent is not None:
            return sent, False
        _refuse_over_the_limit(fields["guardian_phone"], hashed)
        counter.last_number += 1
        counter.save(update_fields=["last_number"])
        application = Application.objects.create(
            reference=f"{row.reference_letters or default_letters(school)}-APP-{year}-{counter.last_number:04d}",
            form_nonce=nonce,
            privacy_notice=privacy_notice,
            consented_at=now,
            address_hash=hashed,
            class_applied_for=level.name,
            section=level.section,
            **fields,
        )
        ApplicationEvent.objects.create(
            application=application, by_name=ONLINE_FORM, to_status=Status.NEW,
            summary=f"Applied online for {application.class_applied_for}.",
        )
        lost = uploads.keep_all(application, files or {})
        if lost:
            application.papers_not_kept = lost
            application.save(update_fields=["papers_not_kept", "updated_at"])
        if application.guardian_email:
            _email(school, application, "send_confirmation")
    return application, True


def _email(school, application, task):
    """Queue one of the two emails, once the change it reports has been kept."""
    from . import tasks

    if tasks.is_quiet(school):
        return
    args = [school.schema_name, application.pk]
    transaction.on_commit(lambda: tasks.publish(getattr(tasks, task), args))


# -- what staff do ---------------------------------------------------------------


def _require_seer(actor, school):
    if not may_see(actor, school):
        raise NotAllowed(MAY_NOT_SEE)


def locked(school, application_id) -> Application:
    """The application, held until the transaction ends. Inside a transaction only.

    One in a section that is switched off is not there to change, until it is on again.
    """
    application = levels.visible(school, Application.objects.select_for_update()).filter(pk=application_id).first()
    if application is None:
        raise NoSuchApplication("There is no such application.")
    return application


def _day(value) -> str:
    return keep_together(value.strftime("%-d %b %Y"))


def write_event(actor, school, application, *, from_status, summary, note=""):
    return ApplicationEvent.objects.create(
        application=application,
        by_id=actor.pk,
        by_name=log.name_of(actor)[:255],
        by_roles=",".join(sorted(actor.roles_at(school)))[:100],
        from_status=from_status,
        to_status=application.status,
        summary=summary[:300],
        note=" ".join(str(note or "").split())[:500],
    )


def _move(actor, school, application_id, to, change, note=""):
    """Lock, check the move is one the status allows, make it, and write who and when.

    `change(application)` sets the fields that go with it and returns the event's sentence.
    """
    _require_seer(actor, school)
    with transaction.atomic():
        application = locked(school, application_id)
        before = Status(application.status)
        if to not in MOVES[before]:
            raise WrongStatus(f"This application is at {before.label}, so it cannot be marked {Status(to).label}.")
        summary = change(application)
        application.status = to
        application.save()
        write_event(actor, school, application, from_status=before, summary=summary, note=note)
    return application


def invite_as(actor, school, application_id, *, on, at, venue, note=""):
    """Invite to the entrance test, or move the test to another day."""
    venue = " ".join(str(venue or "").split())
    if on is None or at is None or not venue:
        raise AdmissionsError("Enter the date, the time and the venue of the test.")
    if on < timezone.localdate():
        raise AdmissionsError("That test date has passed. Choose a later one.")
    if len(venue) > 200:
        raise AdmissionsError("The venue is too long. Use at most 200 characters.")

    def change(application):
        same = (application.test_on, application.test_at, application.test_venue) == (on, at, venue)
        again = application.status == Status.INVITED
        application.test_on, application.test_at, application.test_venue = on, at, venue
        if application.guardian_email and not (again and same):
            _email(school, application, "send_test_invitation")
        word = "Test moved to" if again else "Invited for a test on"
        return f"{word} {_day(on)}, {at.strftime('%-I:%M %p').lower()}, at {venue}"[:299] + "."

    return _move(actor, school, application_id, Status.INVITED, change, note)


def _number(value, what):
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise AdmissionsError(f"Enter {what} as a number.")
    if not number.is_finite() or number != number.quantize(Decimal("0.01")):
        raise AdmissionsError(f"Enter {what} as a number with at most two decimal places.")
    return number


def plain(number) -> str:
    """72.50 as "72.5" and 72.00 as "72"."""
    return f"{number:f}".rstrip("0").rstrip(".") if "." in f"{number:f}" else f"{number:f}"


def score_as(actor, school, application_id, *, score, out_of="100", note=""):
    score, out_of = _number(score, "the score"), _number(out_of, "the total")
    if not 0 < out_of <= 1000:
        raise AdmissionsError("The total must be more than 0 and at most 1000.")
    if not 0 <= score <= out_of:
        raise AdmissionsError(f"The score must be between 0 and {plain(out_of)}.")

    def change(application):
        word = "Score corrected to" if application.status == Status.SCORED else "Scored"
        application.test_score, application.test_out_of = score, out_of
        return f"{word} {plain(score)} out of {plain(out_of)}."

    return _move(actor, school, application_id, Status.SCORED, change, note)


def offer_as(actor, school, application_id, *, offered_level, resumes_on, note=""):
    """Offer a place, or correct the offer. The letter's words are copied now and stay as they were."""
    level = next((lv for lv in levels.offered(school) if lv.number == offered_level), None)
    if level is None:
        raise AdmissionsError("Choose the class you are offering.")
    if resumes_on is None:
        raise AdmissionsError("Enter the resumption date.")

    def change(application):
        word = "Offer changed to" if application.status == Status.OFFERED else "Offered"
        application.offered_class, application.offered_level = level.name, level.number
        # A child who applied for Nursery 2 and is offered Primary 1 is primary's from here.
        application.section, application.resumes_on = level.section, resumes_on
        application.offered_on = timezone.localdate()
        application.offer_text = settings().offer_text or DEFAULT_OFFER_TEXT
        return f"{word} {level.name}, resuming {_day(resumes_on)}."

    return _move(actor, school, application_id, Status.OFFERED, change, note)


_ENDINGS = {
    Status.DECLINED: "The family declined the offer.",
    Status.WITHDRAWN: "The family withdrew the application.",
    Status.NOT_ADMITTED: "Not admitted.",
    Status.NEW: "Reopened.",
}


def close_as(actor, school, application_id, to, note=""):
    """Declined, Withdrawn or Not admitted; or New again, for one closed by mistake."""
    if to not in _ENDINGS:
        raise AdmissionsError("That is not something an application can be marked by hand.")

    def change(application):
        if to == Status.NEW:
            # Reopened, it is back to what the parent applied for.
            applied = levels.find(school, application.level)
            application.section = applied.section if applied else application.section
        return _ENDINGS[Status(to)]

    return _move(actor, school, application_id, Status(to), change, note)


def note_fee_as(actor, school, application_id, *, received, method="", reference="", amount=""):
    """"Form fee received", or that note taken back. **Only a note**: nothing is written to the fee books."""
    _require_seer(actor, school)
    with transaction.atomic():
        application = locked(school, application_id)
        if received:
            if method not in FeeMethod.values:
                raise AdmissionsError("Choose how the form fee was paid.")
            reference = " ".join(str(reference or "").split())
            if len(reference) > 80:
                raise AdmissionsError("That reference is too long. Use at most 80 characters.")
            kobo = settings().form_fee_kobo
            if str(amount or "").strip():
                try:
                    kobo = kobo_from_naira(amount)
                except NotAnAmount as exc:
                    raise AdmissionsError(str(exc))
            application.fee_received_at = timezone.now()
            application.fee_amount_kobo, application.fee_method = kobo, method
            application.fee_reference = reference
            how = FeeMethod(method).label.lower()
            how = "card or POS" if method == FeeMethod.CARD else how
            summary = "Form fee received" + (f": ₦{naira(kobo)}" if kobo else "") + f", {how}"
            summary += f", reference {reference}." if reference else "."
        else:
            if application.fee_received_at is None:
                raise AdmissionsError("No form fee is noted on this application.")
            application.fee_received_at = application.fee_amount_kobo = None
            application.fee_method = application.fee_reference = ""
            summary = "Form fee note taken back."
        application.save()
        write_event(actor, school, application, from_status=application.status, summary=summary)
    return application


def naira(kobo) -> str:
    """1500050 as "15,000.50", and whole naira with no decimals."""
    whole, rest = divmod(int(kobo), 100)
    return f"{whole:,}" + (f".{rest:02d}" if rest else "")


def phone(value) -> str:
    """"+2348031234567" as "0803 123 4567", which a spreadsheet leaves as text; any other number as it is kept."""
    digits = value[4:]
    if value.startswith("+234") and len(digits) == 10 and digits.isdigit():
        return f"0{digits[:3]} {digits[3:6]} {digits[6:]}"
    return value


__all__ = [
    "AdmissionsError",
    "Closed",
    "MOVES",
    "NoSuchApplication",
    "NotAllowed",
    "TooMany",
    "WrongStatus",
    "address_hash",
    "by_nonce",
    "close_as",
    "default_letters",
    "invite_as",
    "locked",
    "naira",
    "new_nonce",
    "note_fee_as",
    "offer_as",
    "open_levels",
    "phone",
    "plain",
    "save_settings_as",
    "score_as",
    "settings",
    "submit",
    "write_event",
]
