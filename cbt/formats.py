"""The exam modes' default numbers, with where each came from (`docs/cbt.md`, "Formats:
every number is a setting", step 6).

Nothing in code reads a question count or a duration for an exam mode from anywhere but
here and a school's own `ExamFormat` rows, and every number is only a starting point: the
mode page copies it into the test, where its writer changes it.

| mode | default | where it came from (for maintainers, not shown in the app) |
| --- | --- | --- |
| UTME-style | Use of English 60 questions, every other subject 40, at most four subjects, one timer of 2 hours for the whole sitting, options A to D | The 2026 UTME format as the exam body published it for its officials, read in October 2026. Re-read each year. |
| WASSCE-style | One subject per paper, options A to D, 50 questions; Mathematics 90 minutes, other subjects 60 | Mathematics from widely copied syllabus text, not confirmed against the exam body; the others are school defaults to check. The printed paper decides the time in a real exam. |

The app says only "Defaults based on the published UTME format", and names no body's
manual or paper (`docs/cbt.md`, "Names and claims").
"""

from .models import ExamFormat, Test

Kind = Test.Kind

#: Read in October 2026, from the format the exam body published for its officials.
UTME_SOURCE = "The 2026 UTME format as published for its officials, read October 2026."
UTME_ENGLISH_QUESTIONS = 60
UTME_OTHER_QUESTIONS = 40
UTME_MINUTES = 120
#: Use of English and three others: one sitting, one timer.
UTME_MAX_SUBJECTS = 4
#: Each subject is shown out of 100, so four make 400.
UTME_SUBJECT_OUT_OF = 100

WASSCE_SOURCE = "Mathematics from widely copied syllabus text; other subjects are school defaults to check."
WASSCE_QUESTIONS = 50
WASSCE_MATHEMATICS_MINUTES = 90
WASSCE_OTHER_MINUTES = 60

#: Said in the app wherever a default is offered.
SAID = "Defaults based on the published UTME format. Every number can be changed; check them each year."
SAID_WASSCE = "Starting numbers to check against the paper you want to practise. Every number can be changed."


def is_english(name: str) -> bool:
    return "english" in (name or "").casefold()


def is_mathematics(name: str) -> bool:
    name = (name or "").casefold().strip()
    return (name.startswith("math") or name == "general mathematics") and "further" not in name


def built_in(kind: str, subject_name: str) -> dict:
    """The default numbers for a mode in a subject: `{"question_count", "duration"}`."""
    if kind == Kind.UTME_STYLE:
        count = UTME_ENGLISH_QUESTIONS if is_english(subject_name) else UTME_OTHER_QUESTIONS
        return {"question_count": count, "duration": None}
    if kind == Kind.WASSCE_STYLE:
        minutes = WASSCE_MATHEMATICS_MINUTES if is_mathematics(subject_name) else WASSCE_OTHER_MINUTES
        return {"question_count": WASSCE_QUESTIONS, "duration": minutes}
    return {"question_count": None, "duration": None}


def defaults_for(kind: str, subjects) -> dict:
    """`subject id -> {"question_count", "duration", "school"}` for these `(id, name)` pairs:
    this school's own `ExamFormat` where it kept one (`school: True`), else the built-in
    numbers. One query."""
    subjects = list(subjects)
    kept = {
        f.subject_id: f
        for f in ExamFormat.objects.filter(kind=kind, subject_id__in=[s for s, _ in subjects])
    } if kind in (Kind.UTME_STYLE, Kind.WASSCE_STYLE) else {}
    out = {}
    for subject_id, name in subjects:
        numbers = built_in(kind, name)
        own = kept.get(subject_id)
        if own is not None:
            numbers = {"question_count": own.question_count, "duration": own.duration if kind == Kind.WASSCE_STYLE else None}
        out[subject_id] = {**numbers, "school": own is not None}
    return out


__all__ = [
    "SAID",
    "SAID_WASSCE",
    "UTME_ENGLISH_QUESTIONS",
    "UTME_MAX_SUBJECTS",
    "UTME_MINUTES",
    "UTME_OTHER_QUESTIONS",
    "UTME_SUBJECT_OUT_OF",
    "WASSCE_MATHEMATICS_MINUTES",
    "WASSCE_OTHER_MINUTES",
    "WASSCE_QUESTIONS",
    "built_in",
    "defaults_for",
    "is_english",
    "is_mathematics",
]
