"""Audit part 3, check 3: CBT answers queued on the exam computer, sent twice or in part.

`docs/audit/2026-12-part3-offline-limits-backups.md`. Two schools, real HTTP routes,
Postgres. The exam computer keeps every choice in its outbox (`static/sit/outbox.js`)
with a sequence number per session, and `(session, client_seq)` is the server's key.

- Passing: a batch sent twice records each answer once; a batch cut off part way and
  sent again leaves every answer present once; each answer in a batch is answered by
  sequence number (acked, and refused with a reason where it was refused).
- H-03, fixed: an answer the server cannot read is refused by its sequence number
  with the reason `unreadable` and logged, and a submit reads every choice it carries
  (up to `MAX_SUBMIT`; past that it is refused whole and closes nothing). Every answer
  is answered by number as `applied`, `duplicate` or `refused`.
"""

from django.test import Client

from cbt.models import AnswerEvent, Attempt, AttemptEvent
from cbt.sitting import MAX_BATCH, MAX_SUBMIT
from cbt.tests import test_sitting
from results.tests.fixtures import THEIR_HOST
from schools.tests.tenants import connected_to


class OfflineAnswersSetUp(test_sitting.SittingSetUp):
    def setUp(self):
        super().setUp()
        self.grace_test_id = test_sitting.TheDoorTests.grace_published(self)
        self.grace_device = Client()

    def both(self):
        """(school, host, device, first item ids, test id) for a student sitting at each."""
        ours = self.started()
        with self.at(self.in_window()):
            door = self.sit(
                "door/",
                {"code": test_sitting.GRACE_CODE, "admission_number": "SM/001",
                 "pin": self.grace_pins["SM/001"]},
                device=self.grace_device, host=THEIR_HOST,
            )
            self.assertEqual(door.status_code, 200, door.content)
            theirs = self.sit(
                "start/", {"ticket": door.json()["ticket"]}, device=self.grace_device,
                host=THEIR_HOST,
            ).json()
        return (
            (self.stmarys, test_sitting.HOST, self.device,
             [i["id"] for i in ours["paper"]["items"]], self.test_id),
            (self.grace, THEIR_HOST, self.grace_device,
             [i["id"] for i in theirs["paper"]["items"]], self.grace_test_id),
        )

    def batch(self, path, answers, device, host, when=None, **extra):
        when = when or self.in_window(6)
        body = {
            "answers": [
                {"seq": s, "item": i, "chosen": c, "chosen_at": when.isoformat()}
                for s, i, c in answers
            ],
            **extra,
        }
        with self.at(when):
            response = self.sit(path, body, device=device, host=host)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def rows(self, school, test_id):
        with connected_to(school):
            attempt = Attempt.objects.get(test_id=test_id)
            return list(
                AnswerEvent.objects.filter(attempt=attempt)
                .order_by("client_seq")
                .values_list("client_seq", "item_id", "chosen")
            )

    def counted(self, school, test_id):
        from cbt import sitting

        with connected_to(school):
            return sitting.counted_answers(Attempt.objects.get(test_id=test_id))


