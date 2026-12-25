"""Dates and files as both pages read them."""

from typing import List, Optional

from django.utils import timezone
from ninja import Schema

from files import service
from files import shared as shared_files
from files.models import State
from files.views import PRIVATE, send
from typography import keep_together


class MessageOut(Schema):
    detail: str


class FileOut(Schema):
    name: str
    file_type: str
    bytes: int
    #: Empty once the bytes have been removed (`homework.retention`): the page says so.
    url: str


class UploadOut(Schema):
    key: str
    state: str
    file_type: str
    bytes: int
    problem: str = ""


class FileIn(Schema):
    key: str
    name: str = ""


class DueOut(Schema):
    #: "Fri 15 Jan 2027, 16:00", in the school's own time.
    said: str
    #: "2027-01-15T16:00", for the field that moves it.
    field: str
    passed: bool


def when(moment) -> str:
    return keep_together(timezone.localtime(moment).strftime("%-d %b %Y, %H:%M"))


def due_out(moment, now) -> Optional[DueOut]:
    if moment is None:
        return None
    local = timezone.localtime(moment)
    return DueOut(
        said=keep_together(local.strftime("%a %-d %b %Y, %H:%M")), field=local.strftime("%Y-%m-%dT%H:%M"),
        passed=now > moment,
    )


def files_out(rows, base) -> List[FileOut]:
    """`rows` are `PostFile`s or `SubmissionFile`s; `base` is the route that sends one."""
    rows = list(rows)
    there = service.find_many([row.file_key for row in rows])
    return [
        FileOut(
            name=row.name, file_type=row.file_type, bytes=row.bytes,
            url=f"{base}{row.file_key}/" if row.file_key in there else "",
        )
        for row in rows
    ]


def send_file(row):
    """The bytes of a `PostFile` or `SubmissionFile` its reader has been shown to have, or None.

    Always as an attachment. A page draws a picture with it all the same, and nothing opens
    as a page of its own on the school's address.
    """
    stored = service.find(row.file_key)
    if stored is None or stored.state != State.READY:
        return None
    return send(
        stored, shared_files.VARIANTS[row.file_type], cache_control=PRIVATE, download_name=row.name, attachment=True
    )


__all__ = ["DueOut", "FileIn", "FileOut", "MessageOut", "UploadOut", "due_out", "files_out", "send_file", "when"]
