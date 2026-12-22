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

**Updating questions** (`check_update()`, `save_update()`). The other thing a file can do:
change questions already in the bank. It needs `subject`, `current_stem` and any of `stem`,
`option_a` to `option_d`, `explanation`, `topic` and the picture columns; a row is matched
by its subject and exact current stem, leading and trailing spaces aside. Only the columns
filled in are changed and a blank cell changes nothing. **The answer is never changed**: a
file with an `answer` column is refused whole. The export (`practice.exporting`) writes the
answer as `answer_in_bank`, which changes nothing and must still agree with the bank. Other
columns are ignored. The pictures are checked exactly as above.

**Two halves, one check.** `check()` reads the file and runs every check above, and says
what it found: each problem by row and column, with the reason and how to fix it
(`Problem`), the rows ready to save, the rows skipped, and a look at the first rows.
`save()` saves what `check()` made ready, in one transaction. `import_csv()` is the two
together, and the staged import in the admin (`practice.staging`) calls the same two:
there is no second set of checks anywhere.
"""

import copy
import csv
import hashlib
import io
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime

from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone

from . import pictures as pics
from .models import IMAGE_FIELDS, LETTERS, MAX_IMAGE_ALT, PracticeQuestion
from .subjects import BY_SLUG, SUBJECTS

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
#: How many of the file's first rows the preview shows with their pictures.
PEEK_ROWS = 20
#: The columns whose text a candidate reads, which may hold maths (`docs/maths.md`).
MATHS_COLUMNS = ("stem", *OPTIONS, "explanation")
_DELIMITER = re.compile(r"\\[()\[\]]")
#: A cell a spreadsheet would run as a formula, and one that was guarded against that.
_FORMULA = re.compile(r"^'*[=+\-@\t\r]")
_GUARDED = re.compile(r"^'(?='*[=+\-@\t\r])")

_SUBJECT = {**{s.slug: s.slug for s in SUBJECTS}, **{s.name.lower(): s.slug for s in SUBJECTS}}
_STATUS = {choice.value: choice.value for choice in PracticeQuestion.Status} | {
    choice.label.lower(): choice.value for choice in PracticeQuestion.Status
}
_SUBJECT_NAMES = ", ".join(s.name for s in SUBJECTS)
_ZIP_FIX = "Correct the zip and add it again."
#: How to fix what the model's own checks refuse, by the field they name.
_CLEAN_FIXES = {
    "reviewer": "Write the name of the person who reviewed it, or make the row a draft.",
    "reviewed_on": "Write the date it was reviewed, or make the row a draft.",
    "option_d": "Make the four options different: in their words, their pictures, or both.",
}


@dataclass
class Problem:
    """One thing wrong: where (a row and a column, or the file as a whole), why, and how to fix it.

    `reason` is said after the column: `Row 24, stem_image_alt: 218 characters, the limit
    is 200`. A problem of a whole file has no row, and its reason is a whole sentence.
    """

    reason: str
    row: int | None = None
    column: str = ""
    fix: str = ""
    #: What joins the column to the reason in `import_csv()`'s own line for the row.
    joiner: str = " "

    @property
    def text(self):
        if self.row is None:
            return self.reason
        return f"Row {self.row}, {self.column}: {self.reason}" if self.column else f"Row {self.row}: {self.reason}"

    @property
    def piece(self):
        """The problem as `import_csv()`'s line for its row says it."""
        return f"{self.column}{self.joiner}{self.reason}" if self.column else self.reason

    def as_dict(self):
        return {"row": self.row, "column": self.column, "reason": self.reason, "fix": self.fix, "text": self.text}


@dataclass
class Outcome:
    created: int = 0
    skipped: int = 0
    #: How many pictures were kept: each file once, however many rows name it.
    pictures: int = 0
    errors: list = field(default_factory=list)
    #: The key of each picture kept.
    keys: list = field(default_factory=list)
    #: The questions saved.
    questions: list = field(default_factory=list)
    #: An update: how many questions were changed, and what was changed on each.
    updated: int = 0
    changes: list = field(default_factory=list)


