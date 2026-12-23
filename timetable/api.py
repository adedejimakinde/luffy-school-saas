"""HTTP for the timetable. `docs/timetable.md`.

**Two refusals.** Anybody who may not read the staff timetable gets a flat 404 before
anything is looked up. A reader who may not edit is told so in a sentence (403), and the
draft is an editor's alone: a teacher asking for it is refused like that too.

**A clash is a 409 whose sentence names what it clashed with.** The database decides it.
So is a bell schedule that would drop lessons (with the list), and a preview or a publish
of a draft somebody has since changed. Bad input is a 422 sentence.

`family/` answers a parent about their own children's classes, and nobody else.
"""

from datetime import time
from functools import wraps
from typing import List, Literal, Optional

from django.http import Http404, HttpResponse
from django.utils import timezone
from django.utils.text import slugify
from ninja import Field, Router, Schema

from academics.models import ClassGroup, Term
from academics.sections import view_for
from accounts.models import Membership, Role
from accounts.session import session_auth
from gradebook.models import Subject, SubjectTeacher
from schools.sections import group_of

from . import bell, filling, grid, printing, publish, services
from .models import Lesson, Publication, Room, Weekday

router = Router(auth=session_auth)


# -- shapes -------------------------------------------------------------------


class MessageOut(Schema):
    detail: str


class TermOut(Schema):
    term_id: int
    term: str
    is_current: bool


class NamedOut(Schema):
    id: int
    name: str


class SubjectOut(NamedOut):
    code: str


class RoomOut(NamedOut):
    is_active: bool


class DayOut(Schema):
    weekday: int
    day: str


class VersionOut(Schema):
    number: int
    at: str
    by: str
    lessons: int
    staff_only: bool


class FillOut(Schema):
    placed: int
    at: str
    by: str


class IndexOut(Schema):
    """What the page needs before it draws a week. The second half is an editor's."""

    terms: List[TermOut]
    term_id: Optional[int]
    days: List[DayOut]
    may_edit: bool
    #: The live version, or null when nothing has been published for the term.
    published: Optional[VersionOut]
    #: What can be opened in the version (or, for an editor, in the draft).
    classes: List[NamedOut]
    teachers: List[NamedOut]
    rooms: List[str]
    subjects: List[SubjectOut] = []
    revision: int = 0
    has_bell: bool = False
    has_targets: bool = False
    has_changes: bool = False
    last_fill: Optional[FillOut] = None
    #: The earlier term whose timetable could be copied into this empty one.
    can_copy_from: str = ""
    daily_maximum: int = 6
    all_rooms: List[RoomOut] = []


class LessonOut(Schema):
    lesson_id: Optional[int]
    subject_id: Optional[int]
    subject: str
    code: str
    teacher_id: int
    teacher: str
    class_ids: List[int]
    classes: List[str]
    room_id: Optional[int]
    room: str
    first_period: int
    double: bool
    split: bool
    by_fill: bool
    warnings: List[str] = []


class CellOut(Schema):
    weekday: int
    open: bool
    label: str
    time: str
    lessons: List[LessonOut]


class RowOut(Schema):
    period: Optional[int]
    label: str
    time: str
    across: bool
    cells: List[CellOut]


class AssignedOut(Schema):
    """Who teaches this subject to this class, from "Who teaches what"."""

    subject_id: int
    teacher_ids: List[int]


class WeekOut(Schema):
    title: str
    term: str
    days: List[DayOut]
    rows: List[RowOut]
    warnings: List[str] = []
    elective_note: str = ""
    #: For one class's draft: what the lesson form fills the teacher in from.
    assigned: List[AssignedOut] = []


class SlotIn(Schema):
    kind: str
    starts_at: time
    ends_at: time
    label: str = Field("", max_length=32)


class BellDayIn(Schema):
    weekday: int
    slots: List[SlotIn] = Field(max_length=bell.MOST_SLOTS + 1)


class BellIn(Schema):
    term_id: int
    days: List[BellDayIn] = Field(max_length=5)
    confirmed: List[int] = []


