"""Marking, and what a family sees of it before and after it is returned."""

from datetime import timedelta

from homework.models import Mark, MarkReturn, Post

from . import base


class MarkingTests(base.HomeworkSetUp):
    def test_only_a_teacher_of_the_class_and_subject_marks(self):
        post_id, theirs = self.posted(), self.posted(school=self.grace)
        self.ok(self.send_in(self.ada_mother, self.ada, post_id), 201)
        self.ok(self.send_in(self.their_parent, self.ngozi, theirs, school=self.grace), 201)
        version = self.versions(post_id, self.ada)[0].pk
        seen = {"submission_id": version, "seen_mark_id": None}
        for user, status in ((self.principal, 403), (self.vice, 403), (self.admin, 403), (self.other_teacher, 404),
                             (self.bursar, 404), (self.ada_mother, 404)):
            self.assertEqual(self.mark(user, post_id, self.ada, 9, **seen).status_code, status)
            self.assertEqual(self.give_back(user, post_id).status_code, status)
        self.assertEqual(self.mark(self.their_teacher, theirs, self.ada, 9, school=self.grace, **seen).status_code, 404)
        self.assertEqual((self.rows(Mark), self.rows(Mark, self.grace)), ([], []))
        self.ok(self.mark(self.teacher, post_id, self.ada, 9))
        self.ok(self.mark(self.their_teacher, theirs, self.ngozi, 4, school=self.grace))

    def test_a_mark_is_a_whole_number_up_to_the_maximum(self):
        post_id = self.posted()
        self.posted(school=self.grace)
        self.ok(self.send_in(self.ada_mother, self.ada, post_id), 201)
        for wrong in (11, -1, 7.5, "7", True, None):
            with self.subTest(wrong=wrong):
                self.assertEqual(self.mark(self.teacher, post_id, self.ada, wrong).status_code, 422)
        self.assertEqual(self.mark(self.teacher, post_id, self.bola, 5).status_code, 422, "nothing to mark")
        self.assertEqual(self.mark(self.teacher, post_id, self.chidi, 5, submission_id=None, seen_mark_id=None).status_code, 404)
        self.assertEqual(self.rows(Mark), [])
        self.ok(self.mark(self.teacher, post_id, self.ada, 0))

    def test_nobody_at_home_sees_a_mark_until_it_is_returned(self):
        post_id, theirs = self.posted(), self.posted(school=self.grace)
        self.ok(self.send_in(self.ada_mother, self.ada, post_id), 201)
        self.ok(self.send_in(self.bola_father, self.bola, post_id), 201)
        self.ok(self.send_in(self.their_parent, self.ngozi, theirs, school=self.grace), 201)
        self.ok(self.mark(self.teacher, post_id, self.ada, 7, "Show your working."))
        self.ok(self.mark(self.teacher, post_id, self.bola, 3))

        answer = self.seen(self.ada_mother, self.ada, post_id)
        self.assertEqual((answer.json()["state"], answer.json()["result"]), ("submitted", None))
        self.assertNotIn("Show your working", answer.content.decode())

        self.assertEqual(self.ok(self.give_back(self.teacher, post_id, [self.ada]))["returned"], 1)
        shown = self.ok(self.seen(self.ada_mother, self.ada, post_id))
        self.assertEqual((shown["state"], shown["result"]["mark"], shown["result"]["comment"]),
                         ("returned", 7, "Show your working."))
        self.assertEqual(self.ok(self.seen(self.bola_father, self.bola, post_id))["state"], "submitted")

        # A new mark is not seen until it is returned too; the old one goes on being shown.
        self.ok(self.mark(self.teacher, post_id, self.ada, 9, "Better than I thought."))
        again = self.ok(self.seen(self.ada_mother, self.ada, post_id))
        self.assertEqual((again["state"], again["result"]["mark"]), ("submitted", 7))
        self.assertEqual(self.ok(self.give_back(self.teacher, post_id))["returned"], 2)
        self.assertEqual(self.ok(self.seen(self.ada_mother, self.ada, post_id))["result"]["mark"], 9)
        self.assertEqual(self.ok(self.give_back(self.teacher, post_id))["returned"], 0)
        self.assertEqual((len(self.rows(Mark)), len(self.rows(MarkReturn))), (3, 3), "every mark is kept")
        self.assertIsNone(self.ok(self.seen(self.their_parent, self.ngozi, theirs, school=self.grace))["result"])

    def test_two_teachers_do_not_write_over_each_other_unseen(self):
        post_id = self.posted()
        self.posted(school=self.grace)
        self.teaches(self.primary_teacher, self.jss2a)
        self.ok(self.send_in(self.ada_mother, self.ada, post_id), 201)
        opened = {"submission_id": self.versions(post_id, self.ada)[0].pk, "seen_mark_id": None}
        self.ok(self.mark(self.teacher, post_id, self.ada, 7, **opened))
        refused = self.mark(self.primary_teacher, post_id, self.ada, 2, **opened)
        self.assertEqual(refused.status_code, 409)
        self.assertIn("Another teacher", refused.json()["detail"])
        self.assertEqual(self.standing(post_id, self.ada).mark.mark, 7)

    def test_marked_in_class_lists_everybody_and_takes_a_mark_for_each(self):
        post_id, theirs = self.posted(answer_by="in_class"), self.posted(school=self.grace, answer_by="in_class")
        self.ok(self.mark(self.teacher, post_id, self.ada, 8))
        self.assertEqual(self.mark(self.teacher, post_id, self.chidi, 8, submission_id=None, seen_mark_id=None).status_code, 404)
        page = self.ok(self.staff_ask("get", f"posts/{post_id}/", self.teacher))
        self.assertEqual([(p["name"], p["mark"]) for p in page["pupils"]], [("Ada Obi", 8), ("Bola Eze", None)])
        self.assertEqual((page["counts"]["marked"], page["counts"]["to_mark"]), (1, 1))
        self.ok(self.give_back(self.teacher, post_id))
        self.assertEqual(self.ok(self.seen(self.ada_mother, self.ada, post_id))["state"], "returned")
        self.assertEqual(self.ok(self.seen(self.bola_father, self.bola, post_id))["state"], "due")
        self.assertEqual(self.ok(self.seen(self.their_parent, self.ngozi, theirs, school=self.grace))["state"], "due")

    def test_the_list_says_who_has_submitted_who_is_late_and_who_has_not(self):
        post_id = self.posted(late_allowed=True)
        theirs = self.posted(school=self.grace)
        due = self.rows(Post)[0].due_at
        self.ok(self.send_in(self.ada_mother, self.ada, post_id), 201)
        self.assertEqual(self.states(post_id), {"Ada Obi": "submitted", "Bola Eze": "none"})
        with self.at(due + timedelta(hours=2)):
            self.ok(self.send_in(self.bola_father, self.bola, post_id), 201)
        self.assertEqual(self.states(post_id), {"Ada Obi": "submitted", "Bola Eze": "late"})
        page = self.ok(self.staff_ask("get", f"posts/?class_id={self.jss2a}", self.principal))["posts"][0]
        self.assertEqual({k: page["counts"][k] for k in ("in_class", "submitted", "late", "not_submitted", "to_mark")},
                         {"in_class": 2, "submitted": 2, "late": 1, "not_submitted": 0, "to_mark": 2})
        there = self.ok(self.staff_ask("get", f"posts/{theirs}/", self.their_teacher, school=self.grace))
        self.assertEqual([(p["name"], p["state"]) for p in there["pupils"]], [("Ngozi Ade", "none")])

    def states(self, post_id):
        return {p["name"]: p["state"] for p in self.ok(self.staff_ask("get", f"posts/{post_id}/", self.teacher))["pupils"]}

    def test_the_section_being_looked_at_narrows_the_classes_and_not_who_may_post(self):
        secondary = {c["name"] for c in self.ok(self.staff_ask("get", "", self.principal))["classes"]}
        self.assertEqual(secondary, {"JSS 2A", "JSS 2B", "SS 1"})
        self.look_at(self.principal, "primary")
        primary = {c["name"] for c in self.ok(self.home_keep("get", ""))["classes"]}
        self.assertEqual(primary, {"Primary 3A", "Primary 3B"})
        theirs = self.ok(self.staff_ask("get", "", self.their_teacher, school=self.grace))
        self.assertEqual([c["name"] for c in theirs["classes"]], ["JSS 2A"])

    def test_the_page_opens_on_the_class_with_the_newest_post_they_may_read(self):
        def opens(user, school=None):
            return self.ok(self.staff_ask("get", "", user, school=school))["newest_class"]

        self.posted(school=self.grace)
        self.assertIsNone(opens(self.principal))
        self.posted()
        newest = self.posted(self.other_teacher, class_id=self.jss2b)
        self.assertEqual((opens(self.principal), opens(self.teacher)), (self.jss2b, self.jss2a))
        self.ok(self.staff_ask("post", f"posts/{newest}/take-down/", self.other_teacher))
        self.assertEqual(opens(self.principal), self.jss2a)
        self.assertEqual(opens(self.their_teacher, self.grace), self.their_class)

    def home_keep(self, method, path):
        """The staff route again, with the login and the choice this client has."""
        return self._ask(method, base.STAFF + path, None, None, None, keep=True)
