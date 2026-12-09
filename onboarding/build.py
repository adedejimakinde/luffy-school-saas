"""Step 1, "Your school": the answers, and what Continue makes from them.

## The answers are kept as they are typed

Every change on the step is saved to `School.setup_answers` (autosave), so a
proprietor who closes the page comes back to what they had chosen. Nothing in
the school's own tables changes until Continue.

## Continue makes only what is missing

`build_as()` can run again without doing anything twice, so a second Continue,
a double tap, or coming back to the step after adding a class by hand is safe:

- **The term**: the chosen session and term, with the usual Nigerian dates
  (`signup.nigeria.dates_of`), made current, but only when no term is current
  yet. A school already teaching a term keeps it.
- **The classes**: each one the arms call for that does not exist yet. None is
  removed: a class with no arm chosen any more is left for the office.
- **The subjects**: the usual JSS and SS list and the state's language, only
  when the school has no subject at all.
- **The report card**: Ogun State's card for a school in Ogun
  (`results.ogun.set_template_as`, which brings its own four papers); for any
  other state the standard card with 1st Test 20, 2nd Test 20 and Exam 60 on
  each subject in the term, where a subject has no paper yet.

The web address is the one change outside the school's schema: its `slug` and
its `Domain`, changed together.
"""

from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone

from academics.models import ClassGroup, Term
from academics.services import can_set_up, create_class_group, create_term, set_current_term
from gradebook.models import Assessment, Subject
from schools.models import Domain, School
from signup import addresses, nigeria


class NotAllowed(Exception):
    """The person asking may not set the school up."""


@dataclass
class Answers:
    state: str = ""
    address: str = ""
    jss: int = 0
    ss: int = 0
    session: str = ""
    term: str = ""

    @property
    def arms(self):
        return {"jss": self.jss, "ss": self.ss}

    def as_json(self):
        return {
            "state": self.state,
            "address": self.address,
            "jss": self.jss,
            "ss": self.ss,
            "session": self.session,
            "term": self.term,
        }


def _arms(value, default):
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return max(0, min(nigeria.MAX_ARMS, n))


def answers_for(school, today=None) -> Answers:
    """What the step shows: what was saved, else sensible first answers."""
    today = today or timezone.localdate()
    saved = school.setup_answers or {}
    now = nigeria.term_for(today)
    session = saved.get("session") or now.session
    term = saved.get("term") or now.name
    if term not in nigeria.TERM_NAMES:
        term = now.name
    return Answers(
        state=saved.get("state") or school.state or "",
        address=saved.get("address") or school.slug,
        jss=_arms(saved.get("jss"), 1),
        ss=_arms(saved.get("ss"), 1),
        session=session,
        term=term,
    )


def from_form(data, school, today=None) -> Answers:
    """The answers a post of the step's form gives. A section left unticked has no arms."""
    answers = answers_for(school, today)
    answers.state = (data.get("state") or "").strip()
    answers.address = (data.get("address") or "").strip().lower()
    answers.jss = _arms(data.get("arms_jss"), answers.jss) if data.get("jss_on") else 0
    answers.ss = _arms(data.get("arms_ss"), answers.ss) if data.get("ss_on") else 0
    adjust = data.get("adjust") or ""
    if adjust:
        section, _, way = adjust.partition("-")
        if section in ("jss", "ss"):
            n = getattr(answers, section) + (1 if way == "up" else -1)
            setattr(answers, section, max(1, min(nigeria.MAX_ARMS, n)))
    if data.get("session"):
        answers.session = data["session"].strip()
    if data.get("term") in nigeria.TERM_NAMES:
        answers.term = data["term"]
    return answers


def save(school, answers: Answers):
    """Autosave: the answers only, never the school's own tables."""
    school.setup_answers = answers.as_json()
    School.objects.filter(pk=school.pk).update(setup_answers=school.setup_answers)


def problems(school, answers: Answers, today=None) -> dict:
    """Each answer that cannot be used, by field, as a sentence."""
    out = {}
    if answers.state not in nigeria.STATES:
        out["state"] = "Choose your school's state."
    problem = addresses.problem_with(answers.address, school=school)
    if problem:
        out["address"] = problem
    if not answers.jss and not answers.ss:
        out["sections"] = "Tick Junior secondary, Senior secondary or both."
    sessions = set(nigeria.session_choices(today or timezone.localdate()))
    if answers.session not in sessions:
        out["session"] = "Choose the session."
    return out


