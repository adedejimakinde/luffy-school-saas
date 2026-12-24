"""HTTP for the applicants page. `docs/admissions.md`; the rules are `admissions.access`'s.

    GET  /api/applicants/                       the list, its counts and what this login may do
    GET  /api/applicants/csv/                   the same list as a file
    GET  /api/applicants/settings/              the settings and the privacy notice
    POST /api/applicants/settings/              save the settings
    POST /api/applicants/notice/                save the privacy notice
    GET  /api/applicants/<id>/                  one applicant and everything that happened
    GET  /api/applicants/<id>/papers/<paper>/   what the parent sent: only here, never on /files/
    GET  /api/applicants/<id>/letter/           the offer letter
    POST /api/applicants/<id>/test/, score/, offer/, close/, fee/
    GET  /api/applicants/<id>/accept/           the arms, the terms and the possible duplicates
    POST /api/applicants/<id>/accept/           make the applicant a student

**Who may is asked first, on every one of them**, of the school this host is, and
before any lookup: a login with no standing gets a 403 whether or not the
application exists. An id is looked for in this school's own schema only, so
another school's applicant is a 404 here.

**The section switcher** (`academics.sections.view_for`) narrows the list, its counts and its
file, as it does every page's. It is a filter for the eye: a link to one applicant opens
whatever is chosen. An application to a section that is switched off is on neither: it is a
404 until the section is on again (`levels.visible`).
"""

import csv
import io
from datetime import date, time
from typing import List, Optional

from django.db.models import Count, Min, Q
from django.http import Http404, HttpResponse
from django.utils import timezone
from ninja import Router, Schema

from academics.models import ClassGroup, Term
from academics.sections import view_for
from accounts.models import Relationship
from accounts.session import session_auth
from audit import log
from schools.sections import ALL, LABELS, group_of
from typography import keep_together

from . import access, convert, letter, levels, notice, services, uploads
from .duplicates import SAME_CHILD, SAME_NAME, possible
from .models import Application, FeeMethod, Status

router = Router(auth=session_auth)

#: How many applicants one page of the list holds.
PAGE = 50


class MessageOut(Schema):
    detail: str


class ChoiceOut(Schema):
    value: str
    label: str
    count: int = 0


class RowOut(Schema):
    id: int
    reference: str
    child: str
    class_applied_for: str
    status: str
    status_label: str
    sent_on: str
    guardian: str
    phone: str
    fee_received: bool


class ListOut(Schema):
    statuses: List[ChoiceOut]
    classes: List[ChoiceOut]
    total: int
    page: int
    pages: int
    rows: List[RowOut]
    #: True while a parent can apply right now.
    is_open: bool
    open_sentence: str
    may_accept: bool
    #: "Primary", when the switcher is on one section of several. Blank otherwise.
    looking_at: str


class EventOut(Schema):
    at: str
    by: str
    summary: str
    note: str
    from_label: str
    to_label: str


class PaperOut(Schema):
    key: str
    label: str
    ready: bool
    processing: bool
    problem: str
    url: str


class DetailOut(RowOut):
    date_of_birth: date
    sex: str
    previous_school: str
    state_of_origin: str
    lga_of_origin: str
    relationship: str
    email: str
    address: str
    consented_at: str
    notice_text: str
    papers: List[PaperOut]
    papers_not_kept: List[str]
    test_on: Optional[date] = None
    test_at: str = ""
    test_venue: str = ""
    score: str = ""
    out_of: str = ""
    offered_class: str = ""
    #: The level's number for the offer's list: the one offered, or the one applied for.
    level: int
    resumes_on: Optional[date] = None
    letter_url: str = ""
    fee_note: str = ""
    fee_setting: str = ""
    fee_methods: List[ChoiceOut]
    #: The statuses this one may be moved to by hand.
    moves: List[str]
    may_accept: bool
    levels: List[ChoiceOut]
    #: "pupil" in nursery and primary, "student" in secondary (`docs/sections.md`).
    child_word: str
    student_membership_id: Optional[int] = None
    events: List[EventOut]


class TestIn(Schema):
    on: Optional[date] = None
    at: Optional[time] = None
    venue: str = ""
    note: str = ""


