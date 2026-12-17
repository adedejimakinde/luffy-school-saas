"""Choosing a test's questions: at random, by topic, or by hand. `docs/cbt.md`, "Tests".

Two schools on their own hosts (`BanksSetUp`), whose first class, term, subject, bank,
question and test share ids. The claims:

- **At random from the whole bank stays the default**, and draws as it always did.
- **By topic** gives each topic's count, at random within it; "No topic" is a topic. The
  counts add up to the test's number of questions.
- **By hand** puts every ticked question on the paper and fills the rest at random from
  the whole bank or from the topics counted, never drawing a ticked one twice.
- **The choice is resolved only when the test is sent**, and a choice that no longer holds
  (a ticked question retired or edited since, a topic without enough questions, counts
  that no longer add up) is refused with one sentence naming it: nothing is copied, and
  no question is swapped.
- **Sending back and withdrawing keep the choice**; once sent, the database refuses a
  change to it.
- **Only who writes the test sees or makes the choice**: the vice principal does not, and
  the administrator never sees a question, named exam officer or not.
- **A choice never names another bank's question, nor another school's.**
"""

from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext

from cbt.models import Question, Test, TestItem, TestPick, TestSection, TestTopicCount
from schools.tests.tenants import connected_to

from . import test_banks_and_tests as banks

BASE, HOST, KEYS, THEIR_HOST = banks.BASE, banks.HOST, banks.KEYS, banks.THEIR_HOST


class ChoosingSetUp(banks.BanksSetUp):
    def topical(self, spec, who=None, host=HOST, subject_id=None):
        """`{"Algebra": 3, "": 2}`: that many questions in use with each topic. Their ids, by topic."""
        out = {}
        n = 100
        for topic, many in spec.items():
            for _ in range(many):
                n += 1
                response = self.add(who or self.teacher, n, subject_id=subject_id, host=host, topic=topic)
                self.assertEqual(response.status_code, 200, response.content)
                out.setdefault(topic, []).append(response.json()["id"])
        return out

    def choose(self, test_id, who=None, host=HOST, **body):
        body.setdefault("selection", "random")
        return self.post(who or self.teacher, f"tests/{test_id}/choice/", body, host=host)

    def picked(self, *ids, version=1):
        return [{"id": i, "version": version} for i in ids]

    def paper(self, test_id, school=None):
        with connected_to(school or self.stmarys):
            return list(TestItem.objects.filter(test_id=test_id).order_by("position").values_list("origin_question_id", "topic"))

    def submit(self, test_id, who=None, host=HOST):
        return self.post(who or self.teacher, f"tests/{test_id}/submit/", host=host)


class AtRandomStaysTheDefaultTests(ChoosingSetUp):
    def test_a_new_test_draws_at_random_from_the_whole_bank(self):
        self.fill(count=6)
        test_id = self.set_test(count=4)

        body = self.get(self.teacher, f"tests/{test_id}/choice/").json()
        self.assertEqual((body["selection"], body["picked"], body["topic_counts"]), ("random", [], []))
        self.assertEqual(body["summary"], "At random from the whole bank.")
        self.assertEqual(self.get(self.teacher, f"tests/{test_id}/").json()["choice"]["selection"], "random")
        self.assertEqual(self.submit(test_id).status_code, 200)
        self.assertEqual(len(self.paper(test_id)), 4)


