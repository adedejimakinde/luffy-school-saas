"""Audit part 3, checks 2 and 3: marks edited offline and sent when the phone reconnects.

`docs/audit/2026-12-part3-offline-limits-backups.md`. Every test runs at two schools,
St Mary's and Grace Academy, through the real HTTP routes against Postgres.

- **Passing tests** are checks that held: two edits of one cell made offline from
  the same version (two teachers, or one teacher on two phones) keep the first to
  arrive and answer the second with a 409 naming the server's value; a queued edit
  that arrives after the class's sheet left draft, or after release, is refused with
  a 423 and a sentence; a queued write sent twice, or a run of writes cut off part
  way and sent again, leaves each mark present once with the value that landed.
- **H-01's two proof tests** were `known_gap` tests until the fix: a mark cleared and
  entered again is not overwritten by a stale queued edit, and a resent clear does not
  take back somebody else's new mark. They are ordinary tests now, and
  `gradebook/tests/test_versions_never_repeat.py` holds the rest of the fix's tests.
"""

import json
import uuid

from django.db import connection

from academics.models import ClassGroup, Term
from academics.services import assign_class_teacher
from accounts.models import Role, User
from accounts.services import grant_membership
from gradebook.models import Assessment, Score
from gradebook.tests.fixtures import PASSWORD, MarkingSetUp
from results import services as results_services
from schools.models import Domain
from schools.tests.tenants import connected_to
from sync.models import SyncReceipt

HOST = "st-marys.testserver"
GRACE_HOST = "grace.testserver"


def _step(move, sheet, actor):
    """One step of the chain, saying "anyway" to unmarked papers (F-05's question)."""
    try:
        return move(sheet, actor)
    except results_services.UnmarkedPapers as exc:
        return move(sheet, actor, unmarked=exc.total)


class OfflineMarksSetUp(MarkingSetUp):
    """`MarkingSetUp`, plus hosts, a second marker at each school, and the chain's people."""

    def setUp(self):
        super().setUp()
        Domain.objects.create(tenant=self.stmarys, domain=HOST, is_primary=True)
        Domain.objects.create(tenant=self.grace, domain=GRACE_HOST, is_primary=True)
        self.ada = self.children["ada"]
        self.grace_head = grant_membership(
            User.objects.create_user("grace-head", PASSWORD, full_name="Bola Grace"),
            self.grace,
            Role.PRINCIPAL,
        )
        # (school, host, first marker, second marker, child id, assessment id)
        self.schools = (
            (self.stmarys, HOST, self.teacher, self.head, self.ada.pk, self.first_ca_id),
            (self.grace, GRACE_HOST, self.grace_teacher, self.grace_head,
             self.grace_child.pk, self.grace_ca_id),
        )

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    # -- the phone's requests ------------------------------------------------------

    def as_(self, membership):
        self.client.force_login(membership.user)

    def put(self, host, assessment_id, student, value, expected_version, key=None):
        body = {"value": value, "expected_version": expected_version}
        if key is not None:
            body["key"] = str(key)
        return self.client.put(
            f"/api/gradebook/assessments/{assessment_id}/scores/{student}/",
            data=json.dumps(body),
            content_type="application/json",
            HTTP_HOST=host,
        )

    def delete(self, host, assessment_id, student, expected_version):
        return self.client.delete(
            f"/api/gradebook/assessments/{assessment_id}/scores/{student}/"
            f"?expected_version={expected_version}",
            HTTP_HOST=host,
        )

    def stored(self, school, assessment_id, student):
        with connected_to(school):
            return list(
                Score.objects.filter(
                    assessment_id=assessment_id, student_membership_id=student
                ).values_list("value", flat=True)
            )


