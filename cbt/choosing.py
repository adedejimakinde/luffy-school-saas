"""How a draft's questions are chosen, and the paper that choice makes. `docs/cbt.md`, "Tests".

Three ways, kept on the draft's `TestSection` and resolved only when it is sent for
approval (`paper_for()`, called by `setting.submit_as()` inside its transaction and under
its lock on the test):

1. **At random from the whole bank** (`random`, the default): `setting.draw()`, as before.
2. **By topic** (`topics`): how many from each topic of the bank (`TestTopicCount`), at
   random within each. The questions with no topic count as one topic, "No topic". The
   counts add up to the test's number of questions.
3. **By hand** (`hand`): the questions ticked (`TestPick`) are always on the paper; the
   rest come at random from the whole bank or (`rest_from`) from the topics counted, and
   then the ticked and the counted add up to the number of questions.

**Nothing is swapped quietly.** A ticked question retired or edited since it was ticked, a
topic without enough questions in use, a count that no longer adds up: sending is refused
with one sentence naming the problem (`problem()`), and the draft page shows the same
sentence before the teacher sends. A ticked question is copied as it is now, and only if it
is still the version that was ticked.

**Who chooses.** Only who writes the test (`setting._test_for(write=True)`): its teacher,
a teacher of its subject to one of its classes, and the principal. The vice principal reads
the paper once it is sent, and the administrator never sees a question (the routes refuse
them before this module is reached, and this module asks again). Every question named is
looked up in the test's own bank, on the school's own connection, so a choice can never
name another bank's question or another school's (and the database says so too: trigger
`a_ticked_question_is_from_its_tests_bank`).

Sending back or withdrawing returns the test to draft and leaves all of this as it was, so
the teacher adjusts and sends again.
"""

import random
from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from django.db import transaction
from django.db.models import Count

from .banks import Refused, live_questions, plain
from .models import MAX_TOPIC, Question, Test, TestPick, TestSection, TestTopicCount

Selection = TestSection.Selection
RestFrom = TestSection.RestFrom

#: Questions on one page of the bank, when ticking by hand.
PAGE_SIZE = 20
#: The longest search a teacher types.
MAX_SEARCH = 100
#: As much of a question as a sentence quotes.
QUOTED = 60

NO_TOPIC = "No topic"


def label(topic) -> str:
    """What a topic is called on the page: its own name, or "No topic"."""
    return topic or NO_TOPIC


def quoted(stem) -> str:
    """A question as a sentence names it: its first words, on one line, in quotation marks."""
    text = " ".join(str(stem or "").split())
    if len(text) > QUOTED:
        text = text[: QUOTED - 1].rstrip() + "…"
    return f"“{text}”"


def _n(count, one, many=None) -> str:
    return f"{count} {one if count == 1 else (many or one + 's')}"


# -- what a choice is ------------------------------------------------------------------------


@dataclass
class Choice:
    """What the teacher sent from the page, before it is checked."""

    selection: str = Selection.RANDOM
    rest_from: str = RestFrom.BANK
    #: `[{"id": question id, "version": the version they ticked}]`
    picked: Sequence[dict] = field(default_factory=list)
    #: `[{"topic": "Algebra", "count": 5}]`; `""` is "No topic".
    topic_counts: Sequence[dict] = field(default_factory=list)


def _from_topics(section) -> bool:
    return section.selection == Selection.TOPICS or (
        section.selection == Selection.HAND and section.rest_from == RestFrom.TOPICS
    )


def _by_name(topic) -> tuple:
    """Topics by name, as the page lists them, with "No topic" last."""
    return (topic == "", topic.casefold(), topic)


def pool_of(section):
    """The questions in use a section draws from: its bank's, and in an exam mode only
    those with four options, A to D (`docs/cbt.md`, step 6: "A to E questions are left
    out"). A class test draws from every question in use, as before."""
    rows = live_questions(section.bank)
    if section.test.kind != Test.Kind.CLASS:
        rows = rows.filter(option_count=4)
    return rows


def topics_in(section, exclude=()) -> List[tuple]:
    """`[(topic, questions in use)]` a section draws from, by name, with "No topic" last. One query."""
    rows = pool_of(section).exclude(pk__in=list(exclude)).values("topic").annotate(n=Count("id"))
    return sorted(((r["topic"], r["n"]) for r in rows), key=lambda p: _by_name(p[0]))


