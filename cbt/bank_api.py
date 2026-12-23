"""HTTP for question banks and tests: the `/tests/` screen. `docs/cbt.md`, step 3.

Mounted under `/api/cbt/` beside the exam slips routes (`cbt.api`). Tenant-host only.
**Every route asks who is asking before it looks anything up** (the oracle rule), and
`cbt.banks` and `cbt.setting` ask again and hold every rule:

- **Banks and questions** answer the principal, the vice principal (to read) and a
  teacher for the subjects and levels they teach this term. **Never a login holding the
  administrator role**, nor a bursar, a parent or a student: 403, before any row is read.
- **Tests** answer the same people for the tests they reach, and the administrator with
  the list alone: title, subject, classes, window, size, state and whether a code is
  set. No route gives the administrator a question, an option or an answer; a test's
  own page refuses them.
- **A question's answer** (`correct_index`, `explanation`) is in a bank's or a test's
  page for staff who read it, and in nothing shaped for a student: the preview is
  `cbt.paper.for_device()`, which carries no key.

A picture in a question, or in one of its options, is sent only by `pictures/`, to a
login that reads a bank or a test naming it, with `Cache-Control: private, no-store`
(`files.views.send`). An option's picture is uploaded by the same route as the question's
(`pictures/` under the bank) and answers to exactly the same rules.
"""

from datetime import datetime
from typing import List, Optional

from django.db.models import Q
from django.http import Http404, HttpResponse
from django.utils import timezone
from ninja import Router, Schema

from academics.models import ClassGroup
from academics.sections import view_for
from gradebook.models import Subject
from schools.sections import NURSERY, group_of, group_of_level
from typography import keep_together

from . import access, banks, modes, paper, setting
from .gate import cbt_staff_auth
from .models import (
    Question,
    QuestionBank,
    Test,
    TestAudience,
    TestAudienceChange,
    TestItem,
    TestSection,
    TestStateChange,
)

router = Router(auth=cbt_staff_auth)

_NOT_BANKS = "Question banks are read by teachers of the subject, the vice principal and the principal."
_NOT_TESTS = "Tests are set by teachers and approved by the principal or the vice principal."
_SUMMARY_ONLY = (
    "The administrator sees each test's title, classes, window and size on the list, and never its questions."
)


class MessageOut(Schema):
    detail: str


# -- shapes --------------------------------------------------------------------------------


class BankRowOut(Schema):
    subject_id: int
    subject: str
    level: int
    level_name: str
    #: Questions in use, and retired ones.
    in_use: int
    retired: int
    may_write: bool


class BanksOut(Schema):
    term: Optional[str] = None
    may_write: bool
    banks: List[BankRowOut]
    #: Why the list is empty, for a teacher with no subject this term.
    empty_because: str = ""


class PictureOut(Schema):
    key: str
    state: str
    url: Optional[str] = None
    error: str = ""


class OptionPictureOut(Schema):
    """An option's picture, in a bank: None and `""` where the option has none."""

    picture: Optional[PictureOut] = None
    image_alt: str = ""


class QuestionOut(Schema):
    id: int
    stem: str
    options: List[str]
    #: One per option, in the order of `options`.
    option_pictures: List[OptionPictureOut]
    correct_index: int
    marks: int
    topic: str
    explanation: str
    picture: Optional[PictureOut] = None
    image_alt: str
    version: int
    retired: bool
    used_in: int
    updated_by: str
    updated_at: str


class BankOut(Schema):
    subject_id: int
    subject: str
    level: int
    level_name: str
    may_write: bool
    #: Who reads it, in a sentence.
    readers: str
    questions: List[QuestionOut]


class OptionPictureIn(Schema):
    image_key: str = ""
    image_alt: str = ""


class QuestionIn(Schema):
    stem: str
    options: List[str]
    #: Each option's picture, in the order of `options`; empty when no option has one.
    option_pictures: List[OptionPictureIn] = []
    correct_index: int
    marks: int = 1
    topic: str = ""
    explanation: str = ""
    image_key: str = ""
    image_alt: str = ""
    #: The version the writer was shown, on an edit.
    version: int = 0


class ClassOut(Schema):
    id: int
    name: str


class TestRowOut(Schema):
    """What anybody who opens the Tests page may see of a test. **No question in it.**"""

    id: int
    title: str
    subject: str
    level_name: str
    classes: List[ClassOut]
    state: str
    state_label: str
    opens_at: str
    closes_at: str
    opens: str
    closes: str
    duration: int
    #: How many questions it has.
    size: int
    code_set: bool
    set_by: str
    #: The mode (`docs/cbt.md`, step 6): `class`, `utme_style` or `wassce_style`, and how
    #: the page says it ("UTME-style practice: English Language, Physics").
    mode: str = "class"
    mode_label: str = ""


class ChoiceOut(Schema):
    subject_id: int
    subject: str
    level: int
    level_name: str
    in_use: int
    classes: List[ClassOut]


class TestsOut(Schema):
    term: Optional[str] = None
    #: The administrator: the list alone, and no test's own page.
    summaries_only: bool
    may_set: bool
    approves: bool
    tests: List[TestRowOut]
    #: Where a new test can draw from, for a login that sets tests.
    choices: List[ChoiceOut]


