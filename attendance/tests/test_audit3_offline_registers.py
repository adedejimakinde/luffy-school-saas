"""Audit part 3, check 3: registers queued on a phone, sent twice or in part.

`docs/audit/2026-12-part3-offline-limits-backups.md`. Two schools, the real route
(`PUT /api/attendance/classes/{id}/terms/{id}/{day}/`), Postgres. The phone queues
one entry per register per day with a key and a base (`static/register/outbox.js`).

- Passing: a register sent twice is one register with one mark per child; a run of
  registers cut off part way and sent again leaves each register and mark once; a
  child the office changed since the phone's base is a conflict for that child alone,
  named with both answers.
- H-04, fixed: a child the phone showed and marked, who has since left the class, is
  refused by name with the reason "left the class", and every child the phone sent is
  in exactly one list of the answer.
"""

import json
import uuid
from datetime import timedelta

from django.db import connection

from academics import services as academics
from academics.models import ClassGroup, Term
from attendance.models import AttendanceMark, AttendanceStatus, Register
from attendance.tests.fixtures import A_SCHOOL_DAY
from accounts.models import User
from accounts.services import enroll_student
from gradebook.tests.fixtures import PASSWORD, MarkingSetUp
from schools.models import Domain
from schools.tests.tenants import connected_to
from sync.models import SyncReceipt

HOST = "st-marys.testserver"
GRACE_HOST = "grace.testserver"


class OfflineRegistersSetUp(MarkingSetUp):
    def setUp(self):
        super().setUp()
        Domain.objects.create(tenant=self.stmarys, domain=HOST, is_primary=True)
        Domain.objects.create(tenant=self.grace, domain=GRACE_HOST, is_primary=True)
        # A second child at Grace, so a child can leave and still leave a roster.
        self.uche = enroll_student(
            User.objects.create_user("uche", PASSWORD, full_name="Uche Obi"), self.grace
        )
        with connected_to(self.grace):
            academics.place_student(self.grace_group, self.grace_term, self.uche)
        with connected_to(self.stmarys):
            st_marys_roster = sorted(c.pk for c in self.children.values())
        # (school, host, teacher, class id, term id, roster)
        self.schools = (
            (self.stmarys, HOST, self.teacher, self.jss1a_id, self.term_id, st_marys_roster),
            (self.grace, GRACE_HOST, self.grace_teacher, self.grace_group_id,
             self.grace_term_id, sorted([self.grace_child.pk, self.uche.pk])),
        )
        # Who leaves the class in H-04's test, at each school.
        self.leavers = {self.stmarys.pk: self.children["tunde"], self.grace.pk: self.uche}

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def take(self, host, teacher, group, term, day, absent, shown, base=None, key=None):
        self.client.force_login(teacher.user)
        body = {"absent_ids": absent, "shown_ids": shown}
        if base is not None:
            body["base"] = base
        if key is not None:
            body["key"] = str(key)
        return self.client.put(
            f"/api/attendance/classes/{group}/terms/{term}/{day.isoformat()}/",
            data=json.dumps(body),
            content_type="application/json",
            HTTP_HOST=host,
        )

    def marks(self, school, group):
        with connected_to(school):
            return sorted(
                AttendanceMark.objects.filter(register__class_group_id=group).values_list(
                    "register__taken_on", "student_membership_id", "status"
                )
            )


