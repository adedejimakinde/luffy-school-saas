"""A test's mode: a class test, UTME-style practice or WASSCE-style objectives.
`docs/cbt.md`, step 6.

The three are one engine with a different format and screen (`docs/cbt.md`, "Two layers
on one engine"). What a mode changes:

| | class test | UTME-style practice | WASSCE-style objectives |
| --- | --- | --- | --- |
| subjects | one | one to four, each from its own bank, one timer for all | one |
| options | A to D or A to E | A to D only | A to D only |
| calculator | the teacher's choice | the teacher's choice, on by default | off unless the teacher allows it |
| screen | as step 4 | subject tabs, a grid per subject, S submits | the exam hall header: candidate, number, subject, paper, time left |
| score | marks out of the marks | each subject out of 100, a total out of 400 | marks and a percentage |

**Who sets it.** The test's teacher or the principal, while it is a draft
(`setting._test_for(write=True)`); once it leaves draft the database refuses any change of
`kind` (`a_set_test_keeps_its_paper`) and of its sections (`a_set_tests_section_is_fixed`).
**A UTME-style sitting of more than one subject** spans subjects, so it is set by the
principal or by an exam officer the principal has named (`docs/cbt.md`, "Decisions":
"Cross-subject practice"), and only from banks the person setting it may use: each added
subject's bank at the test's level must be one their reach writes, refused otherwise.
The first subject stays the test's own (the one Set a test chose), so whose test it is,
and so who runs its sitting, marks it and releases it, is what it was.

Every number is a setting: the defaults are `cbt.formats` and the school's own
`ExamFormat` rows, copied into the test, where its writer changes them.
"""

from dataclasses import dataclass, field
from typing import List, Optional

from django.db import transaction

from schools.sections import SECONDARY, group_of_level

from . import access, formats
from .banks import NotAllowed, Refused, level_names, name_of
from .models import MAX_DURATION, ExamFormat, QuestionBank, Test, TestSection

Kind = Test.Kind
MAX_QUESTIONS = 200

MULTI_SUBJECT = (
    "A UTME-style sitting of more than one subject is set by the principal, or by an exam officer the "
    "principal has named."
)


@dataclass
class ModeDraft:
    """What the mode page sends: the mode, each subject after the first with its count
    (`[{"subject_id", "question_count"}]`), the first subject's count, the time and the
    calculator. `keep` asks for the numbers to be kept as the school's for these subjects."""

    kind: str
    question_count: int
    duration: int
    calculator: bool = False
    subjects: List[dict] = field(default_factory=list)
    keep: bool = False


def _whole(value, what, low, high) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise Refused(f"{what} is a whole number.")
    if not low <= number <= high:
        raise Refused(f"{what} is {low} to {high}.")
    return number


def may_span_subjects(actor, school, reach) -> bool:
    """The principal, or an exam officer the principal has named."""
    return reach.writes_all or access.is_exam_officer(actor, school)


def _usable_banks(reach, level, lead_subject_id) -> list:
    """The banks at this level this reach may add to a sitting: the ones it writes, other
    than the test's own. Each with how many questions in use it has, and how many A to D."""
    from django.db.models import Count, Q

    rows = (
        QuestionBank.objects.filter(level=level)
        .exclude(subject_id=lead_subject_id)
        .select_related("subject")
        .annotate(
            in_use=Count("questions", filter=Q(questions__retired_at__isnull=True)),
            four=Count("questions", filter=Q(questions__retired_at__isnull=True, questions__option_count=4)),
        )
        .order_by("subject__name", "id")
    )
    return [b for b in rows if reach.writes_bank(b.subject_id, level)]


def _four_of(bank) -> tuple:
    from django.db.models import Count, Q

    got = QuestionBank.objects.filter(pk=bank.pk).aggregate(
        in_use=Count("questions", filter=Q(questions__retired_at__isnull=True)),
        four=Count("questions", filter=Q(questions__retired_at__isnull=True, questions__option_count=4)),
    )
    return got["in_use"], got["four"]


def offers_exam_modes(level) -> bool:
    """UTME-style and WASSCE-style practice are for secondary classes (`docs/sections.md`)."""
    return group_of_level(level) == SECONDARY