class AnswersSentTwiceOrInPartTests(OfflineAnswersSetUp):
    def test_a_batch_sent_twice_is_recorded_once(self):
        for school, host, device, items, test_id in self.both():
            with self.subTest(school=school.name):
                answers = [(1, items[0], 1), (2, items[1], 2), (3, items[0], 3)]
                first = self.batch("sync/", answers, device, host)
                again = self.batch("sync/", answers, device, host)
                self.assertEqual(first["acks"], [1, 2, 3])
                self.assertEqual(again["acks"], [1, 2, 3])
                self.assertEqual(len(self.rows(school, test_id)), 3)
                self.assertEqual(self.counted(school, test_id), {items[0]: 3, items[1]: 2})

    def test_a_batch_cut_off_part_way_and_sent_again_leaves_each_answer_once(self):
        for school, host, device, items, test_id in self.both():
            with self.subTest(school=school.name):
                answers = [(1, items[0], 1), (2, items[1], 2), (3, items[2], 0), (4, items[3], 1)]
                # The first two reached the school; the answer to that request was lost.
                self.batch("sync/", answers[:2], device, host)
                again = self.batch("sync/", answers, device, host)
                self.assertEqual(again["acks"], [1, 2, 3, 4])
                self.assertEqual(
                    self.rows(school, test_id),
                    [(s, i, c) for s, i, c in answers],
                )

    def test_each_answer_is_answered_by_its_sequence_number(self):
        """Check 3 (c): the computer drops from its outbox only what was acked."""
        for school, host, device, items, test_id in self.both():
            with self.subTest(school=school.name):
                body = self.batch("sync/", [(1, items[0], 1), (2, items[1], 0)], device, host)
                self.assertEqual(sorted(body["acks"]), [1, 2])
                self.assertEqual(body["refused"], [])


class WhatTheComputerIsNeverToldTests(OfflineAnswersSetUp):
    def test_an_answer_the_school_cannot_read_is_refused_by_number(self):
        """H-03. An option that is not on the paper (a corrupt or stale entry) gets no
        ack and no refusal, so the computer sends it with every sync until the submit,
        and then forgets it. Safe: it is refused by its sequence number, with a reason."""
        for school, host, device, items, test_id in self.both():
            with self.subTest(school=school.name):
                body = self.batch("sync/", [(1, items[0], 1), (2, items[1], 99)], device, host)
                self.assertIn(1, body["acks"])
                self.assertIn(2, [r["seq"] for r in body["refused"]] + body["acks"])

    def test_a_submit_with_more_than_max_batch_choices_reads_every_one(self):
        """H-03. A student offline for most of the test who changes answers often can
        hold more than 500 choices. The submit reads the first 500, closes the attempt,
        and the computer clears its outbox on the 200: the later choices, which are the
        student's final answers, are never recorded. Safe: every choice sent is read
        (or the submit refused until the rest are sent), and the last choice counts."""
        for school, host, device, items, test_id in self.both():
            with self.subTest(school=school.name):
                total = MAX_BATCH + 1
                answers = [(seq, items[0], seq % 2) for seq in range(1, total)]
                answers.append((total, items[1], 3))  # the last choice, on another item
                body = self.batch("submit/", answers, device, host)
                self.assertTrue(body["closed"])
                self.assertEqual(max(body["acks"]), total)
                self.assertEqual(self.counted(school, test_id).get(items[1]), 3)


