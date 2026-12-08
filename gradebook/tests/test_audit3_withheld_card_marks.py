"""Follow-up to audit part 3, H-11: a card withheld for fees, and the marks behind it.

`docs/audit/2026-12-part3-offline-limits-backups.md`, H-11, and `docs/withholding.md`.
Two schools, Postgres, the application's own connection.

**The question.** A class is released, and one child's card is held back from the
family for unpaid fees (`results.withholding`). Are that child's marks still protected
by the release trigger (`gradebook_scores_stop_at_release`, migration `0008`), or does
withholding leave them editable?

**What this proves.** They are protected, the same as every other child's on that card.
Withholding gates only whether the card is *served*; `release()` freezes a
`ReleasedCard` for every child on the roster whatever the fees say
(`results/withholding.py`, "The freeze is never conditional"), and the trigger asks
that card and the class's sheet state, never the withholding log. So the withheld
child's mark refuses UPDATE, DELETE and INSERT round the service, with the conduct
section off, with the child still in the class and after a move to a class in draft,
and whether the card was held back before the release or after it. The service refuses
it too. One school's withheld child does not lock the other school's draft.
"""

from django.db import connection, transaction

from academics.models import ClassGroup, Term
from academics.services import move_student
from gradebook import services
from gradebook.models import Assessment
from gradebook.tests.test_audit3_database_guards import (
    CARD_RELEASED,
    TwoSchoolsWithAReleasedCard,
    _step,
)
from results import ratings, services as results_services, withholding
from results.models import ReleasedCard
from schools.tests.tenants import connected_to

CLASS_RELEASED = "its marks are part of a card somebody is holding and UPDATE is not allowed"
CONTACT = "The bursar, 0803 000 0000"


class AWithheldCardsMarksTests(TwoSchoolsWithAReleasedCard):
    """At each school: conduct off, the class released, the child's card withheld."""

    def release(self, story):
        with connected_to(story["school"]):
            self.assertEqual(ratings.enabled_groups(), [])  # the conduct section is off
            term = Term.objects.get(pk=story["term_id"])
            group = ClassGroup.objects.get(pk=story["group_id"])
            sheet = results_services.open_sheet(group, term, story["principal"])
            _step(results_services.submit, sheet, story["teacher"])
            _step(results_services.check, sheet, story["vp"])
            _step(results_services.approve, sheet, story["principal"])
            results_services.release(sheet, story["principal"])

    def withhold(self, story):
        with connected_to(story["school"]):
            withholding.set_policy(enabled=True, contact=CONTACT)
            withholding.withhold(
                story["child"].pk, Term.objects.get(pk=story["term_id"]),
                actor=story["principal"], reason="First term fees outstanding.",
            )

    def move(self, story):
        with connected_to(story["school"]):
            move_student(
                ClassGroup.objects.create(name="JSS 3B", level=3),
                Term.objects.get(pk=story["term_id"]), story["child"],
            )

    def refused(self, story, message, statement, params, op):
        with connected_to(story["school"]):
            with self.assertRefusedBy(message.replace("UPDATE", op)):
                with transaction.atomic():
                    with connection.cursor() as cursor:
                        cursor.execute(statement, params)

    def every_write_is_refused(self, story, message):
        child, paper = story["child"].pk, story["paper_id"]
        self.refused(
            story, message,
            "UPDATE gradebook_score SET value = 3 WHERE assessment_id = %s "
            "AND student_membership_id = %s", [paper, child], "UPDATE",
        )
        self.refused(
            story, message,
            "DELETE FROM gradebook_score WHERE assessment_id = %s "
            "AND student_membership_id = %s", [paper, child], "DELETE",
        )
        with connected_to(story["school"]):
            second = Assessment.objects.create(
                term_id=story["term_id"], subject=Assessment.objects.get(pk=paper).subject,
                name=f"Second CA {Assessment.objects.count()}", max_score=20,
            )
        self.refused(
            story, message,
            "INSERT INTO gradebook_score (assessment_id, student_membership_id, value, "
            "version, created_at, updated_at) VALUES (%s, %s, 9, 1, now(), now())",
            [second.pk, child], "INSERT",
        )
        with connected_to(story["school"]):
            self.assertEqual(self.mark_of(story), 15)

    def the_card_is_held_back_and_frozen(self, story):
        with connected_to(story["school"]):
            term = Term.objects.get(pk=story["term_id"])
            self.assertTrue(withholding.is_withheld(story["child"].pk, term))
            self.assertTrue(
                ReleasedCard.objects.filter(
                    student_membership_id=story["child"].pk, term_id=story["term_id"]
                ).exists()
            )

    def test_withheld_after_release_the_child_still_in_the_class(self):
        for story in self.stories.values():
            with self.subTest(school=story["school"].name):
                self.release(story)
                self.withhold(story)
                self.the_card_is_held_back_and_frozen(story)
                self.every_write_is_refused(story, CLASS_RELEASED)

    def test_withheld_after_release_then_moved_to_a_class_in_draft(self):
        """The harder case: the class check no longer reaches the child, only the card."""
        for story in self.stories.values():
            with self.subTest(school=story["school"].name):
                self.release(story)
                self.withhold(story)
                self.move(story)
                self.the_card_is_held_back_and_frozen(story)
                self.every_write_is_refused(story, CARD_RELEASED)

    def test_withheld_before_release_then_released_and_moved(self):
        for story in self.stories.values():
            with self.subTest(school=story["school"].name):
                self.withhold(story)
                self.release(story)
                self.move(story)
                self.the_card_is_held_back_and_frozen(story)
                self.every_write_is_refused(story, CARD_RELEASED)

    def test_the_service_refuses_it_too(self):
        for story in self.stories.values():
            with self.subTest(school=story["school"].name):
                self.release(story)
                self.withhold(story)
                self.move(story)
                with connected_to(story["school"]):
                    paper = Assessment.objects.get(pk=story["paper_id"])
                    for write in (
                        lambda: services.set_score(paper, story["child"], 3, expected_version=1),
                        lambda: services.clear_score(paper, story["child"], expected_version=1),
                    ):
                        with self.assertRaises(services.MarksLocked):
                            write()
                    self.assertEqual(self.mark_of(story), 15)

    def test_one_schools_withheld_child_does_not_lock_the_other_schools_draft(self):
        stmarys = self.stories[self.stmarys.pk]
        grace = self.stories[self.grace.pk]
        self.release(stmarys)
        self.withhold(stmarys)
        self.every_write_is_refused(stmarys, CLASS_RELEASED)
        with connected_to(self.grace):
            self.assertEqual(self.update_the_mark(grace), 1)
            self.assertEqual(self.mark_of(grace), 3)


__all__ = []
