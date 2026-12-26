"""HTTP for school transport: `/api/transport/`. The rules are in `access`, `places`,
`fleet`, `lists`, `boarding` and `family`; `docs/transport.md` holds them in words.

    GET  /api/transport/                     routes, buses, the term, and what to choose from
    GET  .../riders/?route_id=               who rides a route
    GET  .../pupils/?class_id=               a class, with each pupil's place
    POST .../preview/                        what a save would do to the bill. Writes nothing
    POST .../riders/                         put a pupil on a route, or move them
    POST .../riders/<id>/end/                take a pupil off
    POST .../buses/, .../buses/<id>/
    POST .../routes/, .../routes/<id>/
    POST .../settings/
    GET  .../lists/<bus>/<direction>/        one bus's list for a day
    POST .../lists/<bus>/<direction>/print/  the same as a PDF, recorded
    GET  .../bus/                            the buses this login may open
    GET  .../bus/<id>/                       today, both ways, with the ticks and the registers
    POST .../bus/<id>/boarding/              the ticks somebody changed, with a key
    GET  .../family/                         a parent's own children

Somebody with no place here, a school with transport off and the portal all get one flat
**404**, before anything is looked up. The principal reads and does not write, so they get a
**403** with a sentence, and no amount is sent to them by any route here.

The list is made by a POST when it is printed, because printing is recorded and a link a
browser fetched ahead of time must not record one.
"""

from datetime import date, datetime, time
from typing import List, Literal, Optional
from uuid import UUID

from django.http import Http404, HttpResponse
from django.utils import timezone
from ninja import Field, Router, Schema

from academics.models import ClassGroup, ClassPlacement, Term
from academics.sections import view_for
from accounts.models import Membership, Role
from accounts.session import session_auth
from fees.money import NotAnAmount, kobo_from_naira
from fees.services import FeeLedgerError
from sync import receipts

from . import access, boarding, family, fleet, lists, places, printing, seats
from .models import Bus, Direction, Rider, Route
from .refusals import NotAllowed, TheTotalMoved, TransportError

router = Router(auth=session_auth)

_NOT_HERE = "No such page."


class MessageOut(Schema):
    detail: str


REFUSALS = {403: MessageOut, 404: MessageOut, 409: MessageOut, 422: MessageOut}


# -- who is asking ----------------------------------------------------------------------------


def _reader(request):
    """The school, for the office and the principal. The flat 404 for everybody else."""
    school = getattr(request, "school", None)
    if not access.may_read(request.user, school):
        raise Http404(_NOT_HERE)
    return school


def _bus(request, bus_id):
    """`(school, bus)` where this login may open that bus's list. The flat 404 otherwise,
    the same for another attendant's bus as for a bus that is not there."""
    school = getattr(request, "school", None)
    bus = access.buses_for(request.user, school).filter(pk=bus_id).first()
    if bus is None:
        raise Http404(_NOT_HERE)
    return school, bus


def _saying(act):
    """Run a write, and turn each refusal into its status and its sentence."""
    try:
        return 200, act()
    except NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    except TheTotalMoved as exc:
        return 409, MessageOut(detail=str(exc))
    except (TransportError, NotAnAmount, FeeLedgerError) as exc:
        return 422, MessageOut(detail=str(exc))


# -- the overview -------------------------------------------------------------------------------


class NamedOut(Schema):
    id: int
    name: str


class TermOut(Schema):
    name: str
    starts_on: date
    ends_on: date
    #: The day a form opens on: today, or the nearest day of the term to it.
    day: date


class LoadOut(Schema):
    morning: int
    afternoon: int
    #: "Morning: 21 riders, 18 seats." when more ride than sit, or "".
    warning: str


class BusOut(Schema):
    id: int
    name: str
    plate_number: str
    seats: int
    driver_name: str
    driver_phone: str
    attendant_id: Optional[int] = None
    attendant: str = ""
    in_use: bool
    load: LoadOut


class StopOut(Schema):
    id: int
    name: str
    landmark: str
    morning_at: str
    afternoon_at: str
    riders: int


class RouteOut(Schema):
    id: int
    name: str
    bus_id: int
    bus: str
    in_use: bool
    stops: List[StopOut]
    riders: int
    #: Kobo, for the bursar and the administrator only.
    one_way_kobo: Optional[int] = None
    both_ways_kobo: Optional[int] = None


