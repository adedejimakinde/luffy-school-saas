"""HTTP for the file share: `/api/shared/`. The rules are in `access`, `sending` and `shares`.

    GET    /api/shared/                    who I am here, what I may send, the space used
    GET    /api/shared/received/           shared with me, newest first
    GET    /api/shared/files/<key>/        one file, recorded as opened, to somebody on its list
    PUT    /api/shared/uploads/            one file, as the whole body of the request
    GET    /api/shared/uploads/<key>/      whether it has been checked yet
    DELETE /api/shared/uploads/<key>/      take back one not sent
    POST   /api/shared/                    send a share
    GET    /api/shared/sent/               what I sent; for the principal, what anybody sent
    GET    /api/shared/sent/<id>/          who opened it and when, and who has not
    POST   /api/shared/sent/<id>/remind/
    POST   /api/shared/sent/<id>/withdraw/

A share or a file somebody may not have is a flat **404** that says nothing more: not
that it exists, was withdrawn, or is another school's. A teacher asking to do what only
their roles forbid is a **403** with a sentence, because their own roles are no secret
from them.
"""

from typing import List, Optional

from django.db.models import prefetch_related_objects
from django.http import Http404
from django.utils import timezone
from ninja import Router, Schema

from academics.models import ClassGroup
from academics.sections import view_for
from accounts.session import session_auth
from files import service
from files import shared as shared_files
from files.views import PRIVATE, send
from schools.quiet import SwitchedOff
from schools.sections import LABELS
from typography import keep_together

from . import access, sending, shares, uploads
from .models import Audience, EmailState, ShareEmail

router = Router(auth=session_auth)


class MessageOut(Schema):
    detail: str


class ChoiceOut(Schema):
    value: str
    label: str


class ClassOut(Schema):
    id: int
    name: str
    #: "Primary", "Junior secondary": the heading it is listed under.
    section: str


class PersonOut(Schema):
    id: int
    name: str
    roles: str


class StorageOut(Schema):
    used_bytes: int
    quota_bytes: int
    sentence: str


class OverviewOut(Schema):
    can_send: bool
    is_staff: bool
    #: The principal: "Sent" is then everybody's, and the space used is shown.
    sees_everything: bool
    #: The classes whose parents they may send to, in the section they are looking at.
    classes: List[ClassOut] = []
    #: Why `classes` is empty, or "".
    no_class: str = ""
    roles: List[ChoiceOut] = []
    staff: List[PersonOut] = []
    storage: Optional[StorageOut] = None
    max_files: int = sending.MAX_FILES
    max_bytes: int = 20 * 1024 * 1024
    unread: int = 0


class ReceivedFileOut(Schema):
    name: str
    file_type: str
    bytes: int
    url: str
    opened: bool


class ReceivedOut(Schema):
    id: int
    title: str
    message: str
    sender: str
    sent_to: str
    #: For a parent, which of their children it is about.
    about: str
    #: "3 Jan 2027, 14:05", in the school's own time.
    sent_at: str
    unread: bool
    files: List[ReceivedFileOut]


class ReceivedListOut(Schema):
    shares: List[ReceivedOut]
    more: bool


class UploadOut(Schema):
    key: str
    state: str
    file_type: str
    bytes: int
    problem: str = ""


class FileIn(Schema):
    key: str
    name: str = ""


class ShareIn(Schema):
    title: str
    message: str = ""
    audience: str
    classes: List[int] = []
    roles: List[str] = []
    staff: List[int] = []
    files: List[FileIn]
    by_email: bool = False


class SentOut(Schema):
    id: int
    #: What happened, in sentences: how many it went to, and who it could not reach.
    detail: str


class SentLineOut(Schema):
    id: int
    title: str
    sent_to: str
    sender: str
    mine: bool
    sent_at: str
    recipients: int
    opened: int
    withdrawn: bool


class SentListOut(Schema):
    shares: List[SentLineOut]
    more: bool
    #: "Primary", where shares to the parents of another section's classes are left out.
    section: str = ""