class ShownPictureOut(Schema):
    """A picture as a test's page shows it: where it is fetched from, and what it shows."""

    url: Optional[str] = None
    image_alt: str = ""


class ItemOut(Schema):
    number: int
    #: The subject it is in, for a sitting of several; "" otherwise.
    subject: str = ""
    stem: str
    options: List[str]
    #: One per option, in the order of `options`; `url` None where the option has none.
    option_pictures: List[ShownPictureOut]
    correct_index: int
    marks: int
    explanation: str
    topic: str
    picture_url: Optional[str] = None
    image_alt: str
    origin_question_id: int
    origin_version: int


class ChangeOut(Schema):
    what: str
    by: str
    note: str
    at: str


class ChoiceSummaryOut(Schema):
    """How a test's questions are chosen, on its own page, for who writes it."""

    selection: str
    summary: str
    #: Why it cannot be sent as it is, in a sentence; `""` when it can (a draft only).
    problem: str


class TestOut(TestRowOut):
    subject_id: int
    level: int
    class_group_ids: List[int]
    question_count: int
    late_window: int
    shuffle_questions: bool
    shuffle_options: bool
    can_go_back: bool
    grid: bool
    calculator: bool
    require_pin: bool
    may_send_to_ca: bool
    total_marks: int
    items: List[ItemOut]
    history: List[ChangeOut]
    may_edit: bool
    may_submit: bool
    may_withdraw: bool
    may_approve: bool
    may_change_classes: bool
    may_delete: bool
    #: Classes the login could add to it, at its level.
    class_choices: List[ClassOut]
    #: How its questions are chosen. Only for who writes the test; None for anybody else.
    choice: Optional[ChoiceSummaryOut] = None


class TestIn(Schema):
    title: str
    subject_id: int
    level: int
    class_group_ids: List[int]
    question_count: int
    opens_at: datetime
    closes_at: datetime
    duration: int
    late_window: int = 2
    shuffle_questions: bool = True
    shuffle_options: bool = True
    can_go_back: bool = True
    grid: bool = True
    calculator: bool = False
    require_pin: bool = True


class NoteIn(Schema):
    note: str = ""


class ClassesIn(Schema):
    class_group_ids: List[int]


class PickedOut(Schema):
    """A question ticked for a draft, as it is in the bank now."""

    id: int
    #: The version that was ticked, and the question's now: they differ once it is edited.
    version: int
    current_version: int
    stem: str
    topic: str
    marks: int
    retired: bool
    edited: bool


class TopicOut(Schema):
    #: `""` is the questions with no topic, `label` "No topic".
    topic: str
    label: str
    in_use: int


class TopicCountOut(Schema):
    topic: str
    count: int


class PaperChoiceOut(Schema):
    """How a draft's questions are chosen: `docs/cbt.md`, "Tests". For who writes the test."""

    test_id: int
    title: str
    state: str
    question_count: int
    may_choose: bool
    selection: str
    rest_from: str
    picked: List[PickedOut]
    topic_counts: List[TopicCountOut]
    topics: List[TopicOut]
    summary: str
    problem: str


class PickIn(Schema):
    id: int
    version: int


class TopicCountIn(Schema):
    topic: str = ""
    count: int = 0


class PaperChoiceIn(Schema):
    selection: str
    rest_from: str = "bank"
    picked: List[PickIn] = []
    topic_counts: List[TopicCountIn] = []


class BankQuestionOut(Schema):
    """A question to tick: its own teacher's bank, so the answer is in it."""

    id: int
    version: int
    stem: str
    options: List[str]
    correct_index: int
    marks: int
    topic: str
    has_picture: bool
    #: What each option's picture shows, in the order of `options`; `""` where it has none.
    option_image_alts: List[str]


class BankPageOut(Schema):
    questions: List[BankQuestionOut]
    total: int
    page: int
    pages: int


# -- helpers -------------------------------------------------------------------------------


def _school_of(request):
    school = getattr(request, "school", None)
    if school is None:
        raise Http404("No tests on this host.")
    return school


def _worded(at) -> str:
    return keep_together(timezone.localtime(at).strftime("%-d %b %Y, %H:%M"))


def _term_label(term) -> Optional[str]:
    if term is None:
        return None
    from academics.models import TermName

    return f"{TermName(term.name).label}, {term.session}"


def _bank_reach(request, school):
    """The reach, or None if this login reads no bank by its roles: asked before any row."""
    if not access.can_read_banks(request.user, school):
        return None
    return banks.reach_now(request.user, school)


def picture_url(key: str) -> str:
    return f"/api/cbt/pictures/{key}/full.webp"


def shown_picture(key: str, alt: str) -> ShownPictureOut:
    return ShownPictureOut(url=picture_url(key) if key else None, image_alt=alt if key else "")


def _picture(key, found=None) -> Optional[PictureOut]:
    """The picture's state for a bank's page. `found` is `files.service.find_many()` of
    every key the page shows, read once; without it the picture is looked up alone."""
    if not key:
        return None
    from files import service

    stored = found.get(key) if found is not None else service.find(key)
    if stored is None:
        return PictureOut(key=key, state="missing", error="This picture is no longer here. Add it again.")
    return PictureOut(
        key=key,
        state=stored.state,
        url=picture_url(key) if stored.state == "ready" else None,
        error=stored.error,
    )


