"""HTTP for the school's calendar. One route, and it has no page.

`Term.school_days` is the denominator of every attendance figure a card prints,
and until this route it had constraints, documentation and **no writer** — no
admin, no form, no service function, reachable only from the ORM. So a school
could keep a perfect register all term and still send home a card with a blank
attendance line, because nothing could ever say how many days the term held.

**There is deliberately no screen**, and D12 in `docs/attendance.md` is the
argument: there are no staff pages anywhere in this project yet, and inventing
one here would drag the attendance slice into the staff-UI problem the register
screen already has to solve — the same problem, once, rather than twice in two
shapes. Nobody should read this route's existence as implying a page.
"""

from datetime import date
from typing import Optional

from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from ninja import Router, Schema

from accounts.session import session_auth

from . import services
from .models import Term

router = Router(auth=session_auth)


class TermLengthIn(Schema):
    """How many teaching days the term held, as the school counts them.

    Nullable, and clearing is a real act rather than a mistake: a term whose
    length was entered wrongly and is not yet known again is better described by
    a blank than by a number somebody has stopped believing. A blank prints as
    "not recorded" on the card rather than as a zero.
    """

    school_days: Optional[int] = None


class TermOut(Schema):
    term_id: int
    term: str
    starts_on: str
    ends_on: str
    calendar_days: int
    school_days: Optional[int]
    #: The school's cut-off, or null when it has set none.
    attendance_cutoff: Optional[str] = None
    #: The last day whose registers count on the report card: the cut-off, or
    #: the term's last day.
    attendance_through: str = ""
    #: The term's Open Day, or null (the Oyo State sheet prints it).
    open_day: Optional[str] = None


class OpenDayIn(Schema):
    """The day of the term's Open Day. Null clears it."""

    open_day: Optional[date] = None


class CutoffIn(Schema):
    """The last day whose registers count on the term's report cards.

    Null clears it, and the term's last day is then the cut-off.
    """

    attendance_cutoff: Optional[date] = None


class MessageOut(Schema):
    detail: str


#: One sentence for every refusal, so that "you may not" and "there is no such
#: term" cannot be told apart by their wording. The gate
#: `gradebook.api._MAY_NOT_MARK` sets, for the reason it gives.
_MAY_NOT_SET = (
    "How many days a term taught is declared by a principal or an "
    "administrator of the school."
)


def _school_of(request):
    school = getattr(request, "school", None)
    if school is None:
        raise Http404("No calendar on this host.")
    return school


@router.put(
    "/terms/{int:term_id}/length/",
    response={200: TermOut, 403: MessageOut, 422: MessageOut},
)
def set_term_length(request, term_id: int, payload: TermLengthIn):
    """Declare how many teaching days this term held.

    Authority **before** the lookup, for the reason
    `attendance.api._refuse_non_markers()` spells out: asking it second turns
    this route into an existence oracle for anybody signed in at the school, who
    could walk the id space and learn which terms are real by reading the status
    code.

    422 rather than 409 for a count the constraints refuse — more days than the
    term contains, or fewer than one. That is the request disagreeing with the
    calendar it names, not the school being in the wrong state.
    """
    school = _school_of(request)
    if not services.can_set_school_days(request.user, school):
        return 403, MessageOut(detail=_MAY_NOT_SET)

    term = get_object_or_404(Term, pk=term_id)
    try:
        term = services.set_school_days(term, payload.school_days, by=request.user)
    except Exception as exc:  # ValidationError from full_clean(), narrowed below
        from django.core.exceptions import ValidationError

        if not isinstance(exc, ValidationError):
            raise
        return 422, MessageOut(detail=_first_message(exc))

    return _term_out(term)


def _term_out(term) -> TermOut:
    return TermOut(
        term_id=term.pk,
        term=str(term),
        starts_on=term.starts_on.isoformat(),
        ends_on=term.ends_on.isoformat(),
        calendar_days=term.calendar_days,
        school_days=term.school_days,
        attendance_cutoff=term.attendance_cutoff.isoformat() if term.attendance_cutoff else None,
        attendance_through=term.attendance_through.isoformat(),
        open_day=term.open_day.isoformat() if term.open_day else None,
    )


@router.put(
    "/terms/{int:term_id}/open-day/",
    response={200: TermOut, 403: MessageOut, 422: MessageOut},
)
def set_open_day(request, term_id: int, payload: OpenDayIn):
    """The day of this term's Open Day. Authority before the lookup, as above."""
    school = _school_of(request)
    if not services.can_set_school_days(request.user, school):
        return 403, MessageOut(detail=_MAY_NOT_SET_OPEN_DAY)

    term = get_object_or_404(Term, pk=term_id)
    from django.core.exceptions import ValidationError

    try:
        term = services.set_open_day_as(request.user, term, payload.open_day, school=school)
    except services.NotAllowedToSetTermLength:
        return 403, MessageOut(detail=_MAY_NOT_SET_OPEN_DAY)
    except ValidationError as exc:
        return 422, MessageOut(detail=_first_message(exc))
    return _term_out(term)


