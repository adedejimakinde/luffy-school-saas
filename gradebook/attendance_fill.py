"""Fill the Oyo State sheet's Attendance part from the register.

`docs/oyo-template.md`. A school setting, **off by default**
(`ReportCardSettings.fill_attendance_from_register`). When it is on, a subject
teacher can fill a class's Attendance marks on their sheet in one press:

    mark = days present / days opened x 10, rounded half up to a whole mark

Days present are the register's count for the card (`attendance.summary.for_the_card()`,
to the term's attendance cut-off) and days opened the term's declared school days
(`Term.school_days`), the two figures the sheet prints. So 57 of 60 days is 9.5,
which is 10, and 55 of 60 is 9.17, which is 9.

**Only empty cells are filled.** A mark already there was typed by a teacher, or
filled before and then corrected, and a press never overwrites it. Every mark it
writes is an ordinary mark: entered through `services.set_score()` with the same
guards, and editable on the grid until the class is approved.
"""

from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

from django.db import transaction

from academics.models import ClassPlacement

from . import assignments, services
from .models import PaperPart, Score


class FillRefused(services.GradebookError):
    """Nothing was filled, and the sentence says why."""


def mark_for(present: int, days_opened: int) -> int:
    """`present / days_opened x 10`, rounded half up to a whole mark, at most 10."""
    if not days_opened:
        raise FillRefused("The term has no days opened set, so there is nothing to divide by.")
    exact = Decimal(present) * Decimal(10) / Decimal(days_opened)
    return min(10, int(exact.quantize(Decimal(1), rounding=ROUND_HALF_UP)))


def can_fill(term, assessment) -> Optional[str]:
    """None when this paper can be filled from the register, else the reason it cannot."""
    from results import look, oyo

    if assessment.part != PaperPart.ATTENDANCE:
        return "Only the Attendance part of the Oyo State sheet is filled from the register."
    if not oyo.is_oyo_term(term):
        return "This term is not on the Oyo State sheet."
    if not look.settings().fill_attendance_from_register:
        return "The school has not switched on filling the Attendance mark from the register."
    if not term.school_days:
        return "Set the term's days opened first: the mark is days present out of days opened."
    return None


def fill_as(actor, school, assessment, class_group):
    """Fill every empty Attendance cell on this class's sheet. Returns `(filled, kept)`.

    `kept` counts the children who already had a mark, which was left as it was.
    """
    from accounts.models import Membership
    from attendance import summary

    services._require_marking_authority(actor, school)
    term = assessment.term
    if not assignments.may_mark(actor, school, term, assessment.subject_id, class_group.pk):
        raise services.NotAssignedToMark(
            "You are not down to teach this subject to this class this term, so you "
            "cannot fill its marks. The principal says who teaches what."
        )
    reason = can_fill(term, assessment)
    if reason:
        raise FillRefused(reason)
    roster = list(ClassPlacement.objects.student_ids(class_group, term))
    members = {m.pk: m for m in Membership.objects.filter(pk__in=roster).select_related("school")}
    held = set(
        Score.objects.filter(assessment=assessment, student_membership_id__in=roster).values_list(
            "student_membership_id", flat=True
        )
    )
    counts = summary.for_the_card(term, roster)
    filled = 0
    with transaction.atomic():
        for sid in roster:
            if sid in held or sid not in members:
                continue
            present = counts[sid].present
            services.set_score(
                assessment, members[sid], mark_for(present, term.school_days),
                expected_version=None, by=actor,
            )
            filled += 1
    return filled, len(held)


__all__ = ["FillRefused", "can_fill", "fill_as", "mark_for"]