class ByTopicTests(ChoosingSetUp):
    def test_each_topic_gives_its_count_and_no_topic_is_a_topic(self):
        self.topical({"Algebra": 4, "Number": 3, "": 2})
        test_id = self.set_test(count=5)

        topics = self.get(self.teacher, f"tests/{test_id}/choice/").json()["topics"]
        self.assertEqual([(t["label"], t["in_use"]) for t in topics], [("Algebra", 4), ("Number", 3), ("No topic", 2)])
        saved = self.choose(test_id, selection="topics", topic_counts=[
            {"topic": "Algebra", "count": 2}, {"topic": "Number", "count": 1}, {"topic": "", "count": 2},
        ])
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertEqual(saved.json()["summary"], "By topic: Algebra 2, Number 1, No topic 2.")
        self.assertEqual(saved.json()["problem"], "")

        self.assertEqual(self.submit(test_id).status_code, 200)
        drawn = sorted(topic for _, topic in self.paper(test_id))
        self.assertEqual(drawn, ["", "", "Algebra", "Algebra", "Number"])

    def test_the_counts_add_up_to_the_tests_number_of_questions(self):
        self.topical({"Algebra": 4, "Number": 3})
        test_id = self.set_test(count=5)
        cases = (
            ([{"topic": "Algebra", "count": 2}], "The topics add up to 2, and this test has 5 questions."),
            ([{"topic": "Algebra", "count": 4}, {"topic": "Number", "count": 3}], "The topics add up to 7, and this test has 5 questions."),
            ([{"topic": "Geometry", "count": 5}], "No question in use has the topic “Geometry”."),
            ([{"topic": "Algebra", "count": -1}, {"topic": "Number", "count": 6}], "The number from “Algebra” is 0 to 5."),
        )
        for counts, sentence in cases:
            with self.subTest(sentence=sentence):
                refused = self.choose(test_id, selection="topics", topic_counts=counts)
                self.assertEqual(refused.status_code, 422)
                self.assertEqual(refused.json()["detail"], sentence)
        with connected_to(self.stmarys):
            self.assertEqual((TestTopicCount.objects.count(), TestSection.objects.get().selection), (0, "random"))

    def test_a_topic_without_enough_questions_is_refused_by_name_and_nothing_is_copied(self):
        ids = self.topical({"Algebra": 3, "Number": 3})
        test_id = self.set_test(count=4)
        self.assertEqual(self.choose(test_id, selection="topics", topic_counts=[
            {"topic": "Algebra", "count": 3}, {"topic": "Number", "count": 1},
        ]).status_code, 200)
        self.post(self.teacher, f"questions/{ids['Algebra'][0]}/retire/")

        sentence = "“Algebra” has 2 questions in use, and this test asks for 3 from it."
        self.assertEqual(self.get(self.teacher, f"tests/{test_id}/").json()["choice"]["problem"], sentence)
        refused = self.submit(test_id)
        self.assertEqual(refused.status_code, 422)
        self.assertEqual(refused.json()["detail"], sentence)
        self.assertEqual(self.paper(test_id), [])
        with connected_to(self.stmarys):
            self.assertEqual(Test.objects.get(pk=test_id).state, "draft")


class ByHandTests(ChoosingSetUp):
    def test_every_ticked_question_is_on_the_paper_and_the_rest_come_from_the_bank(self):
        ids = self.fill(count=10)
        test_id = self.set_test(count=6)
        saved = self.choose(test_id, selection="hand", picked=self.picked(ids[2], ids[7]))
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertEqual(saved.json()["summary"], "By hand: 2 ticked, and the other 4 at random from the whole bank.")

        for attempt in range(3):
            with self.subTest(attempt=attempt):
                self.assertEqual(self.submit(test_id).status_code, 200)
                drawn = [q for q, _ in self.paper(test_id)]
                self.assertEqual(len(drawn), 6)
                self.assertEqual(len(set(drawn)), 6)
                self.assertTrue({ids[2], ids[7]} <= set(drawn))
                self.assertEqual(self.post(self.teacher, f"tests/{test_id}/withdraw/").status_code, 200)

    def test_a_paper_wholly_by_hand_is_exactly_the_ticked_questions(self):
        ids = self.fill(count=6)
        test_id = self.set_test(count=3)
        self.choose(test_id, selection="hand", picked=self.picked(ids[0], ids[3], ids[5]))
        self.assertEqual(self.submit(test_id).status_code, 200)
        self.assertEqual(sorted(q for q, _ in self.paper(test_id)), sorted([ids[0], ids[3], ids[5]]))

    def test_ticked_and_topics_mix_and_a_ticked_question_is_not_drawn_again(self):
        ids = self.topical({"Algebra": 2, "Number": 3, "": 1})
        test_id = self.set_test(count=5)
        refused = self.choose(test_id, selection="hand", rest_from="topics", picked=self.picked(ids["Algebra"][0]),
                              topic_counts=[{"topic": "Algebra", "count": 2}, {"topic": "Number", "count": 1}])
        self.assertEqual(refused.status_code, 422)
        self.assertEqual(refused.json()["detail"], "The ticked questions and the topics add up to 4, and this test has 5.")
        # Algebra has two in use, but one is ticked: only one more can be drawn from it.
        saved = self.choose(test_id, selection="hand", rest_from="topics", picked=self.picked(ids["Algebra"][0]),
                            topic_counts=[{"topic": "Algebra", "count": 2}, {"topic": "Number", "count": 2}])
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertEqual(
            saved.json()["problem"],
            "“Algebra” has 1 question in use besides the ones you ticked, and this test asks for 2 from it.",
        )
        self.assertEqual(self.submit(test_id).status_code, 422)

        self.choose(test_id, selection="hand", rest_from="topics", picked=self.picked(ids["Algebra"][0]),
                    topic_counts=[{"topic": "Algebra", "count": 1}, {"topic": "Number", "count": 2}, {"topic": "", "count": 1}])
        self.assertEqual(self.submit(test_id).status_code, 200)
        drawn = self.paper(test_id)
        self.assertEqual(sorted(t for _, t in drawn), ["", "Algebra", "Algebra", "Number", "Number"])
        self.assertIn(ids["Algebra"][0], [q for q, _ in drawn])
        self.assertEqual(len({q for q, _ in drawn}), 5)

    def test_more_ticked_than_the_test_has_is_refused(self):
        ids = self.fill(count=6)
        test_id = self.set_test(count=2)
        refused = self.choose(test_id, selection="hand", picked=self.picked(*ids[:3]))
        self.assertEqual(refused.status_code, 422)
        self.assertEqual(refused.json()["detail"], "You ticked 3 questions, and this test has 2.")
        # Saved before the test was made smaller, it is refused when it is sent.
        test_id = self.set_test(count=3)
        self.choose(test_id, selection="hand", picked=self.picked(*ids[:3]))
        self.assertEqual(self.post(self.teacher, f"tests/{test_id}/", self.paper_body(count=2)).status_code, 200)
        refused = self.submit(test_id)
        self.assertEqual(refused.json()["detail"], "You ticked 3 questions, and this test has 2.")
        self.assertEqual(self.paper(test_id), [])


