"""Live invigilation: `docs/cbt.md`, "Live invigilation".

Two schools on their own hosts (`results.tests.fixtures.ChainSetUp`, through the sitting's
own set-up), whose first class, term, test and student share ids. The claims:

- **The live view** says, per student, not started, writing and online, offline since a
  time (the heartbeat gap the server already uses), submitted, or closed by the clock; how
  many questions have a current choice out of the paper's total; the deadline with extra
  time; and the flags the log counts. Offline and not started come first.
- **Nothing in it is an item, an option, a choice or a score**, asserted on every key.
- **Two statements for the rows**: the whole request costs the same at 40 students as at
  300, and the counted answers are read in one statement, not one per student.
- **Counted per account**: past the limit a 429 that says how long to wait; another
  account is not held up; the next window opens again.
- **Invigilators**: named by the principal or an exam officer, logged, removable. One sees
  the live view of that test and gets 404 on every other CBT route, on another test, and at
  the other school; removed, they lose it on the very next request. Everybody who reads
  the sitting log reads the live view; a parent, a student and a bursar get 404.
"""

import json
from datetime import timedelta

from django.db import IntegrityError, connection, transaction
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import URLResolver, get_resolver

import menu
from academics.models import ClassPlacement
from accounts.models import Membership, Role, User
from accounts.services import grant_membership
from cbt import officers, sittings
from cbt.models import (
    AnswerEvent,
    Attempt,
    AttemptEvent,
    AttemptSession,
    InvigilatorGrant,
    QuestionBank,
    Test,
    TestItem,
    TimeExtension,
)
# The module, not the class: a class in this module's namespace is collected here too.
from cbt.tests import test_sitting
from results.tests.fixtures import HOST, THEIR_HOST
from schools.tests.tenants import connected_to

#: Nothing in the live view may be named for any of these: a key containing one is a leak.
FORBIDDEN = ("item", "option", "choice", "chosen", "score", "correct", "explanation", "stem", "event", "key", "mark")


def keys_of(value):
    """Every key in a JSON body, at any depth."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from keys_of(v)
    elif isinstance(value, list):
        for v in value:
            yield from keys_of(v)


class LiveSetUp(test_sitting.SittingSetUp):
    def ada(self):
        return self.children["ada"].pk

    def live(self, who, test_id=None, host=HOST, class_id=None, when=None):
        path = f"tests/{test_id or self.test_id}/live/" + (f"?class_id={class_id}" if class_id else "")
        with self.at(when or self.in_window(8)):
            return self.get(who, path, host=host)

    def name(self, who, member, test_id=None, host=HOST):
        return self.post(who, f"tests/{test_id or self.test_id}/invigilators/", {"membership_id": member.pk}, host=host)

    def remove(self, who, member, test_id=None):
        return self.post(who, f"tests/{test_id or self.test_id}/invigilators/{member.pk}/remove/")

    def rows(self, body):
        return {r["name"]: r for r in body["rows"]}

    def grace_published(self):
        """Grace's own approved test, which has St Mary's test's id."""
        self.fill(self.grace_teacher, 4, host=THEIR_HOST, subject_id=self.grace_maths_id)
        body = self.paper_body(classes=[self.grace_group_id], subject_id=self.grace_maths_id)
        response = self.post(self.grace_teacher, "tests/", body, host=THEIR_HOST)
        self.assertEqual(response.status_code, 200, response.content)
        test_id = response.json()["id"]
        self.assertEqual(self.post(self.grace_teacher, f"tests/{test_id}/submit/", host=THEIR_HOST).status_code, 200)
        self.assertEqual(self.post(self.their_head, f"tests/{test_id}/approve/", host=THEIR_HOST).status_code, 200)
        return test_id