_MAY_NOT_SET_OPEN_DAY = "A term's Open Day is set by a principal or an administrator of the school."


@router.put(
    "/terms/{int:term_id}/attendance-cutoff/",
    response={200: TermOut, 403: MessageOut, 409: MessageOut, 422: MessageOut},
)
def set_attendance_cutoff(request, term_id: int, payload: CutoffIn):
    """Set the last day whose registers count on this term's report cards.

    Audit finding G-10, as decided: registers are never locked; a teacher may
    correct one at any time. What the card prints is the count of school days
    to this day, frozen when the card is released. Authority before the lookup,
    as above. 409 once a card of the term has gone home (every card of a term is
    counted to one day); 422 for a day outside the term.
    """
    school = _school_of(request)
    if not services.can_set_school_days(request.user, school):
        return 403, MessageOut(detail=_MAY_NOT_SET_CUTOFF)

    term = get_object_or_404(Term, pk=term_id)
    try:
        term = services.set_attendance_cutoff_as(
            request.user, term, payload.attendance_cutoff, school=school
        )
    except services.NotAllowedToSetTermLength:
        return 403, MessageOut(detail=_MAY_NOT_SET_CUTOFF)
    except services.CutoffFixed as exc:
        return 409, MessageOut(detail=str(exc))
    except Exception as exc:  # ValidationError from full_clean(), narrowed below
        from django.core.exceptions import ValidationError

        if not isinstance(exc, ValidationError):
            raise
        return 422, MessageOut(detail=_first_message(exc))
    return _term_out(term)


_MAY_NOT_SET_CUTOFF = (
    "The day a term's attendance is counted to on the report card is set by a "
    "principal or an administrator of the school."
)


def _first_message(exc) -> str:
    """One sentence out of a `ValidationError`, whatever shape it arrived in.

    `full_clean()` raises with `message_dict` for field errors and
    `messages` for constraint ones, and a check constraint surfaces as the
    latter carrying the constraint's own name. Both are flattened here rather
    than at the call site, so the route has one answer shape.
    """
    messages = getattr(exc, "messages", None) or [str(exc)]
    return messages[0]


# ---------------------------------------------------------------------------
# Setting the school up: the calendar, and the groups children sit in.
#
# Both are tenant tables, so there is **no school slug in any path**: the
# connection has already been pointed at one schema by `TenantMainMiddleware`,
# and a slug would be a second opinion about which school this is, free to
# disagree with it. `gradebook/api.py` sets that rule out at length.
# ---------------------------------------------------------------------------

from datetime import date  # noqa: E402
from typing import Dict, List, Optional  # noqa: E402

from . import calendar_preset, enrolment_check, oyo_calendar  # noqa: E402
from schools import sections  # noqa: E402

from .models import ClassGroup, TermName  # noqa: E402

#: What a caller who may not shape the school is told. One sentence for every
#: refusal here, so "may you?" and "does that exist?" cannot be told apart by
#: their wording.
_MAY_NOT_SET_UP = (
    "The calendar and the class groups are set up by a principal or an "
    "administrator of the school."
)


class TermRowOut(Schema):
    term_id: int
    session: str
    name: str
    name_label: str
    starts_on: str
    ends_on: str
    school_days: Optional[int] = None
    #: The school's attendance cut-off, or null when it has set none.
    attendance_cutoff: Optional[str] = None
    #: The last day whose registers count on the report card.
    attendance_through: str = ""
    #: The term's Open Day, or null (the Oyo State sheet prints it).
    open_day: Optional[str] = None
    is_current: bool


class ClassRowOut(Schema):
    class_group_id: int
    name: str
    level: int
    is_active: bool


class CardLookOut(Schema):
    """How this school's report card looks: its one colour, and whether it has
    a crest. The crest itself is `GET card/crest/`, an image, so this answer
    stays small. `crest_version` changes whenever the crest does, for the page
    to put on the image's URL."""

    colour: str
    default_colour: str
    has_crest: bool
    crest_version: Optional[str] = None
    #: A new crest is being drawn by the media worker: ask again in a moment.
    crest_processing: bool = False
    #: Why the last crest uploaded could not be used, in a sentence; else "".
    crest_problem: str = ""
    #: What the card prints in the circle when there is no crest.
    initials: str = ""
    #: Which card the school prints: "standard" or "ogun" (`results.ogun`).
    template: str = "standard"
    #: Whether the card prints the child's position in class.
    show_position: bool = False
    #: Whether the Ogun State card opens with the ministry's heading.
    show_ministry: bool = False
    #: Oyo State sheet: fill the Attendance part from the register.
    fill_attendance_from_register: bool = False
    #: Oyo State sheet: the Ministry approval number in its head.
    ministry_approval_no: str = ""


