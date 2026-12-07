"""A mark's version never repeats, a stale write is a conflict, and a released mark stays put.

Audit part 3, findings H-01 and H-11 (`docs/audit/2026-12-part3-offline-limits-backups.md`).
Every test runs at two schools, St Mary's and Grace Academy, against Postgres.

**H-01.** Clearing a mark and entering it again used to restart its version at 1, so a
queued edit or a resent clear made against the *old* version 1 matched the new mark and
overwrote or deleted it with a 200. Now the version carries on through a clear
(`gradebook/migrations/0007_a_marks_version_never_repeats`): every such write is a 409 that
says "conflict" and names both values, the server's value stands, and a `ScoreConflict`
row records the refusal.

**H-11.** The trigger that stops a released mark changing asked the conduct ratings table,
so at a school with the conduct section off, a child moved to a draft class after release
could have the released mark changed round the service. It now asks `ReleasedCard`
(`gradebook/migrations/0008_the_release_trigger_asks_the_card`).
"""

import uuid

from django.db import connection, transaction

from academics.models import ClassGroup, Term
from gradebook import services
from gradebook.models import Assessment, ClearedMark, Score, ScoreConflict
from gradebook.tests.test_audit3_database_guards import (
    CARD_RELEASED,
    TwoSchoolsWithAReleasedCard,
)
from results import ratings
from schools.tests.tenants import connected_to
from sync.tests.test_audit3_offline_marks import OfflineMarksSetUp
from tests.refusals import RefusalAssertions


class _Conflicts:
    def conflicts(self, school):
        with connected_to(school):
            return list(
                ScoreConflict.objects.order_by("id").values(
                    "kind", "sent_value", "expected_version", "kept_value",
                    "student_membership_id", "assessment_id", "by_id",
                )
            )


class AStaleEditAfterAClearAndReentryTests(_Conflicts, OfflineMarksSetUp):
    """A queued edit made against the mark that was cleared cannot land on the new one."""

    def test_it_is_a_conflict_with_both_values_and_the_server_keeps_its_own(self):
        for school, host, first, second, child, paper in self.schools:
            with self.subTest(school=school.name):
                self.as_(first)
                shown = self.put(host, paper, child, 10, None).json()["version"]

                self.as_(second)
                self.assertEqual(self.delete(host, paper, child, shown).status_code, 200)
                again = self.put(host, paper, child, 12, None).json()

                self.as_(first)
                stale = self.put(host, paper, child, 17, shown, key=uuid.uuid4())
                self.assertEqual(stale.status_code, 409, stale.content)
                body = stale.json()
                self.assertEqual(body["outcome"], "conflict")
                self.assertEqual(body["yours"], 17)
                self.assertEqual(body["current"]["value"], 12)
                self.assertEqual(body["current"]["version"], again["version"])
                self.assertIn("17", body["detail"])
                self.assertIn("12", body["detail"])
                self.assertEqual(self.stored(school, paper, child), [12])

                # Recorded, at this school only, with both values.
                self.assertEqual(
                    self.conflicts(school),
                    [dict(kind="edit", sent_value=17, expected_version=shown,
                          kept_value=12, student_membership_id=child,
                          assessment_id=paper, by_id=first.user.pk)],
                )

    def test_the_same_without_a_key_from_the_live_page(self):
        """The live page sends no key; the refusal and its record are the same."""
        for school, host, first, second, child, paper in self.schools:
            with self.subTest(school=school.name):
                self.as_(first)
                shown = self.put(host, paper, child, 10, None).json()["version"]
                self.as_(second)
                self.delete(host, paper, child, shown)
                self.put(host, paper, child, 12, None)

                self.as_(first)
                stale = self.put(host, paper, child, 17, shown)
                self.assertEqual(stale.status_code, 409, stale.content)
                self.assertEqual(self.stored(school, paper, child), [12])
                self.assertEqual([c["sent_value"] for c in self.conflicts(school)], [17])

    def test_every_old_version_is_refused_after_several_clears(self):
        """Enter, clear, enter, clear, enter: the versions only ever go up."""
        for school, host, first, _, child, paper in self.schools:
            with self.subTest(school=school.name):
                self.as_(first)
                seen = []
                version = None
                for value in (10, 11, 12):
                    version = self.put(host, paper, child, value, None).json()["version"]
                    seen.append(version)
                    if value != 12:
                        self.assertEqual(
                            self.delete(host, paper, child, version).status_code, 200
                        )
                self.assertEqual(seen, sorted(set(seen)), "a version repeated")

                for old in seen[:-1]:
                    late = self.put(host, paper, child, 19, old, key=uuid.uuid4())
                    self.assertEqual(late.status_code, 409, late.content)
                self.assertEqual(self.stored(school, paper, child), [12])

    def test_the_teacher_who_moved_it_can_still_save_against_what_they_were_shown(self):
        """Not a lock: the version handed back after the re-entry is the one that saves."""
        for school, host, first, second, child, paper in self.schools:
            with self.subTest(school=school.name):
                self.as_(first)
                shown = self.put(host, paper, child, 10, None).json()["version"]
                self.delete(host, paper, child, shown)
                now = self.put(host, paper, child, 12, None).json()["version"]
                saved = self.put(host, paper, child, 13, now)
                self.assertEqual(saved.status_code, 200, saved.content)
                self.assertEqual(saved.json()["version"], now + 1)
                self.assertEqual(self.conflicts(school), [])


