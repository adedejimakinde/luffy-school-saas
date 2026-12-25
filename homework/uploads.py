"""The two desks a file waits at here: a teacher's, for a post, and a pupil's work. `files.desk`."""

from files.desk import Desk
from files.kinds import Kind

from .models import PostFile, SubmissionFile

MAX_FILES = 5
#: The principal is told from here on, on `/assignments/` and on Home.
NEARLY_FULL = 0.8


def _on_a_post(keys):
    return PostFile.objects.filter(file_key__in=keys).values_list("file_key", flat=True)


def _in_work(keys):
    return SubmissionFile.objects.filter(file_key__in=keys).values_list("file_key", flat=True)


LESSON = Desk(
    kind=Kind.LESSON_FILE,
    placed=_on_a_post,
    max_waiting=10,
    max_files=MAX_FILES,
    too_big="That file is bigger than 20 MB. Save it smaller, or split it, and try again.",
    empty="Choose a file. An empty file cannot be posted.",
    too_many="You have 10 files waiting to be posted. Post them or remove some first.",
    wrong_number=f"A post has at most {MAX_FILES} files.",
    again="post",
)

WORK = Desk(
    kind=Kind.SUBMISSION_FILE,
    placed=_in_work,
    # A parent with two children may have two lots of work open.
    max_waiting=10,
    max_files=MAX_FILES,
    too_big="That file is bigger than 20 MB. Take the photo again, or send a smaller PDF.",
    empty="Choose a photo or a PDF. An empty file cannot be sent.",
    too_many="You have 10 photos waiting to be submitted. Submit them or remove some first.",
    wrong_number=f"Send one to {MAX_FILES} photos or PDFs.",
    again="submit",
)


def nearly_full(used: int, quota: int) -> bool:
    """Whether the space for pupils' work has reached the point the principal is told at."""
    return bool(quota) and used >= NEARLY_FULL * quota


__all__ = ["LESSON", "MAX_FILES", "NEARLY_FULL", "WORK", "nearly_full"]
