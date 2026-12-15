"""The live view of a running sitting, for whoever invigilates it. `docs/cbt.md`, "Live
invigilation".

One row per student of the test's classes (or of one of them): where they stand now, how
many questions have a current choice out of the paper's total, the deadline the server
holds (extra time included), and the flags the sitting log already counts. **A count
only**: never which questions, never an option, a choice or a score, and none of the
event history the full log carries.

Read by everybody who reads the sitting log, and by an invigilator named for this test
(`access.watches_live()`); anybody else is told there is no such test.

**Two statements for the rows whatever the size of the class**: the roster, with names
and admission numbers, and each student's latest attempt with everything about it worked
out by the database in correlated subqueries (extra minutes, when the computer holding it
was last heard from, answers counted, flags). The test (with its paper's size) and its
classes (with each one's latest hand control) are one statement each; what the access
check costs depends on who asks and never on the class. `cbt.tests.test_live` pins the
total at 40 students and at 300.

**Nothing is written.** The log's read closes attempts whose time is over
(`sitting.settle_all()`); this one, asked every fifteen seconds from several screens,
only says "Closed by the clock" for an attempt past its deadline and late window, which
the server closes the next time anything touches it.

**Online** is the server's own rule for a gap (`sitting.GAP_SECONDS`): the computer that
holds the attempt was heard from (`AttemptSession.last_seen_at`, moved by every heartbeat
and sync) no longer ago than that.
"""

from dataclasses import dataclass
from datetime import timedelta
from typing import List, Optional

from django.db.models import Count, Exists, IntegerField, OuterRef, Q, Subquery, Sum, Value
from django.db.models.fields.json import KT
from django.db.models.functions import Cast, Coalesce
from django.utils import timezone

from academics.models import ClassPlacement
from accounts.models import Membership, Role

from . import access, sitting
from .banks import NotYours
from .models import (
    AnswerEvent,
    Attempt,
    AttemptEvent,
    AttemptSession,
    SittingControl,
    Test,
    TestAudience,
    TestItem,
    TimeExtension,
)

#: How often the page asks again while the sitting runs.
REFRESH_SECONDS = 15

NOT_STARTED = "not_started"
WRITING = "writing"
OFFLINE = "offline"
SUBMITTED = "submitted"
CLOCK = "clock"
ENDED = "ended"

#: Offline first, then who has not started, then who is writing; who has finished last.
_ORDER = {OFFLINE: 0, NOT_STARTED: 1, WRITING: 2, SUBMITTED: 3, CLOCK: 3, ENDED: 3}

_NO_TEST = "There is no such test of yours here."


@dataclass
class Row:
    """One student's line. No item, option, choice or score: counts and times only."""

    student_id: int
    name: str
    admission_number: str
    class_name: str
    status: str
    number: int = 0
    answered: int = 0
    deadline: Optional[str] = None
    last_seen_at: Optional[str] = None
    submitted_at: Optional[str] = None
    extra_minutes: int = 0
    left_page: int = 0
    replaced: int = 0
    late_refused: int = 0


@dataclass
class Live:
    test: Test
    now: str
    questions: int
    classes: List[dict]
    class_id: Optional[int]
    rows: List[Row]
    summary: dict
    #: Should the page keep asking? Some attempt is still open, or a class is open and
    #: somebody in it has not started.
    live: bool
    #: Does this login read the full sitting log (a link to it), or only this view?
    may_read_log: bool
    refresh_seconds: int = REFRESH_SECONDS
    gap_seconds: int = sitting.GAP_SECONDS


def _iso(at):
    return at.isoformat() if at else None


def _count(model, **match):
    """The number of `model` rows for the attempt, as a correlated subquery."""
    return Coalesce(
        Subquery(
            model.objects.filter(attempt_id=OuterRef("pk"), **match)
            .values("attempt_id")
            .annotate(n=Count("pk"))
            .values("n"),
            output_field=IntegerField(),
        ),
        Value(0),
    )


def _attempts(test, chosen, placed):
    """Each student's latest attempt of this test in these classes, with what the view
    shows of it worked out in the same statement."""
    later_row = AnswerEvent.objects.filter(supersedes_id=OuterRef("pk"))
    # `sitting.counted_answers()`'s rule, counted: accepted, superseded by nobody and lost
    # to nobody, and a choice rather than a cleared answer.
    answered = (
        AnswerEvent.objects.filter(
            attempt_id=OuterRef("pk"), accepted=True, superseded_by__isnull=True, chosen__isnull=False
        )
        .filter(~Exists(later_row))
        .values("attempt_id")
        .annotate(n=Count("item_id", distinct=True))
        .values("n")
    )
    extra = (
        TimeExtension.objects.filter(
            test_id=OuterRef("test_id"), student_membership_id=OuterRef("student_membership_id"), number=OuterRef("number")
        )
        .values("student_membership_id")
        .annotate(n=Sum("minutes"))
        .values("n")
    )
    holding = AttemptSession.objects.filter(attempt_id=OuterRef("pk"), ended_at__isnull=True).values("last_seen_at")[:1]
    any_seen = AttemptSession.objects.filter(attempt_id=OuterRef("pk")).order_by("-last_seen_at").values("last_seen_at")[:1]
    late = (
        AttemptEvent.objects.filter(attempt_id=OuterRef("pk"), kind=AttemptEvent.Kind.LATE_REFUSED)
        .values("attempt_id")
        .annotate(n=Sum(Coalesce(Cast(KT("detail__count"), IntegerField()), Value(1))))
        .values("n")
    )
    return (
        Attempt.objects.filter(test=test)
        .filter(Q(class_group_id__in=chosen) | Q(student_membership_id__in=placed.values("student_membership_id")))
        .order_by("student_membership_id", "-number")
        .distinct("student_membership_id")
        .annotate(
            answered=Coalesce(Subquery(answered, output_field=IntegerField()), Value(0)),
            extra=Coalesce(Subquery(extra, output_field=IntegerField()), Value(0)),
            holding_seen=Subquery(holding),
            any_seen=Subquery(any_seen),
            left=_count(AttemptEvent, kind=AttemptEvent.Kind.LEFT_PAGE),
            swapped=_count(AttemptEvent, kind=AttemptEvent.Kind.REPLACED),
            late=Coalesce(Subquery(late, output_field=IntegerField()), Value(0)),
        )
        .values_list(
            "student_membership_id", "student_name", "admission_number", "class_group_name", "number",
            "base_deadline", "submitted_at", "ended_by", "answered", "extra", "holding_seen", "any_seen",
            "left", "swapped", "late",
        )
    )


