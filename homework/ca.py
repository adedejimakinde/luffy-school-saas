"""An assignment's marks into CA: the preview, and the send. `cbt.ca`'s rules, for an assignment.

1. The teacher picks a CA part: an `Assessment` of the assignment's subject and term. On the
   Oyo State sheet, only School test or Teacher test.
2. Each mark is `round_half_up(mark / maximum x max_score)`, a whole number.
3. **The preview writes nothing.** For each pupil it says the mark in CA now, the mark that
   would go there, and what the send would do.
4. **The send is a caller of `gradebook.services.set_score_as()`**, never a second write
   path, with the version the preview showed. A pupil with no mark gets no call: no zero,
   ever. A class whose results are submitted or released is refused by the gradebook.

**What is written is what was previewed.** The send carries what the preview showed, and if
a mark or a CA score has moved since, it is refused whole and the teacher looks again.
**Every replace is asked for**: `confirm_replace` is needed whenever one CA mark would be
written over, whoever wrote it.
"""

from collections import Counter
from dataclasses import dataclass, field
from typing import List, Optional

from django.db import transaction
from django.db.models import Max

from accounts.models import Membership, Role
from cbt.ca import columns_for, lock_of, may_go_into
from cbt.marking import round_half_up

from . import access
from .marking import students_in
from .models import SentToCA, SentToCALine
from .posting import NotYours, Refused, name_of
from .work import Standing, standings

Outcome = SentToCALine.Outcome
Existing = SentToCA.Existing

LOOK_AGAIN = "Marks have changed since your preview. Look at the preview again, then send."
NOT_YOURS = "Marks are sent to CA by a teacher of the class and subject, or by the principal."
#: What a line would do. `new`, `replace` and `same` are the preview's own words.
NEW, REPLACE, SAME = "new", "replace", "same"


@dataclass
class Line:
    student_id: int
    name: str
    #: Out of the assignment's maximum, and the same out of the CA part's.
    earned: Optional[int]
    mark: Optional[int]
    #: The mark in CA now, and its version.
    current: Optional[int]
    version: Optional[int]
    will: str
    locked_state: str = ""


@dataclass
class Preview:
    post: object
    assessment: object
    existing: str
    lines: List[Line] = field(default_factory=list)

    @property
    def counts(self) -> dict:
        return dict(Counter(line.will for line in self.lines))

    @property
    def replaces(self) -> int:
        return self.counts.get(REPLACE, 0)


def _sendable(actor, school, post_id):
    found = access.post_for_staff(actor, school, post_id)
    if found is None:
        return None
    post, here = found
    principal = Role.PRINCIPAL.value in access.roles_of(actor, school)
    if not (principal or here.teaches(post.subject_id, post.class_group_id)):
        raise NotYours(NOT_YOURS)
    if not post.is_assignment:
        raise Refused("A note has no marks to send.")
    return post


def parts_as(actor, school, post_id):
    """The CA parts this assignment's marks may go into, or None if there is no such post here."""
    post = _sendable(actor, school, post_id)
    return None if post is None else columns_for(post.term_id, post.subject_id)


def _part(post, assessment_id):
    from gradebook.models import Assessment

    found = Assessment.objects.filter(pk=assessment_id, term_id=post.term_id, subject_id=post.subject_id).first()
    if found is None:
        raise Refused(f"Choose one of {post.subject_name}'s CA parts for this term.")
    if not may_go_into(found):
        raise Refused(
            "On the Oyo State sheet an assignment's marks go into the School test or the Teacher test, "
            "and into no other part."
        )
    return found


def _preview(school, post, assessment, existing) -> Preview:
    from gradebook.models import Score

    if existing not in Existing.values:
        raise Refused("Say whether a mark already in CA is kept or replaced.")
    here = students_in(post.class_group_id, post.term, school)
    have = {student: s for (_, student), s in standings([post]).items()}
    scores = {
        s.student_membership_id: s
        for s in Score.objects.filter(assessment=assessment, student_membership_id__in=list(here))
    }
    out = Preview(post, assessment, existing)
    for student_id, name in sorted(here.items(), key=lambda pair: (pair[1].casefold(), pair[0])):
        given = have.get(student_id, Standing()).mark
        now = scores.get(student_id)
        line = Line(
            student_id, name, earned=given.mark if given else None, mark=None,
            current=now.value if now else None, version=now.version if now else None, will=Outcome.NO_MARK.value,
        )
        if given is not None:
            line.mark = round_half_up(given.mark, post.max_mark, assessment.max_score)
            line.locked_state = lock_of(assessment, student_id, post.class_group_id)
            if line.locked_state:
                line.will = Outcome.LOCKED.value
            elif now is None:
                line.will = NEW
            elif now.value == line.mark:
                line.will = SAME
            elif existing == Existing.KEEP:
                line.will = Outcome.KEPT.value
            else:
                line.will = REPLACE
        out.lines.append(line)
    return out