class NothingIsSwappedQuietlyTests(ChoosingSetUp):
    def test_a_ticked_question_retired_since_is_named_and_nothing_is_copied(self):
        ids = self.fill(count=8)
        test_id = self.set_test(count=4)
        self.choose(test_id, selection="hand", picked=self.picked(ids[0], ids[1]))
        self.assertEqual(self.post(self.teacher, f"questions/{ids[1]}/retire/").status_code, 200)

        refused = self.submit(test_id)
        self.assertEqual(refused.status_code, 422)
        self.assertEqual(refused.json()["detail"], "The question “What is 2 + 2?” has been retired since you ticked it.")
        self.assertEqual(self.paper(test_id), [])
        body = self.get(self.teacher, f"tests/{test_id}/choice/").json()
        self.assertEqual([(p["id"], p["retired"]) for p in body["picked"]], [(ids[0], False), (ids[1], True)])
        # The rest of the choice can still be saved with it ticked; a newly ticked retired one cannot.
        self.assertEqual(self.choose(test_id, selection="hand", picked=self.picked(ids[0], ids[1], ids[2])).status_code, 200)
        self.post(self.teacher, f"questions/{ids[3]}/retire/")
        late = self.choose(test_id, selection="hand", picked=self.picked(ids[0], ids[3]))
        self.assertEqual(late.json()["detail"], "The question “What is 4 + 4?” is retired, so it cannot be ticked.")

        self.choose(test_id, selection="hand", picked=self.picked(ids[0], ids[2]))
        self.assertEqual(self.submit(test_id).status_code, 200)

    def test_a_ticked_question_edited_since_is_named_until_it_is_ticked_again(self):
        ids = self.fill(count=6)
        test_id = self.set_test(count=3)
        self.choose(test_id, selection="hand", picked=self.picked(ids[0]))
        edited = self.post(self.head, f"questions/{ids[0]}/", {**self.question(1, stem="What is one plus one?"), "version": 1})
        self.assertEqual(edited.status_code, 200)

        refused = self.submit(test_id)
        self.assertEqual(refused.status_code, 422)
        self.assertEqual(refused.json()["detail"], "The question “What is one plus one?” has been edited since you ticked it.")
        self.assertEqual(self.paper(test_id), [])
        [picked] = self.get(self.teacher, f"tests/{test_id}/choice/").json()["picked"]
        self.assertEqual((picked["version"], picked["current_version"], picked["edited"]), (1, 2, True))

        self.choose(test_id, selection="hand", picked=self.picked(ids[0], version=2))
        self.assertEqual(self.submit(test_id).status_code, 200)
        stems = [i["stem"] for i in self.get(self.teacher, f"tests/{test_id}/").json()["items"]]
        self.assertIn("What is one plus one?", stems)

    def test_a_ticked_question_is_kept_not_deleted(self):
        ids = self.fill(count=4)
        test_id = self.set_test(count=2)
        self.choose(test_id, selection="hand", picked=self.picked(ids[0]))
        refused = self.post(self.teacher, f"questions/{ids[0]}/delete/")
        self.assertEqual(refused.status_code, 422)
        self.assertIn("ticked this question", refused.json()["detail"])
        self.assertEqual(self.post(self.teacher, f"questions/{ids[1]}/delete/").status_code, 200)