class AResentClearTests(_Conflicts, OfflineMarksSetUp):
    """A clear the outbox sends again, because its answer was lost."""

    def test_after_somebody_entered_a_new_mark_it_is_refused_and_recorded(self):
        for school, host, first, second, child, paper in self.schools:
            with self.subTest(school=school.name):
                self.as_(first)
                shown = self.put(host, paper, child, 10, None).json()["version"]
                self.assertEqual(self.delete(host, paper, child, shown).status_code, 200)

                self.as_(second)
                self.assertEqual(self.put(host, paper, child, 18, None).status_code, 200)

                self.as_(first)
                resent = self.delete(host, paper, child, shown)
                self.assertEqual(resent.status_code, 409, resent.content)
                self.assertEqual(resent.json()["outcome"], "conflict")
                self.assertIsNone(resent.json()["yours"])
                self.assertEqual(resent.json()["current"]["value"], 18)
                self.assertEqual(self.stored(school, paper, child), [18])
                self.assertEqual(
                    self.conflicts(school),
                    [dict(kind="clear", sent_value=None, expected_version=shown,
                          kept_value=18, student_membership_id=child,
                          assessment_id=paper, by_id=first.user.pk)],
                )

    def test_after_a_new_mark_was_entered_and_cleared_too_it_is_still_a_conflict(self):
        """Empty either way, but not this phone's clear arriving twice: refused, not applied."""
        for school, host, first, second, child, paper in self.schools:
            with self.subTest(school=school.name):
                self.as_(first)
                shown = self.put(host, paper, child, 10, None).json()["version"]
                self.delete(host, paper, child, shown)

                self.as_(second)
                entered = self.put(host, paper, child, 18, None).json()["version"]
                self.assertEqual(self.delete(host, paper, child, entered).status_code, 200)

                self.as_(first)
                resent = self.delete(host, paper, child, shown)
                self.assertEqual(resent.status_code, 409, resent.content)
                self.assertEqual(resent.json()["outcome"], "conflict")
                self.assertIsNone(resent.json()["current"])
                self.assertEqual(self.stored(school, paper, child), [])
                self.assertEqual(
                    [(c["kind"], c["kept_value"]) for c in self.conflicts(school)],
                    [("clear", None)],
                )

    def test_with_nothing_in_between_it_is_still_the_200_it_was(self):
        """The clear's own retry: the cleared version is exactly what it left."""
        for school, host, first, _, child, paper in self.schools:
            with self.subTest(school=school.name):
                self.as_(first)
                shown = self.put(host, paper, child, 10, None).json()["version"]
                self.assertEqual(self.delete(host, paper, child, shown).status_code, 200)
                again = self.delete(host, paper, child, shown)
                self.assertEqual(again.status_code, 200, again.content)
                self.assertEqual(self.stored(school, paper, child), [])
                self.assertEqual(self.conflicts(school), [])

    def test_the_clear_records_who_and_what_and_the_version_it_took(self):
        for school, host, first, _, child, paper in self.schools:
            with self.subTest(school=school.name):
                self.as_(first)
                shown = self.put(host, paper, child, 10, None).json()["version"]
                self.delete(host, paper, child, shown)
                with connected_to(school):
                    cleared = ClearedMark.objects.get(
                        assessment_id=paper, student_membership_id=child
                    )
                self.assertEqual(
                    (cleared.version, cleared.value, cleared.cleared_by_id),
                    (shown + 1, 10, first.user.pk),
                )