class SlotOut(Schema):
    kind: str
    number: Optional[int]
    label: str
    starts_at: str
    ends_at: str


class BellDayOut(Schema):
    weekday: int
    slots: List[SlotOut]


class BellOut(Schema):
    #: False when this is the default, offered and not yet saved.
    is_set: bool
    days: List[BellDayOut]


class DroppedOut(Schema):
    lesson_id: int
    says: str


class WouldDropOut(Schema):
    detail: str
    dropped: List[DroppedOut]


class SavedBellOut(Schema):
    dropped: int


class LessonIn(Schema):
    term_id: int
    weekday: int
    first_period: int
    double: bool = False
    class_group_ids: List[int] = Field(max_length=40)
    subject_id: int
    teacher_membership_id: int
    room_id: Optional[int] = None
    split: bool = False


class SavedOut(Schema):
    lesson_id: int


class TargetOut(Schema):
    subject_id: int
    subject: str
    target: int
    placed: int
    teachers: List[str]


class TargetsOut(Schema):
    class_group: str
    rows: List[TargetOut]


class TargetIn(Schema):
    subject_id: int
    periods: int


class TargetsIn(Schema):
    term_id: int
    #: Several classes may be given the same numbers in one save.
    class_group_ids: List[int] = Field(max_length=100)
    targets: List[TargetIn] = Field(max_length=100)


class RoomIn(Schema):
    name: str
    is_active: bool = True


class SettingsIn(Schema):
    daily_maximum: int


class ProposedIn(Schema):
    weekday: int
    period: int
    class_group_id: int
    subject_id: int
    teacher_membership_id: int


class ProposedOut(ProposedIn):
    says: str


class MissedOut(Schema):
    periods: int
    says: str


class PreviewOut(Schema):
    revision: int
    lessons: List[ProposedOut]
    missed: List[MissedOut]
    warnings: List[str]


class ConfirmIn(Schema):
    revision: int
    lessons: List[ProposedIn] = Field(max_length=5000)


class RevisionIn(Schema):
    revision: int


class CountOut(Schema):
    count: int


class CopiedOut(Schema):
    from_term: str
    copied: int
    skipped_class: int
    skipped_subject: int
    skipped_teacher: int
    skipped_period: int


class TodayOut(Schema):
    time: str
    label: str
    lessons: List[LessonOut]


class MineOut(Schema):
    teacher: str
    term: str
    published: Optional[VersionOut]
    #: Null at the weekend.
    today: Optional[DayOut]
    lessons_today: List[TodayOut]
    week: Optional[WeekOut]


class ChildOut(Schema):
    name: str
    class_group: str
    week: Optional[WeekOut]


class FamilyOut(Schema):
    children: List[ChildOut]


# -- the pieces every route needs --------------------------------------------


def _school_of(request):
    """`None` is the portal, where these tables do not exist: the same flat 404."""
    school = getattr(request, "school", None)
    if school is None:
        raise Http404("No timetable on this host.")
    return school


_MAY_NOT_EDIT = (
    "The timetable is set by the principal, the vice principal (academic) or an administrator."
)
_REFUSALS = {403: MessageOut, 409: MessageOut, 422: MessageOut}


def _reader(request):
    """The school, for somebody who may read its timetable. The flat 404 comes first."""
    school = _school_of(request)
    if not services.may_read(request.user, school):
        raise Http404("No such timetable.")
    return school


def editor_only(view):
    """The flat 404, then the 403 sentence, then the rules' own refusals as statuses."""

    @wraps(view)
    def asked(request, *args, **kwargs):
        school = _reader(request)
        if not services.may_edit(request.user, school):
            return 403, MessageOut(detail=_MAY_NOT_EDIT)
        try:
            return view(request, *args, **kwargs)
        except (services.Clash, services.DraftMoved, services.TimetableNotEmpty, services.NoEarlierTerm) as exc:
            return 409, MessageOut(detail=str(exc))
        except bell.WouldDrop:
            raise
        except services.TimetableError as exc:
            return 422, MessageOut(detail=str(exc))

    return asked


def _term_or_404(term_id) -> Term:
    term = Term.objects.filter(pk=term_id).first()
    if term is None:
        raise Http404("No such timetable.")
    return term


