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
- **The sections**: those ticked (`academics.sections.start_with()`). Later, only the
  administrator adds one here, and none is switched off here.
- **The subjects**: the usual list for each section and the state's language, only
  when that section has no subject at all.
- **The report card**: Ogun State's card for a school in Ogun
  (`results.ogun.set_template_as`, which brings its own four papers) where it runs JSS
  or SS, whose sheet it is; for primary and for any
  other state the standard card with 1st Test 20, 2nd Test 20 and Exam 60 on
  each subject in the term, where a subject has no paper yet.

The web address is the one change outside the school's schema: its `slug` and
its `Domain`, changed together.
"""

from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone

from academics.models import ClassGroup, Term
from academics.sections import start_with
from academics.services import can_set_up, create_class_group, create_term, set_current_term
from gradebook.models import Assessment, Subject
from schools import sections
from schools.models import Domain, School
from signup import addresses, nigeria


class NotAllowed(Exception):
    """The person asking may not set the school up."""


@dataclass
class Answers:
    state: str = ""
    address: str = ""
    nursery: int = 0
    primary: int = 0
    jss: int = 0
    ss: int = 0
    session: str = ""
    term: str = ""

    @property
    def arms(self):
        return {key: getattr(self, key) for key in nigeria.SECTION_OF}

    @property
    def sections(self):
        """The sections ticked, as `schools.sections` names them."""
        return [section for key, section in nigeria.SECTION_OF.items() if getattr(self, key)]

    def as_json(self):
        return {
            "state": self.state,
            "address": self.address,
            **self.arms,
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
        # Ticked first: the sections the school runs, or chose when it signed up.
        **{
            key: _arms(saved.get(key), 1 if section in sections.running(school) else 0)
            for key, section in nigeria.SECTION_OF.items()
        },
        session=session,
        term=term,
    )


def from_form(data, school, today=None) -> Answers:
    """The answers a post of the step's form gives. A section left unticked has no arms."""
    answers = answers_for(school, today)
    answers.state = (data.get("state") or "").strip()
    answers.address = (data.get("address") or "").strip().lower()
    for key in nigeria.SECTION_OF:
        setattr(answers, key, _arms(data.get(f"arms_{key}"), getattr(answers, key)) if data.get(f"{key}_on") else 0)
    adjust = data.get("adjust") or ""
    if adjust:
        section, _, way = adjust.partition("-")
        if section in nigeria.SECTION_OF:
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
    if not answers.sections:
        out["sections"] = "Tick at least one section."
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
    #: "The usual JSS and SS list": whose subjects those are.
    subject_list: str = ""
    existing: dict = field(default_factory=dict)


#: Each section as the subjects line names it.
_SHORT = {"nursery": "Nursery", "primary": "Primary", "jss": "JSS", "ss": "SS"}


def _wanted_subjects(answers: Answers) -> list:
    """`[(group, name, code, department)]` for every section ticked."""
    return [
        (group, *row)
        for group in sections.GROUPS
        if any(sections.group_of(s) == group for s in answers.sections)
        for row in nigeria.usual_subjects(group, answers.state, answers.arms)
    ]


def section_rows(answers: Answers) -> list:
    """The step's list of sections: what each is, whether it is ticked, and its arms."""
    return [
        {
            "key": key, "name": name, "low": name.lower(), "arms": getattr(answers, key) or 1,
            "on": bool(getattr(answers, key)), "years": SPAN[key],
        }
        for key, name, _years in nigeria.SECTIONS
    ]


#: Each section's levels, in one phrase.
SPAN = {
    "nursery": "Creche to Nursery 2", "primary": "Primary 1 to 6", "jss": "JSS 1 to 3", "ss": "SS 1 to 3",
}


def summary(answers: Answers, school=None) -> Summary:
    ticked = [_SHORT[key] for key, n in answers.arms.items() if n]
    named = " and ".join([", ".join(ticked[:-1]), ticked[-1]] if len(ticked) > 1 else ticked)
    ogun = answers.state == nigeria.OGUN and (answers.jss or answers.ss)
    return Summary(
        classes=len(nigeria.class_names(answers.arms, school)),
        class_range=nigeria.class_range(answers.arms, school),
        subjects=len(_wanted_subjects(answers)),
        session=answers.session,
        term=nigeria.TERM_NAMES.get(answers.term, ""),
        report_card="Ogun State" if ogun else "Standard",
        subject_list=f"The usual {named} list" if named else "",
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


def _classes(school, answers):
    have = {name.lower() for name in ClassGroup.objects.values_list("name", flat=True)}
    made = 0
    for name, level in nigeria.class_names(answers.arms, school):
        if name.lower() not in have:
            group = sections.group_of_level(level)
            section = group if group != sections.SECONDARY else sections.secondary_section(name, level)
            create_class_group(name, level, section=section)
            made += 1
    return made


def _subjects(answers):
    """The usual list for each section ticked that has no subject at all yet."""
    started = set(Subject.objects.values_list("section", flat=True))
    made = 0
    for group, name, code, department in _wanted_subjects(answers):
        if group not in started:
            Subject.objects.create(name=name, code=code, department=department, section=group)
            made += 1
    return made


def _standard_papers(term, *groups):
    """Two tests and the exam for each of these sections' subjects with no paper yet."""
    made = 0
    with_papers = set(Assessment.objects.filter(term=term).values_list("subject_id", flat=True))
    for subject in Subject.objects.filter(is_active=True, section__in=groups).exclude(pk__in=with_papers):
        Assessment.objects.bulk_create(
            Assessment(term=term, subject=subject, name=name, max_score=out_of, position=(i + 1) * 10)
            for i, (name, out_of) in enumerate(nigeria.STANDARD_PAPERS)
        )
        made += len(nigeria.STANDARD_PAPERS)
    return made


def _card(actor, school, answers, term):
    from results.models import CardTemplate
    from results.ogun import set_template_as

    if answers.state == nigeria.OGUN and sections.runs_secondary(school):
        set_template_as(actor, school, CardTemplate.OGUN)
        # The state sheet is JSS and SS; primary is on the Standard card.
        return _standard_papers(term, sections.PRIMARY)
    return _standard_papers(term, sections.PRIMARY, sections.SECONDARY)


def add_usual_subjects_as(actor, school, group: str) -> int:
    """The usual subjects for nursery or primary, switched on after setup, in one press.

    Only where the section has none, so it never adds to a list the school has made.
    Primary's come with the usual two tests and an exam in the current term.
    """
    if not can_set_up(actor, school):
        raise NotAllowed("Only the principal or the school administrator sets the school up.")
    if group not in sections.groups(school) or Subject.objects.filter(section=group).exists():
        return 0
    with transaction.atomic():
        rows = nigeria.usual_subjects(group, school.state or "")
        for name, code, department in rows:
            Subject.objects.create(name=name, code=code, department=department, section=group)
        term = Term.objects.filter(is_current=True).first()
        if group == sections.PRIMARY and term is not None:
            _standard_papers(term, group)
    return len(rows)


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
    # First, so the classes and subjects below land in sections that are on.
    start_with(actor, school, answers.sections)
    term = _term(answers)
    classes = _classes(school, answers)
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


__all__ = [
    "Answers", "Built", "NotAllowed", "add_usual_subjects_as", "answers_for", "build_as", "from_form", "problems", "save", "summary",
]