@dataclass
class Summary:
    """The "What we will set up" box beside the step."""

    classes: int
    class_range: str
    subjects: int
    session: str
    term: str
    report_card: str
    existing: dict = field(default_factory=dict)


def summary(answers: Answers) -> Summary:
    return Summary(
        classes=len(nigeria.class_names(answers.arms)),
        class_range=nigeria.class_range(answers.arms),
        subjects=len(nigeria.subjects_for(answers.arms, answers.state)),
        session=answers.session,
        term=nigeria.TERM_NAMES.get(answers.term, ""),
        report_card="Ogun State" if answers.state == nigeria.OGUN else "Standard",
    )


@dataclass
class Built:
    term: Term
    classes_made: int
    subjects_made: int
    papers_made: int
    moved_to: str = ""


def _term(answers):
    current = Term.objects.filter(is_current=True).first()
    if current is not None:
        return current
    dates = nigeria.dates_of(answers.session, answers.term)
    term = Term.objects.filter(session=dates.session, name=dates.name).first()
    if term is None:
        term = create_term(dates.session, dates.name, dates.starts_on, dates.ends_on)
    return set_current_term(term)


def _classes(answers):
    have = {name.lower() for name in ClassGroup.objects.values_list("name", flat=True)}
    made = 0
    for name, level in nigeria.class_names(answers.arms):
        if name.lower() not in have:
            create_class_group(name, level)
            made += 1
    return made


def _subjects(answers):
    if Subject.objects.exists():
        return 0
    made = 0
    for name, code, department in nigeria.subjects_for(answers.arms, answers.state):
        Subject.objects.create(name=name, code=code, department=department)
        made += 1
    return made


def _standard_papers(term):
    made = 0
    with_papers = set(Assessment.objects.filter(term=term).values_list("subject_id", flat=True))
    for subject in Subject.objects.filter(is_active=True).exclude(pk__in=with_papers):
        Assessment.objects.bulk_create(
            Assessment(term=term, subject=subject, name=name, max_score=out_of, position=(i + 1) * 10)
            for i, (name, out_of) in enumerate(nigeria.STANDARD_PAPERS)
        )
        made += len(nigeria.STANDARD_PAPERS)
    return made


def _card(actor, school, answers, term):
    from results.models import CardTemplate
    from results.ogun import set_template_as

    if answers.state == nigeria.OGUN:
        set_template_as(actor, school, CardTemplate.OGUN)
        return 0
    return _standard_papers(term)


def _move(school, label):
    """Give the school the address `label`: its slug and its primary `Domain`."""
    if label == school.slug:
        return ""
    host = addresses.host_for(label)
    School.objects.filter(pk=school.pk).update(slug=label)
    Domain.objects.filter(tenant_id=school.pk, is_primary=True).update(domain=host)
    if not Domain.objects.filter(tenant_id=school.pk, is_primary=True).exists():
        Domain.objects.create(tenant=school, domain=host, is_primary=True)
    school.slug = label
    return host


@transaction.atomic
def build_as(actor, school, answers: Answers) -> Built:
    """Continue on step 1. The caller has checked `problems()` is empty."""
    if not can_set_up(actor, school):
        raise NotAllowed("Only the principal or the school administrator sets the school up.")
    term = _term(answers)
    classes = _classes(answers)
    subjects = _subjects(answers)
    papers = _card(actor, school, answers, term)
    moved = _move(school, answers.address)
    now = timezone.now()
    School.objects.filter(pk=school.pk).update(
        state=answers.state, setup_answers=answers.as_json(), school_step_done_at=now
    )
    school.state = answers.state
    school.setup_answers = answers.as_json()
    school.school_step_done_at = now
    return Built(term=term, classes_made=classes, subjects_made=subjects, papers_made=papers, moved_to=moved)


__all__ = ["Answers", "Built", "NotAllowed", "answers_for", "build_as", "from_form", "problems", "save", "summary"]