class TheDatabaseKeepsCountingTests(RefusalAssertions, OfflineMarksSetUp):
    """The rule is a trigger, so a write that goes round the service meets it too."""

    def sql(self, statement, params):
        with connection.cursor() as cursor:
            cursor.execute(statement, params)
            return cursor.rowcount

    def version_of(self, paper, child):
        return Score.objects.get(assessment_id=paper, student_membership_id=child).version

    def test_a_delete_and_an_insert_round_the_service_carry_the_version_on(self):
        for school, _, _, _, child, paper in self.schools:
            with self.subTest(school=school.name), connected_to(school):
                Score.objects.create(assessment_id=paper, student_membership_id=child, value=10)
                self.assertEqual(self.version_of(paper, child), 1)
                self.sql(
                    "DELETE FROM gradebook_score WHERE assessment_id = %s "
                    "AND student_membership_id = %s", [paper, child],
                )
                self.sql(
                    "INSERT INTO gradebook_score (assessment_id, student_membership_id, value, "
                    "version, created_at, updated_at) VALUES (%s, %s, 12, 1, now(), now())",
                    [paper, child],
                )
                self.assertEqual(self.version_of(paper, child), 3)

    def test_an_update_that_changes_the_value_moves_the_version(self):
        for school, _, _, _, child, paper in self.schools:
            with self.subTest(school=school.name), connected_to(school):
                Score.objects.create(assessment_id=paper, student_membership_id=child, value=10)
                self.sql(
                    "UPDATE gradebook_score SET value = 3 WHERE assessment_id = %s "
                    "AND student_membership_id = %s", [paper, child],
                )
                self.assertEqual(self.version_of(paper, child), 2)

    def test_a_version_cannot_go_back(self):
        for school, _, _, _, child, paper in self.schools:
            with self.subTest(school=school.name), connected_to(school):
                Score.objects.create(
                    assessment_id=paper, student_membership_id=child, value=10, version=5
                )
                with self.assertRefusedBy("a mark's version never goes back: 1 would follow 5"):
                    with transaction.atomic():
                        self.sql(
                            "UPDATE gradebook_score SET version = 1 WHERE assessment_id = %s "
                            "AND student_membership_id = %s", [paper, child],
                        )
                self.assertEqual(self.version_of(paper, child), 5)

    def test_a_recorded_conflict_cannot_be_edited_or_removed(self):
        for school, _, _, _, child, paper in self.schools:
            with self.subTest(school=school.name), connected_to(school):
                row = ScoreConflict.objects.create(
                    assessment_id=paper, assessment_name="First CA",
                    student_membership_id=child, kind="edit", sent_value=17,
                    expected_version=1, kept_value=12, kept_version=3, detail="Conflict",
                )
                for op, statement in (
                    ("UPDATE", "UPDATE gradebook_scoreconflict SET kept_value = 17 WHERE id = %s"),
                    ("DELETE", "DELETE FROM gradebook_scoreconflict WHERE id = %s"),
                ):
                    with self.assertRefusedBy(
                        f"gradebook_scoreconflict is append-only; {op} is not allowed"
                    ):
                        with transaction.atomic():
                            self.sql(statement, [row.pk])
                row.refresh_from_db()
                self.assertEqual(row.kept_value, 12)


class AStaleEditMeetsTheChainTests(_Conflicts, TwoSchoolsWithAReleasedCard):
    """A stale edit to a class in the approval chain, or released, is locked, not conflicted."""

    def walk(self, story, *states):
        from gradebook.tests.test_audit3_database_guards import _step
        from results import services as results_services

        with connected_to(story["school"]):
            term = Term.objects.get(pk=story["term_id"])
            group = ClassGroup.objects.get(pk=story["group_id"])
            sheet = results_services.open_sheet(group, term, story["principal"])
            moves = {
                "submitted": (results_services.submit, story["teacher"]),
                "checked": (results_services.check, story["vp"]),
                "approved": (results_services.approve, story["principal"]),
            }
            for state in states:
                if state == "released":
                    results_services.release(sheet, story["principal"])
                else:
                    move, actor = moves[state]
                    _step(move, sheet, actor)

    def clear_and_reenter(self, story):
        """The mark of 15 is cleared and 12 entered: the phone still holds version 1."""
        with connected_to(story["school"]):
            paper = Assessment.objects.get(pk=story["paper_id"])
            services.clear_score(paper, story["child"], expected_version=1)
            return services.set_score(paper, story["child"], 12).version

    def test_in_the_chain_it_is_refused_with_a_sentence_and_not_recorded(self):
        for story in self.stories.values():
            with self.subTest(school=story["school"].name):
                self.clear_and_reenter(story)
                self.walk(story, "submitted")
                with connected_to(story["school"]):
                    paper = Assessment.objects.get(pk=story["paper_id"])
                    with self.assertRaisesRegex(
                        services.MarksLocked, "Ask for the sheet to be sent back"
                    ):
                        services.set_score(paper, story["child"], 17, expected_version=1)
                    self.assertEqual(self.mark_of(story), 12)
                self.assertEqual(self.conflicts(story["school"]), [])

    def test_after_release_it_is_refused_with_a_sentence(self):
        for story in self.stories.values():
            with self.subTest(school=story["school"].name):
                self.clear_and_reenter(story)
                self.walk(story, "submitted", "checked", "approved", "released")
                with connected_to(story["school"]):
                    paper = Assessment.objects.get(pk=story["paper_id"])
                    with self.assertRaisesRegex(services.MarksLocked, "released to (a )?parent"):
                        services.set_score(paper, story["child"], 17, expected_version=1)
                    with self.assertRaisesRegex(services.MarksLocked, "released to (a )?parent"):
                        services.clear_score(paper, story["child"], expected_version=1)
                    self.assertEqual(self.mark_of(story), 12)


