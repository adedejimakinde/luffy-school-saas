"""UTME-style practice and WASSCE-style objectives: `docs/cbt.md`, step 6.

Two schools on their own hosts (`results.tests.fixtures.ChainSetUp`), whose first class,
term, subject, assessment, test and student share ids. The claims, each with a control
in `docs/cbt.md` ("Built", step 6):

- **A test's mode** is set by its teacher or the principal while it is a draft, and is
  fixed once it is sent for approval, by the service and by the database. A test made
  before this step is a class test, and the migration that adds the modes writes no row.
- **A sitting of several subjects** is set only by the principal or a named exam officer,
  and only from banks they may set tests from; anything else is refused and changes nothing.
- **The exam modes draw A to D questions only.**
- **A UTME-style sitting** is one paper and one timer: its questions come subject by
  subject, each numbered from 1; the answers saved on the device are kept per subject and
  counted at one submit; the job that closes overdue attempts closes the whole sitting.
  Each subject is scored out of 100 and the total is their sum; the item analysis and the
  corrections name the subject.
- **CA** takes one subject's score into that subject's column, never the total, and
  only from who teaches that subject to the class.
- **A release** freezes each subject's score, and a restore hides them again.
- **A WASSCE-style paper** is one subject with marks and a percentage; the calculator is
  off unless the teacher allows it.
- **A class test** is what it was: one subject, the same order, the same numbers.
- **Two schools** keep their own modes, papers and scores.
"""

from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.test import Client

from cbt import formats, modes, officers, paper
from cbt.models import Attempt, ExamFormat, Question, ReleasedTestScore, Test, TestItem, TestSection
from cbt.tests import test_marking, test_sitting
from gradebook.models import Assessment, SubjectTeacher
from results.tests.fixtures import HOST, THEIR_HOST
from schools.tests.tenants import connected_to

UTME = Test.Kind.UTME_STYLE
WASSCE = Test.Kind.WASSCE_STYLE


class ModesSetUp(test_marking.MarkingSetUp):
    """Kemi's First CA test for JSS 1A as a UTME-style sitting of two subjects: four
    Mathematics questions and three English Language ones, every key A (index 0). The
    principal adds English, which Kemi does not teach, and sends it for approval.

    `finish()` sits a student: Ada gets all seven right, Emeka two Mathematics and one
    English, Bisi none, Tunde does not sit.
    """

    CHOICES = {
        "SM/001": [0, 0, 0, 0, 0, 0, 0],
        "SM/002": [0, 1, 0, 2, 0, 1, 1],
        "SM/003": [1, 1, 1, 1, 1, 1, 1],
    }

    def english(self, count=3, who=None):
        for n in range(1, count + 1):
            response = self.add(who or self.head, n, subject_id=self.english_id, stem=f"Which word means {n}?")
            self.assertEqual(response.status_code, 200, response.content)

    def mode(self, test_id, who=None, host=HOST, **body):
        payload = {"kind": UTME, "question_count": 4, "duration": 30, "calculator": True, "subjects": []}
        payload.update(body)
        return self.post(who or self.teacher, f"tests/{test_id}/mode/", payload, host=host)

    def published(self, who=None):
        self.fill(self.teacher, 4)
        self.english()
        test_id = self.set_test(self.teacher)
        response = self.mode(test_id, self.head, subjects=[{"subject_id": self.english_id, "question_count": 3}])
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.post(self.head, f"tests/{test_id}/submit/").status_code, 200)
        self.assertEqual(self.post(self.head, f"tests/{test_id}/approve/").status_code, 200)
        return test_id

    def sections(self):
        with connected_to(self.stmarys):
            return list(TestSection.objects.filter(test_id=self.test_id).order_by("position").values_list("pk", flat=True))


# -- setting the mode ---------------------------------------------------------------