class ScoreIn(Schema):
    score: str
    out_of: str = "100"
    note: str = ""


class OfferIn(Schema):
    offered_level: int
    resumes_on: Optional[date] = None
    note: str = ""


class CloseIn(Schema):
    to: str
    note: str = ""


class FeeIn(Schema):
    received: bool
    method: str = ""
    reference: str = ""
    amount: str = ""


class PossibleOut(Schema):
    student_membership_id: int
    name: str
    admission_number: str
    class_name: str
    on_the_roll: bool
    why: str


class AcceptFormOut(Schema):
    child: str
    offered_class: str
    #: "Primary": the section the place is in, whose classes these are.
    section: str
    groups: List[ChoiceOut]
    terms: List[ChoiceOut]
    duplicates: List[PossibleOut]


class AcceptIn(Schema):
    class_group_id: int
    term_id: int
    admission_number: str = ""
    existing_student_id: Optional[int] = None
    #: The possible duplicates this person was shown and says are other children.
    different_from: List[int] = []
    note: str = ""


class AcceptedOut(Schema):
    student_membership_id: int
    student: str
    username: str
    admission_number: str
    created: bool
    already: bool
    notes: List[str]


class DuplicatesOut(MessageOut):
    duplicates: List[PossibleOut] = []


class SettingsOut(Schema):
    is_on: bool
    open_levels: List[int]
    levels: List[ChoiceOut]
    closes_on: Optional[date] = None
    reference_letters: str
    default_letters: str
    form_fee: str
    offer_text: str
    default_offer_text: str
    notice_text: str
    #: False until the school has saved a notice of its own: the text is then the starter.
    notice_saved: bool
    notice_saved_line: str
    starter_label: str
    may_save_notice: bool
    open_sentence: str
    form_url: str


class SettingsIn(Schema):
    is_on: bool
    open_levels: List[int] = []
    closes_on: Optional[date] = None
    reference_letters: str = ""
    form_fee: str = ""
    offer_text: str = ""


class NoticeIn(Schema):
    text: str


# -- who is asking ---------------------------------------------------------------


def _school_of(request):
    school = getattr(request, "school", None)
    if school is None:
        raise Http404("No applicants on this host.")
    return school


def _refused(request):
    """`(school, None)`, or `(school, the 403)` for a login that may not see applicants here."""
    school = _school_of(request)
    if not access.may_see(request.user, school):
        return school, (403, MessageOut(detail=access.MAY_NOT_SEE))
    return school, None


def _application(school, application_id) -> Application:
    """The applicant, whatever the switcher is on; and nobody, while their section is off."""
    known = levels.visible(school, Application.objects.select_related("privacy_notice"))
    application = known.filter(pk=application_id).first()
    if application is None:
        raise Http404("No such applicant.")
    return application


def _when(moment) -> str:
    return keep_together(timezone.localtime(moment).strftime("%-d %b %Y, %H:%M"))


# -- the list ----------------------------------------------------------------------


def _choices(offered) -> list:
    return [ChoiceOut(value=str(level.number), label=level.name) for level in offered]


def _looked_at(request, school):
    """The applications in the sections this person is looking at."""
    view = view_for(request)
    rows = levels.visible(school, Application.objects.all())
    if view.plain:
        return rows
    return rows.filter(section__in=[s for s in view.running if group_of(s) in view.looking_at])


def _chosen(rows, status, class_name, q):
    """The list a person asked for, out of `rows`: the same for the page and the file."""
    if class_name:
        rows = rows.filter(class_applied_for=class_name)
    for word in (q or "").split()[:6]:
        rows = rows.filter(
            Q(first_name__icontains=word) | Q(other_names__icontains=word) | Q(surname__icontains=word)
            | Q(reference__icontains=word) | Q(guardian_name__icontains=word)
            # "0803" is typed and "+234803" is kept.
            | (Q(guardian_phone__contains=word.lstrip("0+")) if word.lstrip("0+").isdigit() else Q())
        )
    if status in Status.values:
        return rows, rows.filter(status=status)
    return rows, rows


