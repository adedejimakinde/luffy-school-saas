"""Audit part 3, checks 9 and 10: the database guards, and who can walk round them.

`docs/audit/2026-12-part3-offline-limits-backups.md`. Two schools, Postgres, with the
connection the application itself uses (`settings.DATABASES["default"]`). In CI and in
production (`deploy/production.env`, `POSTGRES_USER=classnode`) that role is the one
the Postgres image creates from `POSTGRES_USER`: a superuser that also owns every
table.

- H-11 (part 1's F-06, database half), fixed: the trigger
  `gradebook_scores_stop_at_release` used to ask `results_releasedtraitrating`, so at
  a school with the conduct section off a child whose card went home and who was then
  moved to a class still in draft could have the released mark changed by any write
  that went round the service. `gradebook/migrations/0008_the_release_trigger_asks_the_card`
  moved it to `results_releasedcard`, and this test was its `known_gap` until then.
- `known_gap` (H-10): the application's role can switch every trigger off for its
  own session (`session_replication_role = replica`), and with it change a released
  mark and rewrite a fee ledger entry; it can also disable a trigger and drop a table.
  A least-powerful application role would be refused all four.
- Passing: with triggers on, the same role is refused both writes — the guards
  themselves work; it is the role that can turn them off.
"""

from django.db import DatabaseError, connection, transaction

from academics.models import ClassGroup, Term
from academics.services import assign_class_teacher, move_student
from accounts.models import Role, User
from accounts.services import grant_membership
from fees import services as fees
from gradebook import services
from gradebook.models import Assessment, Score
from results import ratings, services as results_services
from results.tests.test_positions import PASSWORD, PositionSetUp, connected_to
from tests.known_gaps import known_gap
from tests.refusals import RefusalAssertions

CARD_RELEASED = (
    "a released card has to keep saying what it said and UPDATE is not allowed"
)
LEDGER_APPEND_ONLY = "fees_feeledgerentry is append-only; UPDATE is not allowed"


def _step(move, sheet, actor):
    try:
        return move(sheet, actor)
    except results_services.UnmarkedPapers as exc:
        return move(sheet, actor, unmarked=exc.total)


class TwoSchoolsWithAReleasedCard(RefusalAssertions, PositionSetUp):
    """At each school: a child marked 15, a class released, then the child moved."""

    def setUp(self):
        super().setUp()
        self.stories = {}
        for school, principal, term_id, group_id, maths_id, tag in (
            (self.stmarys, self.principal, self.term_id, self.group_id, self.maths_id, "sm"),
            (self.grace, self.their_principal, self.their_term_id, self.their_group_id,
             self.their_maths_id, "gr"),
        ):
            child = self.enrol(school, f"ada-{tag}", "Ada Obi", group_id, term_id)
            teacher = User.objects.create_user(f"kemi-{tag}", PASSWORD, full_name="Kemi Bello")
            vp = User.objects.create_user(f"ify-{tag}", PASSWORD, full_name="Ify Nwosu")
            grant_membership(teacher, school, Role.TEACHER)
            grant_membership(vp, school, Role.VICE_PRINCIPAL_ACADEMIC)
            with connected_to(school):
                term = Term.objects.get(pk=term_id)
                group = ClassGroup.objects.get(pk=group_id)
                assign_class_teacher(
                    group, term, teacher.memberships.get(school=school, role=Role.TEACHER)
                )
                paper = Assessment.objects.create(
                    term=term, subject_id=maths_id, name="First CA", max_score=20
                )
                services.set_score(paper, child, 15)
                fees.charge(child, term, 50_000_00, narration="First term tuition")
            self.stories[school.pk] = dict(
                school=school, child=child, term_id=term_id, group_id=group_id,
                paper_id=paper.pk, teacher=teacher, vp=vp, principal=principal,
            )

    def release_and_move(self, story):
        with connected_to(story["school"]):
            self.assertEqual(ratings.enabled_groups(), [])  # the conduct section is off
            term = Term.objects.get(pk=story["term_id"])
            group = ClassGroup.objects.get(pk=story["group_id"])
            sheet = results_services.open_sheet(group, term, story["principal"])
            _step(results_services.submit, sheet, story["teacher"])
            _step(results_services.check, sheet, story["vp"])
            _step(results_services.approve, sheet, story["principal"])
            results_services.release(sheet, story["principal"])
            move_student(ClassGroup.objects.create(name="JSS 3B", level=3), term, story["child"])

    def mark_of(self, story):
        return Score.objects.get(
            assessment_id=story["paper_id"], student_membership_id=story["child"].pk
        ).value

    def update_the_mark(self, story, value=3):
        """Round the service, as an import or a shell would: one SQL statement."""
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE gradebook_score SET value = %s "
                "WHERE assessment_id = %s AND student_membership_id = %s",
                [value, story["paper_id"], story["child"].pk],
            )
            return cursor.rowcount

    def rewrite_the_ledger(self):
        """Round `LedgerIsAppendOnly` in Python, which only the ORM's `update()` meets."""
        with connection.cursor() as cursor:
            cursor.execute("UPDATE fees_feeledgerentry SET amount_kobo = 1")
            return cursor.rowcount


