"""The practice questions in the admin: staff superusers add, edit, import and retire them,
nobody else reaches them, and a question goes live only once it has been reviewed."""

from datetime import date

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction

from accounts.models import User
from practice import demo, importing
from practice.models import PracticeQuestion
from practice.tests.fixtures import PORTAL, SITE, SchoolSetUp, question

LIST = "/admin/practice/practicequestion/"
IMPORT = LIST + "import/"
HEADER = "subject,topic,stem,option_a,option_b,option_c,option_d,answer,explanation,reviewer,reviewed_on,status\n"


def csv_row(stem="What carries oxygen in the blood?", subject="Biology", answer="B", status="live",
            reviewer="Mrs Adeyemi", reviewed_on="02/12/2026"):
    return f'{subject},Blood,"{stem}",plasma,red blood cells,platelets,white blood cells,{answer},"Red cells carry oxygen.",{reviewer},{reviewed_on},{status}\n'


class AdminSetUp(SchoolSetUp):
    def setUp(self):
        super().setUp()
        self.boss = User.objects.create_user("boss", "a-long-password-1", is_platform_staff=True, is_superuser=True)
        self.staff = User.objects.get(username="ops")

    def get(self, path=LIST, host=PORTAL, **extra):
        return self.client.get(path, HTTP_HOST=host, **extra)

    def post(self, path, data, **extra):
        return self.client.post(path, data, HTTP_HOST=PORTAL, **extra)

    def upload(self, text):
        return self.post(IMPORT, {"file": SimpleUploadedFile("questions.csv", text.encode(), content_type="text/csv")})


class OnlyStaffSuperusersTests(AdminSetUp):
    def test_a_staff_superuser_sees_the_list_and_the_import(self):
        self.client.force_login(self.boss)
        question()
        self.assertContains(self.get(), "biology question 1")
        self.assertContains(self.get(), "Import CSV")
        self.assertContains(self.get(IMPORT), "Import practice questions")

    def test_platform_staff_who_are_not_superusers_are_refused_everything(self):
        q = question()
        self.client.force_login(self.staff)
        for path in (LIST, IMPORT, f"{LIST}add/", f"{LIST}{q.pk}/change/", "/admin/practice/practicecount/"):
            with self.subTest(path=path):
                self.assertIn(self.get(path).status_code, (302, 403))
        self.assertNotContains(self.get("/admin/"), "Practice questions", status_code=200)

    def test_nobody_signed_out_and_no_other_host(self):
        self.assertEqual(self.get().status_code, 302)
        self.client.force_login(self.boss)
        self.assertEqual(self.get(host=SITE).status_code, 404)


class AddEditRetireTests(AdminSetUp):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.boss)

    def form(self, **more):
        data = {
            "subject": "physics", "topic": "Motion", "stem": "What is the SI unit of force?", "option_a": "joule",
            "option_b": "watt", "option_c": "newton", "option_d": "pascal", "answer": "C",
            "explanation": "Force is measured in newtons.", "reviewer": "", "reviewed_on": "", "status": "draft",
        }
        data.update(more)
        return data

    def test_add_a_draft_then_review_it_and_put_it_live(self):
        response = self.post(f"{LIST}add/", self.form())
        self.assertEqual(response.status_code, 302)
        q = PracticeQuestion.objects.get()
        self.assertEqual((q.subject, q.answer, q.status), ("physics", "C", "draft"))
        response = self.post(f"{LIST}{q.pk}/change/", self.form(status="live"))
        self.assertEqual(response.status_code, 200, "refused: no reviewer yet")
        self.assertContains(response, "A live question needs the name of the person who reviewed it.")
        response = self.post(f"{LIST}{q.pk}/change/", self.form(status="live", reviewer="Mr Okafor", reviewed_on="2026-12-01"))
        self.assertEqual(response.status_code, 302)
        q.refresh_from_db()
        self.assertEqual((q.status, q.reviewer, q.reviewed_on), ("live", "Mr Okafor", date(2026, 12, 1)))

    def test_four_options_the_same_are_refused(self):
        response = self.post(f"{LIST}add/", self.form(option_b="Joule"))
        self.assertContains(response, "The four options must all be different.")

    def test_retire_and_back_to_draft_take_questions_off_the_site(self):
        live = [question(n=n) for n in range(3)]
        self.post(LIST, {"action": "retire", "_selected_action": [live[0].pk, live[1].pk]})
        self.post(LIST, {"action": "back_to_draft", "_selected_action": [live[2].pk]})
        self.assertEqual(list(PracticeQuestion.objects.order_by("pk").values_list("status", flat=True)), ["retired", "retired", "draft"])
        self.assertFalse(PracticeQuestion.objects.live().exists())

    def test_put_live_leaves_an_unreviewed_question_as_it_was(self):
        reviewed = question(status="draft", n=1, reviewer="Mrs Adeyemi", reviewed_on=date(2026, 11, 2))
        unreviewed = question(status="draft", n=2)
        response = self.post(LIST, {"action": "make_live", "_selected_action": [reviewed.pk, unreviewed.pk]}, follow=True)
        self.assertContains(response, "1 question(s) are live.")
        self.assertContains(response, "a live question needs a reviewer and a review date")
        self.assertEqual(PracticeQuestion.objects.get(pk=reviewed.pk).status, "live")
        self.assertEqual(PracticeQuestion.objects.get(pk=unreviewed.pk).status, "draft")

    def test_a_draft_may_be_deleted_and_a_question_that_was_live_is_retired_instead(self):
        draft, live = question(status="draft", n=1), question(n=2)
        self.assertEqual(self.get(f"{LIST}{live.pk}/delete/").status_code, 403)
        self.assertEqual(self.post(f"{LIST}{draft.pk}/delete/", {"post": "yes"}).status_code, 302)
        self.assertEqual(list(PracticeQuestion.objects.values_list("pk", flat=True)), [live.pk])