class SettingsOut(Schema):
    boarding_check: bool
    contact_number: str
    show_driver_to_parents: bool


class OverviewOut(Schema):
    may_change: bool
    term: Optional[TermOut] = None
    buses: List[BusOut]
    routes: List[RouteOut]
    #: The classes in the section being looked at.
    classes: List[NamedOut]
    #: Who may be named attendant, and the settings: only for somebody who may change them.
    staff: List[NamedOut] = []
    settings: Optional[SettingsOut] = None


def _load_out(load) -> LoadOut:
    return LoadOut(morning=load.morning, afternoon=load.afternoon, warning=load.warning)


def _settings_out(row) -> SettingsOut:
    return SettingsOut(boarding_check=row.boarding_check, contact_number=row.contact_number,
                       show_driver_to_parents=row.show_driver_to_parents)


@router.get("/", response={200: OverviewOut, 404: MessageOut})
def overview(request):
    school = _reader(request)
    may_change = access.may_change(request.user, school)
    term = Term.objects.filter(is_current=True).first()
    buses = list(Bus.objects.order_by("-in_use", "name", "pk"))
    loads = seats.loads(school, term, buses)
    staff = fleet.staff_to_name(school)
    names = dict(staff)
    at_stop = {}
    for stop_id in seats.riding(school, term).values_list("stop_id", flat=True):
        at_stop[stop_id] = at_stop.get(stop_id, 0) + 1
    routes = []
    for route in Route.objects.select_related("bus").prefetch_related("stops").order_by("-in_use", "name", "pk"):
        stops = [
            StopOut(id=s.pk, name=s.name, landmark=s.landmark, morning_at=f"{s.morning_at:%H:%M}",
                    afternoon_at=f"{s.afternoon_at:%H:%M}", riders=at_stop.get(s.pk, 0))
            for s in route.stops.all() if s.in_use
        ]
        routes.append(RouteOut(
            id=route.pk, name=route.name, bus_id=route.bus_id, bus=route.bus.name, in_use=route.in_use,
            stops=stops, riders=sum(s.riders for s in stops),
            one_way_kobo=route.one_way_kobo if may_change else None,
            both_ways_kobo=route.both_ways_kobo if may_change else None,
        ))
    return OverviewOut(
        may_change=may_change,
        term=TermOut(name=str(term), starts_on=term.starts_on, ends_on=term.ends_on, day=places.start_day(term))
        if term else None,
        buses=[
            BusOut(id=b.pk, name=b.name, plate_number=b.plate_number, seats=b.seats, driver_name=b.driver_name,
                   driver_phone=b.driver_phone, attendant_id=b.attendant_membership_id,
                   # Named, but with no way in now: the page says so, and somebody else is named.
                   attendant=names.get(b.attendant_membership_id, "") if b.attendant_membership_id else "",
                   in_use=b.in_use, load=_load_out(loads[b.pk]))
            for b in buses
        ],
        routes=routes,
        classes=[
            NamedOut(id=g.pk, name=g.name)
            for g in view_for(request).classes(ClassGroup.objects.filter(is_active=True))
        ],
        staff=[NamedOut(id=pk, name=name) for pk, name in staff] if may_change else [],
        settings=_settings_out(fleet.settings_here()) if may_change else None,
    )


# -- who rides ------------------------------------------------------------------------------------


class RiderOut(Schema):
    rider_id: int
    student_membership_id: int
    student: str
    class_name: str
    route_id: int
    route: str
    stop_id: int
    stop: str
    morning: bool
    afternoon: bool
    ways: str
    starts_on: date
    #: They have left the school and still have a place: it is there to be ended.
    left: bool = False


class RidersOut(Schema):
    riders: List[RiderOut]
    #: Riders of this route in a section that is not being looked at.
    elsewhere: int = 0


class PupilOut(Schema):
    student_membership_id: int
    student: str
    place: Optional[RiderOut] = None


def _rider_out(place, pupil, class_name) -> RiderOut:
    return RiderOut(
        rider_id=place.pk, student_membership_id=pupil.pk, student=pupil.name, class_name=class_name,
        route_id=place.stop.route_id, route=place.stop.route.name, stop_id=place.stop_id, stop=place.stop.name,
        morning=place.morning, afternoon=place.afternoon, ways=place.ways, starts_on=place.starts_on,
        left=not pupil.is_live,
    )