class SetUpOut(Schema):
    """The school's shape: every term and every class group.

    **Nothing here costs a child a query.** A "45 enrolled" column per class
    would be a per-group read on the screen an administrator opens to add one
    more group, and the number it produced would be a second implementation of
    something the placement screens already answer.
    """

    terms: List[TermRowOut]
    classes: List[ClassRowOut]
    may_set_up: bool
    #: "Nursery, Primary and Junior secondary", or null for a school with junior and senior
    #: secondary only, whose page is what it always was. `docs/sections.md`.
    sections: Optional[str] = None
    #: Whether the settings that are about JSS and SS classes are this school's.
    secondary: bool = True
    card: Optional[CardLookOut] = None
    #: Blank until the office sets it up. `docs/messaging.md` D17: every email
    #: this platform sends on the school's behalf carries this as `Reply-To`.
    contact_email: str = ""
    #: What the school's public page says: its short about text, address and phone.
    about: str = ""
    address: str = ""
    phone: str = ""
    #: What the header calls the school; blank means the name before its first comma.
    short_name: str = ""
    short_name_default: str = ""
    #: The local government area the school sits in, printed on the Ogun
    #: State card beside its name, and the twenty Ogun ones to offer.
    lga: str = ""
    lga_choices: List[str] = []
    #: The school's code with the state, printed after the LGA.
    school_code: str = ""
    #: Each subject and its department, for the Ogun State senior card.
    subjects: List[dict] = []
    departments: List[dict] = []
    #: The affective and psychomotor sections, their traits and the scale, with
    #: the latest changes (`results.conduct_api`). Edited through that router.
    conduct: Optional[dict] = None
    #: The session of the calendar an Oyo State template school may load
    #: (`academics.calendar_preset`), else null.
    calendar: Optional[str] = None


class NewTermIn(Schema):
    session: str
    name: str
    starts_on: date
    ends_on: date
    next_term_starts_on: Optional[date] = None


class NewClassIn(Schema):
    name: str
    level: int = 0


def _term_row(term) -> TermRowOut:
    return TermRowOut(
        term_id=term.pk,
        session=term.session,
        name=term.name,
        name_label=TermName(term.name).label,
        starts_on=term.starts_on.isoformat(),
        ends_on=term.ends_on.isoformat(),
        school_days=term.school_days,
        attendance_cutoff=term.attendance_cutoff.isoformat() if term.attendance_cutoff else None,
        attendance_through=term.attendance_through.isoformat(),
        open_day=term.open_day.isoformat() if term.open_day else None,
        is_current=term.is_current,
    )


def _class_row(group) -> ClassRowOut:
    return ClassRowOut(
        class_group_id=group.pk,
        name=group.name,
        level=group.level,
        is_active=group.is_active,
    )


def _refuse_outsiders(request, school):
    """Authority **before either read**, the oracle rule this app already keeps.

    Admitted on `SETUP_ROLES`, which is also who may write: there is nothing on
    this screen a person may look at and not change, so a wider viewing set
    would be a list of the school's shape shown to anybody signed in there.
    """
    if not services.can_set_up(request.user, school):
        return 403, MessageOut(detail=_MAY_NOT_SET_UP)
    return None


def _conduct_settings(actor, school):
    """The conduct sections' settings, for whoever may change them."""
    from results import conduct_api, ratings

    if not ratings.can_configure_ratings(actor, school):
        return None
    return conduct_api.settings_payload().dict()


@router.get("/setup/", response={200: SetUpOut, 403: MessageOut})
def setup(request):
    """Every term and every class group, in the order each declares.

    Two queries, and neither touches a student.
    """
    school = _school_of(request)
    refused = _refuse_outsiders(request, school)
    if refused is not None:
        return refused

    return SetUpOut(
        terms=[_term_row(t) for t in Term.objects.all()],
        classes=[_class_row(g) for g in ClassGroup.objects.filter(hidden_by_section=False)],
        sections=None if sections.as_before(school) else sections.names(school),
        secondary=sections.runs_secondary(school),
        may_set_up=True,
        card=_card_look(school),
        contact_email=school.contact_email,
        about=school.about,
        address=school.address,
        phone=school.phone,
        short_name=school.short_name,
        short_name_default=short_name_of("", school.name),
        lga=school.lga,
        lga_choices=list(contact.OGUN_LGAS),
        school_code=school.school_code,
        subjects=[
            {"subject_id": s.pk, "name": s.name, "department": s.department}
            for s in Subject.objects.filter(is_active=True, section=sections.SECONDARY).order_by("name")
        ],
        departments=[{"value": d.value, "label": d.label} for d in Department],
        conduct=_conduct_settings(request.user, school),
        calendar=oyo_calendar.SESSION if calendar_preset.is_offered() else None,
    )


class TermPlanOut(Schema):
    name: str
    label: str
    fills: List[str]
    kept: List[str]
    #: Days opened the school may confirm, or null when it has one already.
    days: Optional[int] = None


class CalendarPreviewOut(Schema):
    session: str
    terms: List[TermPlanOut]


class CalendarConfirmIn(Schema):
    #: Days opened the school confirmed, by term name. A term left out keeps none.
    days: Dict[str, int] = {}


class CalendarDoneOut(Schema):
    done: List[str]