def _keys_of(questions) -> list:
    """Every picture key these questions name, their own and their options'."""
    keys = []
    for q in questions:
        keys.append(q.image_key)
        keys.extend(o.image_key for o in q.options.all())
    return [k for k in keys if k]


def _question_out(q, used, found=None) -> QuestionOut:
    from files import service

    options = sorted(q.options.all(), key=lambda o: o.position)
    found = found if found is not None else service.find_many(_keys_of([q]))
    return QuestionOut(
        id=q.pk,
        stem=q.stem,
        options=[o.text for o in options],
        option_pictures=[OptionPictureOut(picture=_picture(o.image_key, found), image_alt=o.image_alt) for o in options],
        correct_index=q.correct_index,
        marks=q.marks,
        topic=q.topic,
        explanation=q.explanation,
        picture=_picture(q.image_key, found),
        image_alt=q.image_alt,
        version=q.version,
        retired=q.is_retired,
        used_in=used.get(q.pk, 0),
        updated_by=q.updated_by_name,
        updated_at=_worded(q.updated_at),
    )


def _draft(payload: QuestionIn) -> banks.Draft:
    return banks.Draft(
        stem=payload.stem,
        options=payload.options,
        correct_index=payload.correct_index,
        marks=payload.marks,
        topic=payload.topic,
        explanation=payload.explanation,
        image_key=payload.image_key,
        image_alt=payload.image_alt,
        option_pictures=[{"image_key": p.image_key, "image_alt": p.image_alt} for p in payload.option_pictures],
    )


# -- banks ---------------------------------------------------------------------------------


def _reachable_pairs(reach) -> set:
    """(subject id, level) of every bank this reach reads: its own pairs, and for a reader
    of all, every bank that exists and every pair somebody teaches this term."""
    pairs = set(reach.bank_pairs)
    if reach.reads_all:
        from gradebook.models import SubjectTeacher

        pairs |= set(QuestionBank.objects.values_list("subject_id", "level"))
        term = banks.current_term()
        if term is not None:
            taught = SubjectTeacher.objects.filter(term=term, class_group__is_active=True)
            pairs |= set(taught.values_list("subject_id", "class_group__level"))
    return pairs


def _in_view(request, pairs) -> set:
    """The (subject id, level) pairs in the section being looked at (`docs/sections.md`).
    Never nursery's, which has no tests."""
    view = view_for(request)
    if view.plain:
        return pairs
    looking = set(view.looking_at) - {NURSERY}
    return {(s, level) for s, level in pairs if group_of_level(level) in looking}


@router.get("/banks/", response={200: BanksOut, 403: MessageOut})
def bank_list(request):
    school = _school_of(request)
    reach = _bank_reach(request, school)
    if reach is None:
        return 403, MessageOut(detail=_NOT_BANKS)
    from django.db.models import Count, Q

    pairs = _in_view(request, _reachable_pairs(reach))
    subjects = dict(Subject.objects.filter(pk__in={s for s, _ in pairs}).values_list("pk", "name"))
    counts = {
        (row["subject_id"], row["level"]): row
        for row in QuestionBank.objects.filter(subject_id__in=subjects)
        .values("subject_id", "level")
        .annotate(
            in_use=Count("questions", filter=Q(questions__retired_at__isnull=True)),
            retired=Count("questions", filter=Q(questions__retired_at__isnull=False)),
        )
    }
    names = banks.level_names({level for _, level in pairs})
    rows = sorted(
        (
            BankRowOut(
                subject_id=s,
                subject=subjects[s],
                level=level,
                level_name=names.get(level, f"Level {level}"),
                in_use=counts.get((s, level), {}).get("in_use", 0),
                retired=counts.get((s, level), {}).get("retired", 0),
                may_write=reach.writes_bank(s, level),
            )
            for s, level in pairs
            if s in subjects
        ),
        key=lambda r: (r.level, r.subject.casefold()),
    )
    empty = ""
    if not rows:
        empty = (
            "You have no subject to teach this term yet. The principal says who teaches what, "
            "and your banks are the subjects and classes you are given."
            if not reach.reads_all
            else "No subject is taught by anybody this term yet, and no bank has a question."
        )
    return 200, BanksOut(term=_term_label(banks.current_term()), may_write=reach.writes_any, banks=rows, empty_because=empty)


@router.get("/banks/{int:subject_id}/{int:level}/", response={200: BankOut, 403: MessageOut, 404: MessageOut})
def bank_detail(request, subject_id: int, level: int):
    school = _school_of(request)
    reach = _bank_reach(request, school)
    if reach is None:
        return 403, MessageOut(detail=_NOT_BANKS)
    try:
        banks.require_read(request.user, school, subject_id, level, reach=reach)
    except banks.NotAllowed:
        return 404, MessageOut(detail="There is no such bank of yours here.")
    subject = Subject.objects.filter(pk=subject_id).first()
    if subject is None:
        return 404, MessageOut(detail="There is no such bank of yours here.")
    bank = banks.bank_of(subject_id, level)
    questions = list(Question.objects.filter(bank=bank).prefetch_related("options").order_by("retired_at", "-updated_at", "-id")) if bank else []
    used = banks.used_in(q.pk for q in questions)
    from files import service

    found = service.find_many(_keys_of(questions))
    level_name = banks.level_names({level}).get(level, f"Level {level}")
    return 200, BankOut(
        subject_id=subject.pk,
        subject=subject.name,
        level=level,
        level_name=level_name,
        may_write=reach.writes_bank(subject_id, level),
        readers=f"Only teachers of {subject.name} in {level_name}, the vice principal and the principal see this bank. "
        "Students never see a question until a test opens, and never see an answer.",
        questions=[_question_out(q, used, found) for q in questions],
    )


