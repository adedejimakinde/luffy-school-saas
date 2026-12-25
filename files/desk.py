"""A file on its way to being used: sent up, checked, and waiting for the thing it is for.

A file is uploaded as soon as it is chosen, one to a request, while the person is still
typing the rest. It belongs to nobody but them until something takes it (a share, a post,
a pupil's work): only they can ask about it, use it or take it back, and nobody can open
it, because every route that sends one starts from the row that took it.

`Desk` is that, for one kind of file. `fileshare.uploads` is one and `homework.uploads` has
two.

**The size is refused before the body is read.** The file is the whole body of the
request, so its size is the `Content-Length`. The reading stops at the limit too, for a
sender whose header does not tell the truth.
"""

import re
import tempfile
import unicodedata
from dataclasses import dataclass
from datetime import timedelta
from typing import Callable

from django.core.files import File
from django.db import transaction
from django.utils import timezone

from . import service, shared
from .kinds import profile_for
from .models import State

_CHUNK = 64 * 1024
#: An upload nothing took is removed after this.
KEEP_UNUSED_FOR = timedelta(hours=24)

CUT_SHORT = "That file did not arrive whole. Check your connection and try again."


class UploadTooBig(service.UploadRefused):
    pass


class NotUsable(Exception):
    """Those files cannot be taken. The sentence is for the person who chose them."""


@dataclass
class Desk:
    kind: str
    #: `placed(keys)`: which of these keys something has already taken.
    placed: Callable
    #: Files one person may have waiting.
    max_waiting: int
    #: Files one thing may take.
    max_files: int
    too_big: str
    empty: str
    too_many: str
    wrong_number: str
    #: What the button is called, in "Wait a moment and ... again".
    again: str = "send"

    def _placed(self, keys) -> set:
        return set(self.placed(list(keys)))

    def waiting_for(self, user_id) -> list:
        """This person's uploads that nothing has taken yet."""
        mine = list(
            service.kept(self.kind).filter(uploaded_by_id=user_id, state__in=(State.PENDING, State.READY))
        )
        placed = self._placed(f.key for f in mine)
        return [f for f in mine if f.key not in placed]

    def find_mine(self, user_id, key):
        """One of this person's uploads that nothing has taken, or None."""
        stored = service.find(key)
        if stored is None or stored.kind != str(self.kind) or stored.uploaded_by_id != user_id:
            return None
        return None if self._placed([key]) else stored

    def receive(self, request, user):
        """Take the body of this request as one file. Returns the stored row, or raises `UploadRefused`."""
        limit = profile_for(self.kind).max_bytes
        try:
            declared = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            declared = 0
        if declared <= 0:
            raise service.UploadRefused(self.empty)
        # Everything that can refuse it without the file itself comes before the first read.
        if declared > limit:
            raise UploadTooBig(self.too_big)
        if len(self.waiting_for(user.pk)) >= self.max_waiting:
            raise service.UploadRefused(self.too_many)
        service.check_room(self.kind, declared)

        with tempfile.TemporaryFile() as body:
            got = 0
            while True:
                chunk = request.read(_CHUNK)
                if not chunk:
                    break
                got += len(chunk)
                if got > limit:
                    raise UploadTooBig(self.too_big)
                body.write(chunk)
            if got < declared:
                raise service.UploadRefused(CUT_SHORT)
            # Its size is asked of the disk, which has none of a small file until this.
            body.flush()
            body.seek(0)
            return service.accept(self.kind, File(body), by=user)

    def take(self, user_id, files, *, fewest=1) -> list:
        """`[(StoredFile, name)]`, locked, in the order given: only this person's own, ready
        and unused. Raises `NotUsable`. Inside the caller's transaction."""
        if not fewest <= len(files) <= self.max_files:
            raise NotUsable(self.wrong_number)
        keys = [key for key, _ in files]
        if len(set(keys)) != len(keys):
            raise NotUsable("The same file is in the list twice.")
        rows = {
            row.key: row
            for row in service.kept(self.kind).select_for_update().filter(key__in=keys, uploaded_by_id=user_id)
        }
        taken = self._placed(keys)
        chosen = []
        for key, name in files:
            row = rows.get(key)
            if row is None or key in taken:
                raise NotUsable("One of those files is not here any more. Remove it and add it again.")
            if row.state == State.PENDING:
                raise NotUsable(f"A file is still being checked. Wait a moment and {self.again} again.")
            if row.state != State.READY:
                raise NotUsable(row.error or f"One of those files could not be used. Remove it and {self.again} again.")
            chosen.append((row, name))
        return chosen

    def sweep_unused(self, now=None) -> int:
        """Remove uploads nothing took within a day. Returns how many."""
        now = now or timezone.now()
        removed = 0
        old = service.kept(self.kind).filter(state=State.READY, created_at__lte=now - KEEP_UNUSED_FOR)
        for pk in list(old.values_list("pk", flat=True)):
            with transaction.atomic():
                # Locked, as `take` locks it: a file being used this moment is not removed.
                stored = service.kept(self.kind).select_for_update().filter(pk=pk).first()
                if stored is None or self._placed([stored.key]):
                    continue
                service.discard(stored)
                removed += 1
        return removed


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


def one_name_each(chosen) -> list:
    """`[(name, type)]` files are saved under, with a number on a repeat: "Form (2).pdf"."""
    names, used = [], set()
    for row, name in chosen:
        kind = shared.type_of(row)
        safe = safe_name(name, kind)
        stem, n = safe[: -len(kind) - 1], 2
        while safe.lower() in used:
            safe, n = f"{stem} ({n}).{kind}", n + 1
        used.add(safe.lower())
        names.append((safe, kind))
    return names


def state_of(stored) -> dict:
    """What a form shows about one upload."""
    ready = stored.state == State.READY
    return {
        "key": stored.key,
        "state": {State.PENDING: "checking", State.READY: "ready"}.get(stored.state, "refused"),
        "file_type": shared.type_of(stored) if ready else "",
        "bytes": stored.bytes if ready else stored.incoming_bytes,
        "problem": stored.error if stored.state == State.FAILED else "",
    }


__all__ = [
    "Desk",
    "KEEP_UNUSED_FOR",
    "NotUsable",
    "UploadTooBig",
    "one_name_each",
    "safe_name",
    "state_of",
]