def preview_as(actor, school, post_id, assessment_id, existing):
    """What a send would do, for every pupil in the arm. Writes nothing."""
    post = _sendable(actor, school, post_id)
    return None if post is None else _preview(school, post, _part(post, assessment_id), existing)


def _role_word(actor, school) -> str:
    return "principal" if Role.PRINCIPAL.value in access.roles_of(actor, school) else "teacher"


def send_as(actor, school, post_id, assessment_id, existing, shown, *, confirm_replace=False):
    """Send what the preview showed. `shown` is `{student id: {"earned", "mark", "current",
    "version"}}` for every pupil on it, as the preview gave them."""
    from gradebook import services as gradebook

    post = _sendable(actor, school, post_id)
    if post is None:
        return None
    shown = {int(student): seen or {} for student, seen in (shown or {}).items()}
    with transaction.atomic():
        # One send at a time for one assignment.
        type(post).objects.select_for_update().get(pk=post.pk)
        assessment = _part(post, assessment_id)
        preview = _preview(school, post, assessment, existing)
        as_shown = {
            line.student_id: (line.earned, line.mark, line.current, line.version) for line in preview.lines
        }
        if as_shown != {
            student: (seen.get("earned"), seen.get("mark"), seen.get("current"), seen.get("version"))
            for student, seen in shown.items()
        }:
            raise Refused(LOOK_AGAIN)
        if not any(line.earned is not None for line in preview.lines):
            raise Refused("Nobody in this class has a mark yet, so there is nothing to send.")
        if preview.replaces and not confirm_replace:
            n = preview.replaces
            raise Refused(
                f"{n} mark{' is' if n == 1 else 's are'} in {assessment.name} already. The preview shows the old "
                "and the new mark: confirm that the new ones replace them, or keep the old ones."
            )
        number = (SentToCA.objects.filter(post=post).aggregate(n=Max("number"))["n"] or 0) + 1
        send = SentToCA.objects.create(
            post=post, assessment=assessment, assessment_name=assessment.name, max_score=assessment.max_score,
            out_of=post.max_mark, existing=existing, number=number, by_id=actor.pk, by_name=name_of(actor),
            role=_role_word(actor, school),
        )
        students = {
            m.pk: m
            for m in Membership.objects.filter(school=school, role=Role.STUDENT, pk__in=list(as_shown))
            .select_related("school", "user")
        }
        SentToCALine.objects.bulk_create(
            _sent(gradebook, actor, send, assessment, line, students[line.student_id]) for line in preview.lines
        )
    return send


def _sent(gradebook, actor, send, assessment, line, student) -> SentToCALine:
    """Write one pupil's mark, or say why not. The mark went as it was previewed or not at all."""
    row = SentToCALine(
        send=send, student_membership_id=line.student_id, student_name=line.name, earned=line.earned,
        mark=line.mark, previous_value=line.current, previous_version=line.version,
    )
    if line.will == Outcome.NO_MARK:
        row.outcome = Outcome.NO_MARK
    elif line.will == SAME:
        row.outcome, row.detail = Outcome.KEPT, "Already this mark."
    elif line.will == Outcome.KEPT:
        row.outcome = Outcome.KEPT
    else:
        # A class already locked is asked too: the gradebook's own answer is what is written.
        try:
            gradebook.set_score_as(actor, assessment, student, line.mark, expected_version=line.version)
            row.outcome = Outcome.WRITTEN
        except (gradebook.MarksLocked, gradebook.NotAssignedToMark) as exc:
            row.outcome, row.detail = Outcome.LOCKED, str(exc)[:300]
        except gradebook.ScoreChangedMeanwhile as exc:
            row.outcome, row.detail = Outcome.CHANGED_MEANWHILE, str(exc)[:300]
        except gradebook.NotAllowedToMark as exc:
            raise NotYours(str(exc))
        except gradebook.GradebookError as exc:
            # Such as a subject this class no longer takes: its own sentence, on this pupil's line.
            row.outcome, row.detail = Outcome.LOCKED, str(exc)[:300]
    return row


def last_sends(post) -> list:
    """What was sent before, newest first, for the assignment's page."""
    return list(SentToCA.objects.filter(post=post).order_by("-number")[:5])


__all__ = ["Preview", "last_sends", "parts_as", "preview_as", "send_as"]