@router.get("/riders/", response={200: RidersOut, 404: MessageOut})
def riders(request, route_id: int):
    school = _reader(request)
    term = Term.objects.filter(is_current=True).first()
    here = list(
        Rider.objects.filter(term=term, ended_on__isnull=True, stop__route_id=route_id)
        .select_related("stop__route").order_by("stop__position", "pk")
    )
    ids = [p.student_membership_id for p in here]
    pupils = {
        m.pk: m for m in Membership.objects.filter(school=school, role=Role.STUDENT, pk__in=ids).select_related("user")
    }
    placed = {
        p.student_membership_id: p.class_group
        for p in ClassPlacement.objects.filter(term=term, student_membership_id__in=ids).select_related("class_group")
    }
    shown = view_for(request).shown_ids()
    out, elsewhere = [], 0
    for place in here:
        pupil, group = pupils.get(place.student_membership_id), placed.get(place.student_membership_id)
        if pupil is None:
            continue
        # A pupil in no class is in no section, so every view shows them.
        if shown is not None and group is not None and group.pk not in shown:
            elsewhere += 1
            continue
        out.append(_rider_out(place, pupil, group.name if group else ""))
    out.sort(key=lambda r: r.student.casefold())
    return RidersOut(riders=out, elsewhere=elsewhere)


@router.get("/pupils/", response={200: List[PupilOut], 404: MessageOut})
def pupils(request, class_id: int):
    school = _reader(request)
    group = ClassGroup.objects.filter(pk=class_id).first()
    if group is None or not view_for(request).sees(group):
        raise Http404(_NOT_HERE)
    term = Term.objects.filter(is_current=True).first()
    ids = ClassPlacement.objects.student_ids(group, term) if term else []
    here = {
        p.student_membership_id: p
        for p in Rider.objects.filter(term=term, ended_on__isnull=True, student_membership_id__in=ids)
        .select_related("stop__route")
    }
    found = Membership.objects.live().filter(school=school, role=Role.STUDENT, pk__in=ids).select_related("user")
    return [
        PupilOut(student_membership_id=m.pk, student=m.name,
                 place=_rider_out(here[m.pk], m, group.name) if m.pk in here else None)
        for m in sorted(found, key=lambda m: m.name.casefold())
    ]


# -- a place, and the bill ----------------------------------------------------------------------------


class ChoiceIn(Schema):
    kind: Literal["keep", "suggested", "full", "amount"]
    #: Naira as typed, for "amount".
    amount: str = ""
    reason: str = ""


class PreviewIn(Schema):
    student_id: int
    day: date
    #: Left out when a pupil is being taken off.
    stop_id: Optional[int] = None
    morning: bool = False
    afternoon: bool = False


class PreviewOut(Schema):
    act: str
    student: str
    #: What they owe now, in kobo. Below zero is a credit.
    balance_kobo: int
    weeks_total: int
    weeks_gone: int
    weeks_left: int
    asks_credit: bool
    asks_charge: bool
    old_route: str = ""
    #: What is left of the old route's charge, and the credit suggested.
    charged_kobo: int = 0
    credit_suggested_kobo: int = 0
    new_route: str = ""
    fee_kobo: int = 0
    charge_suggested_kobo: int = 0
    #: "Morning: 21 riders, 18 seats." for the new bus with this pupil on it, or "".
    seats_warning: str = ""


class AssignIn(PreviewIn):
    stop_id: int
    form_key: UUID
    #: What they will owe, as the form showed it. A save that would come to anything else
    #: is refused.
    saw_total_kobo: int
    credit: Optional[ChoiceIn] = None
    charge: Optional[ChoiceIn] = None


class EndIn(Schema):
    day: date
    form_key: UUID
    saw_total_kobo: int
    credit: Optional[ChoiceIn] = None


class SavedOut(Schema):
    detail: str
    rider_id: int
    balance_kobo: int
    seats_warning: str = ""


def _choice(sent) -> Optional[places.Choice]:
    if sent is None:
        return None
    amount = kobo_from_naira(sent.amount) if sent.kind == places.AMOUNT else None
    return places.Choice(kind=sent.kind, amount_kobo=amount, reason=sent.reason)