def live_as(actor, school, test_id, class_id=None, now=None) -> Live:
    """The live view of this test's sitting, for all its classes or one."""
    now = now or timezone.now()
    questions = (
        TestItem.objects.filter(test_id=OuterRef("pk")).values("test_id").annotate(n=Count("pk")).values("n")
    )
    test = (
        Test.objects.select_related("term")
        .annotate(questions=Coalesce(Subquery(questions, output_field=IntegerField()), Value(0)))
        .filter(pk=test_id)
        .first()
        if access._here(school)
        else None
    )
    if test is None:
        raise NotYours(_NO_TEST)
    watches, may_read_log = access.live_access(actor, school, test)
    if not watches:
        raise NotYours(_NO_TEST)

    latest_control = (
        SittingControl.objects.filter(test_id=OuterRef("test_id"), class_group_id=OuterRef("class_group_id"))
        .order_by("-id")
        .values("kind")[:1]
    )
    published = test.state == Test.State.PUBLISHED
    in_window = test.opens_at <= now < test.closes_at
    classes = []
    for group_id, name, control in (
        TestAudience.objects.filter(test=test)
        .annotate(control=Subquery(latest_control))
        .order_by("class_group__name", "class_group_id")
        .values_list("class_group_id", "class_group__name", "control")
    ):
        is_open = published and (control == SittingControl.Kind.OPENED if control else in_window)
        classes.append({"id": group_id, "name": name, "open": is_open})
    if class_id is not None and class_id not in {c["id"] for c in classes}:
        raise NotYours("That class does not sit this test.")
    chosen = [class_id] if class_id is not None else [c["id"] for c in classes]
    names = {c["id"]: c["name"] for c in classes}

    placed = ClassPlacement.objects.filter(term_id=test.term_id, class_group_id__in=chosen)
    roster = (
        Membership.objects.filter(school=school, role=Role.STUDENT, pk__in=placed.values("student_membership_id"))
        .annotate(
            class_id=Subquery(placed.filter(student_membership_id=OuterRef("pk")).values("class_group_id")[:1])
        )
        .values_list("pk", "display_name", "user__full_name", "user__username", "reference", "class_id")
    )
    rows = {}
    for pk, display, full, username, reference, group_id in roster:
        rows[pk] = Row(
            student_id=pk,
            name=display or full or username,
            admission_number=" ".join((reference or "").split()),
            class_name=names.get(group_id, ""),
            status=NOT_STARTED,
        )

    late_window = timedelta(minutes=test.late_window)
    gap = timedelta(seconds=sitting.GAP_SECONDS)
    for (
        sid, name, number_typed, class_name, number, base, submitted, ended_by, answered, extra, holding, seen,
        left, swapped, late,
    ) in _attempts(test, chosen, placed):
        deadline = base + timedelta(minutes=extra)
        row = rows.get(sid) or Row(
            student_id=sid, name=name, admission_number=number_typed, class_name=class_name, status=NOT_STARTED
        )
        row.number = number
        row.answered = answered
        row.extra_minutes = extra
        row.deadline = _iso(deadline)
        row.submitted_at = _iso(submitted)
        row.left_page, row.replaced, row.late_refused = left, swapped, late
        last = holding or seen
        row.last_seen_at = _iso(last)
        if submitted is not None:
            row.status = {
                Attempt.EndedBy.STUDENT: SUBMITTED, Attempt.EndedBy.CLOCK: CLOCK,
            }.get(ended_by, ENDED)
        elif now >= deadline + late_window:
            # Over: the server closes it the next time anything touches it.
            row.status = CLOCK
            row.submitted_at = _iso(deadline + late_window)
        elif last is not None and now - last <= gap:
            row.status = WRITING
        else:
            row.status = OFFLINE
        rows[sid] = row

    ordered = sorted(rows.values(), key=lambda r: (_ORDER[r.status], r.name.casefold(), r.student_id))
    counts = {s: sum(1 for r in ordered if r.status == s) for s in _ORDER}
    summary = {
        "started": sum(1 for r in ordered if r.number),
        "writing": counts[WRITING],
        "offline": counts[OFFLINE],
        "submitted": counts[SUBMITTED] + counts[CLOCK] + counts[ENDED],
        "not_started": counts[NOT_STARTED],
    }
    still_open = summary["writing"] + summary["offline"] > 0
    can_start = summary["not_started"] > 0 and any(c["open"] for c in classes if c["id"] in chosen)
    return Live(
        test=test,
        now=_iso(now),
        questions=test.questions,
        classes=classes,
        class_id=class_id,
        rows=ordered,
        summary=summary,
        live=still_open or can_start,
        may_read_log=may_read_log,
    )


__all__ = ["CLOCK", "ENDED", "Live", "NOT_STARTED", "OFFLINE", "REFRESH_SECONDS", "Row", "SUBMITTED", "WRITING", "live_as"]