def _groups(ids):
    rows = {g.pk: g for g in ClassGroup.objects.filter(pk__in=ids)}
    if not ids or set(ids) != set(rows):
        raise services.NotUsable("Choose one of the school's classes.")
    return tuple(rows[pk] for pk in dict.fromkeys(ids))


def _version_out(row) -> VersionOut:
    return VersionOut(
        number=row.number, at=timezone.localtime(row.at).strftime("%Y-%m-%d"), by=row.by_name,
        lessons=row.lesson_count, staff_only=row.staff_only,
    )


def _lesson_out(view, warnings=()) -> LessonOut:
    return LessonOut(
        lesson_id=view.lesson_id, subject_id=view.subject_id, subject=view.subject, code=view.code,
        teacher_id=view.teacher_id, teacher=view.teacher, class_ids=list(view.class_ids),
        classes=list(view.classes), room_id=view.room_id, room=view.room, first_period=view.first_period,
        double=view.length == 2, split=view.is_split, by_fill=view.by_fill, warnings=list(warnings),
    )


def _week_out(title, term, week, *, said=None, warnings=()) -> WeekOut:
    """`said` is `{lesson id: [warning]}`."""
    said = said or {}
    return WeekOut(
        title=title, term=str(term), days=[DayOut(weekday=d, day=name) for d, name in week.days],
        rows=[
            RowOut(
                period=row.number, label=row.label, time=row.time, across=row.across,
                cells=[
                    CellOut(
                        weekday=c.weekday, open=c.open, label=c.label, time=c.time,
                        lessons=[_lesson_out(v, said.get(v.lesson_id, ())) for v in c.lessons],
                    )
                    for c in row.cells
                ],
            )
            for row in week.rows
        ],
        warnings=list(warnings),
        elective_note=services.ELECTIVE_NOTE
        if any(v.is_split for row in week.rows for c in row.cells for v in c.lessons) else "",
    )


# -- reading ------------------------------------------------------------------


@router.get("/", response=IndexOut)
def index(request, term_id: Optional[int] = None):
    school = _reader(request)
    terms = list(Term.objects.order_by("-starts_on", "-pk"))
    if term_id is not None:
        term = next((t for t in terms if t.pk == term_id), None)
        if term is None:
            raise Http404("No such timetable.")
    else:
        term = next((t for t in terms if t.is_current), terms[0] if terms else None)

    editing = services.may_edit(request.user, school)
    live = publish.live(term) if term else None
    out = IndexOut(
        terms=[TermOut(term_id=t.pk, term=str(t), is_current=t.is_current) for t in terms],
        term_id=term.pk if term else None,
        days=[DayOut(weekday=d.value, day=d.label) for d in Weekday],
        may_edit=editing, published=_version_out(live) if live else None, classes=[], teachers=[], rooms=[],
    )
    if term is None:
        return out
    view = view_for(request)
    if not editing:
        if live is not None:
            views = publish.lessons_of(live)
            shown = view.shown_ids()
            out.classes = [NamedOut(**row) for row in live.classes if shown is None or row["id"] in shown]
            out.teachers = _by_name({v.teacher_id: v.teacher for v in views})
            out.rooms = sorted({v.room for v in views if v.room})
        return out

    rooms = list(Room.objects.all())
    out.classes = [NamedOut(id=g.pk, name=g.name) for g in view.classes(ClassGroup.objects.filter(is_active=True))]
    out.teachers = _by_name(services.live_teachers())
    out.rooms = [r.name for r in rooms if r.is_active]
    out.all_rooms = [RoomOut(id=r.pk, name=r.name, is_active=r.is_active) for r in rooms]
    out.subjects = [
        SubjectOut(id=s.pk, name=view.subject_name(s), code=s.code)
        for s in view.subjects(Subject.objects.filter(is_active=True).order_by("name"))
    ]
    out.revision = services.revision_of(term)
    out.has_bell = publish.draft_bell_exists(term)
    out.has_targets = bool(services.targets_of(term))
    out.has_changes = services.has_unpublished_changes(term)
    out.daily_maximum = services.settings_here().daily_maximum
    done = filling.last_fill(term)
    if done is not None:
        out.last_fill = FillOut(
            placed=done.placed, at=timezone.localtime(done.at).strftime("%Y-%m-%d"), by=done.by_name
        )
    if not Lesson.objects.filter(term=term).exists():
        earlier = services.previous_term(term)
        if earlier is not None and Lesson.objects.filter(term=earlier).exists():
            out.can_copy_from = str(earlier)
    return out