class TheLiveViewTests(LiveSetUp):
    def test_each_status_in_plain_order_with_counts_and_time_left(self):
        # Ada writes and stays online; Emeka goes quiet; Bisi submits; Tunde never starts.
        ada = self.started("SM/001", when=self.in_window(1))
        items = ada["paper"]["items"]
        self.answer(1, items[0]["id"], items[0]["options"][0]["index"], when=self.in_window(2))
        self.answer(2, items[1]["id"], items[1]["options"][1]["index"], when=self.in_window(2))
        # A change of mind is one question, and a cleared answer is none.
        self.answer(3, items[0]["id"], items[0]["options"][2]["index"], when=self.in_window(3))
        self.answer(4, items[2]["id"], items[2]["options"][0]["index"], when=self.in_window(3))
        self.answer(5, items[2]["id"], None, when=self.in_window(3))
        with self.at(self.in_window(7)):
            self.sit("sync/", {"events": [{"seq": 1, "kind": "left_page", "at": self.in_window(7).isoformat(), "seconds": 9}]})
        emeka = test_sitting.Client()
        self.started("SM/002", device=emeka, when=self.in_window(1))
        bisi = test_sitting.Client()
        self.started("SM/003", device=bisi, when=self.in_window(1))
        with self.at(self.in_window(4)):
            self.sit("submit/", {}, device=bisi)
        self.staff(self.teacher, f"tests/{self.test_id}/students/{self.ada()}/extra-time/", {"minutes": 10, "reason": "Power cut"})

        response = self.live(self.head, when=self.in_window(8))

        self.assertEqual(response.status_code, 200, response.content)
        body = response.json()
        rows = self.rows(body)
        self.assertEqual(rows["Ada Obi"]["status"], "writing")
        self.assertEqual(rows["Emeka Nwosu"]["status"], "offline", "not heard from for seven minutes")
        self.assertEqual(rows["Emeka Nwosu"]["last_seen_at"], self.in_window(1).isoformat())
        self.assertEqual(rows["Bisi Ade"]["status"], "submitted")
        self.assertEqual(rows["Ada Obi"]["answered"], 2, "one changed, one cleared")
        self.assertEqual(body["questions"], len(self.item_ids))
        deadline = self.in_window(1) + timedelta(minutes=self.duration + 10)
        self.assertEqual(rows["Ada Obi"]["deadline"], deadline.isoformat(), "extra time is in it")
        self.assertEqual((rows["Ada Obi"]["left_page"], rows["Ada Obi"]["extra_minutes"]), (1, 10))
        order = [r["status"] for r in body["rows"]]
        self.assertEqual(order[0], "offline")
        self.assertEqual(order[1], "not_started")
        self.assertEqual(order[-1], "submitted")
        self.assertEqual(body["summary"], {"started": 3, "writing": 1, "offline": 1, "submitted": 1, "not_started": len(order) - 3})
        self.assertTrue(body["live"])
        self.assertEqual((body["refresh_seconds"], body["gap_seconds"]), (15, 60))

        # Past the deadline and the late window, an open attempt reads as closed by the clock,
        # and nothing was written to say so.
        late = self.live(self.head, when=deadline + timedelta(minutes=10)).json()
        self.assertEqual(self.rows(late)["Ada Obi"]["status"], "clock")
        with connected_to(self.stmarys):
            self.assertEqual(Attempt.objects.filter(submitted_at__isnull=True).count(), 2)

    def test_a_computer_replaced_and_late_answers_refused_are_flagged(self):
        self.started("SM/001", when=self.in_window(1))
        second = test_sitting.Client()
        body = self.started("SM/001", device=second, when=self.in_window(2), seat="Seat 9")
        item = body["paper"]["items"][0]
        deadline = timezone_of(body["deadline"])
        # The old computer, heard from after the deadline, sends an answer: refused, logged.
        with self.at(deadline + timedelta(seconds=30)):
            self.sit("sync/", {}, device=second)
        self.answer(1, item["id"], item["options"][0]["index"], device=second, when=deadline + timedelta(seconds=40))
        ada = self.rows(self.live(self.head, when=deadline + timedelta(seconds=50)).json())["Ada Obi"]
        self.assertEqual((ada["replaced"], ada["late_refused"]), (1, 1))

    def test_one_class_at_a_time_and_a_class_that_does_not_sit_it_is_not_found(self):
        response = self.live(self.head, class_id=self.jss1a_id)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual({r["class_name"] for r in response.json()["rows"]}, {"JSS 1A"})
        self.assertEqual(response.json()["class_id"], self.jss1a_id)
        self.assertEqual(self.live(self.head, class_id=self.jss2a_id).status_code, 404)

    def test_it_stops_once_nobody_is_writing_and_nobody_else_can_start(self):
        self.started("SM/001", when=self.in_window(1))
        with self.at(self.in_window(2)):
            self.sit("submit/", {})
        self.assertTrue(self.live(self.head, when=self.in_window(3)).json()["live"], "others may still start")
        self.assertFalse(self.live(self.head, when=self.closes + timedelta(minutes=1)).json()["live"])

    def test_nothing_in_it_is_an_item_an_option_a_choice_or_a_score(self):
        body = self.started()
        item = body["paper"]["items"][0]
        self.answer(1, item["id"], item["options"][0]["index"])
        response = self.live(self.admin)
        self.assertEqual(response.status_code, 200, response.content)
        keys = set(keys_of(response.json()))
        for key in keys:
            for word in FORBIDDEN:
                with self.subTest(key=key):
                    self.assertNotIn(word, key.lower())
        self.assertLessEqual(keys, LIVE_KEYS, "a key nobody decided on")
        text = response.content.decode()
        with connected_to(self.stmarys):
            for i in TestItem.objects.all():
                self.assertNotIn(i.stem, text)
                for option in i.options:
                    self.assertNotIn(f'"{option}"', text)
        self.assertNotIn(f'"{item["id"]}"', text)


