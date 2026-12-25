"""HTTP for pupils and parents: `/api/assignments/home/`. The rules are in `family`, `door` and `work`.

    POST   .../sign-in/                       a pupil's admission number and PIN
    POST   .../sign-out/                      ends this phone's pupil session
    GET    .../                               who I am here, and my children
    GET    .../children/<id>/                 everything up for this child
    GET    .../children/<id>/posts/<id>/      one of them, whole
    POST   .../children/<id>/posts/<id>/      send work in, or replace it
    PUT    .../uploads/                       one photo or PDF, as the whole body
    GET    .../uploads/<key>/                 whether it has been checked yet
    DELETE .../uploads/<key>/                 take back one not submitted
    GET    .../files/<key>/                   one file of a post, or of my child's own work

A child, a post or a file that is not this caller's is a flat **404** that says nothing more:
not that it exists, was taken down, or is another school's.

**The pupil's cookie** is `HttpOnly`, `SameSite=Strict`, `Secure` on HTTPS, and scoped to
this path, so no other route is ever sent it. Every write is checked for CSRF, a pupil's
too, because the credential is a cookie.
"""

from typing import List, Optional

from django.conf import settings
from django.http import Http404, HttpResponse
from django.utils import timezone
from ninja import Router, Schema
from ninja.utils import check_csrf

from accounts.session import SchoolSessionAuth
from accounts.throttling import client_address
from cbt.sit_views import device_of, keep_device
from files import service
from files.desk import UploadTooBig, state_of

from . import door, family, uploads, work
from .models import AnswerBy, SentBy
from .posting import Refused
from .words import DueOut, FileIn, FileOut, MessageOut, UploadOut, due_out, files_out, send_file, when

COOKIE = "homework"
PATH = "/api/assignments/home/"


class HomeAuth(SchoolSessionAuth):
    """A parent's account session, or a pupil's cookie. `request.auth` is a `family.Caller`.

    The CSRF check is the account session's own (`_get_key`), and comes first for both."""

    def authenticate(self, request, key):
        who = family.caller(request, request.COOKIES.get(COOKIE, ""))
        if who is None:
            # For the 401's reason: whether this browser had a session that has lapsed.
            super().authenticate(request, key)
        return who


router = Router(auth=HomeAuth())


class ChildOut(Schema):
    id: int
    name: str
    #: "JSS 2A", or "" for a child in no class this term.
    class_name: str


class HomeOut(Schema):
    #: "parent" or "pupil".
    kind: str
    name: str
    children: List[ChildOut]


class RefusedOut(MessageOut):
    #: "csrf_failed", which `web/http.js` answers by fetching a token and asking again.
    code: str = ""


class SignInIn(Schema):
    admission_number: str
    pin: str


class ItemOut(Schema):
    id: int
    kind: str
    title: str
    subject: str
    posted_at: str
    due: Optional[DueOut] = None
    #: "read", "due", "submitted" or "returned".
    state: str
    in_class: bool
    missed: bool
    late: bool
    late_allowed: bool
    #: "14 out of 20", only once returned.
    mark: str = ""


class ListOut(Schema):
    child: ChildOut
    items: List[ItemOut]


class WorkOut(Schema):
    version: int
    at: str
    #: "Mrs Obi" for a parent, "" for the pupil.
    by_parent: str
    late: bool
    text: str
    files: List[FileOut]


class ResultOut(Schema):
    mark: int
    out_of: int
    comment: str
    at: str
    #: Which version it was for, where that is not the latest.
    for_version: Optional[int] = None


class PostOut(ItemOut):
    child: ChildOut
    teacher: str
    text: str
    files: List[FileOut]
    answer_by: str
    max_mark: Optional[int] = None
    #: Whether work can be sent in or replaced now, and why not in a sentence.
    can_send: bool
    why_not: str
    work: Optional[WorkOut] = None
    result: Optional[ResultOut] = None


class WorkIn(Schema):
    text: str = ""
    files: List[FileIn] = []


def _child_out(child) -> ChildOut:
    return ChildOut(
        id=child.pk, name=child.student.user.full_name, class_name=child.group.name if child.group else ""
    )


def _the_child(request, child_id):
    child = request.auth.child(child_id)
    if child is None:
        raise Http404("Nothing here.")
    return child


def _the_item(request, child_id, post_id):
    child = _the_child(request, child_id)
    item = family.item_for(child, post_id, timezone.now())
    if item is None:
        raise Http404("Nothing here.")
    return child, item


def _item_out(item, now) -> dict:
    post, shown = item.post, item.standing.shown
    return {
        "id": post.pk,
        "kind": post.kind,
        "title": post.title,
        "subject": post.subject_name,
        "posted_at": when(post.at),
        "due": due_out(post.due_now, now),
        "state": item.state,
        "in_class": post.answer_by == AnswerBy.IN_CLASS,
        "missed": item.missed,
        "late": item.standing.is_late(post) if post.is_assignment else False,
        "late_allowed": post.late_allowed,
        "mark": f"{shown.mark} out of {post.max_mark}" if item.state == family.RETURNED else "",
    }