def problem(section, picks, counts, *, in_use: int, by_topic: dict) -> str:
    """Why this choice cannot make a paper now, in one sentence, or `""`.

    `picks` carry their questions; `in_use` and `by_topic` are the bank's questions in use
    **not ticked**, in all and by topic. Pure, so `paper_for()` asks it of the very rows it
    then draws from, and the draft page of a count it reads.
    """
    count = section.question_count
    if section.selection == Selection.RANDOM:
        return "" if in_use >= count else _too_few(in_use, count)
    ticked = list(picks) if section.selection == Selection.HAND else []
    if section.selection == Selection.HAND:
        if not ticked:
            return "No question is ticked yet: tick the ones you want, or choose another way."
        for pick in ticked:
            question = pick.question
            if question.bank_id != section.bank_id:
                return f"The question {quoted(question.stem)} is not in this test's bank."
            if question.retired_at is not None:
                return f"The question {quoted(question.stem)} has been retired since you ticked it."
            if question.version != pick.version:
                return f"The question {quoted(question.stem)} has been edited since you ticked it."
            if section.test.kind != Test.Kind.CLASS and question.option_count != 4:
                return (
                    f"The question {quoted(question.stem)} has options A to E, and this test takes "
                    "questions with A to D only."
                )
        if len(ticked) > count:
            return f"You ticked {len(ticked)} questions, and this test has {count}."
    rest = count - len(ticked)
    if _from_topics(section):
        total = sum(c.count for c in counts)
        if total != rest:
            if ticked:
                return (
                    f"The ticked questions and the topics add up to {len(ticked) + total}, "
                    f"and this test has {count}."
                )
            return f"The topics add up to {total}, and this test has {_n(count, 'question')}."
        for c in counts:
            have = by_topic.get(c.topic, 0)
            if have < c.count:
                besides = " besides the ones you ticked" if ticked else ""
                return (
                    f"{quoted(label(c.topic))} has {_n(have, 'question')} in use{besides}, "
                    f"and this test asks for {c.count} from it."
                )
        return ""
    if ticked and in_use < rest:
        return (
            f"The bank has {_n(in_use, 'more question')} in use besides the ones you ticked, "
            f"and this test needs {rest} more."
        )
    return ""


def _too_few(have, count) -> str:
    from .setting import too_few

    return too_few(have, count)


def summary(section, picks, counts) -> str:
    """How the questions are chosen, in a sentence, for the test's own page."""
    named = ", ".join(f"{label(c.topic)} {c.count}" for c in counts)
    if section.selection == Selection.TOPICS:
        return f"By topic: {named}." if counts else "By topic, with no topic counted yet."
    if section.selection == Selection.HAND:
        ticked = len(picks)
        rest = section.question_count - ticked
        if not ticked:
            return "By hand, with no question ticked yet."
        if rest <= 0:
            return f"By hand: {_n(ticked, 'question')} ticked."
        if _from_topics(section):
            where = f"from {named}" if counts else "from topics not counted yet"
        else:
            where = "from the whole bank"
        return f"By hand: {ticked} ticked, and the other {rest} at random {where}."
    return "At random from the whole bank."


# -- reading and saving a draft's choice --------------------------------------------------------


@dataclass
class ChoiceView:
    test: Test
    section: TestSection
    picks: list
    counts: list
    #: `[(topic, questions in use)]` in the bank, ticked ones included.
    topics: list
    problem: str
    summary: str


def _picks(section) -> list:
    return list(TestPick.objects.filter(section=section).select_related("question").order_by("id"))


def view_of(test, section) -> ChoiceView:
    """The choice as the page shows it. A fixed number of statements, whatever the bank."""
    picks = _picks(section)
    counts = sorted(TestTopicCount.objects.filter(section=section), key=lambda c: _by_name(c.topic))
    topics = topics_in(section)
    ticked = {p.question_id for p in picks} if section.selection == Selection.HAND else set()
    if ticked:
        left = dict(topics_in(section, exclude=ticked))
    else:
        left = dict(topics)
    said = problem(section, picks, counts, in_use=sum(left.values()), by_topic=left) if test.state == Test.State.DRAFT else ""
    return ChoiceView(test, section, picks, counts, topics, said, summary(section, picks, counts))


