"""A file on its way to being shared: `files.desk`, for `Kind.SHARED_FILE`.

It belongs to nobody but the sender until a share takes it, and nobody can open it,
because the one route that sends a shared file starts from a `ShareFile` row and there
is none.
"""

from files.desk import Desk, UploadTooBig, safe_name, state_of
from files.kinds import Kind

from .models import ShareFile

#: Files one person may have waiting to be sent: two shares' worth.
MAX_WAITING = 10
#: Files one share may have.
MAX_FILES = 5

TOO_BIG = "That file is bigger than 20 MB. Save it smaller, or split it, and try again."
EMPTY = "Choose a file to share. An empty file cannot be shared."
TOO_MANY = "You have 10 files waiting to be sent. Send them or remove some first."


def _placed(keys):
    return ShareFile.objects.filter(file_key__in=keys).values_list("file_key", flat=True)


DESK = Desk(
    kind=Kind.SHARED_FILE,
    placed=_placed,
    max_waiting=MAX_WAITING,
    max_files=MAX_FILES,
    too_big=TOO_BIG,
    empty=EMPTY,
    too_many=TOO_MANY,
    wrong_number=f"A share has one to {MAX_FILES} files.",
)

waiting_for = DESK.waiting_for
find_mine = DESK.find_mine
receive = DESK.receive

__all__ = [
    "DESK",
    "MAX_FILES",
    "MAX_WAITING",
    "TOO_BIG",
    "UploadTooBig",
    "find_mine",
    "receive",
    "safe_name",
    "state_of",
    "waiting_for",
]