def _row(a) -> dict:
    return {
        "id": a.pk,
        "reference": a.reference,
        "child": a.child_name,
        "class_applied_for": a.class_applied_for,
        "status": a.status,
        "status_label": Status(a.status).label,
        "sent_on": keep_together(timezone.localtime(a.submitted_at).strftime("%-d %b %Y")),
        "guardian": a.guardian_name,
        "phone": services.phone(a.guardian_phone),
        "fee_received": a.fee_received_at is not None,
    }


def _open_sentence(row, classes) -> str:
    if classes:
        until = f" until {keep_together(row.closes_on.strftime('%-d %b %Y'))}" if row.closes_on else ""
        return f"Open{until} for {', '.join(keep_together(c.name) for c in classes)}."
    if not row.is_on:
        return "Online applications are switched off."
    if row.closes_on is not None and timezone.localdate() > row.closes_on:
        return f"Closed on {keep_together(row.closes_on.strftime('%-d %b %Y'))}."
    return "Closed: none of the classes chosen is offered now."


@router.get("/", response={200: ListOut, 403: MessageOut}, tags=["applicants"])
def applicants(request, status: str = "", class_name: str = "", q: str = "", page: int = 1):
    school, refused = _refused(request)
    if refused is not None:
        return refused
    here = _looked_at(request, school)
    in_class, rows = _chosen(here, status, class_name, q)
    # Counts per status for the class chosen, so choosing a status never hides the others' numbers.
    counts = dict(in_class.order_by().values_list("status").annotate(n=Count("pk")))
    # Youngest level first. A level renamed since is listed under each name it was applied for by.
    by_class = here.order_by().values_list("class_applied_for").annotate(
        n=Count("pk"), at=Min("level")
    ).order_by("at", "class_applied_for")
    total = rows.count()
    pages = max(1, -(-total // PAGE))
    page = min(max(page, 1), pages)
    row = services.settings()
    classes = services.open_levels(school, row)
    view = view_for(request)
    return ListOut(
        statuses=[ChoiceOut(value=s.value, label=s.label, count=counts.get(s.value, 0)) for s in Status],
        classes=[ChoiceOut(value=name, label=name, count=n) for name, n, _ in by_class],
        total=total,
        page=page,
        pages=pages,
        rows=[_row(a) for a in rows[(page - 1) * PAGE: page * PAGE]],
        is_open=bool(classes),
        open_sentence=_open_sentence(row, classes),
        may_accept=access.may_accept(request.user, school),
        looking_at=view.label if view.choices and view.chosen != ALL else "",
    )


_COLUMNS = (
    ("Reference", lambda a: a.reference),
    ("Status", lambda a: Status(a.status).label),
    ("Sent", lambda a: timezone.localtime(a.submitted_at).date()),
    ("Child's first name", lambda a: a.first_name),
    ("Other names", lambda a: a.other_names),
    ("Surname", lambda a: a.surname),
    ("Date of birth", lambda a: a.date_of_birth),
    ("Sex", lambda a: a.get_sex_display()),
    ("Class applied for", lambda a: a.class_applied_for),
    ("Previous school", lambda a: a.previous_school),
    ("State of origin", lambda a: a.state_of_origin),
    ("LGA of origin", lambda a: a.lga_of_origin),
    ("Parent or guardian", lambda a: a.guardian_name),
    ("Relationship", lambda a: a.get_relationship_display()),
    ("Phone", lambda a: services.phone(a.guardian_phone)),
    ("Email", lambda a: a.guardian_email),
    ("Address", lambda a: a.guardian_address),
    ("Test date", lambda a: a.test_on),
    ("Test score", lambda a: a.test_score),
    ("Out of", lambda a: a.test_out_of),
    ("Class offered", lambda a: a.offered_class),
    ("Resumption date", lambda a: a.resumes_on),
    ("Form fee received", lambda a: "Yes" if a.fee_received_at else ""),
    ("Form fee method", lambda a: a.get_fee_method_display() if a.fee_method else ""),
    ("Form fee reference", lambda a: a.fee_reference),
)


@router.get("/csv/", response={200: None, 403: MessageOut}, tags=["applicants"])
def applicants_csv(request, status: str = "", class_name: str = "", q: str = ""):
    """The list as a file. Each download is written in the setup log with its row count."""
    from results.national_ca import _csv_cell

    school, refused = _refused(request)
    if refused is not None:
        return refused
    rows = list(_chosen(_looked_at(request, school), status, class_name, q)[1])
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow([name for name, _ in _COLUMNS])
    for a in rows:
        writer.writerow([_csv_cell(read(a)) for _, read in _COLUMNS])
    log.record(
        request.user, school, action="exported", kind="applicants", item_name="Applicants",
        summary=f"Downloaded {len(rows)} applicant{'' if len(rows) == 1 else 's'} as a CSV file.",
    )
    response = HttpResponse("\ufeff" + out.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="applicants-{timezone.localdate().isoformat()}.csv"'
    response["Cache-Control"] = "private, no-store"
    return response


# -- the settings --------------------------------------------------------------------


def _settings_out(request, school) -> SettingsOut:
    # Every section's levels, whatever the switcher is on: these settings are the whole school's.
    row, saved = services.settings(), notice.current()
    return SettingsOut(
        is_on=row.is_on,
        open_levels=[level.number for level in levels.among(school, row.open_levels)],
        levels=_choices(levels.offered(school)),
        closes_on=row.closes_on,
        reference_letters=row.reference_letters,
        default_letters=services.default_letters(school),
        form_fee=services.naira(row.form_fee_kobo) if row.form_fee_kobo else "",
        offer_text=row.offer_text,
        default_offer_text=services.DEFAULT_OFFER_TEXT,
        notice_text=saved.text if saved else notice.starter(school),
        notice_saved=saved is not None,
        notice_saved_line=f"Saved by {saved.saved_by_name} on {_when(saved.saved_at)}." if saved else "",
        starter_label=notice.STARTER_LABEL,
        may_save_notice=access.may_save_notice(request.user, school),
        open_sentence=_open_sentence(row, services.open_levels(school, row)),
        form_url=f"{request.scheme}://{request.get_host()}/apply/",
    )


@router.get("/settings/", response={200: SettingsOut, 403: MessageOut}, tags=["applicants"])
def read_settings(request):
    school, refused = _refused(request)
    return refused or _settings_out(request, school)


@router.post("/settings/", response={200: SettingsOut, 403: MessageOut, 422: MessageOut}, tags=["applicants"])
def save_settings(request, payload: SettingsIn):
    school, refused = _refused(request)
    if refused is not None:
        return refused
    try:
        services.save_settings_as(request.user, school, **payload.dict())
    except services.AdmissionsError as exc:
        return 422, MessageOut(detail=str(exc))
    return _settings_out(request, school)


@router.post("/notice/", response={200: SettingsOut, 403: MessageOut, 422: MessageOut}, tags=["applicants"])
def save_notice(request, payload: NoticeIn):
    school, refused = _refused(request)
    if refused is not None:
        return refused
    try:
        notice.save_as(request.user, school, payload.text)
    except notice.NotAllowedToSave as exc:
        return 403, MessageOut(detail=str(exc))
    except notice.NoticeRefused as exc:
        return 422, MessageOut(detail=str(exc))
    return _settings_out(request, school)


# -- one applicant ---------------------------------------------------------------------


def _fee_note(a) -> str:
    if a.fee_received_at is None:
        return ""
    amount = f"₦{services.naira(a.fee_amount_kobo)}, " if a.fee_amount_kobo else ""
    reference = f", reference {a.fee_reference}" if a.fee_reference else ""
    method = FeeMethod(a.fee_method).label
    return f"{amount}{method}{reference}, noted {_when(a.fee_received_at)}"


def _detail(request, school, a) -> DetailOut:
    row = services.settings()
    return DetailOut(
        **_row(a),
        date_of_birth=a.date_of_birth,
        sex=a.get_sex_display(),
        previous_school=a.previous_school,
        state_of_origin=a.state_of_origin,
        lga_of_origin=a.lga_of_origin,
        relationship=Relationship(a.relationship).label,
        email=a.guardian_email,
        address=a.guardian_address,
        consented_at=_when(a.consented_at),
        notice_text=a.privacy_notice.text,
        papers=[
            PaperOut(url=f"/api/applicants/{a.pk}/papers/{p['key']}/", **p) for p in uploads.described(a)
        ],
        papers_not_kept=a.papers_not_kept,
        test_on=a.test_on,
        test_at=a.test_at.strftime("%H:%M") if a.test_at else "",
        test_venue=a.test_venue,
        score=services.plain(a.test_score) if a.test_score is not None else "",
        out_of=services.plain(a.test_out_of) if a.test_out_of is not None else "",
        offered_class=a.offered_class,
        level=a.level if a.offered_level is None else a.offered_level,
        resumes_on=a.resumes_on,
        letter_url=f"/api/applicants/{a.pk}/letter/" if a.status in letter.PRINTABLE else "",
        fee_note=_fee_note(a),
        fee_setting=services.naira(row.form_fee_kobo) if row.form_fee_kobo else "",
        fee_methods=[ChoiceOut(value=m.value, label=m.label) for m in FeeMethod],
        moves=[s.value for s in Status if s in services.MOVES[Status(a.status)]],
        may_accept=access.may_accept(request.user, school),
        levels=_choices(levels.offered(school)),
        child_word=levels.child_word(a),
        student_membership_id=a.student_membership_id,
        events=[
            EventOut(
                at=_when(e.at), by=e.by_name, summary=e.summary, note=e.note,
                from_label=Status(e.from_status).label if e.from_status else "",
                to_label=Status(e.to_status).label,
            )
            for e in a.events.all()
        ],
    )


@router.get("/{int:application_id}/", response={200: DetailOut, 403: MessageOut}, tags=["applicants"])
def applicant(request, application_id: int):
    school, refused = _refused(request)
    return refused or _detail(request, school, _application(school, application_id))


@router.get("/{int:application_id}/papers/{paper}/", response={200: None, 403: MessageOut}, tags=["applicants"])
def a_paper(request, application_id: int, paper: str):
    """What the parent sent, to somebody who may see applicants here."""
    from files import service
    from files.views import PRIVATE, send

    school, refused = _refused(request)
    if refused is not None:
        return refused
    a = _application(school, application_id)
    if paper not in uploads.BY_KEY:
        raise Http404("No such paper.")
    stored = service.current(uploads.stored_for(a, paper))
    if stored is None:
        raise Http404("No such paper.")
    return send(
        stored, uploads.shown_variant(stored), cache_control=PRIVATE, download_name=f"{a.reference}-{paper}.pdf"
    )


@router.get(
    "/{int:application_id}/letter/", response={200: None, 403: MessageOut, 409: MessageOut}, tags=["applicants"]
)
def offer_letter(request, application_id: int):
    school, refused = _refused(request)
    if refused is not None:
        return refused
    a = _application(school, application_id)
    if a.status not in letter.PRINTABLE:
        return 409, MessageOut(detail="There is a letter to print once an offer has been made.")
    response = HttpResponse(letter.render(a, school), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{letter.filename(a)}"'
    response["Cache-Control"] = "private, no-store"
    return response


_CHANGED = {200: DetailOut, 403: MessageOut, 409: MessageOut, 422: MessageOut}


def _changing(request, act):
    """Run one staff act and answer with the applicant as they are now, or the refusal's sentence."""
    school, refused = _refused(request)
    if refused is not None:
        return refused
    try:
        application = act(school)
    except services.NoSuchApplication:
        raise Http404("No such applicant.")
    except services.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    except services.WrongStatus as exc:
        return 409, MessageOut(detail=str(exc))
    except services.AdmissionsError as exc:
        return 422, MessageOut(detail=str(exc))
    return _detail(request, school, _application(school, application.pk))


@router.post("/{int:application_id}/test/", response=_CHANGED, tags=["applicants"])
def invite(request, application_id: int, payload: TestIn):
    return _changing(request, lambda school: services.invite_as(
        request.user, school, application_id, on=payload.on, at=payload.at, venue=payload.venue, note=payload.note
    ))


@router.post("/{int:application_id}/score/", response=_CHANGED, tags=["applicants"])
def score(request, application_id: int, payload: ScoreIn):
    return _changing(request, lambda school: services.score_as(
        request.user, school, application_id, score=payload.score, out_of=payload.out_of, note=payload.note
    ))


@router.post("/{int:application_id}/offer/", response=_CHANGED, tags=["applicants"])
def offer(request, application_id: int, payload: OfferIn):
    return _changing(request, lambda school: services.offer_as(
        request.user, school, application_id,
        offered_level=payload.offered_level, resumes_on=payload.resumes_on, note=payload.note,
    ))


@router.post("/{int:application_id}/close/", response=_CHANGED, tags=["applicants"])
def close(request, application_id: int, payload: CloseIn):
    return _changing(request, lambda school: services.close_as(
        request.user, school, application_id, payload.to, note=payload.note
    ))


@router.post("/{int:application_id}/fee/", response=_CHANGED, tags=["applicants"])
def fee(request, application_id: int, payload: FeeIn):
    """A note that the form fee came in. Nothing here writes to the fee books."""
    return _changing(request, lambda school: services.note_fee_as(
        request.user, school, application_id, **payload.dict()
    ))


# -- accepting ---------------------------------------------------------------------------


def _why(child) -> str:
    said = []
    if SAME_CHILD in child.reasons:
        said.append("Same name and date of birth")
    if SAME_NAME in child.reasons:
        said.append("Same name, with no date of birth on record")
    if len(said) < len(child.reasons):
        said.append("A parent has the same phone number or email")
    return ". ".join(said) + "."


def _possible(children) -> list:
    return [
        PossibleOut(
            student_membership_id=c.membership_id, name=c.name, admission_number=c.admission_number,
            class_name=c.class_name, on_the_roll=c.on_the_roll, why=_why(c),
        )
        for c in children
    ]


def _refused_accepting(request):
    school, refused = _refused(request)
    if refused is None and not access.may_accept(request.user, school):
        refused = (403, MessageOut(detail=access.MAY_NOT_ACCEPT))
    return school, refused


@router.get("/{int:application_id}/accept/", response={200: AcceptFormOut, 403: MessageOut}, tags=["applicants"])
def accept_form(request, application_id: int):
    """What the administrator chooses from: the arms of the section (the offered level's first), the terms, the duplicates."""
    school, refused = _refused_accepting(request)
    if refused is not None:
        return refused
    a = _application(school, application_id)
    groups = levels.likeliest_first(ClassGroup.objects.filter(is_active=True, section=a.section), a)
    terms = Term.objects.filter(Q(is_current=True) | Q(ends_on__gte=timezone.localdate())).order_by("starts_on")
    return AcceptFormOut(
        child=a.child_name,
        offered_class=a.offered_class,
        section=LABELS[a.section],
        groups=[ChoiceOut(value=str(g.pk), label=g.name) for g in groups],
        terms=[ChoiceOut(value=str(t.pk), label=f"{t}{' (current)' if t.is_current else ''}") for t in terms],
        duplicates=_possible(possible(school, a)) if a.status == Status.OFFERED else [],
    )


@router.post(
    "/{int:application_id}/accept/",
    response={200: AcceptedOut, 403: MessageOut, 409: DuplicatesOut, 422: MessageOut},
    tags=["applicants"],
)
def accept(request, application_id: int, payload: AcceptIn):
    school, refused = _refused_accepting(request)
    if refused is not None:
        return refused
    group = ClassGroup.objects.filter(pk=payload.class_group_id).first()
    term = Term.objects.filter(pk=payload.term_id).first()
    if group is None or term is None:
        return 422, MessageOut(detail="Choose the class and the term.")
    try:
        done = convert.accept_as(
            request.user, school, application_id, class_group=group, term=term,
            reference=payload.admission_number, existing_student_id=payload.existing_student_id,
            different_from=payload.different_from, note=payload.note,
        )
    except convert.PossibleDuplicates as exc:
        return 409, DuplicatesOut(detail=str(exc), duplicates=_possible(exc.children))
    except services.NoSuchApplication:
        raise Http404("No such applicant.")
    except services.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    except services.WrongStatus as exc:
        return 409, DuplicatesOut(detail=str(exc))
    except services.AdmissionsError as exc:
        return 422, MessageOut(detail=str(exc))
    return AcceptedOut(
        student_membership_id=done.membership.pk,
        student=done.membership.display_name or done.membership.user.full_name,
        username=done.membership.user.username,
        admission_number=done.membership.reference or "",
        created=done.created,
        already=done.already,
        notes=done.notes,
    )


__all__ = ["router"]
