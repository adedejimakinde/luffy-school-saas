"""When a shared file's bytes go: 30 days after it is withdrawn, or a day after it was
uploaded and never sent. Run by the hourly `check_storage`, in every school's schema.

Only the stored file goes. The share, its list and who opened it are never deleted.
"""

from datetime import timedelta

from django.utils import timezone

from files import service

from . import uploads
from .models import ShareFile

KEEP_WITHDRAWN_FOR = timedelta(days=30)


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

    return {"shares_withdrawn": withdrawn, "shares_unsent": uploads.DESK.sweep_unused(now)}


__all__ = ["KEEP_WITHDRAWN_FOR", "sweep"]