def view_as(actor, school, test_id) -> dict:
    """What the mode page shows: the test's mode and numbers, the banks this login may add,
    and the defaults for each. Only for who writes the test."""
    from .setting import _test_for

    test, reach = _test_for(actor, school, test_id, write=True)
    sections = list(test.sections.select_related("bank", "bank__subject").order_by("position"))
    lead = sections[0]
    level = lead.bank.level
    spans = may_span_subjects(actor, school, reach)
    banks = _usable_banks(reach, level, lead.bank.subject_id) if spans else []
    in_use, four = _four_of(lead.bank)
    subjects = [(lead.bank.subject_id, lead.bank.subject.name)] + [(b.subject_id, b.subject.name) for b in banks]
    for s in sections[1:]:
        if s.bank.subject_id not in {x for x, _ in subjects}:
            subjects.append((s.bank.subject_id, s.bank.subject.name))
    return {
        "test": {
            "id": test.pk,
            "title": test.title,
            "state": test.state,
            "kind": test.kind,
            "duration": test.duration,
            "calculator": test.calculator,
            "window_minutes": int((test.closes_at - test.opens_at).total_seconds() // 60),
            "level_name": level_names({level}).get(level, f"Level {level}"),
        },
        "editable": test.state == Test.State.DRAFT,
        "exam_modes": offers_exam_modes(level),
        "may_span_subjects": spans,
        "spans_why": "" if spans else MULTI_SUBJECT,
        "max_subjects": formats.UTME_MAX_SUBJECTS,
        "lead": {
            "subject_id": lead.bank.subject_id,
            "subject": lead.bank.subject.name,
            "question_count": lead.question_count,
            "in_use": in_use,
            "four": four,
        },
        "subjects": [
            {"subject_id": s.bank.subject_id, "subject": s.bank.subject.name, "question_count": s.question_count}
            for s in sections[1:]
        ],
        "banks": [
            {"subject_id": b.subject_id, "subject": b.subject.name, "in_use": b.in_use, "four": b.four}
            for b in banks
        ],
        "defaults": {
            kind: {str(k): v for k, v in formats.defaults_for(kind, subjects).items()}
            for kind in (Kind.UTME_STYLE, Kind.WASSCE_STYLE)
        },
        "utme_minutes": formats.UTME_MINUTES,
        "said": formats.SAID,
        "said_wassce": formats.SAID_WASSCE,
    }


def set_as(actor, school, test_id, draft: ModeDraft) -> Test:
    """Set a draft's mode and its numbers. Frozen once the test is sent for approval."""
    from .setting import _test_for

    if draft.kind not in Kind.values:
        raise Refused("Choose a class test, UTME-style practice or WASSCE-style objectives.")
    with transaction.atomic():
        test, reach = _test_for(actor, school, test_id, write=True, lock=True)
        if test.state != Test.State.DRAFT:
            raise Refused("A test's mode is set while it is a draft. Once it is sent for approval, it is fixed.")
        sections = list(test.sections.select_related("bank", "bank__subject").order_by("position"))
        lead = sections[0]
        level = lead.bank.level
        if draft.kind != Kind.CLASS and not offers_exam_modes(level):
            raise Refused("UTME-style and WASSCE-style practice are for JSS and SS classes.")
        count = _whole(draft.question_count, f"The number of {lead.bank.subject.name} questions", 1, MAX_QUESTIONS)
        duration = _whole(draft.duration, "The time, in minutes,", 1, MAX_DURATION)
        if duration > (test.closes_at - test.opens_at).total_seconds() / 60:
            raise Refused("The time is longer than the test is open. Move its closing time first, on the test.")

        wanted = []  # (bank, count) after the first
        if draft.kind == Kind.UTME_STYLE:
            raw = draft.subjects or []
            if not isinstance(raw, list):
                raise Refused("Say which subjects the sitting holds.")
            if len(raw) + 1 > formats.UTME_MAX_SUBJECTS:
                raise Refused(f"A UTME-style sitting holds at most {formats.UTME_MAX_SUBJECTS} subjects.")
            if raw and not may_span_subjects(actor, school, reach):
                raise NotAllowed(MULTI_SUBJECT)
            seen = {lead.bank.subject_id}
            for entry in raw:
                entry = entry if isinstance(entry, dict) else {}
                try:
                    subject_id = int(entry.get("subject_id"))
                except (TypeError, ValueError):
                    raise Refused("Choose each subject's bank.")
                if subject_id in seen:
                    raise Refused("Each subject of a sitting comes from its own bank, once.")
                seen.add(subject_id)
                bank = QuestionBank.objects.filter(subject_id=subject_id, level=level).select_related("subject").first()
                # Who may use it, before anything about it is said: a bank this login does
                # not write is refused alike whether it exists or not.
                if not reach.writes_bank(subject_id, level):
                    raise NotAllowed(
                        "A sitting uses only banks you may set tests from, and one of these subjects is not yours "
                        "at this level."
                    )
                if bank is None:
                    raise Refused("One of these subjects has no questions at this level yet.")
                n = _whole(entry.get("question_count"), f"The number of {bank.subject.name} questions", 1, MAX_QUESTIONS)
                wanted.append((bank, n))

        # The draft's sections: the first keeps its bank and its choice; the rest are
        # exactly the subjects asked for, at random from each bank.
        TestSection.objects.filter(test=test, position__gt=0).delete()
        lead.question_count = count
        lead.save(update_fields=["question_count"])
        TestSection.objects.bulk_create(
            TestSection(test=test, bank=bank, question_count=n, position=i)
            for i, (bank, n) in enumerate(wanted, start=1)
        )
        test.kind = draft.kind
        test.duration = duration
        test.calculator = bool(draft.calculator)
        test.save(update_fields=["kind", "duration", "calculator", "updated_at"])

        if draft.keep and draft.kind in (Kind.UTME_STYLE, Kind.WASSCE_STYLE):
            for bank, n in [(lead.bank, count), *wanted]:
                ExamFormat.objects.update_or_create(
                    kind=draft.kind,
                    subject_id=bank.subject_id,
                    defaults={
                        "question_count": n,
                        "duration": duration if draft.kind == Kind.WASSCE_STYLE else None,
                        "by_id": actor.pk,
                        "by_name": name_of(actor),
                    },
                )
    return test


def sections_of(test) -> list:
    """`[{"id", "position", "subject", "count"}]`: the test's subjects, first one first."""
    return [
        {"id": s.pk, "position": s.position, "subject": s.bank.subject.name, "count": s.question_count}
        for s in test.sections.select_related("bank__subject").order_by("position")
    ]


def describe(test, sections: Optional[list] = None) -> str:
    """One line for a test's mode, as a list or a page says it."""
    sections = sections if sections is not None else sections_of(test)
    if test.kind == Kind.UTME_STYLE:
        return "UTME-style practice: " + ", ".join(s["subject"] for s in sections)
    return Kind(test.kind).label


__all__ = ["MULTI_SUBJECT", "ModeDraft", "describe", "may_span_subjects", "sections_of", "set_as", "view_as"]
