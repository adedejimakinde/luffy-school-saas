"""A practice paper, drawn at random from the live questions, and the anonymous counts.

**Only live questions are ever drawn**: a draft or a retired one is never sent, not
even its id. The paper carries each question's answer and explanation, because the
test is marked in the browser, with no network, and reviewed there at the end
(`static/practice/app.js`). Nothing a candidate does is sent back except the two
counts below.

**A picture travels with its question** (`practice.pictures`): the stem's under
`picture`, and each option's on the option, so it follows its option through the shuffle,
each as `{src, small, alt, width, height, small_width}`. A question or option with no
picture is sent exactly as before, with no `picture` key at all. A question naming a
picture that is no longer there, or that could not be drawn, is not drawn into a paper:
a missing picture never stands between a candidate and an answer.

**The day a question is first drawn is kept** (`first_served_on`), and nothing else about
the paper: from then on a candidate may have answered it, so the import that made it can
no longer be undone (`practice.staging.undo`).
"""

import random

from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from files import service

from . import pictures
from .models import IMAGE_FIELDS, PracticeCount, PracticeQuestion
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


def _picture(found, key, alt):
    return {**pictures.shown(found[key]), "alt": alt}


def _option(question, i, found):
    option = {"index": i, "text": question.options[i]}
    key, alt = question.option_pictures[i]
    if key:
        option["picture"] = _picture(found, key, alt)
    return option


def _item(question, found=None):
    order = [0, 1, 2, 3]
    _random.shuffle(order)
    item = {
        "id": question.id,
        "topic": question.topic,
        "stem": question.stem,
        # `index` is the option's own letter (0 for A); the list is in the order drawn.
        "options": [_option(question, i, found) for i in order],
        "answer": question.answer_index,
        "explanation": question.explanation,
    }
    if question.stem_image:
        item["picture"] = _picture(found, question.stem_image, question.stem_image_alt)
    return item


def _drawable(subject):
    """The ids of the subject's live questions whose every picture is there, and those pictures.

    The pictures are looked up only when a question names one, in one query.
    """
    rows = list(PracticeQuestion.objects.live().filter(subject=subject).values_list("id", *IMAGE_FIELDS))
    keys = sorted({k for row in rows for k in row[1:] if k})
    found = service.find_many(keys) if keys else {}
    return [row[0] for row in rows if all(pictures.usable(found, k) for k in row[1:] if k)], found


def draw(mode, subjects):
    """The paper: each subject's questions at random, its options shuffled, and the time allowed.

    A subject with fewer live questions than the UTME's count gives what it has; a
    subject with none refuses the paper, with the subject's name.
    """
    sections = []
    for slug in subjects_for(mode, subjects):
        subject = BY_SLUG[slug]
        ids, shown = _drawable(slug)
        if not ids:
            raise NoQuestions(f"There are no {subject.name} questions yet. Try another subject.")
        chosen = _random.sample(ids, min(subject.questions, len(ids)))
        found = PracticeQuestion.objects.live().in_bulk(chosen)
        items = [_item(found[pk], shown) for pk in chosen if pk in found]
        sections.append({"subject": slug, "name": subject.name, "items": items})
    served = [item["id"] for section in sections for item in section["items"]]
    PracticeQuestion.objects.filter(pk__in=served, first_served_on__isnull=True).update(first_served_on=timezone.localdate())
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