_WRITE = {200: QuestionOut, 403: MessageOut, 404: MessageOut, 422: MessageOut}


@router.post("/banks/{int:subject_id}/{int:level}/questions/", response=_WRITE)
def add_question(request, subject_id: int, level: int, payload: QuestionIn):
    school = _school_of(request)
    if _bank_reach(request, school) is None:
        return 403, MessageOut(detail=_NOT_BANKS)
    try:
        question = banks.add_as(request.user, school, subject_id, level, _draft(payload))
    except banks.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    except banks.Refused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, _question_out(question, {})


@router.post("/banks/{int:subject_id}/{int:level}/pictures/", response={200: PictureOut, 403: MessageOut, 422: MessageOut})
def add_picture(request, subject_id: int, level: int):
    """A picture for a question or one of its options, as a multipart `picture`: PNG, JPG
    or WebP, at most 5 MB. The one upload route for both: an option's picture is a
    question picture like any other, and the question names it on save.

    Read from `request.FILES` by hand, after the authority check, for the reason
    `academics.api.set_card_crest` gives. Answers with the key the question then names.
    """
    school = _school_of(request)
    reach = _bank_reach(request, school)
    if reach is None:
        return 403, MessageOut(detail=_NOT_BANKS)
    try:
        banks.require_write(request.user, school, subject_id, level, reach=reach)
    except banks.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    from files import service
    from files.kinds import Kind

    upload = request.FILES.get("picture")
    try:
        stored = service.accept(Kind.QUESTION_IMAGE, upload, by=request.user)
    except service.UploadRefused as exc:
        return 422, MessageOut(detail=str(exc))
    if stored.state == "failed":
        return 422, MessageOut(detail=stored.error)
    return 200, _picture(stored.key)


def banks_naming(key):
    """The banks with a question naming this picture, as its own or an option's."""
    return QuestionBank.objects.filter(Q(questions__image_key=key) | Q(questions__options__image_key=key)).distinct()


def _reads_picture(request, school, key) -> bool:
    """Does this login read a bank, or a test's questions, that names this picture, as a
    question's or an option's? The same answer for both: an option's picture follows the
    question's rules exactly."""
    if not access.can_read_banks(request.user, school):
        return False
    reach = banks.reach_now(request.user, school)
    for bank in banks_naming(key):
        if reach.reads_bank(bank.subject_id, bank.level):
            return True
    for test in Test.objects.filter(pk__in=paper.items_naming(key).values("test_id")):
        if setting.reads_questions(access.reach(request.user, school, test.term), test):
            return True
    # A picture just uploaded, not yet saved with a question: its uploader's.
    from files import service

    stored = service.find(key)
    named = banks_naming(key).exists() or paper.items_naming(key).exists()
    return stored is not None and not named and stored.uploaded_by_id == request.user.pk


@router.get("/pictures/{key}/{variant}", response={403: MessageOut, 404: MessageOut})
def picture(request, key: str, variant: str):
    school = _school_of(request)
    if not access.can_read_banks(request.user, school):
        return 403, MessageOut(detail=_NOT_BANKS)
    from files import service, views
    from files.kinds import Kind

    if variant not in ("full.webp", "small.webp") or len(key) != 32:
        return 404, MessageOut(detail="No such picture.")
    stored = service.find(key)
    if stored is None or stored.kind != Kind.QUESTION_IMAGE or not _reads_picture(request, school, key):
        return 404, MessageOut(detail="No such picture.")
    try:
        return views.send(stored, variant, cache_control=views.PRIVATE)
    except Http404:
        return 404, MessageOut(detail="No such picture.")


@router.get("/questions/{int:question_id}/", response={200: QuestionOut, 403: MessageOut, 404: MessageOut})
def question_detail(request, question_id: int):
    school = _school_of(request)
    if _bank_reach(request, school) is None:
        return 403, MessageOut(detail=_NOT_BANKS)
    try:
        question = banks.question_as(request.user, school, question_id)
    except banks.NotYours as exc:
        return 404, MessageOut(detail=str(exc))
    except banks.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    return 200, _question_out(question, banks.used_in([question.pk]))


@router.post("/questions/{int:question_id}/", response=_WRITE)
def edit_question(request, question_id: int, payload: QuestionIn):
    school = _school_of(request)
    if _bank_reach(request, school) is None:
        return 403, MessageOut(detail=_NOT_BANKS)
    try:
        question = banks.edit_as(request.user, school, question_id, _draft(payload), version=payload.version)
    except banks.NotYours as exc:
        return 404, MessageOut(detail=str(exc))
    except banks.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    except banks.Refused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, _question_out(question, banks.used_in([question.pk]))