def _section(test):
    """The section the choose page works on: the test's first subject. In a UTME-style
    sitting the other subjects draw at random from their banks (`docs/cbt.md`, step 6)."""
    section = test.sections.select_related("bank", "bank__subject").first()
    if section is not None:
        section.test = test
    return section


def choice_as(actor, school, test_id) -> ChoiceView:
    """How this test's questions are chosen. Only for who writes the test."""
    from .setting import _test_for

    test, _ = _test_for(actor, school, test_id, write=True)
    return view_of(test, _section(test))


def _whole(value, what) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        raise Refused(f"{what} is a whole number.")


def choose_as(actor, school, test_id, choice: Choice) -> ChoiceView:
    """Keep the teacher's choice on the draft. Nothing is drawn until it is sent.

    Refused, with a sentence: a question not in this test's bank, a retired one newly
    ticked, more ticked than the test has, a topic the bank has no question in, and counts
    that do not add up. A ticked question retired or edited **since** it was ticked is kept
    as it was ticked, so the rest of the choice can still be saved; the page and the send
    both name it.
    """
    from .setting import _test_for

    with transaction.atomic():
        test, _ = _test_for(actor, school, test_id, write=True, lock=True)
        if test.state != Test.State.DRAFT:
            raise Refused("A test's questions are chosen while it is a draft. Withdraw it from approval first.")
        section = _section(test)
        if choice.selection not in Selection.values:
            raise Refused("Choose how the questions are chosen.")
        if choice.rest_from not in RestFrom.values:
            raise Refused("Choose where the questions you do not tick come from.")
        selection, rest_from = choice.selection, choice.rest_from
        count = section.question_count

        picked = {}
        for entry in (choice.picked or []) if selection == Selection.HAND else []:
            entry = entry if isinstance(entry, dict) else {}
            question_id = _whole(entry.get("id"), "A question's number")
            picked.setdefault(question_id, _whole(entry.get("version"), "A question's version"))
        if len(picked) > count:
            raise Refused(f"You ticked {len(picked)} questions, and this test has {count}.")
        # Looked up in this test's bank alone: another bank's question, or an id that is a
        # question only at another school, is not here.
        questions = Question.objects.filter(pk__in=list(picked), bank=section.bank).in_bulk()
        had = set(TestPick.objects.filter(section=section).values_list("question_id", flat=True))
        for question_id, version in picked.items():
            question = questions.get(question_id)
            if question is None:
                raise Refused("A question you ticked is not in this test's bank.")
            if question.retired_at is not None and question_id not in had:
                raise Refused(f"The question {quoted(question.stem)} is retired, so it cannot be ticked.")
            if test.kind != Test.Kind.CLASS and question.option_count != 4 and question_id not in had:
                raise Refused(
                    f"The question {quoted(question.stem)} has options A to E, and this test takes questions "
                    "with A to D only."
                )
            if not 1 <= version <= question.version:
                raise Refused(f"Open the questions again: {quoted(question.stem)} has changed.")

        counts = {}
        from_topics = selection == Selection.TOPICS or (selection == Selection.HAND and rest_from == RestFrom.TOPICS)
        for entry in (choice.topic_counts or []) if from_topics else []:
            entry = entry if isinstance(entry, dict) else {}
            topic = plain(entry.get("topic", ""), limit=MAX_TOPIC, what="The topic", required=False, lines=False)
            n = _whole(entry.get("count"), f"The number from {quoted(label(topic))}")
            if not 0 <= n <= count:
                raise Refused(f"The number from {quoted(label(topic))} is 0 to {count}.")
            if n:
                counts[topic] = counts.get(topic, 0) + n
        if from_topics:
            known = dict(topics_in(section))
            for topic in counts:
                if topic not in known:
                    raise Refused(f"No question in use has the topic {quoted(label(topic))}.")
            total = sum(counts.values()) + len(picked)
            if total != count:
                if picked:
                    raise Refused(
                        f"The ticked questions and the topics add up to {total}, and this test has {count}."
                    )
                raise Refused(f"The topics add up to {total}, and this test has {_n(count, 'question')}.")

        TestPick.objects.filter(section=section).delete()
        TestTopicCount.objects.filter(section=section).delete()
        TestPick.objects.bulk_create(
            TestPick(section=section, question_id=question_id, version=version) for question_id, version in picked.items()
        )
        TestTopicCount.objects.bulk_create(
            TestTopicCount(section=section, topic=topic, count=n) for topic, n in sorted(counts.items())
        )
        section.selection = selection
        section.rest_from = rest_from if selection == Selection.HAND else RestFrom.BANK
        section.save(update_fields=["selection", "rest_from"])
    return view_of(test, section)