def _post_out(child, item, now) -> PostOut:
    post, now_at = item.post, item.standing
    latest, shown = now_at.latest, now_at.shown
    return PostOut(
        **_item_out(item, now),
        child=_child_out(child),
        teacher=post.by_name,
        text=post.text,
        files=files_out(post.files.all(), f"{PATH}files/"),
        answer_by=post.answer_by,
        max_mark=post.max_mark,
        can_send=post.is_sent_in and not item.why_not,
        why_not=item.why_not,
        work=WorkOut(
            version=latest.version,
            at=when(latest.at),
            by_parent=latest.by_name if latest.submitted_by == SentBy.PARENT else "",
            late=now_at.is_late(post),
            text=latest.text,
            files=files_out(latest.files.all(), f"{PATH}files/"),
        ) if latest else None,
        result=ResultOut(
            mark=shown.mark,
            out_of=post.max_mark,
            comment=shown.comment,
            at=when(shown.returned.at),
            for_version=next(
                (v.version for v in now_at.versions if v.pk == shown.submission_id and v.pk != latest.pk), None
            ) if latest else None,
        ) if shown else None,
    )


# -- who is here --------------------------------------------------------------------------


@router.get("/", response={200: HomeOut}, tags=["assignments"])
def home(request):
    who = request.auth
    return HomeOut(kind=who.kind, name=who.name, children=[_child_out(c) for c in who.children])


@router.post(
    "/sign-in/", auth=None, response={200: HomeOut, 401: MessageOut, 403: RefusedOut, 429: MessageOut},
    tags=["assignments"],
)
def sign_in(request, payload: SignInIn, response: HttpResponse):
    school = getattr(request, "school", None)
    if school is None:
        raise Http404("Nothing here.")
    # By hand, as `/api/login/` does and for its reason: somebody signed in as another
    # pupil without knowing it would send their work in under that name.
    if check_csrf(request) is not None:
        return 403, RefusedOut(
            detail="This page has been open too long. Reload it and sign in again.", code="csrf_failed"
        )
    device, made = device_of(request)
    # On a refusal too: it is what wrong tries on this phone are counted against.
    keep_device(response, request, device, made, path=PATH)
    try:
        student, token = door.sign_in(
            school, admission_number=payload.admission_number, pin=payload.pin, device=device,
            address=client_address(request),
        )
    except door.MustWait as exc:
        response["Retry-After"] = str(exc.retry_after)
        return 429, MessageOut(detail=str(exc))
    except door.NotOpened as exc:
        return 401, MessageOut(detail=str(exc))
    response.set_cookie(
        COOKIE, token, max_age=settings.HOMEWORK_SIGNED_IN_DAYS * 24 * 3600, path=PATH, httponly=True,
        samesite="Strict", secure=request.is_secure(),
    )
    request.COOKIES[COOKIE] = token
    who = family.caller(request, token)
    return 200, HomeOut(kind=who.kind, name=who.name, children=[_child_out(c) for c in who.children])


@router.post("/sign-out/", response={204: None}, tags=["assignments"])
def sign_out(request, response: HttpResponse):
    door.sign_out(request.COOKIES.get(COOKIE, ""))
    response.delete_cookie(COOKIE, path=PATH, samesite="Strict")
    return 204, None


# -- reading and sending in ----------------------------------------------------------------


@router.get("/children/{child_id}/", response={200: ListOut}, tags=["assignments"])
def everything_for(request, child_id: int):
    child, now = _the_child(request, child_id), timezone.now()
    return ListOut(child=_child_out(child), items=[ItemOut(**_item_out(i, now)) for i in family.items_for(child, now)])


@router.get("/children/{child_id}/posts/{post_id}/", response={200: PostOut}, tags=["assignments"])
def one_post(request, child_id: int, post_id: int):
    child, item = _the_item(request, child_id, post_id)
    return _post_out(child, item, timezone.now())


@router.post(
    "/children/{child_id}/posts/{post_id}/", response={201: PostOut, 409: MessageOut, 422: MessageOut},
    tags=["assignments"],
)
def send_work(request, child_id: int, post_id: int, payload: WorkIn):
    """One version of this child's work. The answer is what the server has, and is what the
    page draws "Submitted" from."""
    child, item = _the_item(request, child_id, post_id)
    who = request.auth
    try:
        work.submit(
            item.post, child.student, submitted_by=who.kind, by=who.user, by_name=who.name, text=payload.text,
            files=[(f.key, f.name) for f in payload.files],
        )
    except work.NotTaken as exc:
        return 409, MessageOut(detail=str(exc))
    except Refused as exc:
        return 422, MessageOut(detail=str(exc))
    child, item = _the_item(request, child_id, post_id)
    return 201, _post_out(child, item, timezone.now())


# -- photos -------------------------------------------------------------------------------


@router.put("/uploads/", response={201: UploadOut, 413: MessageOut, 422: MessageOut}, tags=["assignments"])
def upload(request):
    """One photo or PDF: the whole body of the request. Its size is read first."""
    try:
        stored = uploads.WORK.receive(request, request.auth.user)
    except UploadTooBig as exc:
        return 413, MessageOut(detail=str(exc))
    except service.UploadRefused as exc:
        return 422, MessageOut(detail=str(exc))
    return 201, UploadOut(**state_of(stored))


def _my_upload(request, key):
    stored = uploads.WORK.find_mine(request.auth.user.pk, key)
    if stored is None:
        raise Http404("Nothing here.")
    return stored


@router.get("/uploads/{key}/", response={200: UploadOut}, tags=["assignments"])
def upload_state(request, key: str):
    stored = _my_upload(request, key)
    service.nudge(stored)
    return UploadOut(**state_of(stored))


@router.delete("/uploads/{key}/", response={204: None}, tags=["assignments"])
def take_back_upload(request, key: str):
    service.discard(_my_upload(request, key))
    return 204, None


@router.get("/files/{key}/", response={200: None}, tags=["assignments"])
def open_file(request, key: str):
    row = family.file_for(request.auth, key)
    response = send_file(row) if row is not None else None
    if response is None:
        raise Http404("Nothing here.")
    return response


__all__ = ["COOKIE", "PATH", "router"]
