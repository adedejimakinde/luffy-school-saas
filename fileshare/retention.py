"""When a shared file's bytes go: 30 days after it is withdrawn, or a day after it was
uploaded and never sent. Run by the hourly `check_storage`, in every school's schema.

Only the stored file goes. The share, its list and who opened it are never deleted.
"""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from files import service
from files.kinds import Kind
from files.models import State

from .models import ShareFile

KEEP_WITHDRAWN_FOR = timedelta(days=30)
KEEP_UNSENT_FOR = timedelta(hours=24)


def sweep(now=None) -> dict:
    """Remove what has had its time. Returns counts. Safe to run as often as you like."""
    now = now or timezone.now()
    withdrawn = 0
    keys = ShareFile.objects.filter(
        share__withdrawal__withdrawn_at__lte=now - KEEP_WITHDRAWN_FOR
    ).values_list("file_key", flat=True)
    for stored in service.find_many(list(keys)).values():
        service.discard(stored)
        withdrawn += 1

    unsent = 0
    old = service.kept(Kind.SHARED_FILE).filter(state=State.READY, created_at__lte=now - KEEP_UNSENT_FOR)
    for pk in list(old.values_list("pk", flat=True)):
        with transaction.atomic():
            # Locked, as `sending` locks it: a file being sent this moment is not removed.
            stored = service.kept(Kind.SHARED_FILE).select_for_update().filter(pk=pk).first()
            if stored is None or ShareFile.objects.filter(file_key=stored.key).exists():
                continue
            service.discard(stored)
            unsent += 1
    return {"shares_withdrawn": withdrawn, "shares_unsent": unsent}


__all__ = ["KEEP_UNSENT_FOR", "KEEP_WITHDRAWN_FOR", "sweep"]
