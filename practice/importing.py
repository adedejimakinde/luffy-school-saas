"""Practice questions from a CSV file: every row checked, and all saved or none.

The columns are the model's, by name, in any order, with a header row:
`subject, topic, stem, option_a, option_b, option_c, option_d, answer, explanation,
reviewer, reviewed_on, status`. `subject` is the page's slug (`biology`) or its name
(`Biology`); `answer` is A to D; `reviewed_on` is `2026-12-02` or `02/12/2026`; a blank
`status` is draft. A row the same as a question already there (same subject and stem)
is skipped and counted, so a file can be imported twice without doubling the bank.

**Pictures** (`practice.pictures`). The file may also have the columns `stem_image,
stem_image_alt, option_a_image, option_a_image_alt` and so on to D, in any order beside
the others; a file without them imports exactly as before. Each `_image` column is
blank or names a file in the zip uploaded with the CSV, by its file name alone; each
picture needs its `_alt`, what it shows for a candidate who cannot see it. An option with
a picture may have no words, and every option has words, a picture, or both.

**Nothing is saved until everything is checked**: every row, every picture a row names,
and every file in the zip. One problem anywhere saves nothing, and the page lists each
by row (or by file, for a file in the zip no row reaches). Then the pictures the new rows
name are handed to the upload service, once each however many rows name them, and the
rows saved, in one transaction.
"""

import csv
import hashlib
import io
from dataclasses import dataclass, field
from datetime import datetime

from django.core.exceptions import ValidationError
from django.db import transaction

from . import pictures as pics
from .models import IMAGE_FIELDS, LETTERS, PracticeQuestion
from .subjects import SUBJECTS

COLUMNS = (
    "subject", "topic", "stem", "option_a", "option_b", "option_c", "option_d", "answer", "explanation",
    "reviewer", "reviewed_on", "status",
)
REQUIRED = COLUMNS[:9]
OPTIONS = COLUMNS[3:7]
#: The picture columns, each with its description beside it. All optional.
PICTURE_COLUMNS = tuple(c for name in IMAGE_FIELDS for c in (name, f"{name}_alt"))
#: A file bigger than this is refused before it is read.
MAX_BYTES = 2 * 1024 * 1024

_SUBJECT = {**{s.slug: s.slug for s in SUBJECTS}, **{s.name.lower(): s.slug for s in SUBJECTS}}
_STATUS = {choice.value: choice.value for choice in PracticeQuestion.Status} | {
    choice.label.lower(): choice.value for choice in PracticeQuestion.Status
}


@dataclass
class Outcome:
    created: int = 0
    skipped: int = 0
    #: How many pictures were kept: each file once, however many rows name it.
    pictures: int = 0
    errors: list = field(default_factory=list)


def _date(text):
    for pattern in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            continue
    raise ValueError


def _stem_key(subject, stem):
    return subject, " ".join(stem.split()).lower()


def read(upload):
    """The file's text, or a ValueError that says why not."""
    raw = upload.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("The file is bigger than 2 MB. Split it into smaller files.")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("Save the file as CSV UTF-8 and try again.") from None


def _placeholder(name):
    """A stand-in key for a picture until it is kept: the same for the same file name."""
    return hashlib.sha256(name.casefold().encode()).hexdigest()[:32]


def _picture_problems(row, pictures):
    """Each problem with the pictures one row names, and `{field: file name}` of those it names."""
    problems, named = [], {}
    for name in IMAGE_FIELDS:
        value, alt = row.get(name, ""), row.get(f"{name}_alt", "")
        if not value:
            if alt:
                problems.append(f"{name}_alt is filled but {name} names no picture")
            continue
        wrong = pics.name_problem(value)
        if wrong:
            problems.append(f"{name} {value!r} {wrong}")
        elif not pics.type_of(value):
            problems.append(f"{name} {value!r} is not {pics.TYPE_WORDS}")
        elif pictures is None:
            problems.append(f"{name} names {value!r}, but no zip of pictures was uploaded with the file")
        elif pictures.problem(value):
            problems.append(f"{name} {value!r} {pictures.problem(value)}")
        elif pictures.get(value) is None:
            problems.append(f"{name} {value!r} is not in the zip")
        else:
            named[name] = value
        if not alt:
            problems.append(f"{name}_alt is blank: describe the picture for a candidate who cannot see it")
    return problems, named


