"""Practice questions as a CSV file, to correct and send back through the update
(`docs/cbt-practice.md`, "Correcting questions in bulk").

The columns are the import's, with `current_stem` beside `subject` so each row finds its
question again (`practice.importing.check_update`). The answer is written as
`answer_in_bank`: an update never changes an answer and refuses an `answer` column, so
the file goes straight back. The `_image` columns are blank, because a CSV cannot carry a
picture and a blank cell changes nothing; the `_alt` columns are filled.

UTF-8 with a byte order mark, so a spreadsheet reads naira and other signs. A cell a
spreadsheet would run as a formula is written with a leading `'`, which the update takes
off (`importing.guard`, `importing.unguard`).
"""

import csv
import io

from .importing import COLUMNS as IMPORT_COLUMNS
from .importing import OPTIONS, PICTURE_COLUMNS, guard
from .models import IMAGE_FIELDS
from .subjects import BY_SLUG

COLUMNS = (
    "subject",
    "current_stem",
    *("answer_in_bank" if column == "answer" else column for column in IMPORT_COLUMNS[1:]),
    *PICTURE_COLUMNS,
)


def _row(question):
    values = {
        "subject": BY_SLUG[question.subject].name,
        "current_stem": question.stem,
        "topic": question.topic,
        "stem": question.stem,
        **{column: getattr(question, column) for column in OPTIONS},
        "answer_in_bank": question.answer,
        "explanation": question.explanation,
        "reviewer": question.reviewer,
        "reviewed_on": question.reviewed_on.isoformat() if question.reviewed_on else "",
        "status": question.status,
    }
    for name in IMAGE_FIELDS:
        values[name] = ""
        values[f"{name}_alt"] = getattr(question, f"{name}_alt") if getattr(question, name) else ""
    return [guard(values[column]) for column in COLUMNS]


def as_csv(questions):
    """`questions` as the file's bytes, by subject and then in the order they were added."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(COLUMNS)
    writer.writerows(_row(question) for question in questions.order_by("subject", "pk"))
    return out.getvalue().encode("utf-8-sig")