@router.post("/questions/{int:question_id}/retire/", response=_WRITE)
def retire_question(request, question_id: int):
    school = _school_of(request)
    if _bank_reach(request, school) is None:
        return 403, MessageOut(detail=_NOT_BANKS)
    try:
        question = banks.retire_as(request.user, school, question_id)
    except banks.NotYours as exc:
        return 404, MessageOut(detail=str(exc))
    except banks.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    except banks.Refused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, _question_out(question, banks.used_in([question.pk]))


@router.post("/questions/{int:question_id}/delete/", response={200: MessageOut, 403: MessageOut, 404: MessageOut, 422: MessageOut})
def delete_question(request, question_id: int):
    school = _school_of(request)
    if _bank_reach(request, school) is None:
        return 403, MessageOut(detail=_NOT_BANKS)
    try:
        banks.delete_as(request.user, school, question_id)
    except banks.NotYours as exc:
        return 404, MessageOut(detail=str(exc))
    except banks.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    except banks.Refused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, MessageOut(detail="Deleted.")


# -- tests ---------------------------------------------------------------------------------


def _rows(tests):
    """Every test's row, in four queries whatever the number of tests."""
    tests = list(tests)
    ids = [t.pk for t in tests]
    sections, sizes, subjects = {}, {}, {}
    for s in TestSection.objects.filter(test_id__in=ids).select_related("bank", "bank__subject").order_by("position"):
        sections.setdefault(s.test_id, s)
        sizes[s.test_id] = sizes.get(s.test_id, 0) + s.question_count
        subjects.setdefault(s.test_id, []).append({"subject": s.bank.subject.name})
    classes = {}
    for a in TestAudience.objects.filter(test_id__in=ids).select_related("class_group"):
        classes.setdefault(a.test_id, []).append(ClassOut(id=a.class_group_id, name=a.class_group.name))
    names = banks.level_names({s.bank.level for s in sections.values()})
    out = []
    for t in tests:
        section = sections.get(t.pk)
        out.append(
            dict(
                id=t.pk,
                title=t.title,
                subject=section.bank.subject.name if section else "",
                level_name=names.get(section.bank.level, "") if section else "",
                classes=classes.get(t.pk, []),
                state=t.state,
                state_label=Test.State(t.state).label,
                opens_at=t.opens_at.isoformat(),
                closes_at=t.closes_at.isoformat(),
                opens=_worded(t.opens_at),
                closes=_worded(t.closes_at),
                duration=t.duration,
                size=sizes.get(t.pk, 0),
                code_set=bool(t.code_digest),
                set_by=t.created_by_name,
                mode=t.kind,
                mode_label=modes.describe(t, subjects.get(t.pk, [])),
            )
        )
    return out, sections


def _visible(request, school, tests):
    """The tests this login reaches. The administrator's are all, as summaries.

    Each test's subject and classes are read for all of them at once, so a teacher's
    list costs what a principal's does, whatever the number of tests.
    """
    tests = list(tests)
    ids = [t.pk for t in tests]
    subjects = dict(TestSection.objects.filter(test_id__in=ids, position=0).values_list("test_id", "bank__subject_id"))
    # A sitting of several subjects is listed only to who reads each of its banks, as its
    # own page is (`setting.reads_questions()`).
    bank_sets = {}
    for test_id, subject_id, level in TestSection.objects.filter(test_id__in=ids).values_list(
        "test_id", "bank__subject_id", "bank__level"
    ):
        bank_sets.setdefault(test_id, []).append((subject_id, level))
    classes = {}
    for test_id, class_id in TestAudience.objects.filter(test_id__in=ids).values_list("test_id", "class_group_id"):
        classes.setdefault(test_id, set()).add(class_id)
    out = []
    reaches = {}
    for t in tests:
        reach = reaches.get(t.term_id)
        if reach is None:
            reach = reaches[t.term_id] = access.reach(request.user, school, t.term)
        theirs = set(classes.get(t.pk, ()))
        if reach.sees_test_summaries or reach.reads_all:
            out.append(t)
        elif reach.class_pairs and (
            (
                setting.teaches_it(reach, t, subjects.get(t.pk), theirs)
                and all(reach.reads_bank(s, level) for s, level in bank_sets.get(t.pk, [])[1:])
            )
            or (t.created_by_id == request.user.pk and not theirs)
        ):
            out.append(t)
    return out