def import_csv(text, pictures=None, by=None):
    """Check every row, then save them all, or save nothing and say what is wrong where.

    `pictures` is the zip beside the file, read (`practice.pictures.read_zip`), or None
    when there is none; `by` is who imported it, kept on each picture as its uploader.
    """
    outcome = Outcome()
    reader = csv.DictReader(io.StringIO(text))
    headers = [h.strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED if c not in headers]
    if missing:
        outcome.errors.append(f"The header row is missing: {', '.join(missing)}.")
        return outcome
    reader.fieldnames = headers
    existing = {_stem_key(s, t) for s, t in PracticeQuestion.objects.values_list("subject", "stem")}
    seen = set()
    reached = set()
    ready = []
    for number, row in enumerate(reader, start=2):
        row = {k: (v or "").strip() for k, v in row.items() if k}
        if not any(row.values()):
            continue
        reached.update(row[name].casefold() for name in IMAGE_FIELDS if row.get(name))
        problems = []
        subject = _SUBJECT.get(row.get("subject", "").lower())
        if not subject:
            problems.append(f"subject {row.get('subject')!r} is not one of the practice subjects")
        answer = row.get("answer", "").upper()
        if answer not in LETTERS:
            problems.append("answer must be A, B, C or D")
        status = _STATUS.get((row.get("status") or "draft").lower())
        if not status:
            problems.append("status must be draft, live or retired")
        reviewed_on = None
        if row.get("reviewed_on"):
            try:
                reviewed_on = _date(row["reviewed_on"])
            except ValueError:
                problems.append("reviewed_on must be a date such as 2026-12-02 or 02/12/2026")
        picture_problems, named = _picture_problems(row, pictures)
        for column in REQUIRED:
            if column in ("subject", "answer") or row.get(column):
                continue
            if column in OPTIONS:
                if not row.get(f"{column}_image"):
                    problems.append(f"{column} is blank: give the option words, a picture, or both")
            else:
                problems.append(f"{column} is blank")
        problems += picture_problems
        if not problems:
            question = PracticeQuestion(
                subject=subject, topic=row["topic"], stem=row["stem"], option_a=row["option_a"],
                option_b=row["option_b"], option_c=row["option_c"], option_d=row["option_d"], answer=answer,
                explanation=row["explanation"], reviewer=row.get("reviewer", ""), reviewed_on=reviewed_on, status=status,
                **{name: _placeholder(value) for name, value in named.items()},
                **{f"{name}_alt": row.get(f"{name}_alt", "") for name in named},
            )
            try:
                question.full_clean()
            except ValidationError as exc:
                problems += [f"{name}: {' '.join(messages)}" for name, messages in exc.message_dict.items()]
        if problems:
            outcome.errors.append(f"Row {number}: {'; '.join(problems)}.")
            continue
        key = _stem_key(subject, row["stem"])
        if key in existing or key in seen:
            outcome.skipped += 1
            continue
        seen.add(key)
        ready.append((question, named))
    if pictures is not None:
        # A file in the zip that is not a picture is refused whether or not a row names it;
        # the rows that name one have said so above, with their row.
        outcome.errors += pictures.errors
        outcome.errors += [
            f"In the zip, {name!r} {problem}." for key, (name, problem) in sorted(pictures.problems.items()) if key not in reached
        ]
    if outcome.errors:
        return outcome
    try:
        with transaction.atomic():
            kept = {}
            for question, named in ready:
                for name, value in named.items():
                    wanted = value.casefold()
                    if wanted not in kept:
                        kept[wanted] = pics.store(pictures.get(value), by=by)
                    setattr(question, name, kept[wanted])
            PracticeQuestion.objects.bulk_create([q for q, _ in ready])
    except ValueError as exc:
        outcome.errors.append(f"Nothing was saved. A picture could not be kept: {exc}")
        return outcome
    outcome.created = len(ready)
    outcome.pictures = len(kept)
    return outcome