@router.get("/calendar-preset/", response={200: CalendarPreviewOut, 403: MessageOut, 409: MessageOut})
def calendar_preview(request):
    """What loading the Oyo State calendar would fill in. Writes nothing."""
    school = _school_of(request)
    refused = _refuse_outsiders(request, school)
    if refused is not None:
        return refused
    if not calendar_preset.is_offered():
        return 409, MessageOut(detail=calendar_preset.NOT_OYO)
    return 200, CalendarPreviewOut(
        session=oyo_calendar.SESSION, terms=[TermPlanOut(**p) for p in calendar_preset.preview()]
    )


@router.post("/calendar-preset/", response={200: CalendarDoneOut, 403: MessageOut, 409: MessageOut, 422: MessageOut})
def calendar_apply(request, payload: CalendarConfirmIn):
    """Fill what is empty, now the school has confirmed."""
    school = _school_of(request)
    refused = _refuse_outsiders(request, school)
    if refused is not None:
        return refused

    from django.core.exceptions import ValidationError

    try:
        done = calendar_preset.apply_as(request.user, school, payload.days)
    except services.NotAllowedToSetUp:
        return 403, MessageOut(detail=_MAY_NOT_SET_UP)
    except calendar_preset.NotOyo as exc:
        return 409, MessageOut(detail=str(exc))
    except calendar_preset.PresetRefused as exc:
        return 422, MessageOut(detail=str(exc))
    except ValidationError as exc:
        return 422, MessageOut(detail=_first_message(exc))
    return 200, CalendarDoneOut(done=done)


class ChildMissingOut(Schema):
    student_membership_id: int
    name: str
    reference: str
    missing: List[str]


class ClassMissingOut(Schema):
    class_group_id: int
    name: str
    size: int
    students: List[ChildMissingOut]


class EnrolmentCheckOut(Schema):
    term: str
    classes: List[ClassMissingOut]


def _enrolment_check(request, term_id, class_group_id):
    """Host, then authority, then what was asked about."""
    school = _school_of(request)
    if not enrolment_check.may_see(request.user, school):
        return (403, MessageOut(detail=enrolment_check.MAY_NOT_SEE)), None, None
    term = Term.objects.filter(pk=term_id).first()
    if term is None:
        return (404, MessageOut(detail="That term is not one of this school's.")), None, None
    if class_group_id:
        classes = list(ClassGroup.objects.filter(pk=class_group_id))
        if not classes:
            return (404, MessageOut(detail="That class is not one of this school's.")), None, None
    else:
        classes = list(ClassGroup.objects.filter(is_active=True))
    return None, term, enrolment_check.check(school, term, classes)


@router.get("/enrolment-details/", response={200: EnrolmentCheckOut, 403: MessageOut, 404: MessageOut})
def enrolment_details(request, term_id: int, class_group_id: Optional[int] = None):
    """Who in each class still lacks an enrolment detail (`academics.enrolment_check`)."""
    refused, term, entries = _enrolment_check(request, term_id, class_group_id)
    if refused:
        return refused
    return 200, EnrolmentCheckOut(term=str(term), classes=[ClassMissingOut(**e) for e in entries])


@router.get("/enrolment-details/export/", response={403: MessageOut, 404: MessageOut})
def enrolment_details_export(request, term_id: int, class_group_id: Optional[int] = None):
    """The same list as a CSV file. It names what is missing and holds no number."""
    refused, term, entries = _enrolment_check(request, term_id, class_group_id)
    if refused:
        return refused
    response = HttpResponse(enrolment_check.write_csv(entries), content_type="text/csv; charset=utf-8")
    name = f"enrolment-details-{term.session.replace('/', '-')}-{term.name}.csv"
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    response["Cache-Control"] = "private, no-store"
    return response


@router.post("/terms/", response={201: TermRowOut, 403: MessageOut, 422: MessageOut})
def create_term(request, payload: NewTermIn):
    """Open a term's record. **This does not make it current.**

    Two decisions, deliberately: a school opening next term's record while this
    one is still being taught is ordinary. `PUT /terms/{id}/current/` is the
    other one, said out loud.

    422 for a calendar that disagrees with itself — a term ending before it
    starts, a next term beginning before this one ends, a session and name
    already used. Those are `full_clean()` turning the model's constraints into
    sentences; the constraints still hold the rule.
    """
    school = _school_of(request)
    refused = _refuse_outsiders(request, school)
    if refused is not None:
        return refused

    from django.core.exceptions import ValidationError

    try:
        with transaction.atomic():
            term = services.create_term_as(
                request.user,
                payload.session,
                payload.name,
                payload.starts_on,
                payload.ends_on,
                school=school,
                next_term_starts_on=payload.next_term_starts_on,
            )
            # An Ogun school's new term opens with the sheet's papers.
            ogun.after_term_opened(term)
    except services.NotAllowedToSetUp:
        return 403, MessageOut(detail=_MAY_NOT_SET_UP)
    except ValidationError as exc:
        return 422, MessageOut(detail=_first_message(exc))

    return 201, _term_row(term)


class NotCarriedOut(Schema):
    name: str
    reference: str = ""
    why: str