def _by_name(names) -> list:
    return sorted(
        (NamedOut(id=pk, name=name) for pk, name in names.items()), key=lambda row: (row.name.lower(), row.id)
    )


def _source(term, school, draft, number=None):
    """`(bell, views, version)`: the draft, one version, or `(None, [], None)`."""
    if draft:
        return bell.week_of(term), services.draft_lessons(term, school), None
    version = (
        Publication.objects.filter(term=term, number=number).first() if number else publish.live(term)
    )
    if version is None:
        return None, [], None
    return version.bell, publish.lessons_of(version), version


def _whose(by, key, views, version):
    """`(title, the lessons)`, or a 404 for a class, teacher or room that is not there."""
    if by == "class":
        names = (
            {row["id"]: row["name"] for row in version.classes} if version is not None
            else dict(ClassGroup.objects.values_list("pk", "name"))
        )
        mine = [v for v in views if str(key) in map(str, v.class_ids)]
    elif by == "teacher":
        names = {v.teacher_id: v.teacher for v in views}
        if version is None:
            names = {**services.live_teachers(), **names}
        mine = [v for v in views if str(v.teacher_id) == str(key)]
    else:
        names = {v.room: v.room for v in views if v.room}
        if version is None:
            names.update({name: name for name in Room.objects.values_list("name", flat=True)})
        mine = [v for v in views if v.room == key]
    title = next((name for pk, name in names.items() if str(pk) == str(key)), None)
    if title is None:
        raise Http404("No such timetable.")
    return title, mine


@router.get("/week/", response={200: WeekOut, 403: MessageOut})
def week(
    request, term_id: int, by: Literal["class", "teacher", "room"], key: str,
    draft: bool = False, version: Optional[int] = None,
):
    """One class's, teacher's or room's week. An older version is an editor's to open."""
    school = _reader(request)
    if (draft or version) and not services.may_edit(request.user, school):
        return 403, MessageOut(detail=_MAY_NOT_EDIT)
    term = _term_or_404(term_id)
    rings, views, row = _source(term, school, draft, version)
    if rings is None:
        raise Http404("No such timetable.")
    title, mine = _whose(by, key, views, row)
    said, general = {}, []
    if draft:
        for warning in services.warnings_for(term, views):
            for pk in warning.lesson_ids:
                said.setdefault(pk, []).append(warning.text)
            about_this = (
                str(key) in map(str, warning.class_ids) if by == "class"
                else by == "teacher" and str(warning.teacher_id) == str(key)
            )
            if about_this or warning.kind == "nobody-assigned":
                general.append(warning.text)
    out = _week_out(title, term, grid.build(rings, mine), said=said, warnings=dict.fromkeys(general))
    if draft and by == "class":
        live, teachers = services.live_teachers(), {}
        for subject_id, pk in SubjectTeacher.objects.filter(term=term, class_group_id=int(key)).values_list(
            "subject_id", "teacher_membership_id"
        ):
            if pk in live:
                teachers.setdefault(subject_id, []).append(pk)
        out.assigned = [AssignedOut(subject_id=s, teacher_ids=ids) for s, ids in teachers.items()]
    return out


@router.get("/versions/", response={200: List[VersionOut], 403: MessageOut})
@editor_only
def versions(request, term_id: int):
    return [_version_out(row) for row in Publication.objects.filter(term=_term_or_404(term_id))]


# -- a teacher's own, and a family's -----------------------------------------------


