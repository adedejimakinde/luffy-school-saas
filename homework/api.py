"""HTTP for staff: `/api/assignments/`. The rules are in `access`, `posting`, `marking` and `ca`.

    GET    /api/assignments/                      my classes, what I may post, the space used
    GET    .../posts/?class_id=                   one class's posts, newest first, with counts
    POST   .../posts/                             post a note, an assignment or a home activity
    GET    .../posts/<id>/                        one, with every pupil on its list
    POST   .../posts/<id>/due/                    move the due date
    POST   .../posts/<id>/take-down/
    GET    .../posts/<id>/pupils/<id>/            one pupil's work, every version
    POST   .../posts/<id>/pupils/<id>/            mark it
    POST   .../posts/<id>/return/                 show the marks to these pupils and their parents
    GET    .../posts/<id>/ca/                     the CA parts its marks may go into
    POST   .../posts/<id>/ca/preview/             what a send would do. Writes nothing
    POST   .../posts/<id>/ca/send/
    PUT    .../uploads/, GET and DELETE .../uploads/<key>/
    GET    .../files/<key>/                       a file of a post, or of a pupil's work

A post, a pupil or a file this person may not have is a flat **404**, whatever the reason
and whichever school it belongs to. Asking to change what they may only read is a **403**
with a sentence.
"""

from typing import Dict, List, Optional

from django.http import Http404
from django.utils import timezone
from ninja import Router, Schema
from pydantic import StrictInt

from academics.models import ClassGroup
from academics.sections import view_for
from accounts.models import Role
from accounts.session import session_auth
from files import service
from files.desk import UploadTooBig, state_of
from files.kinds import SUBMISSIONS_POOL
from schools.sections import LABELS, child_word, group_of
from typography import keep_together

from . import access, ca, marking, posting, uploads
from .models import Post, PostFile, SentBy, SubmissionFile
from .posting import NotYours, Refused
from .words import DueOut, FileIn, FileOut, MessageOut, UploadOut, due_out, files_out, send_file, when

router = Router(auth=session_auth)

PAGE = 20
FILES = "/api/assignments/files/"


class SubjectOut(Schema):
    id: int
    name: str


class ArmOut(Schema):
    id: int
    name: str
    section: str
    #: Nursery: notes and home activities, and the subject may be left out.
    nursery: bool
    subjects: List[SubjectOut]


class ClassOut(Schema):
    id: int
    name: str
    section: str


class OverviewOut(Schema):
    #: The classes this person may read, in the section they are looking at.
    classes: List[ClassOut]
    #: The one with the newest post they may read, for the page to open on, or None.
    newest_class: Optional[int] = None
    #: The arms and subjects they may post to, whatever section they are looking at.
    arms: List[ArmOut]
    #: Why there is nothing to post to, or "".
    cannot_post: str
    #: For the principal once the space for pupils' work is 80% full, or "".
    storage: str
    max_files: int


class CountsOut(Schema):
    in_class: int
    submitted: int
    late: int
    not_submitted: int
    marked: int
    to_mark: int
    returned: int


class LineOut(Schema):
    id: int
    kind: str
    title: str
    subject: str
    class_name: str
    by: str
    posted_at: str
    due: Optional[DueOut] = None
    answer_by: str
    taken_down: bool
    counts: Optional[CountsOut] = None


class LinesOut(Schema):
    posts: List[LineOut]
    more: bool


class PostIn(Schema):
    kind: str
    class_id: int
    subject_id: Optional[int] = None
    title: str
    text: str = ""
    files: List[FileIn] = []
    #: "2027-01-15T16:00", in the school's own time.
    due: str = ""
    max_mark: Optional[StrictInt] = None
    late_allowed: bool = False
    answer_by: str = ""


class PostedOut(Schema):
    id: int
    detail: str


class PupilOut(Schema):
    id: int
    name: str
    #: "submitted", "late", "none", or "in_class".
    state: str
    at: str
    by_parent: str
    version: int
    mark: Optional[int] = None
    comment: str
    mark_id: Optional[int] = None
    returned: bool
    moved: bool


class PostOut(LineOut):
    text: str
    files: List[FileOut]
    max_mark: Optional[int] = None
    late_allowed: bool
    #: Whether this person marks and changes it, and whether they may send its marks to CA.
    mine: bool
    may_send_to_ca: bool
    child_word: str
    children_word: str
    pupils: List[PupilOut] = []
    #: The due date moved, the post taken down, marks sent to CA: in sentences, oldest first.
    history: List[str] = []