class OpeningOut(Schema):
    file: str
    at: str


class RecipientOut(Schema):
    name: str
    about: str
    openings: List[OpeningOut] = []


class SentFileOut(Schema):
    name: str
    file_type: str
    bytes: int
    opened: int


class WithdrawnOut(Schema):
    by: str
    at: str


class ReminderOut(Schema):
    by: str
    at: str
    emails: int


class ShareOut(SentLineOut):
    message: str
    files: List[SentFileOut]
    opened_by: List[RecipientOut]
    not_opened_by: List[RecipientOut]
    by_email: bool
    emails_sent: int
    emails_waiting: int
    reminders: List[ReminderOut]
    #: Why "Remind" cannot be pressed now, or "".
    cannot_remind: str
    withdrawal: Optional[WithdrawnOut] = None


def _school_of(request):
    school = getattr(request, "school", None)
    if school is None:
        raise Http404("No shared files on this host.")
    return school


def _somebody_here(request):
    """The school, for staff or a parent of it. Anybody else gets the 404 the portal gives."""
    school = _school_of(request)
    if not access.is_here(request.user, school):
        raise Http404("No shared files here.")
    return school


def _a_sender(request):
    school = _somebody_here(request)
    return school, None if access.may_send(request.user, school) else (403, MessageOut(detail=access.MAY_NOT_SEND))


def _when(moment) -> str:
    return keep_together(timezone.localtime(moment).strftime("%-d %b %Y, %H:%M"))


def _s(n, one, many=None):
    return f"{n:,} {one if n == 1 else many or one + 's'}"


@router.get("/", response={200: OverviewOut}, tags=["shared"])
def overview(request):
    school = _somebody_here(request)
    user = request.user
    out = OverviewOut(
        can_send=access.may_send(user, school),
        is_staff=access.is_staff(user, school),
        sees_everything=access.sees_every_share(user, school),
        unread=shares.unread_by(user, school),
    )
    if out.can_send:
        theirs = access.classes_for(user, school)
        view = view_for(request)
        shown = theirs
        if not view.plain:
            looking = set(view.classes(ClassGroup.objects.filter(is_active=True)).values_list("pk", flat=True))
            shown = [g for g in theirs if g.pk in looking]
        out.classes = [ClassOut(id=g.pk, name=g.name, section=LABELS[g.section]) for g in shown]
        if not shown:
            out.no_class = _why_no_class(user, school, view, theirs)
        out.roles = [ChoiceOut(value=value, label=label) for value, label in sending.ROLE_WORDS.items()]
        out.staff = [
            PersonOut(id=p.user_id, name=p.name, roles=p.about)
            for p, _ in sending.staff_here(school)
            if p.user_id != user.pk
        ]
    if out.sees_everything:
        used, quota = service.usage()["bytes"], service.quota_for(school)
        out.storage = StorageOut(
            used_bytes=used,
            quota_bytes=quota,
            sentence=f"Your school has used {service.said_size(used)} of its {service.said_size(quota)} of storage. "
            "Photos and the school crest count too.",
        )
    return out


def _why_no_class(user, school, view, theirs) -> str:
    if theirs:
        return f"You have no class in {view.label}. Choose another section at the top to send to parents."
    if access.may_send_to_anyone(user, school):
        return "To send to parents, your school needs a class first."
    return access.NO_CLASS


# -- receiving -------------------------------------------------------------------------


@router.get("/received/", response={200: ReceivedListOut}, tags=["shared"])
def received(request, offset: int = 0):
    school = _somebody_here(request)
    rows, more = shares.received_by(request.user, school, max(offset, 0))
    return ReceivedListOut(shares=[_received_out(row) for row in rows], more=more)