def _seats_with(school, plan) -> str:
    """The new bus's warning once this pupil is on it."""
    if plan.stop is None or plan.act == "same":
        return ""
    bus = plan.stop.route.bus
    load = seats.loads(school, plan.term, [bus])[bus.pk]
    was = plan.current if plan.current is not None and plan.current.stop.route.bus_id == bus.pk else None
    return seats.Load(
        seats=bus.seats,
        morning=load.morning + plan.morning - bool(was and was.morning),
        afternoon=load.afternoon + plan.afternoon - bool(was and was.afternoon),
    ).warning


@router.post("/preview/", response={200: PreviewOut, **REFUSALS})
def preview(request, payload: PreviewIn):
    school = _reader(request)

    def act():
        plan = places.preview_as(request.user, school, payload.student_id, day=payload.day, stop_id=payload.stop_id,
                                 morning=payload.morning, afternoon=payload.afternoon)
        return PreviewOut(
            act=plan.act, student=plan.student.name, balance_kobo=plan.balance_kobo,
            weeks_total=plan.weeks.total, weeks_gone=plan.weeks.gone, weeks_left=plan.weeks.left,
            asks_credit=plan.asks_credit, asks_charge=plan.asks_charge,
            old_route=plan.current.stop.route.name if plan.current else "",
            charged_kobo=plan.charged_kobo, credit_suggested_kobo=plan.credit_suggested_kobo,
            new_route=plan.stop.route.name if plan.stop else "",
            fee_kobo=plan.fee_kobo, charge_suggested_kobo=plan.charge_suggested_kobo,
            seats_warning=_seats_with(school, plan),
        )

    return _saying(act)


def _saved_out(school, saved) -> SavedOut:
    from fees.models import FeeLedgerEntry

    bus = saved.rider.stop.route.bus
    warning = seats.loads(school, saved.rider.term, [bus])[bus.pk].warning if saved.rider.ended_on is None else ""
    return SavedOut(
        detail=saved.detail, rider_id=saved.rider.pk, seats_warning=warning,
        balance_kobo=FeeLedgerEntry.objects.for_student(saved.rider.student_membership_id).balance(),
    )


@router.post("/riders/", response={200: SavedOut, **REFUSALS})
def assign(request, payload: AssignIn):
    school = _reader(request)
    return _saying(lambda: _saved_out(school, places.assign_as(
        request.user, school, payload.student_id, stop_id=payload.stop_id, morning=payload.morning,
        afternoon=payload.afternoon, day=payload.day, form_key=payload.form_key,
        credit=_choice(payload.credit), charge=_choice(payload.charge), saw_total_kobo=payload.saw_total_kobo,
    )))


@router.post("/riders/{int:rider_id}/end/", response={200: SavedOut, **REFUSALS})
def end(request, rider_id: int, payload: EndIn):
    school = _reader(request)
    return _saying(lambda: _saved_out(school, places.end_as(
        request.user, school, rider_id, day=payload.day, form_key=payload.form_key,
        credit=_choice(payload.credit), saw_total_kobo=payload.saw_total_kobo,
    )))


# -- buses, routes, settings ------------------------------------------------------------------------------


class BusIn(Schema):
    name: str
    plate_number: str
    seats: int
    driver_name: str = ""
    driver_phone: str = ""
    attendant_id: Optional[int] = None
    in_use: bool = True


class StopIn(Schema):
    id: Optional[int] = None
    name: str
    landmark: str = ""
    morning_at: time
    afternoon_at: time


class RouteIn(Schema):
    name: str
    bus_id: int
    #: Naira as typed.
    one_way: str
    both_ways: str
    stops: List[StopIn] = Field(max_length=200)
    in_use: bool = True


def _bus_saved(request, payload, bus_id=None):
    school = _reader(request)

    def act():
        bus = fleet.save_bus_as(request.user, school, bus_id, **payload.model_dump())
        return MessageOut(detail=f"{bus.name} is saved.")

    return _saying(act)


@router.post("/buses/", response={200: MessageOut, **REFUSALS})
def add_bus(request, payload: BusIn):
    return _bus_saved(request, payload)


@router.post("/buses/{int:bus_id}/", response={200: MessageOut, **REFUSALS})
def change_bus(request, bus_id: int, payload: BusIn):
    return _bus_saved(request, payload, bus_id)