def _choices(request, reach) -> List[ChoiceOut]:
    if not reach.writes_any:
        return []
    from django.db.models import Count, Q

    groups = list(ClassGroup.objects.filter(is_active=True).order_by("level", "name"))
    if reach.writes_all:
        # A bank is one section's: Primary's Mathematics is not Secondary's.
        pairs = {
            (s, g.level)
            for s, section in Subject.objects.filter(is_active=True).values_list("pk", "section")
            for g in groups
            if group_of(g.section) == section
        }
    else:
        pairs = set(reach.bank_pairs)
    pairs = _in_view(request, pairs)
    in_use = {
        (row["subject_id"], row["level"]): row["n"]
        for row in QuestionBank.objects.values("subject_id", "level").annotate(
            n=Count("questions", filter=Q(questions__retired_at__isnull=True))
        )
    }
    subjects = dict(Subject.objects.filter(pk__in={s for s, _ in pairs}).values_list("pk", "name"))
    names = banks.level_names({level for _, level in pairs})
    out = []
    for s, level in pairs:
        if s not in subjects or not in_use.get((s, level)):
            continue
        classes = [ClassOut(id=g.pk, name=g.name) for g in groups if g.level == level and reach.teaches(s, g.pk)]
        if classes:
            out.append(
                ChoiceOut(
                    subject_id=s, subject=subjects[s], level=level, level_name=names.get(level, f"Level {level}"),
                    in_use=in_use[(s, level)], classes=classes,
                )
            )
    return sorted(out, key=lambda c: (c.level, c.subject.casefold()))


@router.get("/tests/", response={200: TestsOut, 403: MessageOut})
def test_list(request):
    school = _school_of(request)
    if not access.may_open_tests(request.user, school):
        return 403, MessageOut(detail=_NOT_TESTS)
    term = banks.current_term()
    reach = access.reach(request.user, school, term)
    tests = _visible(request, school, Test.objects.select_related("term").order_by("-opens_at", "-id")[:200])
    view = view_for(request)
    if not view.plain:
        levels = dict(
            TestSection.objects.filter(test__in=tests, position=0).values_list("test_id", "bank__level")
        )
        tests = [t for t in tests if group_of_level(levels.get(t.pk, 0)) in view.looking_at]
    rows, _ = _rows(tests)
    return 200, TestsOut(
        term=_term_label(term),
        summaries_only=reach.sees_test_summaries,
        may_set=reach.writes_any,
        approves=reach.approves,
        tests=[TestRowOut(**r) for r in rows],
        choices=_choices(request, reach),
    )


def _test_out(request, school, test) -> TestOut:
    reach = access.reach(request.user, school, test.term)
    [row], sections = _rows([test])
    section = sections.get(test.pk)
    items = list(TestItem.objects.filter(test=test).order_by("position"))
    history = [
        ChangeOut(
            what=f"{Test.State(c.from_state).label} to {Test.State(c.to_state).label}",
            by=c.by_name, note=c.note, at=_worded(c.at),
        )
        for c in TestStateChange.objects.filter(test=test)
    ] + [
        ChangeOut(what=f"{c.class_group_name} {c.kind}", by=c.by_name, note="", at=_worded(c.at))
        for c in TestAudienceChange.objects.filter(test=test)
    ]
    writes = reach.writes_all or (
        bool(reach.class_pairs) and setting.teaches_it(reach, test) and setting.writes_every_bank(reach, test)
    ) or (
        test.created_by_id == request.user.pk and bool(reach.class_pairs) and not row["classes"]
    )
    draft = test.state == Test.State.DRAFT
    # A sitting of several subjects numbers each subject's questions from 1, as its paper does.
    numbers = {}
    parts = list(test.sections.select_related("bank__subject").order_by("position"))
    if len(parts) > 1:
        names = {p.pk: p.bank.subject.name for p in parts}
        counted = {}
        for i in items:
            counted[i.section_id] = counted.get(i.section_id, 0) + 1
            numbers[i.pk] = (counted[i.section_id], names.get(i.section_id, ""))
    class_choices = []
    if writes and section:
        class_choices = [
            ClassOut(id=g.pk, name=g.name)
            for g in ClassGroup.objects.filter(is_active=True, level=section.bank.level).order_by("name")
            if reach.teaches(section.bank.subject_id, g.pk)
        ]
    return TestOut(
        **row,
        subject_id=section.bank.subject_id if section else 0,
        level=section.bank.level if section else 0,
        class_group_ids=[c.id for c in row["classes"]],
        question_count=section.question_count if section else 0,
        late_window=test.late_window,
        shuffle_questions=test.shuffle_questions,
        shuffle_options=test.shuffle_options,
        can_go_back=test.can_go_back,
        grid=test.grid,
        calculator=test.calculator,
        require_pin=test.require_pin,
        may_send_to_ca=test.may_send_to_ca,
        total_marks=sum(i.marks for i in items),
        items=[
            ItemOut(
                number=numbers.get(i.pk, (i.position + 1, ""))[0],
                subject=numbers.get(i.pk, (0, ""))[1],
                stem=i.stem,
                options=list(i.options),
                option_pictures=[shown_picture(p["key"], p["alt"]) for p in i.option_pictures()],
                correct_index=i.correct_index,
                marks=i.marks,
                explanation=i.explanation,
                topic=i.topic,
                picture_url=picture_url(i.image_key) if i.image_key else None,
                image_alt=i.image_alt,
                origin_question_id=i.origin_question_id,
                origin_version=i.origin_version,
            )
            for i in items
        ],
        history=history,
        may_edit=writes and draft,
        may_submit=writes and draft,
        may_withdraw=writes and test.state == Test.State.SUBMITTED,
        may_approve=reach.approves and test.state == Test.State.SUBMITTED,
        may_change_classes=writes and test.state in (Test.State.SUBMITTED, Test.State.PUBLISHED),
        may_delete=writes and draft and not TestStateChange.objects.filter(test=test).exists(),
        class_choices=class_choices,
        choice=_choice_summary(test, section) if writes and section else None,
    )