class SendingBackKeepsTheChoiceTests(ChoosingSetUp):
    def test_a_send_back_and_a_withdrawal_keep_the_choice_and_a_sent_one_is_fixed(self):
        ids = self.topical({"Algebra": 3, "Number": 4})
        test_id = self.set_test(count=4)
        self.choose(test_id, selection="hand", rest_from="topics", picked=self.picked(ids["Algebra"][0]),
                    topic_counts=[{"topic": "Number", "count": 3}])
        before = self.get(self.teacher, f"tests/{test_id}/choice/").json()
        self.assertEqual(self.submit(test_id).status_code, 200)

        refused = self.choose(test_id, selection="random")
        self.assertEqual(refused.status_code, 422)
        self.assertIn("while it is a draft", refused.json()["detail"])
        with connected_to(self.stmarys):
            for change in (
                lambda: TestPick.objects.all().delete(),
                lambda: TestTopicCount.objects.update(count=2),
                lambda: TestPick.objects.create(section=TestSection.objects.get(), question_id=ids["Number"][0], version=1),
                lambda: TestSection.objects.update(selection="random"),
            ):
                with self.assertRaisesRegex(Exception, "a_set_tests_(choice|section)_is_fixed"), transaction.atomic():
                    change()

        self.assertEqual(self.post(self.head, f"tests/{test_id}/send-back/", {"note": "Fewer on Number"}).status_code, 200)
        self.assertEqual(self.get(self.teacher, f"tests/{test_id}/choice/").json(), {**before})
        self.choose(test_id, selection="hand", rest_from="topics", picked=self.picked(ids["Algebra"][0], ids["Algebra"][1]),
                    topic_counts=[{"topic": "Number", "count": 2}])
        self.assertEqual(self.submit(test_id).status_code, 200)
        self.assertEqual(self.post(self.teacher, f"tests/{test_id}/withdraw/").status_code, 200)
        kept = self.get(self.teacher, f"tests/{test_id}/choice/").json()
        self.assertEqual([p["id"] for p in kept["picked"]], ids["Algebra"][:2])
        self.assertEqual(kept["topic_counts"], [{"topic": "Number", "count": 2}])

    def test_a_draft_never_sent_is_deleted_with_its_choice(self):
        ids = self.topical({"Algebra": 3, "Number": 3})
        test_id = self.set_test(count=3)
        self.choose(test_id, selection="hand", rest_from="topics", picked=self.picked(ids["Algebra"][0]),
                    topic_counts=[{"topic": "Number", "count": 2}])
        self.assertEqual(self.post(self.teacher, f"tests/{test_id}/delete/").status_code, 200)
        with connected_to(self.stmarys):
            self.assertEqual((Test.objects.count(), TestPick.objects.count(), TestTopicCount.objects.count()), (0, 0, 0))
            self.assertEqual(Question.objects.count(), 6)

    def test_moving_a_draft_to_another_bank_clears_its_choice(self):
        self.fill(self.head, count=4)
        self.fill(self.head, count=4, subject_id=self.english_id)
        test_id = self.set_test(self.head, count=2)
        with connected_to(self.stmarys):
            maths = list(Question.objects.filter(bank__subject_id=self.maths_id).values_list("pk", flat=True))
        self.choose(test_id, self.head, selection="hand", picked=self.picked(maths[0]))

        moved = self.post(self.head, f"tests/{test_id}/", self.paper_body(subject_id=self.english_id, count=2))
        self.assertEqual(moved.status_code, 200, moved.content)
        self.assertEqual(moved.json()["choice"]["selection"], "random")
        with connected_to(self.stmarys):
            self.assertEqual(TestPick.objects.count(), 0)