def _received_out(row) -> ReceivedOut:
    share = row.share
    opened = {opening.file_id for opening in row.openings.all()}
    is_parent = share.audience == Audience.PARENTS
    return ReceivedOut(
        id=share.pk,
        title=share.title,
        message=share.message,
        sender=share.sender_name,
        sent_to=share.audience_label,
        about=row.about if is_parent else "",
        sent_at=_when(share.sent_at),
        unread=not opened,
        files=[
            ReceivedFileOut(
                name=f.name,
                file_type=f.file_type,
                bytes=f.bytes,
                url=f"/api/shared/files/{f.file_key}/",
                opened=f.pk in opened,
            )
            for f in share.files.all()
        ],
    )


@router.get("/files/{key}/", response={200: None}, tags=["shared"])
def open_file(request, key: str):
    """One file, to somebody on its share's list, as an attachment. Recorded first."""
    school = _school_of(request)
    found = shares.open_file_as(request.user, school, key)
    if found is None:
        raise Http404("No such file.")
    file, stored, recipient = found
    # Built before the row is written, so a file missing from the disk is a 404 and not
    # an opening. Nothing has left yet: that is what returning it does.
    response = send(
        stored,
        shared_files.VARIANTS[file.file_type],
        cache_control=PRIVATE,
        download_name=file.name,
        attachment=True,
    )
    shares.record_opening(file, recipient)
    return response


# -- sending ---------------------------------------------------------------------------


@router.put(
    "/uploads/", response={201: UploadOut, 403: MessageOut, 413: MessageOut, 422: MessageOut}, tags=["shared"]
)
def upload(request):
    """One file: the whole body of the request, whatever it is called. Its size is read first."""
    _, refused = _a_sender(request)
    if refused is not None:
        return refused
    try:
        stored = uploads.receive(request, request.user)
    except uploads.UploadTooBig as exc:
        return 413, MessageOut(detail=str(exc))
    except service.UploadRefused as exc:
        return 422, MessageOut(detail=str(exc))
    return 201, UploadOut(**uploads.state_of(stored))


def _my_upload(request, key):
    school = _somebody_here(request)
    stored = uploads.find_mine(request.user.pk, key) if access.may_send(request.user, school) else None
    if stored is None:
        raise Http404("No such file.")
    return stored


@router.get("/uploads/{key}/", response={200: UploadOut}, tags=["shared"])
def upload_state(request, key: str):
    stored = _my_upload(request, key)
    service.nudge(stored)
    return UploadOut(**uploads.state_of(stored))


@router.delete("/uploads/{key}/", response={204: None}, tags=["shared"])
def take_back_upload(request, key: str):
    service.discard(_my_upload(request, key))
    return 204, None


@router.post("/", response={201: SentOut, 403: MessageOut, 422: MessageOut}, tags=["shared"])
def share(request, payload: ShareIn):
    school, refused = _a_sender(request)
    if refused is not None:
        return refused
    try:
        sent = sending.send_as(
            request.user,
            school,
            title=payload.title,
            message=payload.message,
            audience=payload.audience,
            classes=payload.classes,
            roles=payload.roles,
            staff=payload.staff,
            files=[(f.key, f.name) for f in payload.files],
            by_email=payload.by_email,
        )
    except sending.NotAllowedToSend as exc:
        return 403, MessageOut(detail=str(exc))
    except sending.ShareRefused as exc:
        return 422, MessageOut(detail=str(exc))
    return 201, SentOut(id=sent.share.pk, detail=_sent_sentence(sent))


def _sent_sentence(sent) -> str:
    to_parents = sent.share.audience == Audience.PARENTS
    said = [f"Shared with {_s(sent.recipients, 'parent' if to_parents else 'member of staff', None if to_parents else 'members of staff')}."]
    if sent.children_without_a_parent:
        said.append(
            f"{sent.children_without_a_parent} {'have' if sent.several_without else 'has'} no parent who can "
            "sign in yet, so nobody at home will see it for them."
        )
    if sent.email_note:
        said.append(sent.email_note)
    elif sent.share.by_email:
        said.append(f"{_s(sent.emails, 'email')} will go out.")
        if sent.without_email:
            said.append(f"{_s(sent.without_email, 'person has', 'people have')} no email on Classnode and will see it when they sign in.")
    return " ".join(said)


# -- watching --------------------------------------------------------------------------