class TermChangeClassOut(Schema):
    class_group_id: int
    name: str
    carried: int
    already_placed: int
    not_carried: List[NotCarriedOut]


class TermChangeReviewOut(Schema):
    """What making a term current would do to the class lists. Nothing is changed."""

    term: TermRowOut
    from_term: Optional[TermRowOut] = None
    #: Whether the class lists are copied into the term. False for a term of another
    #: session (promotion's work), a step back, and a school with no term yet.
    carries: bool
    why_not: str = ""
    classes: List[TermChangeClassOut]
    carried: int
    already_placed: int
    not_carried: int
    in_new_term: int
    #: Leaving a third term for a new session: children not yet promoted.
    not_promoted: int = 0
    #: Sent back as `seen` on the `PUT` that makes the term current, which is
    #: refused without it or once the review no longer holds.
    token: str


class SeenIn(Schema):
    #: The `token` of the review the person was shown.
    seen: str = ""


class CurrentTermOut(TermRowOut):
    #: How many children's classes were copied into the term by this call. 0 on a
    #: second call, and whenever nothing is carried.
    carried: int = 0


@router.get(
    "/terms/{int:term_id}/current/review/",
    response={200: TermChangeReviewOut, 403: MessageOut},
)
def review_current_term(request, term_id: int):
    """Before the switch: each class, how many children go with it, who does not.

    Read-only (`term_change.review()`). The setup page shows this and asks before
    it sends the `PUT` below.
    """
    school = _school_of(request)
    refused = _refuse_outsiders(request, school)
    if refused is not None:
        return refused

    from . import term_change

    term = get_object_or_404(Term, pk=term_id)
    found = term_change.review(term)
    return 200, TermChangeReviewOut(
        term=_term_row(found.term),
        from_term=_term_row(found.from_term) if found.from_term else None,
        carries=found.carries,
        why_not=found.why_not,
        classes=[
            TermChangeClassOut(
                class_group_id=line.class_group_id,
                name=line.name,
                carried=line.carried,
                already_placed=line.already_placed,
                not_carried=[
                    NotCarriedOut(name=child.name, reference=child.reference, why=child.why)
                    for child in line.not_carried
                ],
            )
            for line in found.classes
        ],
        carried=found.carried,
        already_placed=found.already_placed,
        not_carried=found.not_carried,
        in_new_term=found.in_new_term,
        not_promoted=found.not_promoted,
        token=found.token,
    )


@router.put(
    "/terms/{int:term_id}/current/",
    response={200: CurrentTermOut, 403: MessageOut, 409: MessageOut, 422: MessageOut},
)
def set_current_term(request, term_id: int, payload: SeenIn = None):
    """Say which term the school is teaching now.

    **Only after the review, and only as reviewed.** `seen` is the `token` of
    `GET .../current/review/`. Without it, or when the review has changed since
    (a child placed, moved or taken off the roll), the answer is 409 and the
    current term stays where it was: look again, then send the new token.

    The previous one is cleared in the same transaction — `one_current_term` is
    a unique constraint on `is_current` where true, so setting a second without
    clearing the first is refused by the database. The service does both, so a
    school never has to know that and never gets half of it.

    Moving on to a later term also carries the subject teachers forward
    (`gradebook.assignments.carry_forward()`) and, within a session, **every
    class list** (`term_change.carry()`, audit finding G-01), all in the same
    transaction: the term is current with its classes in it, or nothing changed.
    Sent twice, the second call finds the term current already and carries
    nothing. A new session's first term gets no class list here; that is
    promotion's, a separate step.
    """
    school = _school_of(request)
    refused = _refuse_outsiders(request, school)
    if refused is not None:
        return refused

    term = get_object_or_404(Term, pk=term_id)
    from gradebook import assignments

    from . import term_change

    try:
        with transaction.atomic():
            # Locked, so two people making a term current at once go one after
            # the other and the second sees what the first did.
            was = Term.objects.select_for_update().filter(is_current=True).first()
            # What this switch will do, worked out under that lock, has to be
            # what the caller was shown.
            term_change.require_seen(term, payload.seen if payload else "")
            term = services.set_current_term_as(request.user, term, school=school)
            # A new term starts with the last one's subject teachers, copied in the
            # same transaction (`docs/subject-teachers.md`). Nothing, if it had none.
            assignments.carry_forward(school, was, term)
            # And with its class lists, so that registers, marking, bills and
            # reminders have children in them on the first day.
            carried = term_change.carry(was, term, by=request.user)
    except services.NotAllowedToSetUp:
        return 403, MessageOut(detail=_MAY_NOT_SET_UP)
    except term_change.ReviewNotSeen as exc:
        return 409, MessageOut(detail=str(exc))
    except services.ResultsInTheChain as exc:
        return 422, MessageOut(detail=f"{exc} The current term was not changed.")

    return 200, CurrentTermOut(**_term_row(term).dict(), carried=carried)