class SettingTheModeTests(test_marking.test_sitting.test_banks_and_tests.BanksSetUp):
    def setUp(self):
        super().setUp()
        self.fill(self.teacher, 4)
        self.test_id = self.set_test(self.teacher)

    mode = ModesSetUp.mode
    english = ModesSetUp.english

    def kind(self, test_id=None, school=None):
        with connected_to(school or self.stmarys):
            test = Test.objects.get(pk=test_id or self.test_id)
            subjects = list(test.sections.order_by("position").values_list("bank__subject__name", "question_count"))
            return test.kind, test.duration, test.calculator, subjects

    def test_a_test_made_before_this_step_is_a_class_test_and_the_migration_writes_no_row(self):
        self.assertEqual(self.kind(), ("class", 30, False, [("Mathematics", 4)]))
        out = StringIO()
        with connected_to(self.stmarys):
            call_command("sqlmigrate", "cbt", "0010", stdout=out)
        sql = out.getvalue().upper()
        self.assertIn("CREATE TABLE", sql)
        for verb in ("INSERT INTO", "UPDATE ", "DELETE FROM"):
            self.assertNotIn(verb, sql, f"migration 0010 must change no data ({verb.strip()})")

    def test_the_teacher_sets_a_mode_of_one_subject_on_a_draft(self):
        response = self.mode(self.test_id, question_count=3, duration=25, calculator=False)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.kind(), (UTME, 25, False, [("Mathematics", 3)]))
        body = response.json()
        self.assertEqual((body["test"]["kind"], body["editable"], body["may_span_subjects"]), (UTME, True, False))
        self.assertEqual(body["spans_why"], modes.MULTI_SUBJECT)
        listed = self.get(self.teacher, "tests/").json()["tests"]
        self.assertEqual([t["mode_label"] for t in listed], ["UTME-style practice: Mathematics"])
        back = self.mode(self.test_id, kind=WASSCE, question_count=4, duration=30)
        self.assertEqual(back.status_code, 200, back.content)
        self.assertEqual(self.kind(), (WASSCE, 30, True, [("Mathematics", 4)]))

    def test_a_teacher_who_is_no_exam_officer_cannot_add_a_subject(self):
        self.english()
        refused = self.mode(self.test_id, subjects=[{"subject_id": self.english_id, "question_count": 3}])
        self.assertEqual(refused.status_code, 403, refused.content)
        self.assertEqual(refused.json()["detail"], modes.MULTI_SUBJECT)
        self.assertEqual(self.kind(), ("class", 30, False, [("Mathematics", 4)]), "nothing changed")

    def test_an_exam_officer_adds_only_banks_they_may_set_tests_from(self):
        """Kemi, named exam officer, does not teach English: its bank is refused, and a
        subject with no bank at all is refused in the same words. Once the principal says
        she teaches English to JSS 1A, she may add it."""
        self.english()
        with connected_to(self.stmarys):
            officers.name_as(self.head.user, self.stmarys, self.teacher.pk)
            from gradebook.models import Subject

            physics_id = Subject.objects.create(name="Physics", code="PHY").pk
        not_hers = self.mode(self.test_id, subjects=[{"subject_id": self.english_id, "question_count": 3}])
        no_bank = self.mode(self.test_id, subjects=[{"subject_id": physics_id, "question_count": 3}])
        for response in (not_hers, no_bank):
            self.assertEqual(response.status_code, 403, response.content)
            self.assertIn("only banks you may set tests from", response.json()["detail"])
        self.assertEqual(self.kind()[3], [("Mathematics", 4)])
        self.assertEqual(self.get(self.teacher, f"tests/{self.test_id}/mode/").json()["banks"], [])
        with connected_to(self.stmarys):
            SubjectTeacher.objects.create(
                term_id=self.term_id, class_group_id=self.jss1a_id, subject_id=self.english_id,
                teacher_membership_id=self.teacher.pk, assigned_by_id=self.head.user.pk,
            )
        view = self.get(self.teacher, f"tests/{self.test_id}/mode/").json()
        self.assertEqual([b["subject"] for b in view["banks"]], ["English Language"])
        allowed = self.mode(self.test_id, subjects=[{"subject_id": self.english_id, "question_count": 3}])
        self.assertEqual(allowed.status_code, 200, allowed.content)
        self.assertEqual(self.kind()[3], [("Mathematics", 4), ("English Language", 3)])

    def test_the_principal_adds_subjects_up_to_four_each_once(self):
        self.english()
        response = self.mode(self.test_id, self.head, subjects=[{"subject_id": self.english_id, "question_count": 3}])
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.kind()[3], [("Mathematics", 4), ("English Language", 3)])
        twice = self.mode(self.test_id, self.head, subjects=[{"subject_id": self.maths_id, "question_count": 3}])
        five = self.mode(self.test_id, self.head, subjects=[{"subject_id": n, "question_count": 3} for n in range(90, 94)])
        self.assertEqual((twice.status_code, five.status_code), (422, 422))
        self.assertIn("at most 4 subjects", five.json()["detail"])
        self.assertEqual(self.kind()[3], [("Mathematics", 4), ("English Language", 3)], "a refusal changes nothing")
        # Kemi no longer writes every bank of her test, so she cannot change it; the
        # principal, who does, can take English out again.
        self.assertEqual(self.mode(self.test_id).status_code, 404)
        back = self.mode(self.test_id, self.head, kind="class")
        self.assertEqual(back.status_code, 200, back.content)
        self.assertEqual(self.kind(), ("class", 30, True, [("Mathematics", 4)]))

    def test_who_sets_a_mode(self):
        body = {"kind": WASSCE, "question_count": 4, "duration": 30}
        for who, status in ((self.admin, 403), (self.tayo, 404), (self.vp, 404), (self.head, 200), (self.teacher, 200)):
            with self.subTest(who=who.user.username):
                self.assertEqual(self.post(who, f"tests/{self.test_id}/mode/", body).status_code, status)
                self.assertEqual(self.get(who, f"tests/{self.test_id}/mode/").status_code, status)
        # No CBT role here: the door's 404 (`cbt.gate`).
        self.assertEqual(self.post(self.student, f"tests/{self.test_id}/mode/", body).status_code, 404)

    def test_a_mode_is_fixed_once_the_test_is_sent_for_approval(self):
        self.english()
        self.assertEqual(self.mode(self.test_id, self.head, subjects=[{"subject_id": self.english_id, "question_count": 3}]).status_code, 200)
        self.assertEqual(self.post(self.head, f"tests/{self.test_id}/submit/").status_code, 200)
        refused = self.mode(self.test_id, self.head, kind="class")
        self.assertEqual(refused.status_code, 422)
        self.assertIn("sent for approval", refused.json()["detail"])
        with connected_to(self.stmarys):
            with self.assertRaises(IntegrityError), transaction.atomic():
                Test.objects.filter(pk=self.test_id).update(kind="class")
            section = TestSection.objects.filter(test_id=self.test_id, position=1).get()
            with self.assertRaises(IntegrityError), transaction.atomic():
                TestSection.objects.filter(pk=section.pk).update(question_count=1)
            with self.assertRaises(IntegrityError), transaction.atomic():
                TestSection.objects.create(test_id=self.test_id, bank=section.bank, question_count=1, position=2)
        self.assertEqual(self.kind(), (UTME, 30, True, [("Mathematics", 4), ("English Language", 3)]))

    def test_the_time_and_counts_are_checked(self):
        for over, says in (
            ({"duration": 0}, "1 to"), ({"duration": 500}, "1 to"), ({"question_count": 0}, "1 to 200"),
            ({"duration": 240}, "longer than the test is open"), ({"kind": "jamb"}, "Choose a class test"),
        ):
            with self.subTest(over=over):
                response = self.mode(self.test_id, **over)
                self.assertEqual(response.status_code, 422, response.content)
                self.assertIn(says, response.json()["detail"])
        self.assertEqual(self.kind()[0], "class")

    def test_the_school_keeps_its_own_numbers_for_a_subject(self):
        view = self.get(self.head, f"tests/{self.test_id}/mode/").json()
        self.assertEqual(view["defaults"][UTME][str(self.maths_id)]["question_count"], formats.UTME_OTHER_QUESTIONS)
        self.english()
        view = self.get(self.head, f"tests/{self.test_id}/mode/").json()
        self.assertEqual(view["defaults"][UTME][str(self.english_id)]["question_count"], formats.UTME_ENGLISH_QUESTIONS)
        self.assertEqual(view["defaults"][WASSCE][str(self.maths_id)]["duration"], formats.WASSCE_MATHEMATICS_MINUTES)
        kept = self.mode(self.test_id, kind=WASSCE, question_count=4, duration=45, keep=True)
        self.assertEqual(kept.status_code, 200, kept.content)
        after = kept.json()["defaults"][WASSCE][str(self.maths_id)]
        self.assertEqual((after["question_count"], after["duration"], after["school"]), (4, 45, True))
        with connected_to(self.stmarys):
            self.assertEqual(ExamFormat.objects.get().by_name, "Kemi Bello")
        with connected_to(self.grace):
            self.assertFalse(ExamFormat.objects.exists(), "the other school keeps its own")

    def test_the_exam_modes_draw_only_a_to_d_questions(self):
        """Two of six questions have five options. A class test may draw them; a WASSCE-style
        or UTME-style paper of four questions never does, and asks for no more than the bank's
        four-option questions."""
        self.add(self.teacher, 11, options=["1", "2", "3", "4", "5"])
        self.add(self.teacher, 12, options=["1", "2", "3", "4", "5"])
        self.assertEqual(self.mode(self.test_id, kind=WASSCE, question_count=4, duration=30).status_code, 200)
        self.assertEqual(self.post(self.teacher, f"tests/{self.test_id}/submit/").status_code, 200)
        with connected_to(self.stmarys):
            self.assertEqual(Question.objects.filter(option_count=5).count(), 2)
            counts = [len(o) for o in TestItem.objects.filter(test_id=self.test_id).values_list("options", flat=True)]
        self.assertEqual(counts, [4, 4, 4, 4])
        too_many = self.set_test(self.teacher)
        self.assertEqual(self.mode(too_many, kind=WASSCE, question_count=5, duration=30).status_code, 200)
        refused = self.post(self.teacher, f"tests/{too_many}/submit/")
        self.assertEqual(refused.status_code, 422, refused.content)

    def test_another_schools_test_of_the_same_id_is_not_reached(self):
        self.fill(self.grace_teacher, 4, host=THEIR_HOST, subject_id=self.grace_maths_id)
        body = self.paper_body(classes=[self.grace_group_id], subject_id=self.grace_maths_id)
        grace_id = self.post(self.grace_teacher, "tests/", body, host=THEIR_HOST).json()["id"]
        self.assertEqual(grace_id, self.test_id)
        self.assertEqual(self.mode(self.test_id, kind=WASSCE).status_code, 200)
        self.assertEqual(self.kind(school=self.grace)[0], "class")
        self.assertIn(self.mode(self.test_id, kind=UTME, host=THEIR_HOST).status_code, (403, 404))
        theirs = self.mode(grace_id, self.grace_teacher, kind=UTME, host=THEIR_HOST)
        self.assertEqual(theirs.status_code, 200, theirs.content)
        self.assertEqual((self.kind()[0], self.kind(school=self.grace)[0]), (WASSCE, UTME))


