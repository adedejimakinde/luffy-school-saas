"""The practice questions in the admin: staff superusers add, edit, import and retire them,
nobody else reaches them, and a question goes live only once it has been reviewed."""

import math
import uuid
from dataclasses import dataclass
from datetime import date
from urllib.parse import quote

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from accounts.models import User
from practice import demo, importing, staging
from practice.models import PracticeQuestion
from practice.tests.fixtures import PORTAL, SITE, SchoolSetUp, question

LIST = "/admin/practice/practicequestion/"
IMPORT = LIST + "import/"
STATE = IMPORT + "state/"
UPLOAD = IMPORT + "upload/"
CLEAR = IMPORT + "clear/"
CONFIRM = IMPORT + "confirm/"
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

    def post_json(self, path, body=None, **extra):
        return self.client.post(path, body or {}, content_type="application/json", HTTP_HOST=PORTAL, **extra)

    def stage(self, name, data, upload_id=None, pieces=None, **extra):
        """Send a file as the import page does: piece by piece, each its own request. The last answer."""
        upload_id = upload_id or str(uuid.uuid4())
        size = staging.CHUNK_BYTES
        count = max(1, math.ceil(len(data) / size))
        response = None
        for index in pieces if pieces is not None else range(count):
            response = self.client.post(
                UPLOAD, data[index * size:(index + 1) * size], content_type="application/octet-stream",
                HTTP_HOST=PORTAL, HTTP_X_UPLOAD_ID=upload_id, HTTP_X_FILE_NAME=quote(name),
                HTTP_X_FILE_SIZE=str(len(data)), HTTP_X_CHUNK_INDEX=str(index), HTTP_X_CHUNK_COUNT=str(count), **extra,
            )
            if response.status_code != 200:
                return response
        return response

    def report(self, fresh=False):
        return self.get(STATE + ("?fresh=1" if fresh else "")).json()["report"]

    def import_files(self, *files):
        """Clear what is waiting, add each `(name, bytes)`, look at the check, and import if it allows."""
        self.post(CLEAR, {})
        for name, data in files:
            answer = self.stage(name, data)
            if answer.status_code != 200:
                return Imported(answer.status_code, None, None, answer, answer.json().get("detail", ""))
        report = self.report()
        if not report["ready"]:
            return Imported(200, report, None, None, "\n".join(p["text"] for p in report["problems"]))
        response = self.post_json(CONFIRM, {"version": report["version"]})
        body = response.json()
        return Imported(response.status_code, report, body.get("imported"), response, body.get("detail", ""))

    def upload(self, text):
        return self.import_files(("questions.csv", text.encode()))


@dataclass
class Imported:
    """What one run of the staged import came to: the check, and what was imported, if anything."""

    status: int
    report: dict | None
    imported: dict | None
    response: object
    #: Every problem the check listed, one a line, or the refusal.
    texts: str


class OnlyStaffSuperusersTests(AdminSetUp):
    def test_a_staff_superuser_sees_the_list_and_the_import(self):
        self.client.force_login(self.boss)
        question()
        self.assertContains(self.get(), "biology question 1")
        self.assertContains(self.get(), "Import questions")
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
        result = self.upload(text)
        self.assertEqual((result.status, result.imported["created"]), (200, 2), result.texts)
        draft, live = PracticeQuestion.objects.order_by("status")
        self.assertEqual((draft.status, live.status), ("draft", "live"))
        self.assertEqual((live.subject, live.answer, live.option_b, live.reviewed_on), ("biology", "B", "red blood cells", date(2026, 12, 2)))
        result = self.upload(text)
        self.assertIsNone(result.imported, "nothing new: import is off")
        self.assertEqual((result.report["new"], result.report["skipped"]), (0, 2))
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
        result = self.upload(text)
        self.assertIsNone(result.imported)
        self.assertFalse(PracticeQuestion.objects.exists())
        for line in (
            "Row 3, subject: 'Knitting' is not one of the practice subjects",
            "Row 4, answer: must be A, B, C or D",
            "Row 5, reviewer: A live question needs the name of the person who reviewed it.",
            "Row 6, reviewed_on: must be a date such as 2026-12-02 or 02/12/2026",
            "Row 7, status: must be draft, live or retired",
        ):
            self.assertIn(line, result.texts)
        # The same checks, said as `import_csv` has always said them.
        errors = importing.import_csv(text).errors
        self.assertEqual(errors[0], "Row 3: subject 'Knitting' is not one of the practice subjects.")
        self.assertTrue(errors[2].startswith("Row 5: reviewer: A live question needs the name of the person who reviewed it."))

    def test_a_file_without_the_columns_is_refused(self):
        result = self.upload("question,answer\nWhat?,A\n")
        self.assertIn("The header row is missing: subject, topic, stem", result.texts)
        self.assertFalse(PracticeQuestion.objects.exists())

    def test_a_file_that_is_not_utf8_is_refused(self):
        result = self.import_files(("q.csv", (HEADER + "Biology,\xe9").encode("latin-1")))
        self.assertIn("q.csv: Save the file as CSV UTF-8 and try again.", result.texts)
        self.assertFalse(PracticeQuestion.objects.exists())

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