class EveryAnswerIsAnsweredByNumberTests(OfflineAnswersSetUp):
    """H-03: applied, duplicate or refused, for every answer sent, at both schools."""

    def test_each_answer_gets_one_result_and_an_unreadable_one_is_refused_and_logged(self):
        for school, host, device, items, test_id in self.both():
            with self.subTest(school=school.name):
                self.batch("sync/", [(1, items[0], 1)], device, host)
                when = self.in_window(7)
                body = {"answers": [
                    {"seq": 1, "item": items[0], "chosen": 1, "chosen_at": when.isoformat()},  # again
                    {"seq": 2, "item": items[1], "chosen": 2, "chosen_at": when.isoformat()},
                    {"seq": 3, "item": 987654, "chosen": 0, "chosen_at": when.isoformat()},  # no such item
                    {"seq": 4, "item": items[2], "chosen": 99, "chosen_at": when.isoformat()},  # no such option
                    {"seq": 5, "item": items[3], "chosen": "B", "chosen_at": when.isoformat()},  # not a number
                    {"seq": "x", "item": items[3], "chosen": 0},  # nothing to name it by
                ]}
                with self.at(when):
                    answer = self.sit("sync/", body, device=device, host=host)
                self.assertEqual(answer.status_code, 200, answer.content)
                out = answer.json()
                self.assertEqual(
                    [(r["seq"], r["result"], r.get("why", "")) for r in out["results"]],
                    [(1, "duplicate", ""), (2, "applied", ""), (3, "refused", "unreadable"),
                     (4, "refused", "unreadable"), (5, "refused", "unreadable"),
                     (None, "refused", "unreadable")],
                )
                # The one with no number is named by where it sat in the batch.
                self.assertEqual(out["results"][-1]["at"], 5)
                self.assertEqual(out["acks"], [1, 2, 3, 4, 5])
                self.assertEqual(
                    [(r["seq"], r["why"]) for r in out["refused"]],
                    [(3, "unreadable"), (4, "unreadable"), (5, "unreadable"), (None, "unreadable")],
                )
                self.assertEqual(out["unread"], [])
                # Nothing kept for the unreadable ones; the log counts them.
                self.assertEqual([r[0] for r in self.rows(school, test_id)], [1, 2])
                with connected_to(school):
                    logged = list(AttemptEvent.objects.filter(
                        attempt__test_id=test_id, kind="unreadable").values_list("detail", flat=True))
                self.assertEqual(logged, [{"count": 4}])

    def test_a_late_answer_is_refused_by_number_with_its_reason(self):
        for school, host, device, items, test_id in self.both():
            with self.subTest(school=school.name):
                cookies = device.cookies.copy()
                body = self.batch("submit/", [(1, items[0], 1)], device, host)
                self.assertTrue(body["closed"])
                # A second tab, or a resend from before the submit's answer arrived.
                device.cookies = cookies
                again = self.batch("sync/", [(1, items[0], 1), (2, items[1], 1)], device, host)
                self.assertEqual(
                    [(r["seq"], r["result"], r.get("why", "")) for r in again["results"]],
                    [(1, "duplicate", ""), (2, "refused", "after_submit")],
                )

    def test_a_sync_past_max_batch_names_the_rest_as_unread_and_reads_them_next_time(self):
        for school, host, device, items, test_id in self.both():
            with self.subTest(school=school.name):
                answers = [(seq, items[seq % 2], seq % 3) for seq in range(1, MAX_BATCH + 4)]
                first = self.batch("sync/", answers, device, host)
                self.assertEqual(len(first["results"]), MAX_BATCH)
                self.assertEqual(first["unread"], [MAX_BATCH + 1, MAX_BATCH + 2, MAX_BATCH + 3])
                self.assertNotIn(MAX_BATCH + 1, first["acks"])
                self.assertEqual(len(self.rows(school, test_id)), MAX_BATCH)
                rest = self.batch("sync/", answers[MAX_BATCH:], device, host)
                self.assertEqual(rest["acks"], [MAX_BATCH + 1, MAX_BATCH + 2, MAX_BATCH + 3])
                self.assertEqual(len(self.rows(school, test_id)), MAX_BATCH + 3)

    def test_a_submit_past_max_submit_is_refused_whole_and_closes_nothing(self):
        for school, host, device, items, test_id in self.both():
            with self.subTest(school=school.name):
                when = self.in_window(6)
                body = {"answers": [
                    {"seq": seq, "item": items[0], "chosen": seq % 2, "chosen_at": when.isoformat()}
                    for seq in range(1, MAX_SUBMIT + 2)
                ]}
                with self.at(when):
                    answer = self.sit("submit/", body, device=device, host=host)
                self.assertEqual(answer.status_code, 413, answer.content)
                self.assertTrue(answer.json()["too_many"])
                self.assertEqual(answer.json()["max_batch"], MAX_BATCH)
                self.assertEqual(self.rows(school, test_id), [])
                with connected_to(school):
                    self.assertTrue(Attempt.objects.get(test_id=test_id).is_open)
                # The computer kept its cookie: a submit it can carry still closes.
                done = self.batch("submit/", [(1, items[0], 1)], device, host)
                self.assertTrue(done["closed"])


__all__ = []