@router.get("/sent/", response={200: SentListOut}, tags=["shared"])
def sent_list(request, offset: int = 0):
    school = _somebody_here(request)
    view = view_for(request)
    rows, more = shares.sent_by(request.user, school, max(offset, 0), view)
    return SentListOut(
        shares=[SentLineOut(**_line(s, request.user)) for s in rows],
        more=more,
        section=view.label if set(view.groups) - set(view.looking_at) and not view.plain else "",
    )


def _line(share, user) -> dict:
    """One share in a list. `on_the_list` and `have_opened` are counted by the query that read it."""
    return {
        "id": share.pk,
        "title": share.title,
        "sent_to": share.audience_label,
        "sender": share.sender_name,
        "mine": share.sender_id == user.pk,
        "sent_at": _when(share.sent_at),
        "recipients": share.on_the_list,
        "opened": share.have_opened,
        "withdrawn": hasattr(share, "withdrawal"),
    }


def _managed_or_404(request, share_id):
    school = _somebody_here(request)
    share = shares.managed_share(request.user, school, share_id)
    if share is None:
        raise Http404("No such share.")
    return school, share


def _share_out(share, user) -> ShareOut:
    prefetch_related_objects([share], "files", "recipients__openings", "reminders")
    files = {f.pk: f for f in share.files.all()}
    opened_by, not_opened_by, openers = [], [], {pk: set() for pk in files}
    for person in share.recipients.all():
        openings = list(person.openings.all())
        for opening in openings:
            openers[opening.file_id].add(person.pk)
        (opened_by if openings else not_opened_by).append(
            RecipientOut(
                name=person.name,
                about=person.about,
                openings=[OpeningOut(file=files[o.file_id].name, at=_when(o.opened_at)) for o in openings],
            )
        )
    states = _email_states(share)
    withdrawal = getattr(share, "withdrawal", None)
    return ShareOut(
        **_line(share, user),
        message=share.message,
        files=[
            SentFileOut(name=f.name, file_type=f.file_type, bytes=f.bytes, opened=len(openers[f.pk]))
            for f in files.values()
        ],
        opened_by=opened_by,
        not_opened_by=not_opened_by,
        by_email=share.by_email,
        emails_sent=states.count(EmailState.ACCEPTED),
        emails_waiting=states.count(EmailState.WAITING),
        reminders=[ReminderOut(by=r.reminded_by_name, at=_when(r.reminded_at), emails=r.emails) for r in share.reminders.all()],
        cannot_remind=shares.why_not_remind(share),
        withdrawal=WithdrawnOut(by=withdrawal.withdrawn_by_name, at=_when(withdrawal.withdrawn_at)) if withdrawal else None,
    )


def _email_states(share) -> list:
    return list(ShareEmail.objects.filter(recipient__share=share).values_list("state", flat=True))


@router.get("/sent/{int:share_id}/", response={200: ShareOut}, tags=["shared"])
def sent_share(request, share_id: int):
    _, share = _managed_or_404(request, share_id)
    return _share_out(share, request.user)


@router.post("/sent/{int:share_id}/remind/", response={200: MessageOut, 409: MessageOut}, tags=["shared"])
def remind(request, share_id: int):
    school, share = _managed_or_404(request, share_id)
    try:
        reminder = shares.remind_as(request.user, school, share)
    except (sending.ShareRefused, SwitchedOff) as exc:
        return 409, MessageOut(detail=str(exc))
    said = f"{_s(reminder.emails, 'reminder')} will go out by email."
    if reminder.without_email:
        said += f" {_s(reminder.without_email, 'person has', 'people have')} no email on Classnode."
    return 200, MessageOut(detail=said)


@router.post("/sent/{int:share_id}/withdraw/", response={200: ShareOut}, tags=["shared"])
def withdraw(request, share_id: int):
    school, share = _managed_or_404(request, share_id)
    shares.withdraw_as(request.user, school, share)
    _, share = _managed_or_404(request, share_id)
    return _share_out(share, request.user)


__all__ = ["router"]
