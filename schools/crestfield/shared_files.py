"""Crestfield's two shared files (`docs/file-share.md`), sent as its staff would send them.

Through the upload service and `fileshare.sending.send_as()`, so each is a
real share: its file checked, its list worked out from the roll, its openings recorded.
Nothing is emailed, because the demo school sends nothing (`schools.quiet`).

- The principal to **all staff**, a circular. Some of them have opened it; the demo's own
  teacher has not, so theirs shows New.
- The demo's teacher to **the parents of JSS 2A**, whom they teach Mathematics. The demo's
  parent has not opened it, so it shows New on a phone, and the teacher sees who has not.
"""

import io
from html import escape

from django.test.utils import override_settings

from fileshare import sending, shares
from fileshare.models import Audience
from files import service
from files.kinds import Kind

CIRCULAR = {
    "title": "Resumption and staff meeting, second term",
    "message": "Please read this before we close. The meeting is at 9:00 am in the staff room.",
    "name": "Second term staff circular.pdf",
    "heading": "Staff circular: second term",
    "lines": (
        "Staff resume two days before pupils and students, at 8:00 am.",
        "The staff meeting is at 9:00 am on the first day, in the staff room.",
        "Bring your scheme of work for the second term to the meeting.",
        "First term marking sheets still open should be submitted before we close.",
        "The duty list for the first two weeks is on the staff room board.",
    ),
}
PRACTICE = {
    "title": "Mathematics holiday practice, JSS 2A",
    "message": "Ten questions for the holiday. Please let your child try them without a calculator first.",
    "name": "JSS 2 Mathematics holiday practice.pdf",
    "heading": "JSS 2 Mathematics: holiday practice",
    "lines": (
        "1. Write 0.00045 in standard form.",
        "2. Find the LCM of 12, 18 and 30.",
        "3. Simplify 3x + 7 + 5x + 2.",
        "4. Solve 4y + 5 = 29.",
        "5. A trader buys a bag for 8,000 naira and sells it for 9,200 naira. Find the profit per cent.",
        "6. Find the area of a triangle with base 14 cm and height 9 cm.",
        "7. Share 6,000 naira in the ratio 2 : 3.",
        "8. Factorise 6a + 15b.",
        "9. Two angles of a triangle are 48 and 67 degrees. Find the third.",
        "10. The mean of five numbers is 12. Four of them are 9, 10, 14 and 15. Find the fifth.",
    ),
}
PRACTICE_CLASS = "JSS 2A"
#: The staff who have opened the circular, by their key in `people.py`.
OPENED_BY = ("vp", "bursar", "t02", "t03", "t05", "t07", "t09")
#: One parent in this many has not opened the practice.
ONE_IN = 3


def _pdf(given):
    from weasyprint import HTML

    lines = "".join(f"<p>{escape(line)}</p>" for line in given["lines"])
    return HTML(string=(
        "<style>@page{size:A4;margin:22mm}body{font:12pt sans-serif}h1{font-size:16pt}p{margin:0 0 5mm}</style>"
        f"<p>Crestfield College, Abeokuta (Demo)</p><h1>{escape(given['heading'])}</h1>{lines}"
    )).write_pdf()


def _send(sender, school, given, **to):
    from django.core.files.base import ContentFile

    # In this process, as the website's photos are: `crestfield reset` needs no media worker.
    with override_settings(FILES_PROCESS_INLINE=True):
        stored = service.accept(Kind.SHARED_FILE, ContentFile(_pdf(given)), by=sender)
    return sending.send_as(
        sender, school, title=given["title"], message=given["message"],
        files=[(stored.key, given["name"])], **to,
    ).share


def _open(share, who):
    file = share.files.get()
    for recipient in share.recipients.order_by("id"):
        if who(recipient):
            shares.record_opening(file, recipient)


def send(school, staff, groups, parent_id):
    """Both shares. `staff` is memberships by key, `parent_id` the demo parent's login."""
    circular = _send(staff["principal"].user, school, CIRCULAR, audience=Audience.ALL_STAFF)
    readers = {staff[key].user_id for key in OPENED_BY}
    _open(circular, lambda r: r.user_id in readers)

    practice = _send(
        staff["teacher"].user, school, PRACTICE, audience=Audience.PARENTS, classes=[groups[PRACTICE_CLASS].pk]
    )
    others = [r.pk for r in practice.recipients.order_by("id") if r.user_id != parent_id]
    readers = {pk for at, pk in enumerate(others) if at % ONE_IN != ONE_IN - 1}
    _open(practice, lambda r: r.pk in readers)
    return circular, practice