@router.post("/classes/", response={201: ClassRowOut, 403: MessageOut, 422: MessageOut})
def create_class_group(request, payload: NewClassIn):
    """Open a class group.

    `level` is the school's own ordering and is not derived from the name:
    "JSS 1A" sorts before "JSS 10A" as text, and no string rule survives a
    school running Nursery, Primary and Senior together.
    """
    school = _school_of(request)
    refused = _refuse_outsiders(request, school)
    if refused is not None:
        return refused

    from django.core.exceptions import ValidationError

    # A class added by name is a JSS or SS one; nursery and primary classes are added by
    # their level, on the section's own page (`academics.sections.add_class_as()`).
    section = sections.secondary_section(payload.name, payload.level)
    if section not in sections.running(school):
        return 422, MessageOut(
            detail=f"{sections.LABELS[section]} is not switched on. Add nursery and primary classes under "
            f"School sections, or ask the administrator to switch {sections.LABELS[section]} on there."
        )
    if payload.level < 0:
        return 422, MessageOut(detail="Where it sits in your order is nought or more.")
    try:
        group = services.create_class_group_as(
            request.user, payload.name, school=school, level=payload.level
        )
    except services.NotAllowedToSetUp:
        return 403, MessageOut(detail=_MAY_NOT_SET_UP)
    except ValidationError as exc:
        return 422, MessageOut(detail=_first_message(exc))

    return 201, _class_row(group)


# ---------------------------------------------------------------------------
# The report card's look: the school's crest and its one colour.
#
# Both live on `results.ReportCardSettings`, in this school's own schema, and
# `results.look` holds every rule about them. These routes are here because
# the setup page is where a school sets them, and they are gated exactly as
# the rest of setup is: host, then authority, then what was sent.
# ---------------------------------------------------------------------------

from django.http import HttpResponse  # noqa: E402

from results import look  # noqa: E402

_MAY_NOT_SET_THE_LOOK = (
    "A school's crest and colour are set by its principal or an administrator."
)


class ColourIn(Schema):
    #: Six hex digits; blank or null is the default blue.
    colour: Optional[str] = None


def _card_look(school) -> CardLookOut:
    row = look.settings()
    crest = look.crest_status()
    return CardLookOut(
        colour=row.colour or look.DEFAULT_COLOUR,
        default_colour=look.DEFAULT_COLOUR,
        has_crest=crest["ready"],
        crest_version=crest["version"],
        crest_processing=crest["processing"],
        crest_problem=crest["problem"],
        initials=look.initials(school.name),
        template=row.template,
        show_position=row.show_position,
        show_ministry=row.show_ministry,
        fill_attendance_from_register=row.fill_attendance_from_register,
        ministry_approval_no=row.ministry_approval_no,
    )


def _refuse_look_outsiders(request, school):
    if not services.can_set_up(request.user, school):
        return 403, MessageOut(detail=_MAY_NOT_SET_THE_LOOK)
    return None


@router.put("/card/colour/", response={200: CardLookOut, 403: MessageOut, 422: MessageOut})
def set_card_colour(request, payload: ColourIn):
    """The card's one colour. Refused, with a sentence, if white text on it
    would not read (`results.look.clean_colour()`)."""
    school = _school_of(request)
    refused = _refuse_look_outsiders(request, school)
    if refused is not None:
        return refused
    try:
        look.set_colour_as(request.user, school, payload.colour)
    except look.NotAllowedToSetTheLook:
        return 403, MessageOut(detail=_MAY_NOT_SET_THE_LOOK)
    except look.LookRefused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, _card_look(school)


class ShowPositionIn(Schema):
    show_position: bool


@router.put("/card/position/", response={200: CardLookOut, 403: MessageOut})
def set_card_position(request, payload: ShowPositionIn):
    """Whether the card prints the position in class. Off unless the school says."""
    school = _school_of(request)
    refused = _refuse_look_outsiders(request, school)
    if refused is not None:
        return refused
    try:
        look.set_show_position_as(request.user, school, payload.show_position)
    except look.NotAllowedToSetTheLook:
        return 403, MessageOut(detail=_MAY_NOT_SET_THE_LOOK)
    return 200, _card_look(school)


class ShowMinistryIn(Schema):
    show_ministry: bool


@router.put("/card/ministry/", response={200: CardLookOut, 403: MessageOut})
def set_card_ministry(request, payload: ShowMinistryIn):
    """Whether the Ogun State card opens with "Ogun State Government / Ministry
    of Education, Science and Technology". Off unless the school says."""
    school = _school_of(request)
    refused = _refuse_look_outsiders(request, school)
    if refused is not None:
        return refused
    try:
        look.set_show_ministry_as(request.user, school, payload.show_ministry)
    except look.NotAllowedToSetTheLook:
        return 403, MessageOut(detail=_MAY_NOT_SET_THE_LOOK)
    return 200, _card_look(school)


class OyoSettingsIn(Schema):
    fill_attendance_from_register: Optional[bool] = None
    ministry_approval_no: Optional[str] = None