#: Every key the live view may carry, decided here: a new one fails until it is decided.
LIVE_KEYS = {
    "test_id", "title", "now", "opens_at", "closes_at", "questions", "class_id", "classes", "id", "name", "open",
    "summary", "started", "writing", "offline", "submitted", "not_started", "rows", "student_id", "admission_number",
    "class_name", "status", "number", "answered", "deadline", "last_seen_at", "submitted_at", "extra_minutes",
    "left_page", "replaced", "late_refused", "live", "may_read_log", "refresh_seconds", "gap_seconds",
}


def timezone_of(iso):
    from datetime import datetime

    return datetime.fromisoformat(iso)


class TwoStatementsWhateverTheClassTests(LiveSetUp):
    """The live view's cost does not grow with the class: 40 and 300 students alike."""

    def crowd(self, start, count):
        """`count` more students in JSS 1A, a quarter writing, a quarter submitted."""
        with connected_to(self.stmarys):
            test = Test.objects.get(pk=self.test_id)
            items = list(TestItem.objects.filter(test=test).values_list("pk", flat=True))
        users = User.objects.bulk_create(
            [User(username=f"crowd-{n}", full_name=f"Crowd Student {n:03d}") for n in range(start, start + count)]
        )
        members = Membership.objects.bulk_create(
            [Membership(user=u, school=self.stmarys, role=Role.STUDENT, reference=f"CR/{start + i:03d}") for i, u in enumerate(users)]
        )
        now = self.in_window(1)
        with connected_to(self.stmarys):
            ClassPlacement.objects.bulk_create(
                [ClassPlacement(class_group_id=self.jss1a_id, term_id=self.term_id, student_membership_id=m.pk) for m in members]
            )
            sitting_now = [m for i, m in enumerate(members) if i % 4 in (0, 1)]
            attempts = Attempt.objects.bulk_create(
                [
                    Attempt(
                        test=test, student_membership_id=m.pk, student_name=f"Crowd {m.pk}", admission_number=m.reference,
                        class_group_id=self.jss1a_id, class_group_name="JSS 1A", seed=f"s{m.pk}", started_at=now,
                        base_deadline=now + timedelta(minutes=self.duration),
                    )
                    for m in sitting_now
                ]
            )
            sessions = AttemptSession.objects.bulk_create(
                [
                    AttemptSession(attempt=a, token_digest=f"crowd{a.pk:059d}", signed_in_at=now, last_seen_at=now)
                    for a in attempts
                ]
            )
            AnswerEvent.objects.bulk_create(
                [
                    AnswerEvent(attempt=s.attempt, session=s, item_id=item, chosen=0, client_seq=n, chosen_at=now, received_at=now, accepted=True)
                    for s in sessions
                    for n, item in enumerate(items[:2], start=1)
                ]
            )
            AttemptEvent.objects.bulk_create(
                [AttemptEvent(test=test, student_membership_id=a.student_membership_id, attempt=a, kind="left_page", at=now) for a in attempts]
            )
            TimeExtension.objects.bulk_create(
                [
                    TimeExtension(test=test, student_membership_id=a.student_membership_id, student_name="x", attempt=a, minutes=5, reason="Power cut", by_id=1, by_name="x", role="teacher")
                    for a in attempts[::3]
                ]
            )
            for a in attempts[::2]:
                Attempt.objects.filter(pk=a.pk).update(submitted_at=now + timedelta(minutes=3), ended_by="student")

    def measured(self, who):
        with self.at(self.in_window(8)):
            self.as_(who)
        with self.at(self.in_window(8)), CaptureQueriesContext(connection) as queries:
            response = self.client.get(f"/api/cbt/tests/{self.test_id}/live/", HTTP_HOST=HOST)
        connection.set_schema_to_public()
        self.assertEqual(response.status_code, 200, response.content)
        statements = [q["sql"] for q in queries.captured_queries if not q["sql"].startswith("SET ")]
        return response.json(), statements

    def test_forty_and_three_hundred_cost_the_same(self):
        with connected_to(self.stmarys):
            InvigilatorGrant.objects.create(
                test_id=self.test_id, membership_id=self.bursar.pk, kind="named", membership_name="Bursar", role="bursar",
                by_id=self.head.user.pk, by_name="Head", by_role="principal",
            )
        placed = len(self.live(self.head).json()["rows"])
        self.crowd(0, 40 - placed)
        counts = {}
        for size, more in ((40, 0), (300, 260)):
            if more:
                self.crowd(1000, more)
            for label, who in (("principal", self.head), ("teacher", self.teacher), ("invigilator", self.bursar)):
                body, statements = self.measured(who)
                with self.subTest(size=size, who=label):
                    self.assertEqual(len(body["rows"]), size)
                    # The counted answers, the sessions and the flags: one statement for all.
                    self.assertEqual(sum('"cbt_answerevent"' in s for s in statements), 1, statements)
                    self.assertEqual(sum('FROM "cbt_attempt"' in s for s in statements), 1, statements)
                    counts.setdefault(label, set()).add(len(statements))
        for who, seen in counts.items():
            with self.subTest(who=who):
                self.assertEqual(len(seen), 1, f"{who}'s cost grew with the class: {seen}")
        # Pinned, so a change in what the view costs is one somebody meant. Not counting each
        # `SET search_path`: the host, the session, the user and their roles (the
        # middleware's, every route's); the counter (one upsert); the test with its paper's
        # size; the access check (the roles again, and for a teacher their assignments, for
        # an invigilator their grants); the classes with their hand controls; **the roster
        # and the attempts, the two for the rows**; and the session written back in its
        # savepoint.
        self.assertEqual(counts, {label: {n} for label, n in PINNED.items()})
        body, _ = self.measured(self.head)
        self.assertEqual(body["summary"]["started"] + body["summary"]["not_started"], 300)