@router.get("/mine/", response=MineOut)
def mine(request):
    """The published week of the teacher asking, and today's list. Never the draft."""
    school = _school_of(request)
    membership = (
        Membership.objects.with_access()
        .filter(user=request.user, school=school, role=Role.TEACHER.value).select_related("user").first()
        if set(request.user.roles_at(school)) & services.MY_TIMETABLE_ROLES else None
    )
    if membership is None:
        raise Http404("No such timetable.")
    term = publish.current_term()
    version = publish.live(term) if term else None
    now = timezone.localdate().isoweekday()
    out = MineOut(
        teacher=membership.name, term=str(term) if term else "",
        published=_version_out(version) if version else None,
        today=DayOut(weekday=now, day=Weekday(now).label) if now in Weekday.values else None,
        lessons_today=[], week=None,
    )
    if version is None:
        return out
    laid = grid.build(version.bell, publish.lessons_of(version, teacher_membership_id=membership.pk))
    out.week = _week_out(membership.name, term, laid)
    for row in laid.rows:
        for cell in row.cells:
            if cell.weekday == now and cell.open and cell.lessons:
                out.lessons_today.append(TodayOut(
                    time=cell.time or row.time, label=cell.label, lessons=[_lesson_out(v) for v in cell.lessons]
                ))
    return out


@router.get("/family/", response=FamilyOut)
def family(request):
    """Each of the caller's own children's class week. Published to families only."""
    school = _school_of(request)
    children = publish.children_of(request.user, school)
    if not children:
        raise Http404("No such timetable.")
    term = publish.current_term()
    version = publish.live(term, for_family=True)
    out = []
    for child, group in children:
        laid = None
        if version is not None and group is not None:
            views = publish.lessons_of(version, class_ids__contains=[group.pk])
            if views:
                laid = _week_out(group.name, term, grid.build(version.bell, views))
        out.append(ChildOut(name=child.name, class_group=group.name if group else "", week=laid))
    return FamilyOut(children=out)


# -- the bell schedule, rooms, targets, settings ------------------------------------------


@router.get("/bell/", response={200: BellOut, 403: MessageOut})
@editor_only
def read_bell(request, term_id: int):
    term = _term_or_404(term_id)
    days = bell.week_of(term)
    if any(day["slots"] for day in days):
        return BellOut(is_set=True, days=days)
    return BellOut(is_set=False, days=bell.default_json())


@router.put("/bell/", response={200: SavedBellOut, 403: MessageOut, 409: WouldDropOut, 422: MessageOut})
@editor_only
def save_bell(request, payload: BellIn):
    """Replace the week's bell. 409 with the list when lessons would go, and nothing changed."""
    school = request.school
    term = _term_or_404(payload.term_id)
    days = {
        day.weekday: [bell.Slot(s.kind, s.starts_at, s.ends_at, s.label) for s in day.slots]
        for day in payload.days
    }
    try:
        return SavedBellOut(dropped=bell.change(term, days, confirmed=payload.confirmed))
    except bell.WouldDrop as exc:
        ids = {lesson.pk for lesson in exc.lessons}
        return 409, WouldDropOut(
            detail=str(exc),
            dropped=[
                DroppedOut(
                    lesson_id=v.lesson_id,
                    says=f"{Weekday(v.weekday).label}, {services.periods_named(v.first_period, v.last_period)}: "
                    f"{v.subject}, {services.and_list(v.classes)}, {v.teacher}",
                )
                for v in services.draft_lessons(term, school) if v.lesson_id in ids
            ],
        )


@router.post("/rooms/", response={201: RoomOut, **_REFUSALS})
@editor_only
def add_room(request, payload: RoomIn):
    room = services.save_room(payload.name)
    return 201, RoomOut(id=room.pk, name=room.name, is_active=room.is_active)


@router.put("/rooms/{int:room_id}/", response={200: RoomOut, **_REFUSALS})
@editor_only
def change_room(request, room_id: int, payload: RoomIn):
    room = Room.objects.filter(pk=room_id).first()
    if room is None:
        raise Http404("No such timetable.")
    room = services.save_room(payload.name, room=room, is_active=payload.is_active)
    return RoomOut(id=room.pk, name=room.name, is_active=room.is_active)


