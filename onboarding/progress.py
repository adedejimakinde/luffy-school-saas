"""The three setup steps, and which are done, read from the school's own tables.

A school that signed itself up (`signup`, `docs/signup.md`) lands here, and so
does one the platform made: one setup flow for both.

1. **Your school**: its state, web address, sections and arms, session and term.
   Continue makes the classes, the term, the subjects and the report card
   (`onboarding.build`).
2. **Add students**: the Excel roll (`accounts.bulk`), or "Add them later".
3. **Invite teachers**: the join link and email invitations (`signup.join`).
   Finish ends setup whether or not anybody has joined yet.

## Done means the data is there

No step is ticked by hand. Each is a question asked of the tables that hold
the thing the step makes: step 1 is done when a term is current and a class
and a subject exist, not when somebody pressed Continue. The two "later"
answers are the only facts written for the purpose (`School.students_later_at`,
and Finish writing `setup_completed_at`).

## One statement, uncached

`read()` is one `SELECT json_build_object(...)`, like `home.facts`. It is not
cached, for the reason `home.facts.load()` already gives for a school still
being set up: a step should show done the moment it is. So the cost is **one
statement per page for an administrator whose school is not yet set up, and
none for anybody else**. `for_request()` keeps the answer on the request, so
the setup chip in the top bar and the page under it share one read.

## The first time every step holds is written down

`School.setup_completed_at` records when setup was first finished: every step
found done, or Finish pressed on step 3. After that the chip is gone and
sign-in stops sending the administrator to the steps, without reading
anything: "a finished setup never redirects again" holds even if a class is
later deleted.

## Tenant safety

The statement names tenant tables bare, so it reads whichever schema the
connection is on, and `read()` refuses to run on any schema but the school's
own. Shared tables (`accounts_membership`) are read with `school_id = %s`.
"""

from dataclasses import dataclass, field
from typing import Optional

from django.db import connection
from django.utils import timezone
from django_tenants.utils import schema_context

from accounts.models import Role

#: Who may open Start here and the step pages: the school administrator and
#: the principal. The steps are mostly the administrator's to do, and several
#: of them (inviting staff, importing the roll) are the administrator's alone,
#: but a principal must be able to see where setup stands and open any step;
#: a step the viewer cannot do says who does it (`Step.doers`).
ONBOARDING_ROLES = frozenset({Role.ADMIN.value, Role.PRINCIPAL.value})

#: Who setup is brought to while it is unfinished: signing in lands them on
#: Start here, the top bar carries the setup chip, and the dashboard opens
#: with the next-step card. The administrator only. The principal's dashboard
#: says how far setup has got and links Start here, without the push.
LEAD_ROLES = frozenset({Role.ADMIN.value})


#: Who can do each kind of step, by the authority each page already asks.
_SETUP = frozenset({Role.ADMIN.value, Role.PRINCIPAL.value})  # academics.services.SETUP_ROLES
_GRANTING = frozenset({Role.ADMIN.value})  # accounts.models.MEMBERSHIP_GRANTING_ROLES


@dataclass(frozen=True)
class Step:
    key: str
    title: str
    #: One line under the title wherever the step is named.
    detail: str
    icon: str
    why: str
    href: str
    minutes: int
    #: The roles that can do this step's work, and who to name to anybody else.
    doers: frozenset = _SETUP
    done_by: str = "your principal or school administrator"


STEPS = (
    Step(
        key="school",
        title="Your school",
        detail="Your sections and classes, this term and your subjects",
        icon="i-calendar",
        why="We make your classes, this term and your subjects from it, and set up the report card for your state.",
        href="/start/school/",
        minutes=3,
    ),
    Step(
        key="students",
        title="Add students",
        detail="Upload your Excel list, or add them later",
        icon="i-people",
        why="Registers list the students in a class, and each report card is one student's.",
        href="/start/students/",
        minutes=5,
        doers=_GRANTING,
        done_by="your school administrator",
    ),
    Step(
        key="teachers",
        title="Invite teachers",
        detail="Share one link. You approve each teacher",
        icon="i-staff",
        why="Teachers take the register and enter marks themselves, so the office does not have to type them.",
        href="/start/teachers/",
        minutes=2,
        doers=_GRANTING,
        done_by="your school administrator",
    ),
)

BY_KEY = {step.key: step for step in STEPS}


@dataclass
class StepState:
    step: Step
    number: int
    state: str  # "done", "next" or "todo"
    status: str = ""

    @property
    def done(self):
        return self.state == "done"


@dataclass
class Progress:
    steps: list
    facts: dict
    complete: bool
    next: Optional[StepState] = None
    total: int = len(STEPS)
    done: int = 0
    minutes_left: int = 0
    by_key: dict = field(default_factory=dict)

    @property
    def percent(self):
        return round(self.done * 100 / self.total)

    @property
    def register_taken(self):
        return bool(self.facts.get("registers"))


# -- the statement -------------------------------------------------------------