def _route_saved(request, payload, route_id=None):
    school = _reader(request)

    def act():
        route = fleet.save_route_as(
            request.user, school, route_id, name=payload.name, bus_id=payload.bus_id,
            one_way_kobo=kobo_from_naira(payload.one_way), both_ways_kobo=kobo_from_naira(payload.both_ways),
            stops=[fleet.StopIn(**stop.model_dump()) for stop in payload.stops], in_use=payload.in_use,
        )
        return MessageOut(detail=f"{route.name} is saved.")

    return _saying(act)


@router.post("/routes/", response={200: MessageOut, **REFUSALS})
def add_route(request, payload: RouteIn):
    return _route_saved(request, payload)


@router.post("/routes/{int:route_id}/", response={200: MessageOut, **REFUSALS})
def change_route(request, route_id: int, payload: RouteIn):
    return _route_saved(request, payload, route_id)


@router.post("/settings/", response={200: SettingsOut, **REFUSALS})
def change_settings(request, payload: SettingsOut):
    school = _reader(request)
    return _saying(lambda: _settings_out(fleet.save_settings_as(request.user, school, **payload.model_dump())))


# -- the bus list --------------------------------------------------------------------------------------------


class LineOut(Schema):
    student_membership_id: int
    student: str
    class_name: str
    guardian: str
    phone: str


class AtStopOut(Schema):
    name: str
    landmark: str
    at: str
    riders: List[LineOut]


class OnRouteOut(Schema):
    name: str
    stops: List[AtStopOut]


class BusListOut(Schema):
    bus_id: int
    bus: str
    direction: str
    day: date
    count: int
    seats: int
    over: int
    routes: List[OnRouteOut]


def _clock(at) -> str:
    return f"{at:%I:%M %p}".lstrip("0")


def _list_out(found) -> BusListOut:
    return BusListOut(
        bus_id=found.bus.pk, bus=found.bus.name, direction=found.direction.value, day=found.day,
        count=len(found.lines), seats=found.bus.seats, over=found.over,
        routes=[
            OnRouteOut(name=route.name, stops=[
                AtStopOut(name=s.name, landmark=s.landmark, at=_clock(s.at), riders=[
                    LineOut(student_membership_id=r.student_membership_id, student=r.student, class_name=r.class_name,
                            guardian=r.guardian, phone=r.phone)
                    for r in s.riders
                ])
                for s in route.stops
            ])
            for route in found.routes
        ],
    )


@router.get("/lists/{int:bus_id}/{direction}/", response={200: BusListOut, 404: MessageOut})
def one_list(request, bus_id: int, direction: Direction, day: Optional[date] = None):
    school, bus = _bus(request, bus_id)
    return _list_out(lists.bus_list(school, bus, direction, day or timezone.localdate()))


@router.post("/lists/{int:bus_id}/{direction}/print/", response={200: None, 404: MessageOut})
def print_list(request, bus_id: int, direction: Direction, day: Optional[date] = None):
    school, bus = _bus(request, bus_id)
    found = lists.bus_list(school, bus, direction, day or timezone.localdate())
    content, name = printing.print_as(request.user, school, found)
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


# -- the attendant's phone --------------------------------------------------------------------------------------


class BusesOut(Schema):
    buses: List[NamedOut]
    boarding_check: bool
    #: Who is asking, so the phone keeps its copy under that person's name (`docs/offline.md`
    #: D8). The caller's own and nobody else's.
    user_id: int
    full_name: str = ""


class TickedOut(Schema):
    student_membership_id: int
    boarded: bool
    dropped: bool


class RunOut(Schema):
    list: BusListOut
    ticked: List[TickedOut]


class TodayOut(Schema):
    bus_id: int
    bus: str
    day: date
    boarding_check: bool
    #: The principal reads the ticks and makes none.
    may_tick: bool
    morning: RunOut
    afternoon: RunOut
    #: That day's registers, by pupil. A pupil with no register yet is in neither.
    present: List[int]
    absent: List[int]


class TickIn(Schema):
    student_membership_id: int
    boarded: Optional[bool] = None
    dropped: Optional[bool] = None
    at: Optional[datetime] = None


class BoardingIn(Schema):
    #: Minted on the phone when the run was queued, and the same on every attempt at it.
    key: UUID
    day: date
    direction: Direction
    ticks: List[TickIn] = Field(max_length=500)


class BoardingOut(Schema):
    saved: int
    #: Ticked on the phone and not on this list now. Nothing written for them.
    not_on_the_list: List[int] = []