class VersionOut(Schema):
    id: int
    version: int
    at: str
    by: str
    late: bool
    text: str
    files: List[FileOut]


class MarkOut(Schema):
    mark: int
    comment: str
    by: str
    at: str
    version: Optional[int] = None
    returned_at: str


class PupilWorkOut(Schema):
    pupil: PupilOut
    max_mark: int
    #: Newest first. The first is the one to mark.
    versions: List[VersionOut]
    marks: List[MarkOut]


class DueIn(Schema):
    due: str


class MarkIn(Schema):
    mark: StrictInt
    comment: str = ""
    #: The version on the screen, and the mark it showed (null for none).
    submission_id: Optional[int] = None
    seen_mark_id: Optional[int] = None


class ReturnIn(Schema):
    #: Null for everybody marked so far.
    pupils: Optional[List[int]] = None


class ReturnedOut(Schema):
    returned: int
    detail: str


class PartOut(Schema):
    id: int
    name: str
    max_score: int


class PartsOut(Schema):
    parts: List[PartOut]
    #: Whether anybody has a mark to send.
    marked: int


class PreviewIn(Schema):
    part_id: int
    existing: str = "keep"


class ShownIn(Schema):
    earned: Optional[int] = None
    mark: Optional[int] = None
    current: Optional[int] = None
    version: Optional[int] = None


class SendIn(PreviewIn):
    #: What the preview showed, by pupil.
    shown: Dict[int, ShownIn]
    confirm_replace: bool = False


class PreviewLineOut(Schema):
    id: int
    name: str
    earned: Optional[int] = None
    mark: Optional[int] = None
    current: Optional[int] = None
    version: Optional[int] = None
    #: "new", "replace", "same", "kept", "locked" or "no_mark".
    will: str


class PreviewOut(Schema):
    part: PartOut
    existing: str
    out_of: int
    lines: List[PreviewLineOut]
    counts: Dict[str, int]
    replaces: int


class SentOut(Schema):
    counts: Dict[str, int]
    detail: str
    #: Anybody it did not go for, and why.
    not_sent: List[str]


def _here(request):
    """The school, for staff who have a part in this. Anybody else gets the 404 the portal gives."""
    school = getattr(request, "school", None)
    if school is None or not access.is_staff_here(request.user, school):
        raise Http404("Nothing here.")
    return school


def _found(thing):
    if thing is None:
        raise Http404("Nothing here.")
    return thing


def _s(n, one, many=None):
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def storage_notice(school) -> str:
    """What the principal is told once the space for pupils' work is 80% full, or ""."""
    used, quota = service.usage(SUBMISSIONS_POOL)["bytes"], service.quota_for(school, SUBMISSIONS_POOL)
    if not uploads.nearly_full(used, quota):
        return ""
    said = f"The space for pupils' work is {min(100, used * 100 // quota)}% full ({service.said_size(used)} of {service.said_size(quota)})."
    if used >= quota:
        return f"{said} New photos of work are being refused. Typed answers still come in. Photos go 30 days after the work is returned, so return what has been marked."
    return f"{said} Photos go 30 days after the work is returned, so ask teachers to mark and return what is waiting."


@router.get("/", response={200: OverviewOut}, tags=["assignments"])
def overview(request):
    school = _here(request)
    term = access.current_term()
    here = access.reach(request.user, school, term)
    arms = access.arms_to_post_to(school, here)
    groups = [g for g in access.open_classes(school) if here.reads_all or g.pk in here.classes]
    view = view_for(request)
    if not view.plain:
        looking = set(view.classes(ClassGroup.objects.filter(is_active=True)).values_list("pk", flat=True))
        groups = [g for g in groups if g.pk in looking]
    teaches = Role.TEACHER.value in access.roles_of(request.user, school)
    why_not = access.NO_TERM if term is None else access.NOTHING_TO_POST_TO if teaches and not arms else ""
    principal = Role.PRINCIPAL.value in access.roles_of(request.user, school)
    return OverviewOut(
        classes=[ClassOut(id=g.pk, name=g.name, section=LABELS[g.section]) for g in groups],
        newest_class=access.newest_class(here, term, [g.pk for g in groups]),
        arms=[
            ArmOut(
                id=a.group.pk, name=a.group.name, section=LABELS[a.group.section], nursery=a.nursery,
                subjects=[SubjectOut(id=s.pk, name=s.name) for s in a.subjects],
            )
            for a in arms
        ],
        cannot_post=why_not,
        storage=storage_notice(school) if principal else "",
        max_files=uploads.MAX_FILES,
    )


