"""Practice questions from a CSV file: every row checked, and all saved or none.

The columns are the model's, by name, in any order, with a header row:
`subject, topic, stem, option_a, option_b, option_c, option_d, answer, explanation,
reviewer, reviewed_on, status`. `subject` is the page's slug (`biology`) or its name
(`Biology`); `answer` is A to D; `reviewed_on` is `2026-12-02` or `02/12/2026`; a blank
`status` is draft. A row the same as a question already there (same subject and stem)
is skipped and counted, so a file can be imported twice without doubling the bank.
"""

import csv
import io
from dataclasses import dataclass, field
from datetime import datetime

from django.core.exceptions import ValidationError
from django.db import transaction

from .models import LETTERS, PracticeQuestion
from .subjects import SUBJECTS

COLUMNS = (
    "subject", "topic", "stem", "option_a", "option_b", "option_c", "option_d", "answer", "explanation",
    "reviewer", "reviewed_on", "status",
)
REQUIRED = COLUMNS[:9]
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


def import_csv(text):
    """Check every row, then save them all, or save nothing and say what is wrong where."""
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
    ready = []
    for number, row in enumerate(reader, start=2):
        row = {k: (v or "").strip() for k, v in row.items() if k}
        if not any(row.values()):
            continue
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
        for column in REQUIRED:
            if column not in ("subject", "answer") and not row.get(column):
                problems.append(f"{column} is blank")
        if not problems:
            question = PracticeQuestion(
                subject=subject, topic=row["topic"], stem=row["stem"], option_a=row["option_a"],
                option_b=row["option_b"], option_c=row["option_c"], option_d=row["option_d"], answer=answer,
                explanation=row["explanation"], reviewer=row.get("reviewer", ""), reviewed_on=reviewed_on, status=status,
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
        ready.append(question)
    if outcome.errors:
        return outcome
    with transaction.atomic():
        PracticeQuestion.objects.bulk_create(ready)
    outcome.created = len(ready)
    return outcome