# -- a UTME-style sitting -------------------------------------------------------------


class UtmeSittingTests(ModesSetUp):
    def test_the_paper_comes_subject_by_subject_each_numbered_from_one(self):
        with self.at(self.in_window()):
            door = self.door()
        self.assertEqual(door.json()["test"]["mode"], UTME)
        self.assertEqual(door.json()["test"]["subjects"], ["Mathematics", "English Language"])
        body = self.started()
        sheet = body["paper"]
        self.assertEqual(sheet["mode"], UTME)
        self.assertEqual(sheet["sections"], [{"subject": "Mathematics", "count": 4}, {"subject": "English Language", "count": 3}])
        self.assertEqual([(i["section"], i["number"]) for i in sheet["items"]],
                         [(0, 1), (0, 2), (0, 3), (0, 4), (1, 1), (1, 2), (1, 3)])
        self.assertTrue(sheet["calculator"])
        with connected_to(self.stmarys):
            maths = set(TestItem.objects.filter(test_id=self.test_id, section__position=0).values_list("pk", flat=True))
        self.assertEqual({i["id"] for i in sheet["items"][:4]}, maths)
        self.assertTrue(all(i["stem"].startswith("Which word") for i in sheet["items"][4:]))
        self.assertNotRegex(str(sheet), test_sitting.KEYS)

    def test_each_subject_is_scored_out_of_100_and_the_total_is_their_sum(self):
        self.sat()
        with self.after():
            body = self.results().json()
        self.assertEqual(body["mode"], UTME)
        self.assertEqual(body["out_of"], 200)
        rows = self.by_name(body)
        got = {n: (r["score"], r["out_of"], [(s["subject"], s["raw"], s["score"]) for s in r["sections"]])
               for n, r in rows.items() if r["score"] is not None}
        self.assertEqual(got, {
            "Ada Obi": (200, 200, [("Mathematics", 4, 100), ("English Language", 3, 100)]),
            "Emeka Nwosu": (83, 200, [("Mathematics", 2, 50), ("English Language", 1, 33)]),
            "Bisi Ade": (0, 200, [("Mathematics", 0, 0), ("English Language", 0, 0)]),
        })
        self.assertEqual([i["subject"] for i in body["items"]], ["Mathematics"] * 4 + ["English Language"] * 3)
        self.assertEqual([i["number"] for i in body["items"]], [1, 2, 3, 4, 1, 2, 3])
        english = body["items"][4]
        self.assertEqual((english["right"], english["blank"], english["chose"]), (2, 0, [2, 1, 0, 0]))

    def test_answers_saved_offline_are_kept_per_subject_and_counted_at_one_submit(self):
        """Emeka's device saves English first, then Mathematics, in two syncs out of order,
        and one submit carries the rest: every answer counts, once, in its own subject."""
        device = Client()
        sheet = self.started("SM/002", device=device)["paper"]
        by_section = {}
        for item in sheet["items"]:
            by_section.setdefault(item["section"], []).append(item["id"])
        when = self.in_window(6)
        english = [{"seq": n + 1, "item": i, "chosen": c, "chosen_at": when.isoformat()}
                   for n, (i, c) in enumerate(zip(by_section[1], [0, 1, 1]))]
        maths = [{"seq": n + 4, "item": i, "chosen": 0, "chosen_at": when.isoformat()}
                 for n, i in enumerate(by_section[0][:2])]
        rest = [{"seq": 6, "item": by_section[0][2], "chosen": 1, "chosen_at": when.isoformat()}]
        with self.at(when + timedelta(minutes=1)):
            self.assertEqual(self.sit("sync/", {"answers": maths}, device=device).status_code, 200)
            self.assertEqual(self.sit("sync/", {"answers": english}, device=device).status_code, 200)
            submitted = self.sit("submit/", {"answers": rest + english}, device=device)
            again = self.sit("submit/", {"answers": rest}, device=device)
        self.assertEqual(submitted.status_code, 200, submitted.content)
        self.assertNotEqual(again.status_code, 500)
        with connected_to(self.stmarys):
            self.assertEqual(Attempt.objects.filter(test_id=self.test_id).count(), 1)
        with self.after():
            row = self.by_name(self.results().json())["Emeka Nwosu"]
        self.assertEqual([(s["subject"], s["raw"], s["answered"]) for s in row["sections"]],
                         [("Mathematics", 2, 3), ("English Language", 1, 3)])
        self.assertEqual(row["score"], 50 + 33)

    def test_one_timer_ends_the_whole_sitting(self):
        """Ada answers one question of each subject and never submits: the job closes her
        attempt at its one deadline, and both answers are counted."""
        device = Client()
        sheet = self.started("SM/001", device=device)["paper"]
        first_maths = next(i["id"] for i in sheet["items"] if i["section"] == 0)
        first_english = next(i["id"] for i in sheet["items"] if i["section"] == 1)
        self.assertEqual(self.answer(1, first_maths, 0, device=device).status_code, 200)
        self.assertEqual(self.answer(2, first_english, 0, device=device).status_code, 200)
        with connected_to(self.stmarys):
            attempt = Attempt.objects.get()
            due = attempt.base_deadline + timedelta(minutes=Test.objects.get(pk=self.test_id).late_window)
        self.assertEqual(attempt.base_deadline - attempt.started_at, timedelta(minutes=30))
        with self.at(due + timedelta(minutes=1)):
            out = StringIO()
            call_command("close_overdue_attempts", stdout=out)
        self.assertEqual(out.getvalue().strip(), "Closed 1 attempt.")
        connection.set_schema_to_public()
        with connected_to(self.stmarys):
            attempt.refresh_from_db()
            self.assertEqual((attempt.submitted_at, attempt.ended_by), (due, "clock"))
        with self.after():
            row = self.by_name(self.results().json())["Ada Obi"]
        self.assertEqual([(s["subject"], s["raw"], s["score"]) for s in row["sections"]],
                         [("Mathematics", 1, 25), ("English Language", 1, 33)])
        self.assertEqual(row["score"], 58)

    def test_ca_takes_one_subjects_score_into_its_own_column_never_the_total(self):
        self.sat()
        sections = self.sections()
        with connected_to(self.stmarys):
            english_ca = Assessment.objects.create(term_id=self.term_id, subject_id=self.english_id, name="English CA", max_score=10).pk
        with self.after():
            no_subject = self.preview()
            choices = self.get(self.teacher, f"tests/{self.test_id}/ca/").json()
            maths = self.get(self.teacher, f"tests/{self.test_id}/ca/?assessment={self.first_ca_id}&existing=keep&section={sections[0]}")
            wrong_column = self.get(self.teacher, f"tests/{self.test_id}/ca/?assessment={english_ca}&existing=keep&section={sections[0]}")
            not_hers = self.get(self.teacher, f"tests/{self.test_id}/ca/?assessment={english_ca}&existing=keep&section={sections[1]}")
            unsent = self.post(self.teacher, f"tests/{self.test_id}/ca/", {
                "assessment_id": self.first_ca_id, "existing": "keep", "shown": {}, "confirm_replace": False})
        self.assertEqual(no_subject.status_code, 422)
        self.assertEqual(unsent.status_code, 422)
        self.assertIn("never the total", no_subject.json()["detail"])
        self.assertEqual([s["subject"] for s in choices["subjects"]], ["Mathematics"], "Kemi teaches only Mathematics")
        self.assertEqual(wrong_column.status_code, 422)
        self.assertEqual(not_hers.status_code, 403)
        self.assertEqual(maths.status_code, 200, maths.content)
        preview = maths.json()
        marks = {x["name"]: (x["test_score"], x["mark"]) for x in preview["lines"]}
        # Mathematics alone, out of its own four marks, scaled to the column's 20.
        self.assertEqual(marks["Emeka Nwosu"], (2, 10))
        self.assertEqual(marks["Ada Obi"], (4, 20))
        shown = {str(x["student_id"]): {"score": x["test_score"], "mark": x["mark"], "current": x["current"], "version": x["version"]}
                 for x in preview["lines"]}
        with self.after():
            sent = self.post(self.teacher, f"tests/{self.test_id}/ca/", {
                "assessment_id": self.first_ca_id, "existing": "keep", "shown": shown, "confirm_replace": False,
                "section_id": sections[0]})
            english = self.get(self.head, f"tests/{self.test_id}/ca/?assessment={english_ca}&existing=keep&section={sections[1]}")
        self.assertEqual(sent.status_code, 200, sent.content)
        self.assertEqual(self.scores_in_column()[self.children["emeka"].pk], 10)
        self.assertEqual(english.status_code, 200, english.content)
        self.assertEqual({x["name"]: x["mark"] for x in english.json()["lines"]}["Emeka Nwosu"], 3, "1 of 3, out of 10")
        self.assertEqual(self.scores_in_column(english_ca), {}, "a preview writes nothing")
        from cbt.models import CaTransfer

        with connected_to(self.stmarys):
            transfer = CaTransfer.objects.get()
            self.assertEqual((transfer.section_id, transfer.subject_name), (sections[0], "Mathematics"))

    def test_a_release_freezes_each_subjects_score_and_a_restore_hides_them(self):
        self.sat()
        with self.after():
            self.assertEqual(self.release().status_code, 200)
            ada = self.student_door()
            emeka = self.student_door("SM/002")
        self.assertEqual(ada.status_code, 200, ada.content)
        this = emeka.json()["this"]
        self.assertEqual((this["score"], this["out_of"]), (83, 200))
        self.assertEqual(this["subject"], "Mathematics, English Language")
        self.assertEqual(this["sections"], [
            {"subject": "Mathematics", "score": 50, "out_of": 100},
            {"subject": "English Language", "score": 33, "out_of": 100},
        ])
        wrong = [(c["subject"], c["number"]) for c in this["corrections"] if not c["right"]]
        self.assertEqual(len(wrong), 4)
        self.assertEqual({s for s, _ in wrong}, {"Mathematics", "English Language"})
        self.assertTrue(all(1 <= n <= 4 for _, n in wrong))
        with connected_to(self.stmarys):
            row = ReleasedTestScore.objects.get(student_membership_id=self.children["emeka"].pk)
            self.assertEqual([x["score"] for x in row.sections], [50, 33])
            with self.assertRaises(IntegrityError), transaction.atomic():
                ReleasedTestScore.objects.filter(pk=row.pk).update(sections=[])
        with self.after():
            release_id = self.results().json()["classes"][0]["release_id"]
            restored = self.post(self.head, f"releases/{release_id}/restore/", {"reason": "Wrong English key"})
            hidden = self.student_door("SM/002")
        self.assertEqual(restored.status_code, 200, restored.content)
        self.assertEqual(hidden.status_code, 409)

    def test_the_tests_teacher_still_runs_marks_and_releases_it(self):
        """English was added by the principal: Kemi still sees her test's results and releases
        it, and the office still never reads a question."""
        self.sat()
        with self.after():
            results = self.results()
            office = self.results(self.admin)
            released = self.release()
        self.assertEqual(results.status_code, 200, results.content)
        self.assertEqual(released.status_code, 200, released.content)
        self.assertNotIn("Which word", office.content.decode())
        self.assertNotIn("stem", office.content.decode())


