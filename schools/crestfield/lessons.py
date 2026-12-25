"""Crestfield's note and two assignments (`docs/assignments.md`), as its staff and families would make them.

All from `cfc.teacher`, who teaches JSS 2A Mathematics, through `homework`'s own services, so
each upload is checked, each version is a row, and only returned marks are seen at home.

- **A note** on ratio and proportion, with a PDF.
- **Ratio word problems**, a typed answer, due yesterday with late work allowed. Five sent
  it in, one of them late. Three are marked and returned; the demo's parent's daughter is
  one, sent in by her mother. Two wait to be marked, so the teacher has something to do.
- **Exercise 7: simple equations**, photos of written work, due in five days. Three have
  sent a photo and the demo's parent's daughter has not, so `cfc.parent` has one Due.

The names are the roll's (`people.py`), in plain spelling.
"""

import io
from datetime import timedelta
from html import escape

from django.core.files.base import ContentFile
from django.test.utils import override_settings
from django.utils import timezone

from files import service
from files.kinds import Kind
from homework import marking, posting, work
from homework.models import Post, PostKind, SentBy

CLASS = "JSS 2A"
NOTE = {
    "title": "Notes: ratio and proportion",
    "text": (
        "Read this before the lesson on Thursday.\n\nA ratio compares two quantities of the same kind. "
        "To share an amount in a ratio, add the parts, divide the amount by the total, then multiply by each part."
    ),
    "name": "Ratio and proportion.pdf",
    "heading": "Ratio and proportion",
    "lines": (
        "A ratio compares two quantities of the same kind, in the same unit.",
        "2 : 3 and 4 : 6 are the same ratio, because both parts were multiplied by 2.",
        "Example: share 5,000 naira between Musa and Ngozi in the ratio 2 : 3.",
        "There are 2 + 3 = 5 parts, and one part is 5,000 / 5 = 1,000 naira.",
        "Musa gets 2,000 naira and Ngozi gets 3,000 naira.",
    ),
}
TYPED = {
    "title": "Ratio word problems",
    "text": (
        "1. Share 12,000 naira between two sisters in the ratio 1 : 3.\n"
        "2. A recipe uses 2 cups of rice for 5 people. How many cups for 20 people?\n\nShow how you got each answer."
    ),
}
PHOTOS = {
    "title": "Exercise 7: simple equations",
    "text": "Do questions 1 to 6 in your exercise book. Write clearly, then send a photo of each page.",
}
#: `(seat in the class, late, the answer, mark, comment)`. Seat 0 is the demo's parent's
#: daughter. No mark is still to be marked. A smaller class has as many as it has seats for.
ANSWERS = (
    (0, False, "1. 1 + 3 = 4 parts. 12,000 / 4 = 3,000. They get 3,000 and 9,000 naira.\n2. 20 / 5 = 4, so 4 x 2 = 8 cups.",
     10, "Very well set out. Keep showing the total parts first."),
    (1, True, "1. 3,000 naira and 9,000 naira.\n2. 10 cups.", None, ""),
    (2, False, "1. 12,000 / 3 = 4,000, so 4,000 and 8,000.\n2. 8 cups because 20 is 4 times 5.",
     5, "Question 2 is right. In question 1, add the parts before you divide."),
    (3, False, "1. 3,000 and 9,000 naira.\n2. 8 cups.", 7, "Both right. Show your working next time."),
    (4, False, "1. 4 parts, one part is 3,000 naira. 3,000 and 9,000.\n2. 2 x 4 = 8 cups.", None, ""),
)
#: Who has sent a photo of Exercise 7.
SENT_PHOTOS = (1, 2, 5)
PAGE = ("Exercise 7", "1.  x + 4 = 11", "     x = 7", "2.  3y = 24", "     y = 8", "3.  2p - 5 = 9", "     p = 7")