def _line(post, now, counts=None) -> dict:
    return {
        "id": post.pk,
        "kind": post.kind,
        "title": post.title,
        "subject": post.subject_name,
        "class_name": post.class_name,
        "by": post.by_name,
        "posted_at": when(post.at),
        "due": due_out(post.due_now, now),
        "answer_by": post.answer_by,
        "taken_down": post.taken_down_at is not None,
        "counts": counts,
    }


@router.get("/posts/", response={200: LinesOut}, tags=["assignments"])
def posts(request, class_id: int, offset: int = 0):
    """One class's posts this term: for a teacher, only the subjects they teach it."""
    school = _here(request)
    term = access.current_term()
    here = access.reach(request.user, school, term)
    if term is None:
        return LinesOut(posts=[], more=False)
    rows = Post.objects.as_it_is().select_related("term").filter(term=term, class_group_id=class_id)
    if not here.reads_all and class_id not in here.arms:
        subjects = [s for s, c in here.pairs if c == class_id]
        if not subjects:
            raise Http404("Nothing here.")
        rows = rows.filter(subject_id__in=subjects)
    offset = max(offset, 0)
    found = list(rows[offset: offset + PAGE + 1])
    shown, now = found[:PAGE], timezone.now()
    counted = marking.counts(shown, school)
    return LinesOut(posts=[LineOut(**_line(p, now, counted.get(p.pk))) for p in shown], more=len(found) > PAGE)


@router.post("/posts/", response={201: PostedOut, 403: MessageOut, 422: MessageOut}, tags=["assignments"])
def post(request, payload: PostIn):
    school = _here(request)
    try:
        made = posting.post_as(
            request.user, school, kind=payload.kind, class_group_id=payload.class_id, subject_id=payload.subject_id,
            title=payload.title, text=payload.text, files=[(f.key, f.name) for f in payload.files], due=payload.due,
            max_mark=payload.max_mark, late_allowed=payload.late_allowed, answer_by=payload.answer_by,
        )
    except NotYours as exc:
        return 403, MessageOut(detail=str(exc))
    except Refused as exc:
        return 422, MessageOut(detail=str(exc))
    return 201, PostedOut(id=made.pk, detail=keep_together(f"Posted to {made.class_name}. They and their parents can see it now."))


def _pupil_out(post, row) -> PupilOut:
    now_at = row.standing
    latest, mark = now_at.latest, now_at.mark
    if not post.is_sent_in:
        state = "in_class"
    elif latest is None:
        state = "none"
    else:
        state = "late" if now_at.is_late(post) else "submitted"
    return PupilOut(
        id=row.student_id, name=row.name, state=state,
        at=when(latest.at) if latest else "",
        by_parent=latest.by_name if latest and latest.submitted_by == SentBy.PARENT else "",
        version=latest.version if latest else 0,
        mark=mark.mark if mark else None, comment=mark.comment if mark else "", mark_id=mark.pk if mark else None,
        returned=now_at.returned, moved=row.moved,
    )


def _history(post) -> list:
    rows = [
        (c.at, f"{c.by_name} moved the due date to {due_out(c.due_at, c.at).said}") for c in post.due_changes.all()
    ]
    if post.taken_down_at:
        rows.append((post.removal.at, f"{post.removal.by_name} took it down"))
    rows += [(s.at, f"{s.by_name} sent the marks to {s.assessment_name}") for s in ca.last_sends(post)]
    return [f"{said}, {when(at)}." for at, said in sorted(rows, key=lambda row: row[0])]


def _post_out(request, school, post, here) -> PostOut:
    mine = here.teaches(post.subject_id, post.class_group_id)
    word = group_of(post.class_group.section)
    rows = marking.roster(post, school) if post.is_assignment else []
    counted = marking.counts([post], school).get(post.pk)
    principal = Role.PRINCIPAL.value in access.roles_of(request.user, school)
    return PostOut(
        **_line(post, timezone.now(), counted),
        text=post.text,
        files=files_out(post.files.all(), FILES),
        max_mark=post.max_mark,
        late_allowed=post.late_allowed,
        mine=mine,
        may_send_to_ca=post.is_assignment and (mine or principal),
        child_word=child_word(word),
        children_word=child_word(word, 2),
        pupils=[_pupil_out(post, row) for row in rows],
        history=_history(post),
    )