@dataclass
class Checked:
    """What `check()` found in a file: its problems, and what would be saved and skipped."""

    problems: list = field(default_factory=list)
    #: `(question, {picture field: file name}, row number)` for each row ready to save.
    ready: list = field(default_factory=list)
    skipped: int = 0
    #: How many rows the file has, blank rows left out.
    rows: int = 0
    #: Every row, as it is in the file, with what will become of it, for the preview.
    peek: list = field(default_factory=list)
    #: `{row, column, text}` of each cell to be saved that has maths in it. Only the page
    #: can tell whether a formula draws, so it is told where to look.
    maths: list = field(default_factory=list)

    @property
    def errors(self):
        """The problems as `import_csv()` has always listed them: one line a row."""
        lines, by_row = [], {}
        for problem in self.problems:
            if problem.row is None:
                lines.append(problem.reason)
            elif problem.row in by_row:
                by_row[problem.row].append(problem.piece)
            else:
                by_row[problem.row] = [problem.piece]
                lines.append(problem.row)
        return [f"Row {line}: {'; '.join(by_row[line])}." if isinstance(line, int) else line for line in lines]

    @property
    def picture_names(self):
        """Each picture the ready rows name, once, ignoring case."""
        return {value.casefold() for _, named, _ in self.ready for value in named.values()}

    @property
    def topics(self):
        """`[(subject name, topic, how many)]` of the ready rows, by subject then topic."""
        counted = Counter((BY_SLUG[q.subject].name, q.topic) for q, _, _ in self.ready)
        return [(subject, topic, n) for (subject, topic), n in sorted(counted.items())]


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


def guard(value):
    """A value as a spreadsheet shows it rather than runs it: `=2+2` is written `'=2+2`."""
    return f"'{value}" if _FORMULA.match(value) else value


def unguard(value):
    """`guard()` undone."""
    return _GUARDED.sub("", value)


def _maths_cells(number, values):
    """`{row, column, text}` of each of `values`, `{column: text}`, that has maths."""
    return [
        {"row": number, "column": column, "text": values[column]}
        for column in MATHS_COLUMNS if _DELIMITER.search(values.get(column, ""))
    ]


def _placeholder(name):
    """A stand-in key for a picture until it is kept: the same for the same file name."""
    return hashlib.sha256(name.casefold().encode()).hexdigest()[:32]


def _file_problem(column, value, pictures):
    """What is wrong with the picture file one cell names, or None."""
    wrong = pics.name_problem(value)
    if wrong:
        return Problem(f"{value!r} {wrong}", column=column,
                       fix="Name the picture by its file name alone, the same in the CSV and in the zip.")
    if not pics.type_of(value):
        return Problem(f"{value!r} is not {pics.TYPE_WORDS}", column=column,
                       fix="Use a PNG, JPG, WebP or SVG picture, and name it so in the CSV.")
    if pictures is None:
        return Problem(f"names {value!r}, but no zip of pictures was uploaded with the file", column=column,
                       fix="Add the zip of pictures, or one zip with the CSV and the pictures together.")
    if pictures.problem(value):
        return Problem(f"{value!r} {pictures.problem(value)}", column=column,
                       fix=f"Replace {value} in the zip, then add the zip again.")
    if pictures.get(value) is None:
        return Problem(f"{value!r} is not in the zip", column=column,
                       fix=f"Put {value} in the zip, or correct the file name in the CSV.")
    return None


def _no_description(name):
    return Problem(
        "is blank: describe the picture for a candidate who cannot see it", column=f"{name}_alt",
        fix=f"Write what the picture shows, in at most {MAX_IMAGE_ALT} characters.",
    )


def _picture_problems(row, pictures):
    """Each problem with the pictures one row names, and `{field: file name}` of those it names."""
    problems, named = [], {}
    for name in IMAGE_FIELDS:
        value, alt = row.get(name, ""), row.get(f"{name}_alt", "")
        if not value:
            if alt:
                problems.append(Problem(
                    f"is filled but {name} names no picture", column=f"{name}_alt",
                    fix=f"Name the picture's file in {name}, or clear {name}_alt.",
                ))
            continue
        wrong = _file_problem(name, value, pictures)
        if wrong:
            problems.append(wrong)
        else:
            named[name] = value
        if not alt:
            problems.append(_no_description(name))
    return problems, named