@router.put("/settings/", response={200: SettingsIn, **_REFUSALS})
@editor_only
def save_settings(request, payload: SettingsIn):
    return SettingsIn(daily_maximum=services.set_daily_maximum(payload.daily_maximum).daily_maximum)


@router.get("/targets/", response={200: TargetsOut, 403: MessageOut})
@editor_only
def read_targets(request, term_id: int, class_group_id: int):
    """Every subject in use: its target for this class, what is placed, and who teaches it."""
    term, group = _term_or_404(term_id), ClassGroup.objects.filter(pk=class_group_id).first()
    if group is None:
        raise Http404("No such timetable.")
    targets = services.targets_of(term)
    placed = services.placed_periods(services.draft_lessons(term, request.school))
    names, teachers = services.live_teachers(), {}
    for subject_id, pk in SubjectTeacher.objects.filter(term=term, class_group=group).values_list(
        "subject_id", "teacher_membership_id"
    ):
        if pk in names:
            teachers.setdefault(subject_id, []).append(names[pk])
    return TargetsOut(class_group=group.name, rows=[
        TargetOut(
            subject_id=s.pk, subject=s.name, target=targets.get((group.pk, s.pk), 0),
            placed=placed[(group.pk, s.pk)], teachers=sorted(teachers.get(s.pk, [])),
        )
        for s in Subject.objects.filter(is_active=True, section=group_of(group.section)).order_by("name")
        if s.taken_by(group)
    ])


@router.put("/targets/", response={200: CountOut, **_REFUSALS})
@editor_only
def save_targets(request, payload: TargetsIn):
    term, groups = _term_or_404(payload.term_id), _groups(payload.class_group_ids)
    periods = {t.subject_id: t.periods for t in payload.targets}
    for group in groups:
        services.set_targets(term, group, periods)
    return CountOut(count=len(groups))


# -- lessons ------------------------------------------------------------------------------


def _wanted(request, payload) -> services.Wanted:
    subject = Subject.objects.filter(pk=payload.subject_id).first()
    if subject is None:
        raise services.NotUsable("Choose one of the school's subjects.")
    # Scoped to this school in the query: another school's teacher is not "found and
    # refused", they are not found, and not named.
    teacher = (
        Membership.objects.select_related("user", "school")
        .filter(pk=payload.teacher_membership_id, school=request.school, role=Role.TEACHER.value).first()
    )
    if teacher is None:
        raise services.NotUsable("Choose one of the school's teachers.")
    room = None
    if payload.room_id is not None:
        room = Room.objects.filter(pk=payload.room_id).first()
        if room is None:
            raise services.NotUsable("Choose one of the school's rooms.")
    return services.Wanted(
        weekday=payload.weekday, first_period=payload.first_period, double=payload.double,
        class_groups=_groups(payload.class_group_ids), subject=subject, teacher=teacher, room=room,
        is_split=payload.split,
    )


@router.post("/lessons/", response={201: SavedOut, **_REFUSALS})
@editor_only
def add_lesson(request, payload: LessonIn):
    term = _term_or_404(payload.term_id)
    return 201, SavedOut(lesson_id=services.place_lesson(term, _wanted(request, payload), by=request.user).pk)


@router.put("/lessons/{int:lesson_id}/", response={200: SavedOut, **_REFUSALS})
@editor_only
def change_lesson(request, lesson_id: int, payload: LessonIn):
    term = _term_or_404(payload.term_id)
    lesson = services.change_lesson(term, lesson_id, _wanted(request, payload), by=request.user)
    return SavedOut(lesson_id=lesson.pk)


@router.delete("/lessons/{int:lesson_id}/", response={204: None, **_REFUSALS})
@editor_only
def remove_lesson(request, lesson_id: int, term_id: int):
    """204 whether or not it was there: either way the period is free now."""
    services.clear_lesson(_term_or_404(term_id), lesson_id)
    return 204, None