def _pdf():
    from weasyprint import HTML

    lines = "".join(f"<p>{escape(line)}</p>" for line in NOTE["lines"])
    return HTML(string=(
        "<style>@page{size:A4;margin:22mm}body{font:12pt sans-serif}h1{font-size:16pt}p{margin:0 0 5mm}</style>"
        f"<p>Crestfield College, Abeokuta (Demo)</p><h1>{NOTE['heading']}</h1>{lines}"
    )).write_pdf()


def _photo(turn):
    """A page of an exercise book, drawn, photographed a little askew."""
    from PIL import Image, ImageDraw, ImageFont

    page = Image.new("RGB", (900, 1200), "#fbfaf5")
    pen = ImageDraw.Draw(page)
    for y in range(140, 1200, 64):
        pen.line((0, y, 900, y), fill="#c7d3e6", width=2)
    pen.line((110, 0, 110, 1200), fill="#e3b7b7", width=3)
    for at, line in enumerate(PAGE):
        pen.text((140, 88 + at * 128), line, fill="#22356b", font=ImageFont.load_default(size=46))
    out = io.BytesIO()
    page.rotate(turn, expand=True, fillcolor="#8a7a66").save(out, "JPEG", quality=85)
    return out.getvalue()


def _up(kind, raw, by, name):
    # In this process, as the shared files are: `crestfield reset` needs no media worker.
    with override_settings(FILES_PROCESS_INLINE=True):
        return service.accept(kind, ContentFile(raw), by=by).key, name


def _typed(moment):
    return timezone.localtime(moment).strftime("%Y-%m-%dT%H:%M")


def add(school, teacher, group, subject, children, parent):
    """All three posts, and the work. `children` are the class's memberships in seat order."""
    now = timezone.now()
    to = {"class_group_id": group.pk, "subject_id": subject.pk}
    posting.post_as(
        teacher, school, kind=PostKind.NOTE, title=NOTE["title"], text=NOTE["text"],
        files=[_up(Kind.LESSON_FILE, _pdf(), teacher, NOTE["name"])], now=now - timedelta(days=7), **to,
    )
    evening = timezone.localtime(now).replace(hour=18, minute=0, second=0, microsecond=0)
    due = evening - timedelta(days=1)
    typed = posting.post_as(
        teacher, school, kind=PostKind.ASSIGNMENT, title=TYPED["title"], text=TYPED["text"], due=_typed(due),
        max_mark=10, answer_by="typed", late_allowed=True, now=due - timedelta(days=5), **to,
    )
    photos = posting.post_as(
        teacher, school, kind=PostKind.ASSIGNMENT, title=PHOTOS["title"], text=PHOTOS["text"],
        due=_typed(evening + timedelta(days=5)), max_mark=20, answer_by="upload", now=now - timedelta(days=2), **to,
    )

    typed = Post.objects.as_it_is().get(pk=typed.pk)
    for seat, late, answer, mark, comment in ANSWERS[:len(children)]:
        child = children[seat]
        who = (SentBy.PARENT, parent) if seat == 0 else (SentBy.PUPIL, child.user)
        made = work.submit(
            typed, child, submitted_by=who[0], by=who[1], by_name=who[1].full_name, text=answer,
            now=due + timedelta(hours=2) if late else due - timedelta(hours=20 - 4 * seat),
        )
        if mark is not None:
            marking.mark_as(teacher, school, typed.pk, child.pk, mark=mark, comment=comment, submission_id=made.pk)
    marking.return_as(teacher, school, typed.pk)

    photos = Post.objects.as_it_is().get(pk=photos.pk)
    for at, seat in enumerate(s for s in SENT_PHOTOS if s < len(children)):
        child = children[seat]
        photo = _up(Kind.SUBMISSION_FILE, _photo((-2, 1, 3)[at]), child.user, "Exercise 7.jpg")
        work.submit(
            photos, child, submitted_by=SentBy.PUPIL, by=child.user, by_name=child.user.full_name, files=[photo],
            now=now - timedelta(hours=20 - 3 * at),
        )


__all__ = ["ANSWERS", "CLASS", "NOTE", "PHOTOS", "SENT_PHOTOS", "TYPED", "add"]