def _clean_problems(exc):
    """The model's own checks (`full_clean`), one problem a field, said where and how to fix it."""
    for name, errors in exc.error_dict.items():
        reasons, fixes = [], []
        for error in errors:
            if error.code == "max_length" and error.params:
                limit = error.params["limit_value"]
                reasons.append(f"{error.params['show_value']} characters, the limit is {limit}")
                fixes.append(f"Shorten it to {limit} characters or fewer.")
            else:
                reasons.extend(error.messages)
        if len(fixes) < len(errors):
            fixes.append(_CLEAN_FIXES.get(name, "Correct the row, then add the file again."))
        yield Problem(" ".join(reasons), column="" if name == NON_FIELD_ERRORS else name, joiner=": ", fix=" ".join(fixes))


def _peek(checked, number, row, subject, answer, status, state):
    if state != "skipped":
        checked.maths += _maths_cells(number, row)
    checked.peek.append({
        "row": number,
        "subject": BY_SLUG[subject].name if subject else row.get("subject", ""),
        "topic": row.get("topic", ""),
        "stem": row.get("stem", ""),
        "options": [row.get(column, "") for column in OPTIONS],
        "explanation": row.get("explanation", ""),
        "answer": answer,
        "status": status or row.get("status", ""),
        "pictures": {name: row[name] for name in IMAGE_FIELDS if row.get(name)},
        "state": state,
    })


def check(text, pictures=None):
    """Every check of every row, with nothing saved: what is wrong where, and what is ready.

    `pictures` is the zip beside the file, read (`practice.pictures.read_zip`), or None
    when there is none.
    """
    checked = Checked()
    reader = csv.DictReader(io.StringIO(text))
    headers = [h.strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED if c not in headers]
    if missing:
        checked.problems.append(Problem(
            f"The header row is missing: {', '.join(missing)}.",
            fix=f"Make the first row of the file name the columns: {', '.join(COLUMNS)}.",
        ))
        return checked
    reader.fieldnames = headers
    existing = {_stem_key(s, t) for s, t in PracticeQuestion.objects.values_list("subject", "stem")}
    seen = set()
    reached = set()
    for number, row in enumerate(reader, start=2):
        row = {k: (v or "").strip() for k, v in row.items() if k}
        if not any(row.values()):
            continue
        checked.rows += 1
        reached.update(row[name].casefold() for name in IMAGE_FIELDS if row.get(name))
        problems = []
        subject = _SUBJECT.get(row.get("subject", "").lower())
        if not subject:
            problems.append(Problem(f"{row.get('subject')!r} is not one of the practice subjects", column="subject",
                                    fix=f"Use one of: {_SUBJECT_NAMES}."))
        answer = row.get("answer", "").upper()
        if answer not in LETTERS:
            problems.append(Problem("must be A, B, C or D", column="answer",
                                    fix="Write the letter of the right option: A, B, C or D."))
        status = _STATUS.get((row.get("status") or "draft").lower())
        if not status:
            problems.append(Problem("must be draft, live or retired", column="status",
                                    fix="Write draft, live or retired, or leave it blank for a draft."))
        reviewed_on = None
        if row.get("reviewed_on"):
            try:
                reviewed_on = _date(row["reviewed_on"])
            except ValueError:
                problems.append(Problem("must be a date such as 2026-12-02 or 02/12/2026", column="reviewed_on",
                                        fix="Write the date as 2026-12-02 or 02/12/2026."))
        picture_problems, named = _picture_problems(row, pictures)
        for column in REQUIRED:
            if column in ("subject", "answer") or row.get(column):
                continue
            if column in OPTIONS:
                if not row.get(f"{column}_image"):
                    problems.append(Problem("is blank: give the option words, a picture, or both", column=column,
                                            fix=f"Write the option's words, or name a picture in {column}_image."))
            else:
                problems.append(Problem("is blank", column=column, fix=f"Fill in {column}."))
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
                problems += list(_clean_problems(exc))
        if problems:
            for problem in problems:
                problem.row = number
            checked.problems += problems
            _peek(checked, number, row, subject, answer, status, "problem")
            continue
        key = _stem_key(subject, row["stem"])
        if key in existing or key in seen:
            checked.skipped += 1
            _peek(checked, number, row, subject, answer, status, "skipped")
            continue
        seen.add(key)
        checked.ready.append((question, named, number))
        _peek(checked, number, row, subject, answer, status, "new")
    checked.problems += _zip_problems(pictures, reached)
    return checked