#: What one live view costs, by who asks, whatever the class size.
PINNED = {"principal": 13, "teacher": 19, "invigilator": 14}


class ItIsCountedPerAccountTests(LiveSetUp):
    @override_settings(CBT_LIVE_MAX_PER_ACCOUNT=3, CBT_LIVE_WINDOW=60)
    def test_past_the_limit_it_says_how_long_to_wait_and_nobody_else_waits(self):
        when = self.in_window(8)
        for _ in range(3):
            self.assertEqual(self.live(self.head, when=when).status_code, 200)
        waiting = self.live(self.head, when=when + timedelta(seconds=5))
        self.assertEqual(waiting.status_code, 429)
        self.assertEqual(waiting.json()["retry_after"], 55)
        self.assertEqual(waiting["Retry-After"], "55")
        self.assertEqual(self.live(self.teacher, when=when).status_code, 200, "another account is not held up")
        self.assertEqual(self.live(self.head, when=when + timedelta(seconds=61)).status_code, 200, "a new window")


class InvigilatorsTests(LiveSetUp):
    def setUp(self):
        super().setUp()
        self.officer = grant_membership(
            User.objects.create_user("obi", "a-long-password-1", full_name="Obi Officer"), self.stmarys, Role.TEACHER
        )
        with connected_to(self.stmarys):
            officers.name_as(self.head.user, self.stmarys, self.officer.pk)

    def second_test(self):
        """Another approved test at St Mary's, for JSS 1A."""
        test_id = self.set_test(title="Second CA test")
        self.assertEqual(self.post(self.teacher, f"tests/{test_id}/submit/").status_code, 200)
        self.assertEqual(self.post(self.head, f"tests/{test_id}/approve/").status_code, 200)
        return test_id

    def test_everybody_who_reads_the_log_reads_the_live_view_and_nobody_else(self):
        for who in (self.teacher, self.head, self.vp, self.admin, self.officer):
            with self.subTest(who=who.user.username):
                self.assertEqual(self.live(who).status_code, 200)
                self.assertEqual(self.get(who, f"tests/{self.test_id}/sitting/").status_code, 200, "the log is unchanged")
        parent = self.parent_user
        student = self.children["ada"].user
        for who in (self.bursar, parent, student, self.tayo):
            with self.subTest(who=getattr(who, "username", None) or who.user.username):
                response = self.live(who)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.json()["detail"], "There is no such test of yours here.")
        self.assertEqual(self.live(self.their_head, host=THEIR_HOST).status_code, 404, "no such test at Grace")

    def test_the_principal_or_an_exam_officer_names_and_removes_and_both_are_logged(self):
        named = self.name(self.head, self.bursar)
        self.assertEqual(named.status_code, 200, named.content)
        self.assertEqual([i["name"] for i in named.json()["current"]], [self.bursar.user.full_name])
        self.assertNotIn(self.bursar.pk, [m["membership_id"] for m in named.json()["staff"]])
        self.assertEqual(self.name(self.officer, self.tayo).status_code, 200)
        self.assertEqual(self.name(self.head, self.bursar).status_code, 422, "already named")
        for who in (self.teacher, self.vp, self.admin):
            with self.subTest(who=who.user.username):
                self.assertEqual(self.name(who, self.vp).status_code, 403)
                self.assertEqual(self.get(who, f"tests/{self.test_id}/invigilators/").status_code, 403)
        for who in (self.bursar, self.parent_user):
            self.assertEqual(self.name(who, self.vp).status_code, 404)
        self.assertEqual(self.name(self.head, self.children["bisi"]).status_code, 422, "a student is not staff")
        self.assertEqual(self.name(self.head, self.their_head).status_code, 422, "another school's staff")
        removed = self.remove(self.officer, self.bursar)
        self.assertEqual(removed.status_code, 200, removed.content)
        self.assertEqual(self.remove(self.head, self.bursar).status_code, 422, "not one now")
        history = removed.json()["history"]
        self.assertEqual(
            [(h["what"], h["by_role"]) for h in history],
            [("Named", "principal"), ("Named", "exam officer"), ("Removed", "exam officer")],
        )
        self.assertTrue(all(h["at"] and h["by"] for h in history))
        with connected_to(self.stmarys):
            row = InvigilatorGrant.objects.first()
            with self.assertRaises(IntegrityError), transaction.atomic():
                InvigilatorGrant.objects.filter(pk=row.pk).update(kind="removed")
            with self.assertRaises(IntegrityError), transaction.atomic():
                InvigilatorGrant.objects.filter(pk=row.pk).delete()

    def test_an_invigilator_sees_this_live_view_and_nothing_else_and_loses_it_at_once(self):
        other = self.second_test()
        self.started()
        self.assertEqual(self.live(self.bursar).status_code, 404, "before naming")
        self.assertEqual(self.name(self.head, self.bursar).status_code, 200)

        mine = self.live(self.bursar)
        self.assertEqual(mine.status_code, 200, mine.content)
        self.assertFalse(mine.json()["may_read_log"], "no link to the full log")
        self.assertEqual(self.live(self.bursar, test_id=other).status_code, 404, "another test")
        # Not a member at Grace: the platform's own door refuses before any CBT route is
        # asked (`OneTestOneSchoolTests` holds a member of both getting 404).
        self.assertIn(self.live(self.bursar, host=THEIR_HOST).status_code, (403, 404), "the same id at Grace")
        listed = self.get(self.bursar, "live/")
        self.assertEqual([t["test_id"] for t in listed.json()["tests"]], [self.test_id])
        with connected_to(self.stmarys):
            roles = self.bursar.user.roles_at(self.stmarys)
            self.assertIn("invigilate", menu.named_keys(roles, self.bursar.user, self.stmarys))

        for path, method in self.every_other_cbt_route(other):
            with self.subTest(path=path, method=method):
                self.as_(self.bursar)
                if method == "get":
                    response = self.client.get(path, HTTP_HOST=HOST)
                else:
                    response = self.client.post(path, data="{}", content_type="application/json", HTTP_HOST=HOST)
                connection.set_schema_to_public()
                self.assertNotIn(b"Ada Obi", response.content)
                if path == "/api/cbt/scores/" and method == "get":
                    # A family's route (`cbt.results_api`): this login's own children here.
                    self.assertEqual(response.json(), {"children": []})
                    continue
                self.assertIn(response.status_code, (404, 405), response.content)
                if response.status_code == 404 and path.startswith(f"/api/cbt/tests/{self.test_id}/"):
                    # The door's own 404, coded so the pages say "not yours" (`cbt.gate`); the
                    # invigilator routes ask their own question (`cbt.live_api`).
                    door = "/invigilators/" not in path
                    self.assertEqual(response.json().get("code"), "not_cbt_staff" if door else None, path)

        self.assertEqual(self.remove(self.head, self.bursar).status_code, 200)
        self.assertEqual(self.live(self.bursar).status_code, 404, "removed: gone on the very next request")
        self.assertEqual(self.get(self.bursar, "live/").status_code, 404)
        with connected_to(self.stmarys):
            self.assertNotIn("invigilate", menu.named_keys(roles, self.bursar.user, self.stmarys))

    def test_a_teacher_named_invigilator_gains_the_live_view_and_nothing_they_lacked(self):
        """Tayo teaches nothing: named, the live view; the log, extra time, retakes and the
        code stay refused as they were."""
        self.started()
        with self.at(self.in_window(7)):
            self.sit("submit/", {})
        self.name(self.head, self.tayo)
        self.assertEqual(self.live(self.tayo).status_code, 200)
        self.assertEqual(self.get(self.tayo, f"tests/{self.test_id}/sitting/").status_code, 403)
        for path, data in (
            (f"tests/{self.test_id}/students/{self.ada()}/extra-time/", {"minutes": 5, "reason": "x"}),
            (f"tests/{self.test_id}/students/{self.ada()}/retake/", {"reason": "x"}),
            (f"tests/{self.test_id}/code/", {}),
            (f"tests/{self.test_id}/classes/{self.jss1a_id}/close/", {"reason": "x"}),
            (f"tests/{self.test_id}/invigilators/", {"membership_id": self.vp.pk}),
        ):
            with self.subTest(path=path):
                self.assertIn(self.post(self.tayo, path, data).status_code, (403, 404))
        for path in (f"tests/{self.test_id}/results/", f"tests/{self.test_id}/preview/", f"tests/{self.test_id}/"):
            with self.subTest(path=path):
                self.assertIn(self.get(self.tayo, path).status_code, (403, 404))

    def test_a_suspended_invigilator_sees_nothing(self):
        self.name(self.head, self.bursar)
        Membership.objects.filter(pk=self.bursar.pk).update(status="suspended")
        self.assertIn(self.live(self.bursar).status_code, (401, 403, 404))

    def every_other_cbt_route(self, other):
        """Every route under `/api/cbt/` but the live view of this test, filled in with this
        school's ids: the test, a class, a student, a question and an item that exist."""
        with connected_to(self.stmarys):
            item = TestItem.objects.filter(test_id=self.test_id).first()
            question = item.origin_question_id
            bank = QuestionBank.objects.first()
        values = {
            "test_id": self.test_id, "class_group_id": self.jss1a_id, "student_id": self.ada(),
            "membership_id": self.bursar.pk, "question_id": question, "item_id": item.pk, "release_id": 1,
            "subject_id": bank.subject_id, "level": bank.level, "key": "x", "variant": "full.webp",
        }
        seen = set()
        for route in _cbt_routes():
            path = "/" + route
            for name, value in values.items():
                path = path.replace(f"<int:{name}>", str(value)).replace(f"<{name}>", str(value))
            if path in (f"/api/cbt/tests/{self.test_id}/live/", "/api/cbt/live/") or path in seen:
                continue
            seen.add(path)
            yield path, "get"
            yield path, "post"
        yield f"/api/cbt/tests/{other}/sitting/", "get"
        yield f"/api/cbt/tests/{other}/live/", "get"


def _cbt_routes():
    def walk(patterns, prefix=""):
        for p in patterns:
            if isinstance(p, URLResolver):
                yield from walk(p.url_patterns, prefix + str(p.pattern))
            else:
                yield prefix + str(p.pattern)

    return [r for r in walk(get_resolver().url_patterns) if r.startswith("api/cbt/")]


class OneTestOneSchoolTests(LiveSetUp):
    def test_a_grant_at_one_school_opens_nothing_at_the_other(self):
        """Grace's test has St Mary's test's id; St Mary's invigilator, a member of staff
        at both, is named at St Mary's only."""
        grace_test = self.grace_published()
        self.assertEqual(grace_test, self.test_id)
        both = grant_membership(self.bursar.user, self.grace, Role.BURSAR)
        self.name(self.head, self.bursar)
        self.assertEqual(self.live(self.bursar).status_code, 200)
        self.assertEqual(self.live(both, host=THEIR_HOST).status_code, 404)
        self.assertEqual(self.live(self.their_head, host=THEIR_HOST).status_code, 200, "Grace's own principal")
        self.assertEqual(json.loads(self.live(self.their_head, host=THEIR_HOST).content)["rows"][0]["name"], "Chidi Eze")
