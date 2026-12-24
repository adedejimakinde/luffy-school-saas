"""When the photos of a pupil's work go: 30 days after it was returned. Run by the hourly
`check_storage`, in every school's schema.

**Work not yet marked and returned is never deleted.** "Returned" is the mark that counts
now: the latest mark, on the latest version. A pupil who sent a new version after a return,
or whose mark was changed and not returned again, keeps every photo until that is done, and
the 30 days start from there.

Only the stored files go, every version's together. Who sent what and when, the typed
answers, the marks and the comments stay for good.
"""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from files import service
from files.kinds import Kind
from files.models import State

from . import uploads
from .models import Post, SubmissionFile
from .work import hold, standing

KEEP_RETURNED_FOR = timedelta(days=30)


def sweep(now=None) -> dict:
    """Remove what has had its time. Returns counts. Safe to run as often as you like."""
    now = now or timezone.now()
    # A return 30 days old is of work older still, so nothing newer needs looking at.
    old = service.kept(Kind.SUBMISSION_FILE).filter(state=State.READY, created_at__lte=now - KEEP_RETURNED_FOR)
    pupils = set(
        SubmissionFile.objects.filter(file_key__in=list(old.values_list("key", flat=True)))
        .values_list("submission__post_id", "submission__student_membership_id")
    )
    returned = 0
    for post_id, student_id in sorted(pupils):
        returned += _files_of(post_id, student_id, now)
    unsent = uploads.WORK.sweep_unused(now) + uploads.LESSON.sweep_unused(now)
    return {"work_returned": returned, "work_unsent": unsent}


@transaction.atomic
def _files_of(post_id, student_id, now) -> int:
    # The lock sending and marking take, so new work arriving this moment is seen.
    hold(post_id, student_id)
    now_at = standing(Post.objects.get(pk=post_id), student_id)
    if not now_at.returned or now_at.mark.returned.at > now - KEEP_RETURNED_FOR:
        return 0
    keys = list(
        SubmissionFile.objects.filter(submission__post_id=post_id, submission__student_membership_id=student_id)
        .values_list("file_key", flat=True)
    )
    gone = 0
    for stored in service.find_many(keys).values():
        service.discard(stored)
        gone += 1
    return gone


__all__ = ["KEEP_RETURNED_FOR", "sweep"]
