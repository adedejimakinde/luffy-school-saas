"""HTTP for live invigilation: `/api/cbt/live/`, `/api/cbt/tests/{id}/live/` and a test's
invigilators. `docs/cbt.md`, "Live invigilation".

The live view is **light**: one row per student with their status, a count of questions
answered, the deadline and three flags, and nothing else. It is not the sitting log: no
event history, no sign-ins, no actions. It is asked every fifteen seconds while a sitting
runs, so it is counted per account (`accounts.throttling.take()`, `SignInScope.CBT_LIVE`):
past the limit it answers 429 with how long to wait, and the page waits that long.

Everybody who is not to see a test's live view is told there is no such test (404), the
same answer as for a test that does not exist, at this school or any other.
"""

from typing import List, Optional

from django.http import Http404, JsonResponse
from ninja import Router, Schema

from accounts import throttling
from accounts.models import SignInScope
from accounts.session import session_auth

from . import access, invigilators, live
from .banks import NotYours, Refused
from .models import Test
from .sittings import NotAllowed

router = Router(auth=session_auth)


class MessageOut(Schema):
    detail: str


class WaitOut(Schema):
    detail: str
    retry_after: int


class LiveClassOut(Schema):
    id: int
    name: str
    open: bool


class SummaryOut(Schema):
    started: int
    writing: int
    offline: int
    submitted: int
    not_started: int


class LiveRowOut(Schema):
    """One student. Counts and times: never an item, an option, a choice or a score."""

    student_id: int
    name: str
    admission_number: str
    class_name: str
    #: not_started, writing, offline, submitted, clock or ended.
    status: str
    number: int
    answered: int
    deadline: Optional[str] = None
    last_seen_at: Optional[str] = None
    submitted_at: Optional[str] = None
    extra_minutes: int
    left_page: int
    replaced: int
    late_refused: int


class LiveOut(Schema):
    test_id: int
    title: str
    now: str
    opens_at: str
    closes_at: str
    questions: int
    class_id: Optional[int] = None
    classes: List[LiveClassOut]
    summary: SummaryOut
    rows: List[LiveRowOut]
    live: bool
    may_read_log: bool
    refresh_seconds: int
    gap_seconds: int


class WatchOut(Schema):
    test_id: int
    title: str
    opens_at: str
    closes_at: str


class WatchListOut(Schema):
    tests: List[WatchOut]


class InvigilatorOut(Schema):
    membership_id: int
    name: str
    role: str
    by: str
    at: str


class StaffOut(Schema):
    membership_id: int
    name: str
    role: str


class GrantOut(Schema):
    what: str
    name: str
    by: str
    by_role: str
    at: str


class BoardOut(Schema):
    test_id: int
    title: str
    current: List[InvigilatorOut]
    staff: List[StaffOut]
    history: List[GrantOut]


class NameIn(Schema):
    membership_id: int = 0


WAIT = "This view is being refreshed too often from your account. It will try again shortly."

_LIVE = {200: LiveOut, 404: MessageOut, 429: WaitOut}
_BOARD = {200: BoardOut, 403: MessageOut, 404: MessageOut, 422: MessageOut}


def _school_of(request):
    school = getattr(request, "school", None)
    if school is None:
        raise Http404("No tests on this host.")
    return school


@router.get("/live/", response={200: WatchListOut, 404: MessageOut})
def my_invigilations(request):
    """The tests this login is named invigilator of, for "Invigilate" in the menu. Offered
    to the roles `access.INVIGILATING_ROLES` names, as the menu is; 404 when there are none."""
    school = _school_of(request)
    roles = request.user.roles_at(school)
    ids = access.invigilated_tests(request.user, school) if access.offers_invigilate(roles) else set()
    if not ids:
        return 404, MessageOut(detail="No test is given to you to invigilate.")
    tests = Test.objects.filter(pk__in=ids).order_by("opens_at", "pk")
    return 200, WatchListOut(
        tests=[
            WatchOut(test_id=t.pk, title=t.title, opens_at=t.opens_at.isoformat(), closes_at=t.closes_at.isoformat())
            for t in tests
        ]
    )


@router.get("/tests/{int:test_id}/live/", response=_LIVE)
def live_view(request, test_id: int, class_id: Optional[int] = None):
    """Who is writing, offline, finished or not started, now. No answer, item or score."""
    school = _school_of(request)
    wait = throttling.take(SignInScope.CBT_LIVE, str(request.user.pk))
    if wait is not None:
        # The field for the page, and the standard header for whatever honours it.
        response = JsonResponse({"detail": WAIT, "retry_after": wait}, status=429)
        response["Retry-After"] = str(wait)
        return response
    try:
        view = live.live_as(request.user, school, test_id, class_id)
    except NotYours as exc:
        return 404, MessageOut(detail=str(exc))
    t = view.test
    return 200, LiveOut(
        test_id=t.pk,
        title=t.title,
        now=view.now,
        opens_at=t.opens_at.isoformat(),
        closes_at=t.closes_at.isoformat(),
        questions=view.questions,
        class_id=view.class_id,
        classes=[LiveClassOut(**c) for c in view.classes],
        summary=SummaryOut(**view.summary),
        rows=[LiveRowOut(**r.__dict__) for r in view.rows],
        live=view.live,
        may_read_log=view.may_read_log,
        refresh_seconds=view.refresh_seconds,
        gap_seconds=view.gap_seconds,
    )


def _board(request, test_id, act):
    school = _school_of(request)
    try:
        board = act(school)
    except NotYours as exc:
        return 404, MessageOut(detail=str(exc))
    except NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    except Refused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, BoardOut(
        test_id=board.test.pk, title=board.test.title, current=board.current, staff=board.staff, history=board.history
    )


@router.get("/tests/{int:test_id}/invigilators/", response=_BOARD)
def invigilator_board(request, test_id: int):
    """A test's invigilators, who could be named, and every naming and removal."""
    return _board(request, test_id, lambda school: invigilators.board_as(request.user, school, test_id))


@router.post("/tests/{int:test_id}/invigilators/", response=_BOARD)
def name_invigilator(request, test_id: int, payload: NameIn):
    return _board(
        request, test_id, lambda school: invigilators.name_as(request.user, school, test_id, payload.membership_id)
    )


@router.post("/tests/{int:test_id}/invigilators/{int:membership_id}/remove/", response=_BOARD)
def remove_invigilator(request, test_id: int, membership_id: int):
    return _board(
        request, test_id, lambda school: invigilators.remove_as(request.user, school, test_id, membership_id)
    )


__all__ = ["WAIT", "router"]