@router.put("/card/oyo/", response={200: CardLookOut, 403: MessageOut, 422: MessageOut})
def set_card_oyo(request, payload: OyoSettingsIn):
    """The Oyo State sheet's register fill (off by default) and Ministry approval number."""
    school = _school_of(request)
    refused = _refuse_look_outsiders(request, school)
    if refused is not None:
        return refused
    try:
        look.set_oyo_settings_as(
            request.user,
            school,
            fill_attendance_from_register=payload.fill_attendance_from_register,
            ministry_approval_no=payload.ministry_approval_no,
        )
    except look.NotAllowedToSetTheLook:
        return 403, MessageOut(detail=_MAY_NOT_SET_THE_LOOK)
    except look.LookRefused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, _card_look(school)


@router.post("/card/crest/", response={200: CardLookOut, 403: MessageOut, 422: MessageOut})
def set_card_crest(request):
    """A new crest, as a multipart `crest` file: PNG, JPG or WebP, at most 5 MB.

    Answers at once with the crest `crest_processing`: the media worker draws
    it, and the page asks for the look again until it is ready (`files`).

    Read from `request.FILES` by hand rather than declared as a required
    parameter, so a caller who may not set the look is told so before being
    told what the route wants: host, then authority, then the field, the
    order every route in this codebase keeps. The size is checked before the
    file is read.
    """
    school = _school_of(request)
    refused = _refuse_look_outsiders(request, school)
    if refused is not None:
        return refused
    upload = request.FILES.get("crest")
    if upload is None:
        return 422, MessageOut(detail="Choose a PNG or JPG file for the crest.")
    try:
        look.set_crest_as(request.user, school, upload)
    except look.NotAllowedToSetTheLook:
        return 403, MessageOut(detail=_MAY_NOT_SET_THE_LOOK)
    except look.LookRefused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, _card_look(school)


@router.delete("/card/crest/", response={200: CardLookOut, 403: MessageOut})
def clear_card_crest(request):
    """No crest: the card prints the school's initials in its colour."""
    school = _school_of(request)
    refused = _refuse_look_outsiders(request, school)
    if refused is not None:
        return refused
    try:
        look.clear_crest_as(request.user, school)
    except look.NotAllowedToSetTheLook:
        return 403, MessageOut(detail=_MAY_NOT_SET_THE_LOOK)
    return 200, _card_look(school)


@router.get("/card/crest/", response={403: MessageOut, 404: MessageOut})
def card_crest(request):
    """This school's crest, as the card prints it: a PNG, from this schema.

    There is no id in the path to guess at. The school is the host's, so the
    only crest this can answer with is the one belonging to the school whose
    address it was asked on.
    """
    school = _school_of(request)
    refused = _refuse_look_outsiders(request, school)
    if refused is not None:
        return refused
    stored = look.crest_file()
    if stored is not None:
        from files.views import send

        return send(stored, "card.png", cache_control="private, max-age=0, must-revalidate")
    crest = look.crest_png()
    if not crest:
        return 404, MessageOut(detail="This school has no crest yet.")
    response = HttpResponse(crest, content_type="image/png")
    response["Cache-Control"] = "private, max-age=0, must-revalidate"
    response["X-Content-Type-Options"] = "nosniff"
    return response


# ---------------------------------------------------------------------------
# The school's contact email — where a reply to its own outgoing mail lands.
# On `School` itself, shared rather than in this schema, for the reason
# `schools.contact` gives; gated exactly as the look above is.
# ---------------------------------------------------------------------------

from schools import contact  # noqa: E402
from schools.models import short_name_of  # noqa: E402


class ContactEmailIn(Schema):
    #: Blank clears it.
    contact_email: str = ""


class ContactEmailOut(Schema):
    contact_email: str


@router.put("/contact-email/", response={200: ContactEmailOut, 403: MessageOut, 422: MessageOut})
def set_contact_email(request, payload: ContactEmailIn):
    """This school's own reply address. Refused, with a sentence, if it does
    not look like an email address."""
    school = _school_of(request)
    refused = _refuse_outsiders(request, school)
    if refused is not None:
        return refused
    try:
        address = contact.set_contact_email_as(request.user, school, payload.contact_email)
    except services.NotAllowedToSetUp:
        return 403, MessageOut(detail=_MAY_NOT_SET_UP)
    except contact.NotAnEmailAddress as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, ContactEmailOut(contact_email=address)


# What the school's public page says: a short about text, an address and a phone
# number. Same authority as the contact email above.


class PublicDetailsIn(Schema):
    #: Blank clears a field.
    about: str = ""
    address: str = ""
    phone: str = ""
    #: Left out, the short name is unchanged; blank goes back to the default.
    short_name: Optional[str] = None


class PublicDetailsOut(Schema):
    about: str
    address: str
    phone: str
    short_name: str = ""


