"""A practice paper, drawn at random from the live questions, and the anonymous counts.

**Only live questions are ever drawn**: a draft or a retired one is never sent, not
even its id. The paper carries each question's answer and explanation, because the
test is marked in the browser, with no network, and reviewed there at the end
(`static/practice/app.js`). Nothing a candidate does is sent back except the two
counts below.
"""

import random

from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from . import availability
from .models import PracticeCount, PracticeQuestion
from .subjects import BY_SLUG, ENGLISH, MOCK_CHOICES, SECONDS_PER_QUESTION

_random = random.SystemRandom()


class Refused(ValueError):
    """A paper or a count asked for in a shape the practice does not have."""


class NoQuestions(Refused):
    """A subject with no live question yet: there is nothing to draw."""


def subjects_for(mode, subjects):
    """The subjects a request names, checked: one subject, or English and three others in a mock."""
    if not isinstance(subjects, (list, tuple)) or not all(isinstance(s, str) for s in subjects):
        raise Refused("Name the subjects as a list.")
    if mode == PracticeCount.Mode.SUBJECT:
        if len(subjects) != 1 or subjects[0] not in BY_SLUG:
            raise Refused("Choose one subject.")
        return [subjects[0]]
    if mode == PracticeCount.Mode.MOCK:
        others = [s for s in subjects if s != ENGLISH]
        if len(others) != MOCK_CHOICES or len(set(others)) != MOCK_CHOICES or any(s not in BY_SLUG for s in others):
            raise Refused(f"A full mock is Use of English and {MOCK_CHOICES} other subjects.")
        return [ENGLISH, *others]
    raise Refused("Choose one subject or a full mock.")


def _item(question):
    order = [0, 1, 2, 3]
    _random.shuffle(order)
    options = question.options
    return {
        "id": question.id,
        "topic": question.topic,
        "stem": question.stem,
        # `index` is the option's own letter (0 for A); the list is in the order drawn.
        "options": [{"index": i, "text": options[i]} for i in order],
        "answer": question.answer_index,
        "explanation": question.explanation,
    }


def draw(mode, subjects):
    """The paper: each subject's questions at random, its options shuffled, and the time allowed.

    A subject with fewer live questions than the UTME's count gives what it has; a
    subject with none refuses the paper, with the subject's name. A full mock refuses a
    subject that has fewer live questions than the public threshold.
    """
    slugs = subjects_for(mode, subjects)
    if mode == PracticeCount.Mode.MOCK:
        # The mock offers only the subjects that are public (`practice.availability`), so a
        # request cannot reach round the page for one that is not.
        open_slugs = availability.public_slugs()
        for slug in slugs:
            if slug not in open_slugs:
                raise Refused(f"{BY_SLUG[slug].name} is not in the full mock yet. Choose another subject.")
    sections = []
    for slug in slugs:
        subject = BY_SLUG[slug]
        ids = list(PracticeQuestion.objects.live().filter(subject=slug).values_list("id", flat=True))
        if not ids:
            raise NoQuestions(f"There are no {subject.name} questions yet. Try another subject.")
        chosen = _random.sample(ids, min(subject.questions, len(ids)))
        found = PracticeQuestion.objects.live().in_bulk(chosen)
        items = [_item(found[pk]) for pk in chosen if pk in found]
        sections.append({"subject": slug, "name": subject.name, "items": items})
    total = sum(len(section["items"]) for section in sections)
    return {"mode": mode, "sections": sections, "seconds": total * SECONDS_PER_QUESTION}


EVENTS = ("started", "finished")


def count(event, mode, subjects):
    """Add one to today's `started` or `finished` for each subject. Nothing else is written."""
    if event not in EVENTS:
        raise Refused("Say whether a test started or finished.")
    slugs = subjects_for(mode, subjects)
    day = timezone.localdate()
    for slug in slugs:
        for attempt in range(2):
            try:
                with transaction.atomic():
                    PracticeCount.objects.get_or_create(day=day, subject=slug, mode=mode)
                    PracticeCount.objects.filter(day=day, subject=slug, mode=mode).update(**{event: F(event) + 1})
                break
            except IntegrityError:
                # Two first counts of the day at once: the other made the row, so add to it.
                if attempt:
                    raise
    return slugs