class OnlyWhoWritesTheTestChoosesTests(ChoosingSetUp):
    def paths(self, test_id):
        return (f"tests/{test_id}/choice/", f"tests/{test_id}/choice/questions/")

    def a_chosen_test(self):
        ids = self.fill(count=6)
        test_id = self.set_test(count=3)
        self.assertEqual(self.choose(test_id, selection="hand", picked=self.picked(ids[0])).status_code, 200)
        return test_id, ids

    def test_the_teacher_and_the_principal_choose(self):
        test_id, ids = self.a_chosen_test()
        for who in (self.teacher, self.head):
            with self.subTest(who=who.user.username):
                for path in self.paths(test_id):
                    self.assertEqual(self.get(who, path).status_code, 200, path)
                self.assertEqual(self.choose(test_id, who, selection="hand", picked=self.picked(ids[1])).status_code, 200)

    def test_the_vice_principal_and_another_teacher_do_not(self):
        test_id, ids = self.a_chosen_test()
        for who in (self.vp, self.tayo):
            with self.subTest(who=who.user.username):
                for path in self.paths(test_id):
                    response = self.get(who, path)
                    self.assertEqual(response.status_code, 404, path)
                    self.assertNotIn(b"What is", response.content)
                self.assertEqual(self.choose(test_id, who, selection="random").status_code, 404)
                # Reading the test, the vice principal is not shown how its questions are chosen.
        self.assertIsNone(self.get(self.vp, f"tests/{test_id}/").json()["choice"])
        with connected_to(self.stmarys):
            self.assertEqual(list(TestPick.objects.values_list("question_id", flat=True)), [ids[0]])

    def test_the_administrator_never_sees_a_question_named_exam_officer_or_not(self):
        test_id, ids = self.a_chosen_test()
        for named in (False, True):
            if named:
                self.assertEqual(self.post(self.head, "officers/", {"membership_id": self.admin.pk}).status_code, 200)
            for path in self.paths(test_id):
                with self.subTest(named=named, path=path):
                    response = self.get(self.admin, path)
                    self.assertEqual(response.status_code, 403)
                    self.assertNotIn(b"What is", response.content)
                    self.assertNotRegex(response.content.decode(), KEYS)
            with self.subTest(named=named, path="choose"):
                self.assertEqual(self.choose(test_id, self.admin, selection="hand", picked=self.picked(ids[1])).status_code, 403)
        # A login with no CBT role here is not found on any staff CBT route (`cbt.gate`).
        for who in (self.bursar, self.parent_user, self.student):
            for path in self.paths(test_id):
                with self.subTest(who=str(who), path=path):
                    self.assertEqual(self.get(who, path).status_code, 404)
        with connected_to(self.stmarys):
            self.assertEqual(list(TestPick.objects.values_list("question_id", flat=True)), [ids[0]])