# -- a WASSCE-style paper and a class test ------------------------------------------


class WassceTests(test_marking.MarkingSetUp):
    def published(self, who=None):
        self.fill(self.teacher, 6)
        test_id = self.set_test(self.teacher)
        response = ModesSetUp.mode(self, test_id, kind=WASSCE, question_count=4, duration=30, calculator=False)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.post(self.teacher, f"tests/{test_id}/submit/").status_code, 200)
        self.assertEqual(self.post(self.head, f"tests/{test_id}/approve/").status_code, 200)
        return test_id

    def test_one_subject_marks_and_a_percentage_and_no_calculator(self):
        sheet = self.started("SM/002", device=Client())["paper"]
        self.assertEqual((sheet["mode"], sheet["calculator"], len(sheet["sections"])), (WASSCE, False, 1))
        self.assertEqual([i["number"] for i in sheet["items"]], [1, 2, 3, 4])
        self.finish("SM/001")
        with self.after():
            body = self.results().json()
        self.assertEqual((body["mode"], body["out_of"]), (WASSCE, 4))
        ada = self.by_name(body)["Ada Obi"]
        self.assertEqual((ada["score"], ada["out_of"], ada["percent"], ada["sections"]), (4, 4, 100, []))

    def test_the_hall_header_has_the_candidate_and_the_paper(self):
        with self.at(self.in_window()):
            door = self.door("SM/002").json()
        self.assertEqual(door["test"]["mode"], WASSCE)
        self.assertEqual((door["student"]["name"], door["student"]["admission_number"]), ("Emeka Nwosu", "SM/002"))
        sheet = self.started("SM/002", device=Client())["paper"]
        self.assertEqual((sheet["title"], sheet["sections"]), ("First CA test", [{"subject": "Mathematics", "count": 4}]))