@router.put("/public-page/", response={200: PublicDetailsOut, 403: MessageOut, 422: MessageOut})
def set_public_page(request, payload: PublicDetailsIn):
    """The about text, address and phone on this school's public page."""
    school = _school_of(request)
    refused = _refuse_outsiders(request, school)
    if refused is not None:
        return refused
    try:
        school = contact.set_public_details_as(
            request.user, school, about=payload.about, address=payload.address,
            phone=payload.phone, short_name=payload.short_name,
        )
    except services.NotAllowedToSetUp:
        return 403, MessageOut(detail=_MAY_NOT_SET_UP)
    except contact.PublicDetailsRefused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, PublicDetailsOut(
        about=school.about, address=school.address, phone=school.phone, short_name=school.short_name
    )


class LgaIn(Schema):
    #: Blank clears each.
    lga: str = ""
    school_code: str = ""


class LgaOut(Schema):
    lga: str
    school_code: str = ""


@router.put("/lga/", response={200: LgaOut, 403: MessageOut, 422: MessageOut})
def set_lga(request, payload: LgaIn):
    """The local government area the school sits in, as its card prints it."""
    school = _school_of(request)
    refused = _refuse_outsiders(request, school)
    if refused is not None:
        return refused
    try:
        with transaction.atomic():
            lga = contact.set_lga_as(request.user, school, payload.lga)
            code = contact.set_school_code_as(request.user, school, payload.school_code)
    except services.NotAllowedToSetUp:
        return 403, MessageOut(detail=_MAY_NOT_SET_UP)
    except contact.PublicDetailsRefused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, LgaOut(lga=lga, school_code=code)


# ---------------------------------------------------------------------------
# Which report card the school prints. Choosing the Ogun State card applies its
# assessments, traits and scale (`results.ogun`), never over a mark or rating.
# ---------------------------------------------------------------------------

from results import ogun  # noqa: E402


class TemplateIn(Schema):
    template: str


class AppliedOut(Schema):
    assessments_set: List[str]
    assessments_kept: List[str]
    traits_added: List[str]
    traits_renamed: List[str]
    traits_hidden: List[str]
    #: Terms that keep the scheme their marks were entered under.
    terms_kept: List[str] = []


class TemplateOut(Schema):
    template: str
    #: What choosing Ogun set up. Absent for the Standard card.
    applied: Optional[AppliedOut] = None


@router.put("/card/template/", response={200: TemplateOut, 403: MessageOut, 422: MessageOut})
def set_card_template(request, payload: TemplateIn):
    """Choose the Standard card or the Ogun State card, which sets itself up."""
    school = _school_of(request)
    refused = _refuse_outsiders(request, school)
    if refused is not None:
        return refused
    try:
        row, applied = ogun.set_template_as(request.user, school, payload.template)
    except ogun.NotAllowedToChooseTheTemplate as exc:
        return 403, MessageOut(detail=str(exc))
    except ogun.TemplateRefused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, TemplateOut(
        template=row.template,
        applied=AppliedOut(**applied.__dict__) if applied else None,
    )


# ---------------------------------------------------------------------------
# Which department a subject sits under on the Ogun State senior card.
# ---------------------------------------------------------------------------

from gradebook.models import Department, Subject  # noqa: E402


class DepartmentIn(Schema):
    #: One of `gradebook.Department`, or blank for none.
    department: str = ""


class DepartmentOut(Schema):
    subject_id: int
    name: str
    department: str


@router.put(
    "/subjects/{int:subject_id}/department/",
    response={200: DepartmentOut, 403: MessageOut, 404: MessageOut, 409: MessageOut, 422: MessageOut},
)
def set_subject_department(request, subject_id: int, payload: DepartmentIn):
    """The heading a subject's column sits under on a senior Ogun card."""
    school = _school_of(request)
    refused = _refuse_outsiders(request, school)
    if refused is not None:
        return refused
    if not ogun.is_ogun():
        return 409, MessageOut(detail="Departments are part of the Ogun State template. Choose it first.")
    if payload.department and payload.department not in Department.values:
        return 422, MessageOut(detail="Choose one of the departments listed.")
    subject = get_object_or_404(Subject, pk=subject_id)
    subject.department = payload.department
    subject.save(update_fields=["department"])
    return 200, DepartmentOut(subject_id=subject.pk, name=subject.name, department=subject.department)


# ---------------------------------------------------------------------------
# The school's national numbers and its EMIS officer (`docs/national-ca.md`).
# ---------------------------------------------------------------------------


class NationalNumbersIn(Schema):
    #: Blank clears each; no officer is nobody.
    nsin: str = ""
    waec_centre_number: str = ""
    neco_centre_number: str = ""
    emis_officer: Optional[int] = None


@router.put("/national/", response={200: dict, 403: MessageOut, 422: MessageOut})
def set_national_numbers(request, payload: NationalNumbersIn):
    """The NSIN, the WAEC and NECO centre numbers, and who the EMIS officer is."""
    from . import national

    school = _school_of(request)
    refused = _refuse_outsiders(request, school)
    if refused is not None:
        return refused
    try:
        national.set_school_numbers_as(
            request.user, school,
            nsin=payload.nsin, waec_centre_number=payload.waec_centre_number,
            neco_centre_number=payload.neco_centre_number, emis_officer=payload.emis_officer,
        )
    except national.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    except national.NationalIdRefused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, national.numbers_payload(school, with_staff=True)