def _zip_problems(pictures, reached):
    """The zip's own problems. A file in it that is not a picture is refused whether or not a
    row names it; the rows that name one have said so already, with their row."""
    if pictures is None:
        return []
    return [Problem(error, fix=_ZIP_FIX) for error in pictures.errors] + [
        Problem(f"In the zip, {name!r} {problem}.", fix=_ZIP_FIX)
        for key, (name, problem) in sorted(pictures.problems.items()) if key not in reached
    ]


def save(checked, pictures=None, by=None, source_import=None):
    """Save every row `check()` made ready, with its pictures, in one transaction: all or none.

    Only for a check with no problems. `source_import` is the import the questions are
    recorded under (`QuestionImport`), or None.
    """
    if checked.problems:
        raise ValueError("A file with problems is not saved.")
    outcome = Outcome(skipped=checked.skipped)
    ready = [question for question, _, _ in checked.ready]
    try:
        with transaction.atomic():
            kept = {}
            for question, named, _ in checked.ready:
                for name, value in named.items():
                    wanted = value.casefold()
                    if wanted not in kept:
                        kept[wanted] = pics.store(pictures.get(value), by=by)
                    setattr(question, name, kept[wanted])
                question.source_import = source_import
            PracticeQuestion.objects.bulk_create(ready)
    except ValueError as exc:
        outcome.errors.append(f"Nothing was saved. A picture could not be kept: {exc}")
        return outcome
    except DatabaseError as exc:
        outcome.errors.append(f"Nothing was saved. The database refused a row: {exc}")
        return outcome
    outcome.created = len(ready)
    outcome.pictures = len(kept)
    outcome.keys = list(kept.values())
    outcome.questions = ready
    return outcome


# -- updating questions already in the bank -----------------------------------------------


UPDATE_REQUIRED = ("subject", "current_stem")
#: The words an update may change. Never the answer.
TEXT_FIELDS = ("topic", "stem", *OPTIONS, "explanation")
UPDATE_COLUMNS = (*UPDATE_REQUIRED, *TEXT_FIELDS, *PICTURE_COLUMNS)
_UPDATE_HEADER_FIX = (
    f"Name the columns {', '.join(UPDATE_REQUIRED)}, and any of: {', '.join((*TEXT_FIELDS, *PICTURE_COLUMNS))}. "
    "current_stem is the question as it is in the bank now."
)


@dataclass
class Update:
    """What one row changes on the question it matched."""

    row: int
    question: PracticeQuestion
    #: `{field: (was, becomes)}` of what changes. A new picture "becomes" a stand-in until
    #: it is kept.
    fields: dict
    #: `{picture field: file name}` of the new pictures.
    named: dict


@dataclass
class CheckedUpdate:
    problems: list = field(default_factory=list)
    updates: list = field(default_factory=list)
    #: Rows that matched a question and change nothing on it.
    unchanged: int = 0
    rows: int = 0
    #: As `Checked.maths`.
    maths: list = field(default_factory=list)

    @property
    def picture_names(self):
        return {value.casefold() for update in self.updates for value in update.named.values()}


def _lines(text):
    """Text with its new lines written one way, however the file or the page wrote them."""
    return text.replace("\r\n", "\n")


def same_words(one, other):
    return _lines(one) == _lines(other)


def _exact_stem(subject, stem):
    """A stem as a row is matched by it: exactly, but for the spaces around it (and whether a
    line ends as Windows or anything else writes it)."""
    return subject, _lines(stem).strip()


def _matching(in_bank, subject, stem):
    """The questions a row's `current_stem` names, as it is written or with a formula guard off."""
    return in_bank.get(_exact_stem(subject, stem)) or in_bank.get(_exact_stem(subject, unguard(stem)), [])