class ConductOffAndAClassMoveAfterReleaseTests(TwoSchoolsWithAReleasedCard):
    """H-11: the released mark holds with the conduct section off and the child moved."""

    def refused(self, story, statement, params, op):
        with connected_to(story["school"]):
            with self.assertRefusedBy(CARD_RELEASED.replace("UPDATE", op)):
                with transaction.atomic():
                    with connection.cursor() as cursor:
                        cursor.execute(statement, params)

    def test_update_delete_and_insert_are_refused_round_the_service(self):
        for story in self.stories.values():
            with self.subTest(school=story["school"].name):
                self.release_and_move(story)
                child, paper = story["child"].pk, story["paper_id"]
                self.refused(
                    story,
                    "UPDATE gradebook_score SET value = 3 WHERE assessment_id = %s "
                    "AND student_membership_id = %s", [paper, child], "UPDATE",
                )
                self.refused(
                    story,
                    "DELETE FROM gradebook_score WHERE assessment_id = %s "
                    "AND student_membership_id = %s", [paper, child], "DELETE",
                )
                with connected_to(story["school"]):
                    second = Assessment.objects.create(
                        term_id=story["term_id"],
                        subject=Assessment.objects.get(pk=paper).subject,
                        name="Second CA", max_score=20,
                    )
                self.refused(
                    story,
                    "INSERT INTO gradebook_score (assessment_id, student_membership_id, value, "
                    "version, created_at, updated_at) VALUES (%s, %s, 9, 1, now(), now())",
                    [second.pk, child], "INSERT",
                )
                with connected_to(story["school"]):
                    self.assertEqual(self.mark_of(story), 15)
                    # The refused DELETE left no cleared-mark row behind it.
                    self.assertFalse(ClearedMark.objects.exists())

    def test_the_service_refuses_it_with_a_sentence_naming_the_card(self):
        for story in self.stories.values():
            with self.subTest(school=story["school"].name):
                self.release_and_move(story)
                with connected_to(story["school"]):
                    self.assertEqual(ratings.enabled_groups(), [])
                    paper = Assessment.objects.get(pk=story["paper_id"])
                    for write in (
                        lambda: services.set_score(paper, story["child"], 3, expected_version=1),
                        lambda: services.clear_score(paper, story["child"], expected_version=1),
                    ):
                        with self.assertRaisesRegex(
                            services.MarksLocked, "report card .* has been released to a parent"
                        ):
                            write()
                    self.assertEqual(self.mark_of(story), 15)

    def test_one_schools_release_does_not_lock_the_other_schools_child(self):
        """Release and move at St Mary's only. Grace's child, in draft, is still editable."""
        stmarys = self.stories[self.stmarys.pk]
        grace = self.stories[self.grace.pk]
        self.release_and_move(stmarys)
        self.refused(
            stmarys,
            "UPDATE gradebook_score SET value = 3 WHERE assessment_id = %s "
            "AND student_membership_id = %s",
            [stmarys["paper_id"], stmarys["child"].pk], "UPDATE",
        )
        with connected_to(self.grace):
            with connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE gradebook_score SET value = 3 WHERE assessment_id = %s "
                    "AND student_membership_id = %s",
                    [grace["paper_id"], grace["child"].pk],
                )
                self.assertEqual(cursor.rowcount, 1)
            self.assertEqual(self.mark_of(grace), 3)