class ClassTestsAreUnchangedTests(test_marking.MarkingSetUp):
    def test_a_class_test_has_one_subject_the_same_order_and_the_same_numbers(self):
        sheet = self.started()["paper"]
        self.assertEqual((sheet["mode"], sheet["sections"]), ("class", [{"subject": "Mathematics", "count": 4}]))
        with connected_to(self.stmarys):
            test = Test.objects.get(pk=self.test_id)
            attempt = Attempt.objects.get()
            items = list(TestItem.objects.filter(test=test).order_by("position"))
            shuffled = test.shuffle_questions
            # The order every class test had before step 6: the attempt's seed over the items.
            before = [items[i].pk for i in paper.order_for(attempt.seed, len(items), shuffled)]
        self.assertTrue(shuffled)
        self.assertEqual([i["id"] for i in sheet["items"]], before)
        self.assertEqual([i["number"] for i in sheet["items"]], [1, 2, 3, 4])
        self.assertTrue(all(i["section"] == 0 for i in sheet["items"]))

    def test_a_class_tests_scores_and_release_are_as_they_were(self):
        self.sat()
        with self.after():
            body = self.results().json()
            self.assertEqual(self.release().status_code, 200)
            ada = self.student_door().json()["this"]
        self.assertEqual((body["mode"], body["out_of"], len(body["subjects"])), ("class", 4, 1))
        self.assertTrue(all(r["sections"] == [] for r in body["rows"]))
        self.assertTrue(all(i["subject"] == "" for i in body["items"]))
        self.assertEqual((ada["score"], ada["out_of"], ada["sections"]), (4, 4, []))
        self.assertTrue(all("subject" not in c for c in ada["corrections"]))


class TwoSchoolsTests(ModesSetUp):
    def test_a_utme_sitting_here_reaches_nothing_at_the_other_school(self):
        grace_test = test_sitting.TheDoorTests.grace_published(self)
        self.assertEqual(grace_test, self.test_id)
        self.sat()
        with connected_to(self.grace):
            self.assertEqual(Test.objects.get(pk=grace_test).kind, "class")
            self.assertEqual(TestSection.objects.filter(test_id=grace_test).count(), 1)
        with self.after():
            theirs = self.results(self.grace_teacher, host=THEIR_HOST)
            mine_there = self.get(self.teacher, f"tests/{self.test_id}/results/", host=THEIR_HOST)
        self.assertEqual(theirs.status_code, 200, theirs.content)
        self.assertEqual((theirs.json()["mode"], theirs.json()["out_of"]), ("class", 4))
        self.assertNotIn("English", theirs.content.decode())
        self.assertIn(mine_there.status_code, (403, 404))
