"""How far the schools that signed themselves up have got: the platform's funnel.

Six stages, each counted from the tables, never from a tick:

1. **Signed up**: a sign-up form was sent (`SignUp`), not counting someone who
   already had an account (they were sent to sign in, `service.start`).
2. **Verified**: the email code was typed (`SignUp.verified_at`).
3. **Step 1 done**: the school's arms, term and subjects were made
   (`School.school_step_done_at`, written by `onboarding.build`).
4. **Students added**: the school has at least one student.
5. **Teachers invited**: a teacher was invited, or asked through the join link.
6. **First register**: at least one register was taken (`attendance_register`,
   in the school's own schema).

Beside the funnel, the same sign-ups counted by where they came from: by their
answer to "How did you hear about Classnode?" and by the `utm_source` of their
first visit (`by_heard`, `by_source`).

Counted over the sign-ups started in the last `days`. The last stage reads one
table in each school's schema, all in one statement, and only for the schools
that reached "Students added": nobody takes a register for a class with no
children in it.
"""

from collections import Counter
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Optional

from django.db import connection
from django.utils import timezone

from accounts.models import Membership, Role
from schools.models import School

from .models import HeardFrom, JoinRequest, SignUp

#: The windows the page offers, in days. The first is the default.
WINDOWS = (30, 7, 90, 365)

STAGES = (
    ("signed_up", "Signed up", "Sent the sign-up form"),
    ("verified", "Verified", "Typed the code from the email"),
    ("step_one", "Step 1 done", "Arms, term and subjects made"),
    ("students", "Students added", "At least one student"),
    ("teachers", "Teachers invited", "Invited, or asked through the join link"),
    ("register", "First register", "At least one register taken"),
)


@dataclass
class Stage:
    key: str
    title: str
    detail: str
    n: int
    #: Of the first stage, as a whole percent, or None when nobody signed up.
    of_all: Optional[int]
    #: Of the stage before it, as a whole percent.
    of_last: Optional[int]


@dataclass
class Row:
    """One sign-up, for the list under the funnel."""

    signup: SignUp
    school: Optional[School]
    reached: set = field(default_factory=set)

    @property
    def furthest(self) -> str:
        for key, title, _ in reversed(STAGES):
            if key in self.reached:
                return title
        return STAGES[0][1]


@dataclass
class Funnel:
    days: int
    stages: list
    rows: list
    #: (answer, how many), most first: "How did you hear", and `utm_source`.
    by_heard: list = field(default_factory=list)
    by_source: list = field(default_factory=list)


def _counted(values, blank):
    """(value, n) for each distinct value, most first, then by name; a blank as `blank`, last."""
    counts = Counter(values)
    none = counts.pop("", 0)
    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0].lower()))
    return ordered + ([(blank, none)] if none else [])


def _pct(part: int, whole: int) -> Optional[int]:
    return round(100 * part / whole) if whole else None


def _with_registers(schools) -> set:
    """The ids of `schools` with at least one register: one statement for all."""
    if not schools:
        return set()
    quote = connection.ops.quote_name
    parts, params = [], []
    for school in schools:
        parts.append(f"SELECT %s WHERE EXISTS (SELECT 1 FROM {quote(school.schema_name)}.attendance_register)")
        params.append(school.pk)
    with connection.cursor() as cursor:
        cursor.execute(" UNION ALL ".join(parts), params)
        return {row[0] for row in cursor.fetchall()}


def funnel(days: int = WINDOWS[0], *, now=None, limit: int = 50) -> Funnel:
    now = now or timezone.now()
    signups = list(
        SignUp.objects.filter(created_at__gte=now - timedelta(days=days), existing_account=False)
        .select_related("school")
        .order_by("-created_at")
    )
    schools = {s.school_id: s.school for s in signups if s.verified_at and s.school_id and s.school is not None}
    ids = list(schools)
    with_students = set(
        Membership.objects.filter(school_id__in=ids, role=Role.STUDENT).values_list("school_id", flat=True).distinct()
    )
    with_teachers = set(
        Membership.objects.filter(school_id__in=ids, role=Role.TEACHER).values_list("school_id", flat=True).distinct()
    ) | set(JoinRequest.objects.filter(school_id__in=ids).values_list("school_id", flat=True).distinct())
    with_registers = _with_registers([schools[pk] for pk in ids if pk in with_students])

    rows = []
    for signup in signups:
        row = Row(signup=signup, school=schools.get(signup.school_id))
        row.reached.add("signed_up")
        if signup.verified_at:
            row.reached.add("verified")
        if row.school is not None:
            pk = row.school.pk
            if row.school.school_step_done_at:
                row.reached.add("step_one")
            for key, found in (("students", with_students), ("teachers", with_teachers), ("register", with_registers)):
                if pk in found:
                    row.reached.add(key)
        rows.append(row)

    stages, first, last = [], None, None
    for key, title, detail in STAGES:
        n = sum(1 for row in rows if key in row.reached)
        first = n if first is None else first
        stages.append(Stage(key, title, detail, n, _pct(n, first), _pct(n, last) if last is not None else None))
        last = n
    labels = dict(HeardFrom.choices)
    return Funnel(
        days=days,
        stages=stages,
        rows=rows[:limit],
        by_heard=_counted((labels.get(s.heard_from, s.heard_from) for s in signups), "Not said"),
        by_source=_counted((s.utm_source for s in signups), "No utm_source"),
    )


__all__ = ["STAGES", "WINDOWS", "Funnel", "funnel"]