def _change(row, question, named):
    """`({field: (was, becomes)}, problems)` of one row against the question it matched."""
    fields, problems = {}, []
    for name in TEXT_FIELDS:
        given, was = _lines(row.get(name, "")), getattr(question, name)
        if given and given != _lines(was).strip():
            fields[name] = (was, given)
    for name in IMAGE_FIELDS:
        given = row.get(f"{name}_alt", "")
        key, alt = getattr(question, name), getattr(question, f"{name}_alt")
        value = named.get(name)
        if value is None:
            if not given or row.get(name):  # nothing given, or its picture has a problem already
                continue
            if not key:
                problems.append(Problem(
                    f"is filled but the question has no picture there, and {name} names none",
                    column=f"{name}_alt", fix=f"Name the picture's file in {name}, or clear {name}_alt.",
                ))
                continue
        else:
            fields[name] = (key, _placeholder(value))
            if not given and not alt:
                problems.append(_no_description(name))
        if given and given != alt:
            fields[f"{name}_alt"] = (alt, given)
    return fields, problems


def check_update(text, pictures=None, lock=False):
    """Every check of a file that updates questions, with nothing saved.

    `lock` holds the matched questions until the transaction ends, for the check made
    just before saving.
    """
    checked = CheckedUpdate()
    reader = csv.DictReader(io.StringIO(text))
    headers = [h.strip().lower() for h in (reader.fieldnames or [])]
    if "answer" in headers:
        checked.problems.append(Problem(
            "The file has an answer column, and an update never changes an answer.",
            fix="Delete the answer column, then add the file again. Change an answer on the question's own page.",
        ))
        return checked
    missing = [c for c in UPDATE_REQUIRED if c not in headers]
    if missing or not {*TEXT_FIELDS, *PICTURE_COLUMNS} & set(headers):
        checked.problems.append(Problem(
            f"The header row is missing: {', '.join(missing)}." if missing else "The header row names no column to change.",
            fix=_UPDATE_HEADER_FIX,
        ))
        return checked
    reader.fieldnames = headers
    rows = []
    for number, raw in enumerate(reader, start=2):
        row = {k: (v or "").strip() for k, v in raw.items() if k}
        if any(row.values()):
            rows.append((number, {k: v if k == "current_stem" else unguard(v) for k, v in row.items()}))
    checked.rows = len(rows)

    subjects = {_SUBJECT.get(row.get("subject", "").lower()) for _, row in rows}
    in_bank, taken = {}, {}
    for pk, subject, stem in PracticeQuestion.objects.filter(subject__in=subjects - {None}).values_list("pk", "subject", "stem"):
        in_bank.setdefault(_exact_stem(subject, stem), []).append(pk)
        taken.setdefault(_stem_key(subject, stem), set()).add(pk)
    wanted = [
        pk for _, row in rows
        for pk in _matching(in_bank, _SUBJECT.get(row.get("subject", "").lower()), row.get("current_stem", ""))
    ]
    matched = PracticeQuestion.objects.filter(pk__in=wanted)
    if lock:
        matched = matched.select_for_update()
    questions = {q.pk: q for q in matched}

    reached, first_row, new_stems = set(), {}, {}
    for number, row in rows:
        reached.update(row[name].casefold() for name in IMAGE_FIELDS if row.get(name))
        problems, named = [], {}
        subject = _SUBJECT.get(row.get("subject", "").lower())
        current = row.get("current_stem", "")
        if not subject:
            problems.append(Problem(f"{row.get('subject')!r} is not one of the practice subjects", column="subject",
                                    fix=f"Use one of: {_SUBJECT_NAMES}."))
        if not current:
            problems.append(Problem("is blank", column="current_stem",
                                    fix="Copy the question's stem, as it is in the bank now."))
        for name in IMAGE_FIELDS:
            if row.get(name):
                wrong = _file_problem(name, row[name], pictures)
                if wrong:
                    problems.append(wrong)
                else:
                    named[name] = row[name]
        question = None
        if subject and current:
            found = [pk for pk in _matching(in_bank, subject, current) if pk in questions]
            if not found:
                problems.append(Problem(
                    f"matches no question in {BY_SLUG[subject].name}", column="current_stem",
                    fix="Copy the stem exactly as it is in the bank, capital letters and all, and check the subject.",
                ))
            elif len(found) > 1:
                problems.append(Problem(
                    f"matches {len(found)} questions in {BY_SLUG[subject].name}", column="current_stem",
                    fix="Change these on their own pages in the admin, or make their stems differ first.",
                ))
            elif found[0] in first_row:
                problems.append(Problem(
                    f"is the same question as row {first_row[found[0]]}", column="current_stem",
                    fix="Put all of a question's changes on one row.",
                ))
            else:
                question = questions[found[0]]
                first_row[question.pk] = number
        fields = {}
        if question is not None:
            said = row.get("answer_in_bank", "").upper()
            if said and said != question.answer:
                problems.append(Problem(
                    f"says {said!r}, but the question's answer is {question.answer}: an update never changes an answer",
                    column="answer_in_bank",
                    fix=f"Write {question.answer} or clear the cell. Change an answer on the question's own page.",
                ))
            fields, more = _change(row, question, named)
            problems += more
        if fields and not problems:
            # The model's own checks, on the question as it would be.
            candidate = copy.copy(question)
            for name, (_, becomes) in fields.items():
                setattr(candidate, name, becomes)
            try:
                candidate.full_clean()
            except ValidationError as exc:
                problems += list(_clean_problems(exc))
        if "stem" in fields and not problems:
            key = _stem_key(question.subject, fields["stem"][1])
            if taken.get(key, set()) - {question.pk}:
                problems.append(Problem(
                    f"is already the stem of another question in {BY_SLUG[question.subject].name}", column="stem",
                    fix="Word it so the two questions differ, or retire one of them.",
                ))
            elif key in new_stems:
                problems.append(Problem(f"is the same as row {new_stems[key]}'s new stem", column="stem",
                                        fix="Word it so the two questions differ."))
            else:
                new_stems[key] = number
        if problems:
            for problem in problems:
                problem.row = number
            checked.problems += problems
            checked.maths += _maths_cells(number, row)
        elif fields:
            checked.updates.append(Update(number, question, fields, named))
            checked.maths += _maths_cells(number, {name: becomes for name, (_, becomes) in fields.items()})
        else:
            checked.unchanged += 1
    checked.problems += _zip_problems(pictures, reached)
    return checked