_STEPS_SQL = """
SELECT json_build_object(
    'term', EXISTS (SELECT 1 FROM academics_term WHERE is_current),
    'classes', (SELECT count(*) FROM academics_classgroup WHERE is_active),
    'subjects', (SELECT count(*) FROM gradebook_subject WHERE is_active),
    'teachers', (
        SELECT count(*) FROM accounts_membership
        WHERE school_id = %(school)s AND role = 'teacher' AND status IN ('active', 'invited')
    ),
    'students', (
        SELECT count(*) FROM accounts_membership
        WHERE school_id = %(school)s AND role = 'student' AND status IN ('active', 'invited')
    ),
    'registers', EXISTS (SELECT 1 FROM attendance_register)
)
"""


class WrongSchema(RuntimeError):
    """`read()` was asked about one school on another school's connection."""


def read(school) -> dict:
    """The facts the steps are judged on: one statement, in the school's schema.

    On the school's own host the connection is already there. Anywhere else
    (the portal's sign-in, the platform's handover page) the statement runs
    inside `schema_context` and the connection goes back where it was."""
    if connection.schema_name == school.schema_name:
        return _read_here(school)
    with schema_context(school.schema_name):
        return _read_here(school)


def _read_here(school) -> dict:
    if connection.schema_name != school.schema_name:
        raise WrongSchema(f"Asked about {school.schema_name} on {connection.schema_name}.")
    with connection.cursor() as cursor:
        cursor.execute(_STEPS_SQL, {"school": school.pk})
        (facts,) = cursor.fetchone()
    facts["students_later"] = school.students_later_at is not None
    facts["finished"] = school.setup_completed_at is not None
    return facts


# -- judging the steps ---------------------------------------------------------


def _is_done(key: str, f: dict) -> bool:
    return {
        "school": f["term"] and f["classes"] > 0 and f["subjects"] > 0,
        "students": f["students"] > 0 or f.get("students_later", False),
        "teachers": f["teachers"] > 0,
    }[key]


def _plural(n, one, many=None):
    return f"{n} {one if n == 1 else (many or one + 's')}"


def _status(key: str, f: dict) -> str:
    """What is there now, in a few words."""
    if key == "school":
        if not f["classes"]:
            return "No classes yet"
        return f"{_plural(f['classes'], 'class', 'classes')}, {_plural(f['subjects'], 'subject')}"
    if key == "students":
        if f["students"]:
            return _plural(f["students"], "student")
        return "To add later" if f.get("students_later") else "No students yet"
    if f["teachers"]:
        return f"{_plural(f['teachers'], 'teacher')} invited or joined"
    return "No teachers yet"


def judge(facts: dict) -> Progress:
    """The steps' states from the facts. Pure, so every rule is testable alone.

    The next step is the first not done, in order. Setup is complete when every
    step is done, or when Finish was pressed (`facts["finished"]`)."""
    states = []
    for number, step in enumerate(STEPS, 1):
        state = "done" if _is_done(step.key, facts) else "todo"
        states.append(StepState(step, number, state, _status(step.key, facts)))
    nxt = next((s for s in states if s.state == "todo"), None)
    if nxt is not None:
        nxt.state = "next"
    complete = facts.get("finished", False) or all(s.done for s in states)
    return Progress(
        steps=states,
        facts=facts,
        complete=complete,
        next=nxt,
        done=sum(s.done for s in states),
        minutes_left=sum(s.step.minutes for s in states if not s.done),
        by_key={s.step.key: s for s in states},
    )


def may_do(step: Step, roles) -> bool:
    """Whether somebody holding `roles` can do this step's work themselves."""
    return bool(set(roles) & step.doers)


def progress_for(school) -> Progress:
    """Read, judge, and write down the first time it was all done."""
    progress = judge(read(school))
    if progress.complete and school.setup_completed_at is None:
        now = timezone.now()
        type(school).objects.filter(pk=school.pk, setup_completed_at__isnull=True).update(
            setup_completed_at=now
        )
        school.setup_completed_at = now
    return progress


def is_onboarding(roles) -> bool:
    """Whether setup is brought to this person (`LEAD_ROLES`)."""
    return bool(set(roles) & LEAD_ROLES)


def for_request(request) -> Optional[Progress]:
    """The steps for the administrator on this request while setup is not
    finished, else None. Read once per request and kept on it."""
    if hasattr(request, "_onboarding_progress"):
        return request._onboarding_progress
    school = getattr(request, "school", None)
    progress = None
    if (
        school is not None
        and school.setup_completed_at is None
        and is_onboarding(getattr(request, "school_roles", ()))
    ):
        progress = progress_for(school)
        if progress.complete:
            # Finished on this very read: from here on it is a finished school.
            progress = None
    request._onboarding_progress = progress
    return progress


__all__ = [
    "BY_KEY",
    "LEAD_ROLES",
    "ONBOARDING_ROLES",
    "Progress",
    "STEPS",
    "Step",
    "StepState",
    "WrongSchema",
    "for_request",
    "is_onboarding",
    "judge",
    "progress_for",
    "may_do",
    "read",
]