class TwoOfflineEditsOfOneMarkTests(OfflineMarksSetUp):
    """Check 2: both edits start from the version both phones were shown."""

    def test_two_teachers_the_first_to_arrive_is_kept_and_the_second_is_told(self):
        for school, host, first, second, child, paper in self.schools:
            with self.subTest(school=school.name):
                self.as_(first)
                shown = self.put(host, paper, child, 10, None).json()["version"]

                # Both phones go offline holding version `shown`. The first back wins.
                landed = self.put(host, paper, child, 15, shown, key=uuid.uuid4())
                self.assertEqual(landed.status_code, 200, landed.content)

                self.as_(second)
                late = self.put(host, paper, child, 17, shown, key=uuid.uuid4())
                self.assertEqual(late.status_code, 409, late.content)
                # The phone is told the server's value, so it can show both.
                self.assertEqual(late.json()["current"]["value"], 15)
                self.assertEqual(self.stored(school, paper, child), [15])

    def test_one_teacher_on_two_phones_is_told_too(self):
        for school, host, first, _, child, paper in self.schools:
            with self.subTest(school=school.name):
                self.as_(first)
                shown = self.put(host, paper, child, 10, None).json()["version"]
                phone_one = self.put(host, paper, child, 15, shown, key=uuid.uuid4())
                self.assertEqual(phone_one.status_code, 200)
                phone_two = self.put(host, paper, child, 17, shown, key=uuid.uuid4())
                self.assertEqual(phone_two.status_code, 409, phone_two.content)
                self.assertEqual(phone_two.json()["current"]["value"], 15)
                self.assertEqual(self.stored(school, paper, child), [15])

    def test_a_mark_cleared_and_entered_again_is_not_overwritten_by_a_stale_edit(self):
        """H-01, fixed. The version no longer restarts when a mark is cleared and entered again.

        The phone was shown 10 at version 1 and queued 17 against version 1. While
        it was offline, somebody cleared the 10 and entered 12. That used to be a new
        row at version 1 again, which the queued 17 matched and overwrote with a 200.
        Now the 12 starts above the version the clear left, so the 17 is a 409
        naming both values, and the 12 is kept.
        """
        for school, host, first, second, child, paper in self.schools:
            with self.subTest(school=school.name):
                self.as_(first)
                shown = self.put(host, paper, child, 10, None).json()["version"]
                self.assertEqual(shown, 1)

                self.as_(second)
                self.assertEqual(self.delete(host, paper, child, shown).status_code, 200)
                again = self.put(host, paper, child, 12, None)
                self.assertEqual(again.status_code, 200)
                self.assertGreater(again.json()["version"], shown)  # no reuse

                self.as_(first)
                stale = self.put(host, paper, child, 17, shown, key=uuid.uuid4())
                self.assertEqual(self.stored(school, paper, child), [12])
                self.assertEqual(stale.status_code, 409, stale.content)
                self.assertEqual(stale.json()["outcome"], "conflict")
                self.assertEqual(stale.json()["yours"], 17)
                self.assertEqual(stale.json()["current"]["value"], 12)

    def test_a_resent_clear_does_not_take_back_somebody_elses_new_mark(self):
        """H-01, the DELETE half, fixed. A resent clear cannot match a mark entered since.

        The phone cleared the 10 (version 1); the clear landed and its answer was
        lost. Somebody entered 18, which used to be version 1 again. The phone sends
        the clear again, as the outbox does with an unanswered write. The 18 stays,
        and the phone is told with a 409 naming it.
        """
        for school, host, first, second, child, paper in self.schools:
            with self.subTest(school=school.name):
                self.as_(first)
                shown = self.put(host, paper, child, 10, None).json()["version"]
                self.assertEqual(self.delete(host, paper, child, shown).status_code, 200)

                self.as_(second)
                self.assertEqual(self.put(host, paper, child, 18, None).status_code, 200)

                self.as_(first)
                resent = self.delete(host, paper, child, shown)  # the resend
                self.assertEqual(self.stored(school, paper, child), [18])
                self.assertEqual(resent.status_code, 409, resent.content)
                self.assertEqual(resent.json()["outcome"], "conflict")
                self.assertEqual(resent.json()["current"]["value"], 18)