def forget(section) -> None:
    """Back to the whole bank at random: for a draft moved to another bank (`update_as()`)."""
    TestPick.objects.filter(section=section).delete()
    TestTopicCount.objects.filter(section=section).delete()
    section.selection = Selection.RANDOM
    section.rest_from = RestFrom.BANK


# -- the bank, a page at a time ------------------------------------------------------------------


@dataclass
class BankPage:
    questions: list
    total: int
    page: int
    pages: int


def bank_page_as(actor, school, test_id, *, text="", topic: Optional[str] = None, page=1) -> BankPage:
    """One page of the test's bank's questions in use, to tick: by text, by topic, or all.

    Paged, never the whole bank: a count and one page, whatever its size. `topic` None is
    every topic; `""` is the questions with no topic.
    """
    from .setting import _test_for

    test, _ = _test_for(actor, school, test_id, write=True)
    if test.state != Test.State.DRAFT:
        raise Refused("A test's questions are chosen while it is a draft. Withdraw it from approval first.")
    section = _section(test)
    rows = pool_of(section)
    text = plain(text, limit=MAX_SEARCH, what="The search", required=False, lines=False)
    if text:
        rows = rows.filter(stem__icontains=text)
    if topic is not None:
        rows = rows.filter(topic=plain(topic, limit=MAX_TOPIC, what="The topic", required=False, lines=False))
    total = rows.count()
    pages = max(1, -(-total // PAGE_SIZE))
    try:
        page = min(max(1, int(page)), pages)
    except (TypeError, ValueError):
        page = 1
    start = (page - 1) * PAGE_SIZE
    questions = list(rows.order_by("id").prefetch_related("options")[start : start + PAGE_SIZE])
    return BankPage(questions, total, page, pages)


# -- the paper -----------------------------------------------------------------------------------


def paper_for(section, *, rng=None) -> list:
    """The questions this section's choice gives, to copy into the test, or `Refused`.

    Called by `setting.submit_as()` with the test locked. The ticked questions are locked
    too, so an edit or a retirement of one waits until the send is done rather than
    slipping between the check and the copy. The check is asked of the very rows drawn
    from. At random from the whole bank is `setting.draw()`, unchanged; by topic or by
    hand, the paper is shuffled once, so the ticked questions are not all at the start.
    """
    from .setting import draw

    rng = rng or random.SystemRandom()
    if section.selection == Selection.RANDOM:
        return draw(section.bank, section.question_count, rng=rng, pool=pool_of(section))
    picks = list(TestPick.objects.filter(section=section).order_by("id")) if section.selection == Selection.HAND else []
    locked = (
        Question.objects.select_for_update().filter(pk__in=[p.question_id for p in picks]).prefetch_related("options").in_bulk()
    )
    for pick in picks:
        pick.question = locked[pick.question_id]
    counts = list(TestTopicCount.objects.filter(section=section).order_by("topic"))
    taken = {p.question_id for p in picks}
    pool = [q for q in pool_of(section).prefetch_related("options").order_by("id") if q.pk not in taken]
    by_topic = {}
    for question in pool:
        by_topic.setdefault(question.topic, []).append(question)
    said = problem(
        section, picks, counts, in_use=len(pool), by_topic={t: len(qs) for t, qs in by_topic.items()}
    )
    if said:
        raise Refused(said)
    chosen = [p.question for p in picks]
    if _from_topics(section):
        for c in counts:
            chosen += rng.sample(by_topic[c.topic], c.count)
    else:
        chosen += rng.sample(pool, section.question_count - len(chosen))
    rng.shuffle(chosen)
    return chosen


__all__ = [
    "BankPage",
    "Choice",
    "ChoiceView",
    "NO_TOPIC",
    "PAGE_SIZE",
    "bank_page_as",
    "choice_as",
    "choose_as",
    "forget",
    "label",
    "paper_for",
    "pool_of",
    "problem",
    "quoted",
    "summary",
    "topics_in",
    "view_of",
]
