"""A file on its way to being shared: sent up, checked, and waiting for its share.

A file is uploaded as soon as it is chosen, one to a request, while the sender is
still typing the title. It belongs to nobody but them until a share takes it: only
they can ask about it, send it or take it back, and nobody can open it, because the
one route that sends a shared file starts from a `ShareFile` row and there is none.

**The size is refused before the body is read.** The file is the whole body of the
request, so its size is the `Content-Length`. The reading stops at the limit too, for
a sender whose header does not tell the truth.
"""

import re
import tempfile
import unicodedata

from django.core.files import File

from files import service, shared
from files.kinds import Kind, profile_for
from files.models import State

from .models import ShareFile

#: Files one person may have waiting to be sent: two shares' worth.
MAX_WAITING = 10
_CHUNK = 64 * 1024

TOO_BIG = "That file is bigger than 20 MB. Save it smaller, or split it, and try again."
EMPTY = "Choose a file to share. An empty file cannot be shared."
CUT_SHORT = "That file did not arrive whole. Check your connection and try again."
TOO_MANY = "You have 10 files waiting to be sent. Send them or remove some first."


class UploadTooBig(service.UploadRefused):
    pass


def _placed(keys) -> set:
    return set(ShareFile.objects.filter(file_key__in=keys).values_list("file_key", flat=True))


def waiting_for(user_id):
    """This person's uploads that no share has taken yet."""
    mine = list(
        service.kept(Kind.SHARED_FILE).filter(uploaded_by_id=user_id, state__in=(State.PENDING, State.READY))
    )
    placed = _placed([f.key for f in mine])
    return [f for f in mine if f.key not in placed]


def find_mine(user_id, key):
    """One of this person's uploads that no share has taken, or None."""
    stored = service.find(key)
    if stored is None or stored.kind != Kind.SHARED_FILE or stored.uploaded_by_id != user_id:
        return None
    return None if _placed([key]) else stored


def receive(request, user):
    """Take the body of this request as one file. Returns the stored row, or raises `UploadRefused`."""
    limit = profile_for(Kind.SHARED_FILE).max_bytes
    try:
        declared = int(request.META.get("CONTENT_LENGTH") or 0)
    except ValueError:
        declared = 0
    if declared <= 0:
        raise service.UploadRefused(EMPTY)
    # Everything that can refuse it without the file itself comes before the first read.
    if declared > limit:
        raise UploadTooBig(TOO_BIG)
    if len(waiting_for(user.pk)) >= MAX_WAITING:
        raise service.UploadRefused(TOO_MANY)
    service.check_room(Kind.SHARED_FILE, declared)

    with tempfile.TemporaryFile() as body:
        got = 0
        while True:
            chunk = request.read(_CHUNK)
            if not chunk:
                break
            got += len(chunk)
            if got > limit:
                raise UploadTooBig(TOO_BIG)
            body.write(chunk)
        if got < declared:
            raise service.UploadRefused(CUT_SHORT)
        # Its size is asked of the disk, which has none of a small file until this.
        body.flush()
        body.seek(0)
        return service.accept(Kind.SHARED_FILE, File(body), by=user)


# -- the name it is saved under ---------------------------------------------------

_ENDING = re.compile(r"\.[A-Za-z0-9]{1,5}$")


def safe_name(name: str, file_type: str) -> str:
    """The sender's name for a file, made safe to save, with the ending of what it is.

    No path, no quote and no invisible character: one that reverses the text after it
    makes "exe.fdp" read as a PDF. The ending is the type found in the bytes, so
    "timetable.pdf.html" cannot be what a parent's phone is given.
    """
    name = unicodedata.normalize("NFC", name or "")
    name = re.split(r"[/\\]", name)[-1]
    name = "".join(c if unicodedata.category(c)[0] != "C" else " " for c in name)
    name = re.sub(r"""["'<>:|?*;%`]""", " ", name)
    name = _ENDING.sub("", re.sub(r"\s+", " ", name).strip())
    name = name.strip(" .")[:110].strip(" .") or "File"
    return f"{name}.{file_type}"


def state_of(stored) -> dict:
    """What the send form shows about one upload."""
    ready = stored.state == State.READY
    return {
        "key": stored.key,
        "state": {State.PENDING: "checking", State.READY: "ready"}.get(stored.state, "refused"),
        "file_type": shared.type_of(stored) if ready else "",
        "bytes": stored.bytes if ready else stored.incoming_bytes,
        "problem": stored.error if stored.state == State.FAILED else "",
    }


__all__ = [
    "MAX_WAITING",
    "TOO_BIG",
    "UploadTooBig",
    "find_mine",
    "receive",
    "safe_name",
    "state_of",
    "waiting_for",
]