def save_update(checked, pictures=None, by=None):
    """Make every change `check_update()` found, with the new pictures, in one transaction.

    Only for a check made with `lock=True` inside the caller's transaction, with no
    problems. Only the changed fields are written. The `Outcome`'s `changes` is what was
    changed, for the record that undoes it; the replaced pictures are kept for that.
    """
    if checked.problems:
        raise ValueError("A file with problems is not saved.")
    outcome, changes, kept = Outcome(), [], {}
    try:
        with transaction.atomic():
            for update in checked.updates:
                question, fields = update.question, dict(update.fields)
                for name, value in update.named.items():
                    wanted = value.casefold()
                    if wanted not in kept:
                        kept[wanted] = pics.store(pictures.get(value), by=by)
                    fields[name] = (fields[name][0], kept[wanted])
                for name, (_, becomes) in fields.items():
                    setattr(question, name, becomes)
                question.updated_at = timezone.now()
                question.save(update_fields=[*fields, "updated_at"])
                changes.append({"question": question.pk, "fields": {n: list(pair) for n, pair in fields.items()}})
    except ValueError as exc:
        outcome.errors.append(f"Nothing was saved. A picture could not be kept: {exc}")
        return outcome
    except DatabaseError as exc:
        outcome.errors.append(f"Nothing was saved. The database refused a row: {exc}")
        return outcome
    outcome.updated = len(changes)
    outcome.changes = changes
    outcome.pictures = len(kept)
    outcome.keys = list(kept.values())
    return outcome


def import_csv(text, pictures=None, by=None):
    """Check every row, then save them all, or save nothing and say what is wrong where.

    `pictures` is the zip beside the file, read (`practice.pictures.read_zip`), or None
    when there is none; `by` is who imported it, kept on each picture as its uploader.
    """
    checked = check(text, pictures)
    if checked.problems:
        return Outcome(errors=checked.errors)
    return save(checked, pictures, by=by)