@router.get("/bus/", response={200: BusesOut, 404: MessageOut})
def my_buses(request):
    school = getattr(request, "school", None)
    mine = access.buses_for(request.user, school)
    buses = [NamedOut(id=b.pk, name=b.name) for b in mine]
    if not buses and not access.may_read(request.user, school):
        raise Http404(_NOT_HERE)
    return BusesOut(buses=buses, boarding_check=fleet.settings_here().boarding_check, user_id=request.user.pk,
                    full_name=request.user.full_name)


def _run_out(school, bus, direction, day) -> RunOut:
    found = lists.bus_list(school, bus, direction, day)
    ticks = boarding.ticks_on(day, direction, [line.student_membership_id for line in found.lines])
    return RunOut(list=_list_out(found), ticked=[
        TickedOut(student_membership_id=sid, boarded=row.boarded_at is not None, dropped=row.dropped_at is not None)
        for sid, row in ticks.items()
    ])


@router.get("/bus/{int:bus_id}/", response={200: TodayOut, 404: MessageOut})
def today(request, bus_id: int):
    school, bus = _bus(request, bus_id)
    day = timezone.localdate()
    morning, afternoon = (_run_out(school, bus, way, day) for way in Direction)
    riding = {
        line.student_membership_id
        for run in (morning, afternoon) for route in run.list.routes for stop in route.stops for line in stop.riders
    }
    marks = boarding.registers_on(day, riding)
    return TodayOut(
        bus_id=bus.pk, bus=bus.name, day=day, boarding_check=fleet.settings_here().boarding_check,
        may_tick=access.may_tick(request.user, school, bus), morning=morning, afternoon=afternoon,
        present=sorted(sid for sid, status in marks.items() if status == "present"),
        absent=sorted(sid for sid, status in marks.items() if status == "absent"),
    )


@router.post("/bus/{int:bus_id}/boarding/", response={200: BoardingOut, **REFUSALS})
def board(request, bus_id: int, payload: BoardingIn):
    """The ticks somebody changed, once, however many times the phone sends them."""
    school, bus = _bus(request, bus_id)

    def act():
        def write():
            ticks = [boarding.Tick(**tick.model_dump()) for tick in payload.ticks]
            missed = boarding.tick_as(request.user, school, bus, payload.direction, payload.day, ticks)
            return BoardingOut(saved=len(ticks) - len(missed), not_on_the_list=missed)

        return _saying(write)

    try:
        return receipts.once(
            key=payload.key, actor=request.user, write=f"POST {request.path}",
            request=payload.model_dump(mode="json", exclude={"key"}), act=act,
        )
    except receipts.KeyAlreadyUsed as exc:
        return 422, MessageOut(detail=str(exc))


# -- a parent's own children ---------------------------------------------------------------------------------------


class RideOut(Schema):
    route: str
    stop: str
    landmark: str
    #: "6:45 AM", or "" where they do not ride that way.
    morning: str
    afternoon: str
    bus: str
    starts_on: date
    #: Only while the school shows them to parents.
    driver_name: str = ""
    driver_phone: str = ""


class ChildOut(Schema):
    name: str
    class_name: str
    ride: Optional[RideOut] = None


class FamilyOut(Schema):
    contact_number: str
    children: List[ChildOut]


@router.get("/family/", response={200: FamilyOut, 404: MessageOut})
def my_children(request):
    school = getattr(request, "school", None)
    children = family.children_on_buses(request.user, school) if school is not None else []
    if not children:
        raise Http404(_NOT_HERE)
    shown = family.what_is_shown()

    def ride(place):
        stop, bus = place.stop, place.stop.route.bus
        return RideOut(
            route=stop.route.name, stop=stop.name, landmark=stop.landmark, bus=bus.name, starts_on=place.starts_on,
            morning=_clock(stop.morning_at) if place.morning else "",
            afternoon=_clock(stop.afternoon_at) if place.afternoon else "",
            driver_name=bus.driver_name if shown["driver"] else "",
            driver_phone=bus.driver_phone if shown["driver"] else "",
        )

    return FamilyOut(contact_number=shown["contact_number"], children=[
        ChildOut(name=child.name, class_name=group.name if group else "", ride=ride(place) if place else None)
        for child, group, place in children
    ])
