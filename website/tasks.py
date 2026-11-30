"""The IndexNow ping, off the request (`website.indexnow`)."""

from celery import shared_task

from . import indexnow


@shared_task
def ping_indexnow(urls):
    """Send `urls` to IndexNow. Safe to run twice: it says the same thing again."""
    return indexnow.submit(urls)