class TheLiveRuleTests(SchoolSetUp):
    def test_the_model_and_the_database_both_refuse_an_unreviewed_live_question(self):
        q = PracticeQuestion(subject="biology", topic="x", stem="y", option_a="1", option_b="2", option_c="3",
                             option_d="4", answer="A", explanation="z", status="live")
        with self.assertRaises(ValidationError):
            q.full_clean()
        with self.assertRaises(IntegrityError), transaction.atomic():
            q.save()
        with self.assertRaises(IntegrityError), transaction.atomic():
            PracticeQuestion.objects.create(subject="biology", topic="x", stem="y", option_a="1", option_b="2",
                                            option_c="3", option_d="4", answer="E", explanation="z")


class ImportTests(AdminSetUp):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.boss)

    def test_a_good_file_is_imported_and_a_second_run_adds_nothing(self):
        text = HEADER + csv_row() + csv_row(stem="Which organ pumps blood?", subject="biology", answer="A", status="", reviewer="", reviewed_on="")
        response = self.upload(text)
        self.assertEqual(response.status_code, 302)
        draft, live = PracticeQuestion.objects.order_by("status")
        self.assertEqual((draft.status, live.status), ("draft", "live"))
        self.assertEqual((live.subject, live.answer, live.option_b, live.reviewed_on), ("biology", "B", "red blood cells", date(2026, 12, 2)))
        response = self.upload(text)
        self.assertEqual(PracticeQuestion.objects.count(), 2)
        outcome = importing.import_csv(text)
        self.assertEqual((outcome.created, outcome.skipped, outcome.errors), (0, 2, []))

    def test_one_bad_row_saves_nothing_and_says_which_row_and_why(self):
        text = (
            HEADER + csv_row()
            + csv_row(stem="Q2", subject="Knitting")
            + csv_row(stem="Q3", answer="E")
            + csv_row(stem="Q4", reviewer="")
            + csv_row(stem="Q5", reviewed_on="next week")
            + csv_row(stem="Q6", status="maybe")
        )
        response = self.upload(text)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(PracticeQuestion.objects.exists())
        page = response.content.decode()
        for line in (
            "Row 3: subject &#x27;Knitting&#x27; is not one of the practice subjects.",
            "Row 4: answer must be A, B, C or D.",
            "Row 5: reviewer: A live question needs the name of the person who reviewed it.",
            "Row 6: reviewed_on must be a date such as 2026-12-02 or 02/12/2026",
            "Row 7: status must be draft, live or retired.",
        ):
            self.assertIn(line, page)

    def test_a_file_without_the_columns_is_refused(self):
        response = self.upload("question,answer\nWhat?,A\n")
        self.assertContains(response, "The header row is missing: subject, topic, stem")
        self.assertFalse(PracticeQuestion.objects.exists())

    def test_a_file_that_is_not_utf8_is_refused(self):
        response = self.post(IMPORT, {"file": SimpleUploadedFile("q.csv", (HEADER + "Biology,\xe9").encode("latin-1"))})
        self.assertContains(response, "Save the file as CSV UTF-8 and try again.")

    def test_the_demo_seed_is_marked_and_left_as_drafts(self):
        added = demo.seed()
        self.assertEqual(added, 3 * 14)
        self.assertEqual(demo.seed(), 0, "a second run adds nothing")
        for q in PracticeQuestion.objects.all():
            self.assertEqual((q.status, q.topic, q.reviewer), ("draft", "Demo", ""))
            self.assertTrue(q.stem.startswith("DEMO: "))
            q.full_clean()
        self.assertFalse(PracticeQuestion.objects.live().exists())
        self.assertEqual(set(PracticeQuestion.objects.values_list("subject", flat=True)), set(demo.QUESTIONS))