@router.get("/posts/{post_id}/", response={200: PostOut}, tags=["assignments"])
def one(request, post_id: int):
    school = _here(request)
    return _post_out(request, school, *_found(access.post_for_staff(request.user, school, post_id)))


def _changed(request, school, act):
    """Run one change, and answer with the post as it is after it."""
    try:
        post = _found(act())
    except NotYours as exc:
        return 403, MessageOut(detail=str(exc))
    except Refused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, _post_out(request, school, *access.post_for_staff(request.user, school, post.pk))


_CHANGED = {200: PostOut, 403: MessageOut, 422: MessageOut}


@router.post("/posts/{post_id}/due/", response=_CHANGED, tags=["assignments"])
def move_due(request, post_id: int, payload: DueIn):
    school = _here(request)
    return _changed(request, school, lambda: posting.move_due_as(request.user, school, post_id, payload.due))


@router.post("/posts/{post_id}/take-down/", response=_CHANGED, tags=["assignments"])
def take_down(request, post_id: int):
    school = _here(request)
    return _changed(request, school, lambda: posting.take_down_as(request.user, school, post_id))


# -- marking -------------------------------------------------------------------------------


def _pupil_work(request, school, post_id, pupil_id) -> PupilWorkOut:
    post, _ = _found(access.post_for_staff(request.user, school, post_id))
    row = next((r for r in marking.roster(post, school) if r.student_id == pupil_id), None) if post.is_assignment else None
    now_at = _found(row).standing
    number = {v.pk: v.version for v in now_at.versions}
    return PupilWorkOut(
        pupil=_pupil_out(post, row),
        max_mark=post.max_mark,
        versions=[
            VersionOut(
                id=v.pk, version=v.version, at=when(v.at), text=v.text, files=files_out(v.files.all(), FILES),
                by=v.by_name, late=v.late and v.at > post.due_now,
            )
            for v in reversed(now_at.versions)
        ],
        marks=[
            MarkOut(
                mark=m.mark, comment=m.comment, by=m.by_name, at=when(m.at), version=number.get(m.submission_id),
                returned_at=when(m.returned.at) if hasattr(m, "returned") else "",
            )
            for m in reversed(now_at.marks)
        ],
    )


@router.get("/posts/{post_id}/pupils/{pupil_id}/", response={200: PupilWorkOut}, tags=["assignments"])
def pupil_work(request, post_id: int, pupil_id: int):
    school = _here(request)
    return _pupil_work(request, school, post_id, pupil_id)


@router.post(
    "/posts/{post_id}/pupils/{pupil_id}/",
    response={200: PupilWorkOut, 403: MessageOut, 409: MessageOut, 422: MessageOut},
    tags=["assignments"],
)
def mark(request, post_id: int, pupil_id: int, payload: MarkIn):
    school = _here(request)
    try:
        _found(marking.mark_as(
            request.user, school, post_id, pupil_id, mark=payload.mark, comment=payload.comment,
            submission_id=payload.submission_id, seen_mark_id=payload.seen_mark_id,
        ))
    except NotYours as exc:
        return 403, MessageOut(detail=str(exc))
    except marking.WorkReplaced as exc:
        return 409, MessageOut(detail=str(exc))
    except Refused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, _pupil_work(request, school, post_id, pupil_id)


@router.post(
    "/posts/{post_id}/return/", response={200: ReturnedOut, 403: MessageOut, 422: MessageOut}, tags=["assignments"]
)
def give_back(request, post_id: int, payload: ReturnIn):
    school = _here(request)
    try:
        n = _found(marking.return_as(request.user, school, post_id, payload.pupils))
    except NotYours as exc:
        return 403, MessageOut(detail=str(exc))
    except Refused as exc:
        return 422, MessageOut(detail=str(exc))
    detail = f"{_s(n, 'mark')} returned. They and their parents can see {'it' if n == 1 else 'them'} now." if n else "There was nothing new to return."
    return 200, ReturnedOut(returned=n, detail=detail)