class NeverAnotherBankOrSchoolTests(ChoosingSetUp):
    def test_a_choice_names_only_this_tests_banks_questions(self):
        ids = self.fill(count=4)
        self.add(self.head, 9, subject_id=self.english_id)
        with connected_to(self.stmarys):
            english = Question.objects.get(bank__subject_id=self.english_id).pk
        test_id = self.set_test(count=2)

        for question_id in (english, 9999):
            with self.subTest(question=question_id):
                refused = self.choose(test_id, selection="hand", picked=self.picked(question_id))
                self.assertEqual(refused.status_code, 422)
                self.assertEqual(refused.json()["detail"], "A question you ticked is not in this test's bank.")
        with connected_to(self.stmarys):
            section = TestSection.objects.get(test_id=test_id)
            # Past the service, the database refuses it too.
            with self.assertRefusedBy("a_ticked_question_is_from_its_tests_bank"), transaction.atomic():
                TestPick.objects.create(section=section, question_id=english, version=1)
            TestPick.objects.create(section=section, question_id=ids[0], version=1)
            with self.assertRefusedBy("a_ticked_question_is_from_its_tests_bank"), transaction.atomic():
                TestSection.objects.filter(pk=section.pk).update(bank_id=Question.objects.get(pk=english).bank_id)

    def test_equal_ids_at_two_schools_reach_only_their_own(self):
        mine = self.fill(count=6)
        test_id = self.set_test(count=3)
        theirs = self.fill(self.grace_teacher, 3, host=THEIR_HOST, subject_id=self.grace_maths_id)
        body = self.paper_body(classes=[self.grace_group_id], subject_id=self.grace_maths_id, title="Grace's own", count=2)
        their_test = self.post(self.grace_teacher, "tests/", body, host=THEIR_HOST).json()["id"]
        self.assertEqual((test_id, theirs), (their_test, mine[:3]))

        # St Mary's question 5 is a question at St Mary's alone: at Grace it is nothing.
        refused = self.choose(their_test, self.grace_teacher, host=THEIR_HOST, selection="hand", picked=self.picked(mine[4]))
        self.assertEqual(refused.status_code, 422)
        self.assertEqual(refused.json()["detail"], "A question you ticked is not in this test's bank.")
        # Grace ticks its own question 1; St Mary's question 1 is untouched, and so is its test.
        with connected_to(self.grace):
            Question.objects.filter(pk=theirs[0]).update(stem="Grace's first question")
        self.assertEqual(self.choose(their_test, self.grace_teacher, host=THEIR_HOST, selection="hand", picked=self.picked(theirs[0])).status_code, 200)
        [picked] = self.get(self.grace_teacher, f"tests/{their_test}/choice/", host=THEIR_HOST).json()["picked"]
        self.assertEqual(picked["stem"], "Grace's first question")
        self.assertEqual(self.get(self.teacher, f"tests/{test_id}/choice/").json()["picked"], [])
        page = self.get(self.grace_teacher, f"tests/{their_test}/choice/questions/", host=THEIR_HOST).json()
        self.assertEqual(page["total"], 3)
        self.assertNotIn("What is 5 + 5?", [q["stem"] for q in page["questions"]])
        # Neither school's people reach the other's test's choice.
        self.assertIn(self.get(self.teacher, f"tests/{their_test}/choice/", host=THEIR_HOST).status_code, (403, 404))
        sent = self.submit(their_test, self.grace_teacher, host=THEIR_HOST)
        self.assertEqual(sent.status_code, 200, sent.content)
        self.assertIn(theirs[0], [q for q, _ in self.paper(their_test, self.grace)])
        self.assertEqual(self.paper(test_id), [])


class TheBankIsPagedTests(ChoosingSetUp):
    def test_a_page_at_a_time_searched_by_text_and_filtered_by_topic(self):
        ids = self.topical({"Algebra": 23, "": 2})
        self.post(self.teacher, f"questions/{ids['Algebra'][0]}/retire/")
        test_id = self.set_test(count=4)
        path = f"tests/{test_id}/choice/questions/"

        first = self.get(self.teacher, path).json()
        self.assertEqual((first["total"], first["page"], first["pages"], len(first["questions"])), (24, 1, 2, 20))
        second = self.get(self.teacher, f"{path}?page=2").json()
        self.assertEqual(len(second["questions"]), 4)
        seen = [q["id"] for q in first["questions"] + second["questions"]]
        self.assertEqual(seen, sorted(set(seen)))
        self.assertNotIn(ids["Algebra"][0], seen)
        self.assertEqual(self.get(self.teacher, f"{path}?page=9").json()["page"], 2)

        none = self.get(self.teacher, f"{path}?topic=").json()
        self.assertEqual(sorted(q["id"] for q in none["questions"]), ids[""])
        algebra = self.get(self.teacher, f"{path}?topic=Algebra&page=2").json()
        self.assertEqual((algebra["total"], len(algebra["questions"])), (22, 2))
        found = self.get(self.teacher, f"{path}?text=110%20%2B").json()
        self.assertEqual([q["stem"] for q in found["questions"]], ["What is 110 + 110?"])

    def test_a_page_costs_the_same_whatever_the_size_of_the_bank(self):
        self.fill(count=3)
        test_id = self.set_test(count=2)
        costs = []
        for more in (0, 40):
            if more:
                self.topical({"Number": more})
            self.client.force_login(self.teacher.user)
            with CaptureQueriesContext(connection) as queries:
                response = self.client.get(f"{BASE}tests/{test_id}/choice/questions/", HTTP_HOST=HOST)
            connection.set_schema_to_public()
            self.assertEqual(response.status_code, 200)
            costs.append(len(queries))
        self.assertEqual(costs[0], costs[1])