@router.post("/terms/{int:term_id}/copy/", response={201: CopiedOut, **_REFUSALS})
@editor_only
def copy(request, term_id: int):
    done = services.copy_last_term(_term_or_404(term_id), by=request.user)
    return 201, CopiedOut(
        from_term=str(done.from_term), copied=done.copied, skipped_class=done.skipped_class,
        skipped_subject=done.skipped_subject, skipped_teacher=done.skipped_teacher,
        skipped_period=done.skipped_period,
    )


# -- fill the rest, and publish ---------------------------------------------------------------


@router.post("/terms/{int:term_id}/fill/preview/", response={200: PreviewOut, **_REFUSALS})
@editor_only
def fill_preview(request, term_id: int):
    """What "Fill the rest" would place. Nothing is saved."""
    term = _term_or_404(term_id)
    done = filling.preview(term, request.school)
    before = services.draft_lessons(term, request.school)
    old = {w.text for w in services.warnings_for(term, before)}
    new = [w.text for w in services.warnings_for(term, before + done.placed) if w.kind != "under-target"]
    return PreviewOut(
        revision=done.revision,
        lessons=[
            ProposedOut(
                weekday=v.weekday, period=v.first_period, class_group_id=v.class_ids[0], subject_id=v.subject_id,
                teacher_membership_id=v.teacher_id,
                says=f"{v.classes[0]}, {Weekday(v.weekday).label} period {v.first_period}: {v.subject}, {v.teacher}",
            )
            for v in done.placed
        ],
        missed=[MissedOut(periods=n, says=says) for n, says in done.missed],
        warnings=[text for text in dict.fromkeys(new) if text not in old],
    )


@router.post("/terms/{int:term_id}/fill/confirm/", response={201: CountOut, **_REFUSALS})
@editor_only
def fill_confirm(request, term_id: int, payload: ConfirmIn):
    done = filling.confirm(
        _term_or_404(term_id), payload.revision, [filling.Proposed(**p.dict()) for p in payload.lessons],
        by=request.user,
    )
    return 201, CountOut(count=done.placed)


@router.post("/terms/{int:term_id}/fill/undo/", response={200: CountOut, **_REFUSALS})
@editor_only
def fill_undo(request, term_id: int):
    return CountOut(count=filling.undo(_term_or_404(term_id)))


@router.post("/terms/{int:term_id}/publish/", response={201: VersionOut, **_REFUSALS})
@editor_only
def publish_draft(request, term_id: int, payload: RevisionIn):
    return 201, _version_out(
        publish.publish(_term_or_404(term_id), request.school, payload.revision, by=request.user)
    )


# -- printing -----------------------------------------------------------------------------------


@router.get("/print/", response={200: None, 403: MessageOut})
def print_sheets(
    request, term_id: int, by: Literal["class", "teacher"], key: str = "", draft: bool = False,
):
    """A PDF: one class or teacher, or every one of them when `key` is left out."""
    school = _reader(request)
    if draft and not services.may_edit(request.user, school):
        return 403, MessageOut(detail=_MAY_NOT_EDIT)
    term = _term_or_404(term_id)
    rings, views, version = _source(term, school, draft)
    if rings is None or not any(day["slots"] for day in rings):
        raise Http404("No such timetable.")
    if key:
        title, mine = _whose(by, key, views, version)
        sheets = [printing.Sheet(title, mine, by)]
    elif by == "class":
        rows = (
            version.classes if version is not None
            else [{"id": g.pk, "name": g.name} for g in ClassGroup.objects.filter(is_active=True)]
        )
        shown = view_for(request).shown_ids()
        sheets = [printing.Sheet(r["name"], [v for v in views if r["id"] in v.class_ids], by)
            for r in rows
            if shown is None or r["id"] in shown
        ]
    else:
        sheets = [
            printing.Sheet(row.name, [v for v in views if v.teacher_id == row.id], by)
            for row in _by_name({v.teacher_id: v.teacher for v in views})
        ]
    if not sheets:
        raise Http404("No such timetable.")
    body = printing.render(
        sheets, school=school, term=term, bell=rings, status="Draft, not published" if draft else ""
    )
    name = slugify(f"timetable {sheets[0].title if key else f'all {by}'} {term}")
    response = HttpResponse(body, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{name}.pdf"'
    return response


__all__ = ["router"]