class TheReleaseTriggerAfterAClassMoveTests(TwoSchoolsWithAReleasedCard):
    """Check 10: F-06's database half."""

    def test_the_service_refuses_the_moved_childs_released_mark(self):
        """Part 1's fix, still holding: the service asks `ReleasedCard`."""
        for story in self.stories.values():
            with self.subTest(school=story["school"].name):
                self.release_and_move(story)
                with connected_to(story["school"]):
                    with self.assertRaises(services.MarksLocked):
                        services.set_score(
                            Assessment.objects.get(pk=story["paper_id"]), story["child"], 3,
                            expected_version=1,
                        )
                    self.assertEqual(self.mark_of(story), 15)

    def test_the_database_refuses_it_too_with_the_conduct_section_off(self):
        """H-11 (F-06's database half), fixed: the trigger asks the released card."""
        for story in self.stories.values():
            with self.subTest(school=story["school"].name):
                self.release_and_move(story)
                with connected_to(story["school"]):
                    with self.assertRefusedBy(CARD_RELEASED):
                        with transaction.atomic():
                            self.update_the_mark(story)
                    self.assertEqual(self.mark_of(story), 15)


class WhatTheApplicationsRoleCanDoTests(TwoSchoolsWithAReleasedCard):
    """Check 9: the guards hold against the role, but the role can switch them off."""

    def release_in_place(self, story):
        """Released, and the child left where she was: the trigger's sheet branch fires."""
        with connected_to(story["school"]):
            term = Term.objects.get(pk=story["term_id"])
            group = ClassGroup.objects.get(pk=story["group_id"])
            sheet = results_services.open_sheet(group, term, story["principal"])
            _step(results_services.submit, sheet, story["teacher"])
            _step(results_services.check, sheet, story["vp"])
            _step(results_services.approve, sheet, story["principal"])
            results_services.release(sheet, story["principal"])

    def test_with_triggers_on_the_role_is_refused_both_writes(self):
        for story in self.stories.values():
            with self.subTest(school=story["school"].name):
                self.release_in_place(story)
                with connected_to(story["school"]):
                    with self.assertRefusedBy("this term has been released"):
                        with transaction.atomic():
                            self.update_the_mark(story)
                    with self.assertRefusedBy(LEDGER_APPEND_ONLY):
                        with transaction.atomic():
                            self.rewrite_the_ledger()
                    self.assertEqual(self.mark_of(story), 15)

    @known_gap("H-10")
    def test_the_role_cannot_switch_the_triggers_off(self):
        """H-10. `session_replication_role = replica` skips every ordinary trigger."""
        for story in self.stories.values():
            with self.subTest(school=story["school"].name):
                self.release_in_place(story)
                with connected_to(story["school"]):
                    changed = None
                    try:
                        with transaction.atomic():
                            with connection.cursor() as cursor:
                                cursor.execute("SET LOCAL session_replication_role = replica")
                            changed = (self.update_the_mark(story), self.rewrite_the_ledger())
                            raise _Undo()
                    except _Undo:
                        pass
                    except DatabaseError:  # the refusal a role without the privilege gets
                        changed = None
                    self.assertIsNone(changed, f"the role changed {changed} rows with triggers off")

    @known_gap("H-10")
    def test_the_role_is_neither_a_superuser_nor_the_owner_of_the_guarded_tables(self):
        """H-10. An owner can `ALTER TABLE ... DISABLE TRIGGER` and `DROP TABLE`."""
        for story in self.stories.values():
            with self.subTest(school=story["school"].name):
                with connected_to(story["school"]):
                    with connection.cursor() as cursor:
                        cursor.execute(
                            "SELECT r.rolsuper, "
                            "       pg_get_userbyid(c.relowner) = current_user "
                            "FROM pg_roles r, pg_class c "
                            "WHERE r.rolname = current_user "
                            "  AND c.oid IN ('gradebook_score'::regclass, "
                            "                'fees_feeledgerentry'::regclass)"
                        )
                        rows = cursor.fetchall()
                self.assertEqual(rows, [(False, False), (False, False)])


class _Undo(Exception):
    """Rolls the bypass back once it has been seen to work."""


__all__ = []