def _choice_summary(test, section) -> ChoiceSummaryOut:
    from . import choosing

    seen = choosing.view_of(test, section)
    return ChoiceSummaryOut(selection=section.selection, summary=seen.summary, problem=seen.problem)


_TEST = {200: TestOut, 403: MessageOut, 404: MessageOut, 422: MessageOut}


def _test_reader(request, school):
    """None, or the refusal for a login that may not open a test's own page."""
    if not access.may_open_tests(request.user, school):
        return 403, MessageOut(detail=_NOT_TESTS)
    if not access.can_read_banks(request.user, school):
        return 403, MessageOut(detail=_SUMMARY_ONLY)
    return None


def _draft_of(payload: TestIn) -> setting.TestDraft:
    return setting.TestDraft(**payload.model_dump())


@router.post("/tests/", response=_TEST)
def create_test(request, payload: TestIn):
    school = _school_of(request)
    refused = _test_reader(request, school)
    if refused:
        return refused
    try:
        test = setting.create_as(request.user, school, _draft_of(payload))
    except banks.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    except banks.Refused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, _test_out(request, school, test)


@router.get("/tests/{int:test_id}/", response=_TEST)
def test_detail(request, test_id: int):
    school = _school_of(request)
    refused = _test_reader(request, school)
    if refused:
        return refused
    try:
        test, _ = setting.test_as(request.user, school, test_id)
    except banks.NotYours as exc:
        return 404, MessageOut(detail=str(exc))
    except banks.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    return 200, _test_out(request, school, test)


def _act(request, test_id, act):
    school = _school_of(request)
    refused = _test_reader(request, school)
    if refused:
        return refused
    try:
        act(school)
        test, _ = setting.test_as(request.user, school, test_id)
    except banks.NotYours as exc:
        return 404, MessageOut(detail=str(exc))
    except banks.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    except banks.Refused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, _test_out(request, school, test)


@router.post("/tests/{int:test_id}/", response=_TEST)
def update_test(request, test_id: int, payload: TestIn):
    return _act(request, test_id, lambda school: setting.update_as(request.user, school, test_id, _draft_of(payload)))


@router.post("/tests/{int:test_id}/submit/", response=_TEST)
def submit_test(request, test_id: int):
    return _act(request, test_id, lambda school: setting.submit_as(request.user, school, test_id))


@router.post("/tests/{int:test_id}/withdraw/", response=_TEST)
def withdraw_test(request, test_id: int):
    return _act(request, test_id, lambda school: setting.withdraw_as(request.user, school, test_id))


@router.post("/tests/{int:test_id}/send-back/", response=_TEST)
def send_back_test(request, test_id: int, payload: NoteIn):
    return _act(request, test_id, lambda school: setting.send_back_as(request.user, school, test_id, payload.note))


@router.post("/tests/{int:test_id}/approve/", response=_TEST)
def approve_test(request, test_id: int):
    return _act(request, test_id, lambda school: setting.approve_as(request.user, school, test_id))


@router.post("/tests/{int:test_id}/classes/", response=_TEST)
def change_classes(request, test_id: int, payload: ClassesIn):
    return _act(
        request, test_id, lambda school: setting.change_classes_as(request.user, school, test_id, payload.class_group_ids)
    )


@router.post("/tests/{int:test_id}/delete/", response={200: MessageOut, 403: MessageOut, 404: MessageOut, 422: MessageOut})
def delete_test(request, test_id: int):
    school = _school_of(request)
    refused = _test_reader(request, school)
    if refused:
        return refused
    try:
        setting.delete_as(request.user, school, test_id)
    except banks.NotYours as exc:
        return 404, MessageOut(detail=str(exc))
    except banks.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    except banks.Refused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, MessageOut(detail="Deleted.")


# -- choosing a draft's questions ------------------------------------------------------------
#
# For who writes the test alone (`cbt.choosing`): its teacher, and the principal. The
# administrator is refused by `_test_reader()` before anything is read, and the vice
# principal, who reads every test but writes none, by `choosing` (404, as for any test
# that is not theirs to write).


def _choice_out(seen) -> PaperChoiceOut:
    from . import choosing

    test, section = seen.test, seen.section
    return PaperChoiceOut(
        test_id=test.pk,
        title=test.title,
        state=test.state,
        question_count=section.question_count,
        may_choose=test.state == Test.State.DRAFT,
        selection=section.selection,
        rest_from=section.rest_from,
        picked=[
            PickedOut(
                id=p.question_id,
                version=p.version,
                current_version=p.question.version,
                stem=p.question.stem,
                topic=p.question.topic,
                marks=p.question.marks,
                retired=p.question.retired_at is not None,
                edited=p.question.version != p.version,
            )
            for p in seen.picks
        ],
        topic_counts=[TopicCountOut(topic=c.topic, count=c.count) for c in seen.counts],
        topics=[TopicOut(topic=t, label=choosing.label(t), in_use=n) for t, n in seen.topics],
        summary=seen.summary,
        problem=seen.problem,
    )


_CHOICE = {200: PaperChoiceOut, 403: MessageOut, 404: MessageOut, 422: MessageOut}