class RegistersSentTwiceOrInPartTests(OfflineRegistersSetUp):
    EMPTY_BASE = {"absent_ids": [], "present_ids": []}

    def test_a_register_sent_twice_is_one_register(self):
        for school, host, teacher, group, term, roster in self.schools:
            with self.subTest(school=school.name):
                key = uuid.uuid4()
                absent = roster[:1]
                one = self.take(host, teacher, group, term, A_SCHOOL_DAY, absent, roster,
                                self.EMPTY_BASE, key)
                two = self.take(host, teacher, group, term, A_SCHOOL_DAY, absent, roster,
                                self.EMPTY_BASE, key)
                self.assertEqual(one.status_code, 200, one.content)
                self.assertEqual(two.json(), one.json())
                with connected_to(school):
                    self.assertEqual(Register.objects.filter(class_group_id=group).count(), 1)
                    self.assertEqual(SyncReceipt.objects.filter(key=key).count(), 1)
                self.assertEqual(len(self.marks(school, group)), len(roster))

    def test_a_run_of_registers_cut_off_part_way_and_sent_again_lands_each_once(self):
        days = [A_SCHOOL_DAY + timedelta(days=n) for n in (0, 1, 2)]  # Wed, Thu, Fri
        for school, host, teacher, group, term, roster in self.schools:
            with self.subTest(school=school.name):
                queued = [(day, uuid.uuid4()) for day in days]
                self.take(host, teacher, group, term, days[0], roster[:1], roster,
                          self.EMPTY_BASE, queued[0][1])  # landed; its answer lost
                answers = [
                    self.take(host, teacher, group, term, day, roster[:1], roster,
                              self.EMPTY_BASE, key)
                    for day, key in queued
                ]
                self.assertEqual([a.status_code for a in answers], [200, 200, 200])
                with connected_to(school):
                    self.assertEqual(Register.objects.filter(class_group_id=group).count(), 3)
                marks = self.marks(school, group)
                self.assertEqual(len(marks), 3 * len(roster))
                self.assertEqual(len(set((d, s) for d, s, _ in marks)), len(marks))

    def test_a_child_the_office_changed_is_a_conflict_for_that_child_alone(self):
        """Check 3 (c): the answer says, child by child, what happened."""
        school, host, teacher, group, term, roster = self.schools[0]
        ada, emeka, *_ = roster
        # The phone opened the register before anybody took it: everyone unmarked.
        # The office then marks Ada present. The phone, offline, marks Ada and Emeka absent.
        self.take(host, self.head, group, term, A_SCHOOL_DAY, [], [ada], self.EMPTY_BASE)
        late = self.take(host, teacher, group, term, A_SCHOOL_DAY, [ada, emeka], roster,
                         self.EMPTY_BASE, uuid.uuid4())
        self.assertEqual(late.status_code, 200, late.content)
        body = late.json()
        self.assertEqual([c["student_membership_id"] for c in body["conflicts"]], [ada])
        self.assertEqual(
            (body["conflicts"][0]["yours"], body["conflicts"][0]["now"]),
            (AttendanceStatus.ABSENT.value, AttendanceStatus.PRESENT.value),
        )
        self.assertIn(emeka, body["absent"])
        with connected_to(school):
            self.assertEqual(
                AttendanceMark.objects.get(student_membership_id=ada).status,
                AttendanceStatus.PRESENT.value,
            )
        # And the other school's register for the same day is untouched by any of it.
        self.assertEqual(self.marks(self.grace, self.grace_group_id), [])

    def test_every_child_the_phone_sent_is_accounted_for(self):
        """H-04. Emeka was on the phone's register and marked present. He was moved to
        JSS 1B before it arrived. The answer used to name him in no list, so neither the
        phone nor the teacher learned that his mark was not written. Now every id in
        `shown_ids` or `absent_ids` is in exactly one list of the answer, and the leaver
        is refused with a reason the teacher can read."""
        for school, host, teacher, group, term, roster in self.schools:
            with self.subTest(school=school.name):
                leaver = self.leavers[school.pk]
                stayer = next(sid for sid in roster if sid != leaver.pk)
                with connected_to(school):
                    elsewhere = ClassGroup.objects.create(name="JSS 1C", level=1)
                    academics.move_student(elsewhere, Term.objects.get(pk=term), leaver)
                # The phone drew both children, marked the stayer absent and the leaver present.
                answer = self.take(host, teacher, group, term, A_SCHOOL_DAY, [stayer],
                                   roster, self.EMPTY_BASE, uuid.uuid4())
                self.assertEqual(answer.status_code, 200, answer.content)
                body = answer.json()
                lists = ("present", "absent", "appeared", "not_on_the_roster",
                         "marked_elsewhere", "untouched", "already")
                named = [sid for name in lists for sid in body[name]]
                named += [c["student_membership_id"] for c in body["conflicts"]]
                self.assertIn(stayer, body["absent"])
                self.assertIn(leaver.pk, named)
                self.assertEqual(sorted(named), sorted(roster), "each child in exactly one list")
                self.assertEqual(
                    body["refused"],
                    [{"student_membership_id": leaver.pk, "yours": "present", "why": "left the class"}],
                )
                with connected_to(school):
                    self.assertFalse(
                        AttendanceMark.objects.filter(student_membership_id=leaver.pk).exists()
                    )

    def test_an_absentee_who_left_is_refused_too_with_or_without_a_base(self):
        """The old half of the rule, now refused with a reason as well: an absentee who
        left, sent by a phone (with a base) and by a page with none."""
        for school, host, teacher, group, term, roster in self.schools:
            with self.subTest(school=school.name):
                leaver = self.leavers[school.pk]
                with connected_to(school):
                    elsewhere = ClassGroup.objects.create(name="JSS 1C", level=1)
                    academics.move_student(elsewhere, Term.objects.get(pk=term), leaver)
                for base in (self.EMPTY_BASE, None):
                    answer = self.take(host, teacher, group, term, A_SCHOOL_DAY, [leaver.pk],
                                       roster, base, uuid.uuid4())
                    self.assertEqual(answer.status_code, 200, answer.content)
                    body = answer.json()
                    self.assertEqual(body["not_on_the_roster"], [leaver.pk])
                    self.assertEqual(
                        body["refused"],
                        [{"student_membership_id": leaver.pk, "yours": "absent", "why": "left the class"}],
                    )

__all__ = []