# -- into CA -------------------------------------------------------------------------------

_CA = {403: MessageOut, 422: MessageOut}


@router.get("/posts/{post_id}/ca/", response={200: PartsOut, **_CA}, tags=["assignments"])
def ca_parts(request, post_id: int):
    school = _here(request)
    try:
        parts = _found(ca.parts_as(request.user, school, post_id))
    except NotYours as exc:
        return 403, MessageOut(detail=str(exc))
    except Refused as exc:
        return 422, MessageOut(detail=str(exc))
    post, _ = access.post_for_staff(request.user, school, post_id)
    return 200, PartsOut(
        parts=[PartOut(id=a.pk, name=a.name, max_score=a.max_score) for a in parts],
        marked=marking.counts([post], school)[post.pk]["marked"],
    )


@router.post("/posts/{post_id}/ca/preview/", response={200: PreviewOut, **_CA}, tags=["assignments"])
def ca_preview(request, post_id: int, payload: PreviewIn):
    school = _here(request)
    try:
        preview = _found(ca.preview_as(request.user, school, post_id, payload.part_id, payload.existing))
    except NotYours as exc:
        return 403, MessageOut(detail=str(exc))
    except Refused as exc:
        return 422, MessageOut(detail=str(exc))
    part = preview.assessment
    return 200, PreviewOut(
        part=PartOut(id=part.pk, name=part.name, max_score=part.max_score),
        existing=preview.existing,
        out_of=preview.post.max_mark,
        lines=[
            PreviewLineOut(
                id=line.student_id, name=line.name, earned=line.earned, mark=line.mark, current=line.current,
                version=line.version, will=line.will,
            )
            for line in preview.lines
        ],
        counts=preview.counts,
        replaces=preview.replaces,
    )


@router.post("/posts/{post_id}/ca/send/", response={200: SentOut, **_CA}, tags=["assignments"])
def ca_send(request, post_id: int, payload: SendIn):
    school = _here(request)
    try:
        send = _found(ca.send_as(
            request.user, school, post_id, payload.part_id, payload.existing,
            {pupil: seen.dict() for pupil, seen in payload.shown.items()}, confirm_replace=payload.confirm_replace,
        ))
    except NotYours as exc:
        return 403, MessageOut(detail=str(exc))
    except Refused as exc:
        return 422, MessageOut(detail=str(exc))
    counts, not_sent = {}, []
    for line in send.lines.all():
        counts[line.outcome] = counts.get(line.outcome, 0) + 1
        if line.outcome in (ca.Outcome.LOCKED, ca.Outcome.CHANGED_MEANWHILE):
            not_sent.append(f"{line.student_name}: {line.get_outcome_display()}. {line.detail}".strip())
    written = counts.get(ca.Outcome.WRITTEN.value, 0)
    return 200, SentOut(
        counts=counts, detail=f"{_s(written, 'mark')} written into {send.assessment_name}.", not_sent=not_sent
    )


# -- files ---------------------------------------------------------------------------------


def _may_post(request):
    school = _here(request)
    if not access.reach(request.user, school, access.current_term()).classes:
        return 403, MessageOut(detail=access.NOTHING_TO_POST_TO)
    return None


@router.put(
    "/uploads/", response={201: UploadOut, 403: MessageOut, 413: MessageOut, 422: MessageOut}, tags=["assignments"]
)
def upload(request):
    """One file: the whole body of the request, whatever it is called. Its size is read first."""
    refused = _may_post(request)
    if refused is not None:
        return refused
    try:
        stored = uploads.LESSON.receive(request, request.user)
    except UploadTooBig as exc:
        return 413, MessageOut(detail=str(exc))
    except service.UploadRefused as exc:
        return 422, MessageOut(detail=str(exc))
    return 201, UploadOut(**state_of(stored))


def _my_upload(request, key):
    _here(request)
    return _found(uploads.LESSON.find_mine(request.user.pk, key))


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
    school = _here(request)
    row = PostFile.objects.filter(file_key=key).first()
    if row is not None:
        post_id = row.post_id
    else:
        row = _found(SubmissionFile.objects.select_related("submission").filter(file_key=key).first())
        post_id = row.submission.post_id
    _found(access.post_for_staff(request.user, school, post_id))
    return _found(send_file(row))


__all__ = ["router", "storage_notice"]