@router.get("/tests/{int:test_id}/choice/", response=_CHOICE)
def test_choice(request, test_id: int):
    school = _school_of(request)
    refused = _test_reader(request, school)
    if refused:
        return refused
    from . import choosing

    try:
        seen = choosing.choice_as(request.user, school, test_id)
    except banks.NotYours as exc:
        return 404, MessageOut(detail=str(exc))
    except banks.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    return 200, _choice_out(seen)


@router.post("/tests/{int:test_id}/choice/", response=_CHOICE)
def choose(request, test_id: int, payload: PaperChoiceIn):
    school = _school_of(request)
    refused = _test_reader(request, school)
    if refused:
        return refused
    from . import choosing

    choice = choosing.Choice(
        selection=payload.selection,
        rest_from=payload.rest_from,
        picked=[p.model_dump() for p in payload.picked],
        topic_counts=[c.model_dump() for c in payload.topic_counts],
    )
    try:
        seen = choosing.choose_as(request.user, school, test_id, choice)
    except banks.NotYours as exc:
        return 404, MessageOut(detail=str(exc))
    except banks.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    except banks.Refused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, _choice_out(seen)


@router.get("/tests/{int:test_id}/choice/questions/", response={200: BankPageOut, 403: MessageOut, 404: MessageOut, 422: MessageOut})
def choice_questions(request, test_id: int, text: str = "", topic: Optional[str] = None, page: int = 1):
    """One page of the test's bank to tick from. `topic` absent is every topic; empty is
    the questions with no topic."""
    school = _school_of(request)
    refused = _test_reader(request, school)
    if refused:
        return refused
    from . import choosing

    try:
        found = choosing.bank_page_as(request.user, school, test_id, text=text, topic=topic, page=page)
    except banks.NotYours as exc:
        return 404, MessageOut(detail=str(exc))
    except banks.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    except banks.Refused as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, BankPageOut(
        questions=[
            BankQuestionOut(
                id=q.pk,
                version=q.version,
                stem=q.stem,
                options=[o.text for o in sorted(q.options.all(), key=lambda o: o.position)],
                correct_index=q.correct_index,
                marks=q.marks,
                topic=q.topic,
                has_picture=bool(q.image_key),
                option_image_alts=[o.image_alt for o in sorted(q.options.all(), key=lambda o: o.position)],
            )
            for q in found.questions
        ],
        total=found.total,
        page=found.page,
        pages=found.pages,
    )


# -- the mode: `docs/cbt.md`, step 6 ---------------------------------------------------------


class ModeIn(Schema):
    kind: str = "class"
    question_count: int = 0
    duration: int = 0
    calculator: bool = False
    #: Each subject after the test's own: `[{"subject_id", "question_count"}]`.
    subjects: List[dict] = []
    #: Keep these numbers as the school's for these subjects (`ExamFormat`).
    keep: bool = False


_MODE = {200: dict, 403: MessageOut, 404: MessageOut, 422: MessageOut}


def _mode(request, test_id, act):
    school = _school_of(request)
    refused = _test_reader(request, school)
    if refused:
        return refused
    try:
        return 200, act(school)
    except banks.NotYours as exc:
        return 404, MessageOut(detail=str(exc))
    except banks.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    except banks.Refused as exc:
        return 422, MessageOut(detail=str(exc))


@router.get("/tests/{int:test_id}/mode/", response=_MODE)
def test_mode(request, test_id: int):
    """The mode page: the test's mode and numbers, and the banks this login may add."""
    return _mode(request, test_id, lambda school: modes.view_as(request.user, school, test_id))


@router.post("/tests/{int:test_id}/mode/", response=_MODE)
def set_mode(request, test_id: int, payload: ModeIn):
    """Set a draft's mode. Refused once it is sent for approval; refused for a sitting of
    several subjects unless the principal or an exam officer sets it, from their own banks."""

    def act(school):
        modes.set_as(request.user, school, test_id, modes.ModeDraft(**payload.model_dump()))
        return modes.view_as(request.user, school, test_id)

    return _mode(request, test_id, act)


@router.get("/tests/{int:test_id}/preview/", response={200: dict, 403: MessageOut, 404: MessageOut, 409: MessageOut})
def preview(request, test_id: int):
    """The paper as one student would get it ("Try it as a student"): a fresh order each
    time, and no answer. `paper.for_device()`'s own dict, the one step 4 sends, passed on
    as it is: its shape is that function's (an option has `image` and `image_alt` only
    when it has a picture), so what is reviewed is byte for byte what a device gets."""
    school = _school_of(request)
    refused = _test_reader(request, school)
    if refused:
        return refused
    try:
        test, _ = setting.test_as(request.user, school, test_id)
    except banks.NotYours as exc:
        return 404, MessageOut(detail=str(exc))
    except banks.NotAllowed as exc:
        return 403, MessageOut(detail=str(exc))
    items = list(TestItem.objects.filter(test=test))
    if not items:
        return 409, MessageOut(detail="Its questions are drawn when it is sent for approval.")
    import secrets

    return 200, paper.for_device(test, items, secrets.token_hex(8), image_url=picture_url)


__all__ = ["router"]