class AQueuedEditMeetsTheChainTests(OfflineMarksSetUp):
    """Check 2's second half: the class entered the approval chain, or was released."""

    def setUp(self):
        super().setUp()
        self.vp = grant_membership(
            User.objects.create_user("ify", PASSWORD, full_name="Ify Nwosu"),
            self.stmarys,
            Role.VICE_PRINCIPAL_ACADEMIC,
        )
        with connected_to(self.stmarys):
            assign_class_teacher(self.jss1a, self.term, self.teacher)

    def walk(self, *states):
        """St Mary's JSS 1A, one step at a time. Grace's class is never touched."""
        with connected_to(self.stmarys):
            group = ClassGroup.objects.get(pk=self.jss1a_id)
            term = Term.objects.get(pk=self.term_id)
            sheet = results_services.open_sheet(group, term, self.head.user)
            moves = {
                "submitted": (results_services.submit, self.teacher.user),
                "checked": (results_services.check, self.vp.user),
                "approved": (results_services.approve, self.head.user),
            }
            for state in states:
                if state == "released":
                    results_services.release(sheet, self.head.user)
                else:
                    move, actor = moves[state]
                    _step(move, sheet, actor)

    def queued_edit_arrives(self, *states):
        """The phone was shown 10, went offline, typed 17. Then the chain moved."""
        self.as_(self.teacher)
        shown = self.put(HOST, self.first_ca_id, self.ada.pk, 10, None).json()["version"]
        self.as_(self.grace_teacher)
        grace_shown = self.put(
            GRACE_HOST, self.grace_ca_id, self.grace_child.pk, 10, None
        ).json()["version"]

        self.walk(*states)

        self.as_(self.teacher)
        here = self.put(HOST, self.first_ca_id, self.ada.pk, 17, shown, key=uuid.uuid4())
        self.as_(self.grace_teacher)
        there = self.put(
            GRACE_HOST, self.grace_ca_id, self.grace_child.pk, 17, grace_shown,
            key=uuid.uuid4(),
        )
        return here, there

    def test_after_submission_it_is_refused_with_a_sentence(self):
        here, there = self.queued_edit_arrives("submitted")
        self.assertEqual(here.status_code, 423, here.content)
        self.assertIn("Ask for the sheet to be sent back", here.json()["detail"])
        self.assertEqual(self.stored(self.stmarys, self.first_ca_id, self.ada.pk), [10])
        # The other school's class is in draft: its queued edit lands.
        self.assertEqual(there.status_code, 200, there.content)
        self.assertEqual(
            self.stored(self.grace, self.grace_ca_id, self.grace_child.pk), [17]
        )
        # A refusal leaves no receipt (the 10 went without a key, and the refused
        # 17's receipt rolled back with it), so after a send-back the phone's
        # deliberate resend is judged again rather than answered with the 423.
        with connected_to(self.stmarys):
            self.assertEqual(SyncReceipt.objects.count(), 0)

    def test_after_release_it_is_refused_with_a_sentence(self):
        here, there = self.queued_edit_arrives("submitted", "checked", "approved", "released")
        self.assertEqual(here.status_code, 423, here.content)
        self.assertIn("released", here.json()["detail"])
        self.assertEqual(self.stored(self.stmarys, self.first_ca_id, self.ada.pk), [10])
        self.assertEqual(there.status_code, 200, there.content)

    def test_a_queued_clear_after_release_is_refused_too(self):
        self.as_(self.teacher)
        shown = self.put(HOST, self.first_ca_id, self.ada.pk, 10, None).json()["version"]
        self.walk("submitted", "checked", "approved", "released")
        self.as_(self.teacher)
        cleared = self.delete(HOST, self.first_ca_id, self.ada.pk, shown)
        self.assertEqual(cleared.status_code, 423, cleared.content)
        self.assertEqual(self.stored(self.stmarys, self.first_ca_id, self.ada.pk), [10])


class AQueuedRunOfMarksSentAgainTests(OfflineMarksSetUp):
    """Check 3 (a) and (b) for marks. The outbox sends one cell per request."""

    def test_the_same_writes_sent_twice_land_once(self):
        for school, host, first, _, child, paper in self.schools:
            with self.subTest(school=school.name):
                self.as_(first)
                key = uuid.uuid4()
                one = self.put(host, paper, child, 14, None, key=key)
                two = self.put(host, paper, child, 14, None, key=key)
                self.assertEqual(one.status_code, 200)
                self.assertEqual(two.status_code, 200)
                self.assertEqual(two.json(), one.json())
                self.assertEqual(self.stored(school, paper, child), [14])
                with connected_to(school):
                    self.assertEqual(SyncReceipt.objects.filter(key=key).count(), 1)

    def test_a_run_cut_off_part_way_and_sent_again_leaves_each_mark_once(self):
        """Four children queued. Two land (the second's answer lost), then all four go again."""
        with connected_to(self.stmarys):
            st_marys_children = [c.pk for c in self.children.values()]
        runs = (
            (self.stmarys, HOST, self.teacher, st_marys_children, self.first_ca_id),
            (self.grace, GRACE_HOST, self.grace_teacher, [self.grace_child.pk],
             self.grace_ca_id),
        )
        for school, host, teacher, children, paper in runs:
            with self.subTest(school=school.name):
                self.as_(teacher)
                queued = [(child, 10 + i, uuid.uuid4()) for i, child in enumerate(children)]
                landed_before_the_cut = queued[: max(1, len(queued) // 2)]
                for child, value, key in landed_before_the_cut:
                    self.assertEqual(self.put(host, paper, child, value, None, key=key).status_code, 200)

                answers = [
                    self.put(host, paper, child, value, None, key=key)
                    for child, value, key in queued
                ]
                self.assertEqual([a.status_code for a in answers], [200] * len(queued))
                with connected_to(school):
                    rows = Score.objects.filter(assessment_id=paper)
                    self.assertEqual(rows.count(), len(queued))
                    self.assertEqual(
                        sorted(rows.values_list("student_membership_id", "value")),
                        sorted((child, value) for child, value, _ in queued),
                    )
                    self.assertEqual(SyncReceipt.objects.count(), len(queued))


__all__ = []
