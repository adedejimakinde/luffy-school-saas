"""The staged import in the admin (`practice/staging.py`, `docs/cbt-practice.md`).

- **Upload on choosing**: a CSV, a zip of pictures, or one zip of both, each sent in pieces
  and joined here; a piece sent twice is kept once, a file that arrives different from the
  one chosen is forgotten, and a file too big or of the wrong kind is refused unkept.
- **The check is the import's own**: problems by row and column, with how to fix them (a
  description over 200 characters among them), never a value changed; Import is off while
  any is listed. A new file replaces the one it stands in for, and the rest stay.
- **Import is one transaction**: every row, its pictures and the import's record, or none.
- **Waiting uploads expire** after a day.
- **Undo** removes that import's questions and pictures and nothing else, and is refused
  once one of them has been put in a practice paper.
- **Staff superusers only**, on every route, and the CSRF check on every POST.
"""

import csv
import io
from datetime import timedelta
from unittest import mock

from django.core.management import call_command
from django.db import IntegrityError, connection
from django.test import Client
from django.utils import timezone

from accounts.models import User
from files.models import StoredFile
from practice import pictures, staging
from practice.models import PracticeQuestion, QuestionImport, StagedChunk, StagedFile, StagedImport
from practice.tests.fixtures import PORTAL, SITE, question

# The modules, not the classes: a class in this module's namespace is collected here too.
from . import test_admin as admin_tests
from . import test_pictures as picture_tests

IMPORT = admin_tests.IMPORT
STATE = admin_tests.STATE
UPLOAD = admin_tests.UPLOAD
CONFIRM = admin_tests.CONFIRM
CLEAR = admin_tests.CLEAR
PICTURE = IMPORT + "picture/"
PROBLEMS = IMPORT + "problems.csv"
PAPER = picture_tests.PAPER

COLUMNS = picture_tests.COLUMNS
GOOD_ZIP = picture_tests.GOOD_ZIP
pictured_row = picture_tests.pictured_row
row = picture_tests.row
zipped = picture_tests.zipped


def two_questions():
    return (COLUMNS + pictured_row() + pictured_row(stem="Which part controls the cell?", status="draft")).encode()


class StagingSetUp(admin_tests.AdminSetUp):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.boss)

    def tearDown(self):
        connection.set_schema_to_public()
        super().tearDown()

    def confirm(self, version=None):
        if version is None:
            version = self.report()["version"]
        response = self.post_json(CONFIRM, {"version": version})
        connection.set_schema_to_public()
        return response

    def texts(self, report):
        return "\n".join(p["text"] for p in report["problems"])


class UploadOnChoosingTests(StagingSetUp):
    def test_a_csv_is_staged_and_checked_and_nothing_is_saved_until_import(self):
        text = (admin_tests.HEADER + admin_tests.csv_row() + admin_tests.csv_row(stem="Which organ pumps blood?")).encode()
        answer = self.stage("questions.csv", text)
        self.assertEqual(answer.status_code, 200)
        body = answer.json()
        self.assertTrue(body["finished"])
        report = body["report"]
        self.assertEqual([(f["name"], f["role"], f["used_for"]) for f in report["files"]], [("questions.csv", "csv", "questions")])
        self.assertEqual((report["new"], report["skipped"], report["rows"], report["pictures"]), (2, 0, 2, 0))
        self.assertEqual(report["topics"], [{"subject": "Biology", "topic": "Blood", "count": 2}])
        self.assertEqual([r["row"] for r in report["peek"]], [2, 3])
        self.assertEqual(report["peek"][0]["state"], "new")
        self.assertTrue(report["ready"])
        self.assertFalse(PracticeQuestion.objects.exists(), "a check saves nothing")
        self.assertEqual(StagedFile.objects.get().data.tobytes(), text)

    def test_a_zip_of_pictures_waits_for_its_csv_then_both_are_checked_with_thumbnails(self):
        report = self.stage("pictures.zip", zipped(GOOD_ZIP)).json()["report"]
        self.assertTrue(report["waiting_for_csv"])
        self.assertEqual((report["files"][0]["role"], report["pictures_in_zip"], report["ready"]), ("pictures", 3, False))
        report = self.stage("questions.csv", two_questions()).json()["report"]
        self.assertEqual([f["role"] for f in report["files"]], ["pictures", "csv"])
        self.assertEqual((report["new"], report["pictures"], report["problems"]), (2, 3, []))
        self.assertEqual(report["peek"][0]["thumbs"], ["cell.png", "membrane.png", "vacuole.png"])
        thumb = self.get(PICTURE + "?name=CELL.png")
        self.assertEqual((thumb.status_code, thumb["Content-Type"]), (200, "image/webp"))
        self.assertEqual(thumb.content[8:12], b"WEBP")
        self.assertEqual(self.get(PICTURE + "?name=nothing.png").status_code, 404)

    def test_one_zip_with_the_csv_and_the_pictures_together_is_imported(self):
        bundle = zipped({"questions.csv": two_questions(), **GOOD_ZIP})
        report = self.stage("everything.zip", bundle).json()["report"]
        self.assertEqual([(f["role"], f["used_for"]) for f in report["files"]], [("bundle", "questions and pictures")])
        self.assertEqual((report["new"], report["pictures"], report["pictures_in_zip"], report["problems"]), (2, 3, 3, []))
        response = self.confirm()
        self.assertEqual(response.status_code, 200, response.content)
        imported = response.json()["imported"]
        self.assertEqual((imported["created"], imported["pictures"], imported["files"]), (2, 3, ["everything.zip"]))
        self.assertEqual(PracticeQuestion.objects.count(), 2)
        self.assertEqual(StoredFile.objects.count(), 3)

    def test_a_zip_with_two_csv_files_is_a_problem_of_its_own(self):
        bundle = zipped({"a.csv": two_questions(), "b.csv": two_questions(), **GOOD_ZIP})
        report = self.stage("everything.zip", bundle).json()["report"]
        self.assertIn("everything.zip holds 2 CSV files: a.csv, b.csv.", self.texts(report))
        self.assertFalse(report["ready"])

    def test_pieces_are_joined_in_order_and_a_piece_sent_twice_is_kept_once(self):
        data = (admin_tests.HEADER + "".join(admin_tests.csv_row(stem=f"Question {n}?") for n in range(8))).encode()
        with mock.patch.object(staging, "CHUNK_BYTES", 400):
            count = -(-len(data) // 400)
            self.assertGreater(count, 2)
            first = self.stage("questions.csv", data, upload_id="5b3c1f8e-1111-4c2d-9e0f-000000000001",
                               pieces=[0, 1, 0, 1])
            self.assertEqual(first.json()["finished"], False)
            self.assertEqual(StagedChunk.objects.count(), 2, "the repeat replaced its piece")
            last = self.stage("questions.csv", data, upload_id="5b3c1f8e-1111-4c2d-9e0f-000000000001",
                              pieces=range(2, count))
        self.assertTrue(last.json()["finished"])
        self.assertEqual(StagedFile.objects.get().data.tobytes(), data)
        self.assertFalse(StagedChunk.objects.exists(), "the pieces go once the file is joined")
        self.assertEqual(last.json()["report"]["new"], 8)

    def test_a_file_that_arrives_different_from_the_one_chosen_is_forgotten(self):
        import hashlib

        data = two_questions()
        wrong = hashlib.sha256(b"another file").hexdigest()
        answer = self.stage("questions.csv", data, HTTP_X_FILE_SHA256=wrong)
        self.assertEqual(answer.status_code, 422)
        self.assertIn("arrived different from the file chosen", answer.json()["detail"])
        self.assertFalse(StagedFile.objects.exists())
        right = hashlib.sha256(data).hexdigest()
        self.assertEqual(self.stage("questions.csv", data, HTTP_X_FILE_SHA256=right).status_code, 200)

    def test_too_big_or_the_wrong_kind_is_refused_before_anything_is_kept(self):
        too_big = self.client.post(
            UPLOAD, b"x", content_type="application/octet-stream", HTTP_HOST=PORTAL,
            HTTP_X_UPLOAD_ID="5b3c1f8e-1111-4c2d-9e0f-000000000002", HTTP_X_FILE_NAME="q.csv",
            HTTP_X_FILE_SIZE=str(2 * 1024 * 1024 + 1), HTTP_X_CHUNK_INDEX="0", HTTP_X_CHUNK_COUNT="5",
        )
        self.assertEqual(too_big.status_code, 413)
        self.assertIn("A CSV file may be at most 2 MB", too_big.json()["detail"])
        self.assertEqual(self.stage("notes.txt", b"hello").status_code, 415)
        with self.assertRaisesMessage(staging.Refused, "empty.csv is empty."):
            staging.receive(self.boss, upload_id="5b3c1f8e-1111-4c2d-9e0f-000000000003", name="empty.csv",
                            size=0, index=0, count=1, data=b"")
        self.assertFalse(StagedFile.objects.exists())

    def test_a_new_file_replaces_the_one_it_stands_in_for_and_the_others_stay(self):
        self.stage("pictures.zip", zipped(GOOD_ZIP))
        self.stage("first.csv", (COLUMNS + pictured_row(stem_alt="")).encode())
        report = self.report()
        self.assertIn("Row 2, stem_image_alt: is blank", self.texts(report))
        report = self.stage("fixed.csv", two_questions()).json()["report"]
        self.assertEqual([f["name"] for f in report["files"]], ["pictures.zip", "fixed.csv"], "the zip was not sent again")
        self.assertEqual((report["problems"], report["ready"]), ([], True))
        remove = self.post(IMPORT + f"files/{StagedFile.objects.get(name='pictures.zip').pk}/remove/", {})
        report = remove.json()["report"]
        self.assertIn("names 'cell.png', but no zip of pictures was uploaded", self.texts(report))
        self.assertEqual(self.post(CLEAR, {}).json()["report"], None)
        self.assertFalse(StagedImport.objects.exists())


class TheCheckTests(StagingSetUp):
    def test_problems_are_listed_by_row_and_column_with_how_to_fix_them_and_nothing_is_cut(self):
        long_alt = "A" * 218
        text = (
            COLUMNS + pictured_row()
            + pictured_row(stem="Q2?", stem_alt=long_alt)
            + pictured_row(stem="Q3?", answer="E")
        )
        self.stage("pictures.zip", zipped(GOOD_ZIP))
        report = self.stage("questions.csv", text.encode()).json()["report"]
        by_where = {(p["row"], p["column"]): p for p in report["problems"]}
        alt = by_where[(3, "stem_image_alt")]
        self.assertEqual(alt["text"], "Row 3, stem_image_alt: 218 characters, the limit is 200")
        self.assertEqual(alt["fix"], "Shorten it to 200 characters or fewer.")
        self.assertEqual(by_where[(4, "answer")]["fix"], "Write the letter of the right option: A, B, C or D.")
        self.assertEqual([r["state"] for r in report["peek"]], ["new", "problem", "problem"])
        self.assertEqual(report["peek"][1]["stem"], "Q2?")
        self.assertFalse(report["ready"])
        listed = list(csv.reader(io.StringIO(self.get(PROBLEMS).content.decode())))
        self.assertEqual(listed[0], ["row", "column", "problem", "how to fix it"])
        self.assertIn(["3", "stem_image_alt", "218 characters, the limit is 200", "Shorten it to 200 characters or fewer."], listed)
        self.assertEqual(self.get(PROBLEMS)["Content-Disposition"], 'attachment; filename="practice-import-problems.csv"')
        # The value itself is kept as it was sent: nothing shortened it.
        staged = StagedFile.objects.get(name="questions.csv").data.tobytes().decode()
        self.assertIn(long_alt, staged)

    def test_import_is_refused_while_any_problem_is_listed(self):
        text = COLUMNS + pictured_row() + pictured_row(stem="Q2?", stem_alt="A" * 201)
        self.stage("pictures.zip", zipped(GOOD_ZIP))
        self.stage("questions.csv", text.encode())
        report = self.report()
        self.assertFalse(report["ready"])
        response = self.confirm(report["version"])
        self.assertEqual(response.status_code, 422)
        self.assertIn("Row 3, stem_image_alt: 201 characters, the limit is 200", [p["text"] for p in response.json()["problems"]])
        self.assertFalse(PracticeQuestion.objects.exists())
        self.assertFalse(StoredFile.objects.exists())
        self.assertFalse(QuestionImport.objects.exists())

    def test_a_problem_csv_cell_never_runs_as_a_formula(self):
        self.stage("=cmd.csv", (admin_tests.HEADER + "Biology,\xe9").encode("latin-1"))
        listed = list(csv.reader(io.StringIO(self.get(PROBLEMS).content.decode())))
        self.assertEqual(listed[1][2], "'=cmd.csv: Save the file as CSV UTF-8 and try again.")
        self.assertIn("=cmd.csv: Save the file as CSV UTF-8", self.texts(self.report()), "shown on the page as it is")

    def test_questions_already_in_the_bank_are_counted_and_skipped(self):
        question("biology", topic="Blood", stem="What carries oxygen in the blood?")
        text = admin_tests.HEADER + admin_tests.csv_row() + admin_tests.csv_row(stem="Which organ pumps blood?")
        report = self.stage("questions.csv", text.encode()).json()["report"]
        self.assertEqual((report["new"], report["skipped"]), (1, 1))
        self.assertEqual([r["state"] for r in report["peek"]], ["skipped", "new"])
        imported = self.confirm().json()["imported"]
        self.assertEqual((imported["created"], imported["skipped"]), (1, 1))
        self.assertEqual(QuestionImport.objects.get().skipped, 1)
        self.assertEqual(PracticeQuestion.objects.count(), 2)

    def test_files_changed_since_the_check_are_not_imported(self):
        self.stage("questions.csv", two_questions().replace(b"cell.png", b"x.png"))
        version = self.report()["version"]
        self.stage("pictures.zip", zipped(GOOD_ZIP))
        response = self.confirm(version)
        self.assertEqual(response.status_code, 409)
        self.assertFalse(PracticeQuestion.objects.exists())


class ImportIsOneTransactionTests(StagingSetUp):
    def stage_good(self):
        self.stage("pictures.zip", zipped(GOOD_ZIP))
        self.stage("questions.csv", two_questions())

    def test_every_row_its_pictures_and_the_record_are_saved_together(self):
        self.stage_good()
        response = self.confirm()
        self.assertEqual(response.status_code, 200, response.content)
        record = QuestionImport.objects.get()
        self.assertEqual((record.by, record.created, record.skipped, record.pictures), (self.boss, 2, 0, 3))
        self.assertEqual(record.file_names, ["pictures.zip", "questions.csv"])
        self.assertEqual(set(record.picture_keys), set(StoredFile.objects.values_list("key", flat=True)))
        self.assertEqual(set(PracticeQuestion.objects.values_list("source_import", flat=True)), {record.pk})
        self.assertEqual(response.json()["imported"]["link"], f"{admin_tests.LIST}?source_import={record.pk}")
        listed = self.get(f"{admin_tests.LIST}?source_import={record.pk}")
        self.assertContains(listed, "Which part controls the cell?")
        self.assertFalse(StagedImport.objects.exists(), "what waited is gone once imported")
        self.assertEqual(self.confirm(1).status_code, 404, "a second tap imports nothing more")
        self.assertEqual(PracticeQuestion.objects.count(), 2)

    def test_a_picture_that_cannot_be_kept_saves_nothing_at_all(self):
        self.stage_good()
        real = pictures.store
        calls = []

        def store(picture, *, by):
            calls.append(picture.name)
            if len(calls) == 2:
                raise ValueError(f"{picture.name}: the disk is full")
            return real(picture, by=by)

        with mock.patch.object(pictures, "store", store):
            response = self.confirm()
        self.assertEqual(response.status_code, 422)
        self.assertIn("Nothing was saved. A picture could not be kept", response.json()["detail"])
        self.assertEqual(len(calls), 2, "the first picture was kept before the second failed")
        self.assertFalse(StoredFile.objects.exists(), "and taken back with everything else")
        self.assertFalse(PracticeQuestion.objects.exists())
        self.assertFalse(QuestionImport.objects.exists())
        self.assertTrue(StagedImport.objects.exists(), "the files still wait, to try again")

    def test_a_row_the_database_refuses_saves_nothing_at_all(self):
        self.stage_good()
        with mock.patch.object(PracticeQuestion.objects, "bulk_create", side_effect=IntegrityError("refused")):
            response = self.confirm()
        self.assertEqual(response.status_code, 422)
        self.assertIn("Nothing was saved. The database refused a row", response.json()["detail"])
        self.assertFalse(StoredFile.objects.exists())
        self.assertFalse(PracticeQuestion.objects.exists())
        self.assertFalse(QuestionImport.objects.exists())
        self.assertEqual(self.confirm().status_code, 200, "and the same files import once the database takes them")


class WaitingUploadsExpireTests(StagingSetUp):
    def test_a_day_after_its_last_file_a_waiting_import_is_removed(self):
        self.stage("questions.csv", two_questions())
        waiting = StagedImport.objects.get()
        self.assertAlmostEqual(waiting.expires_at, timezone.now() + timedelta(hours=24), delta=timedelta(minutes=1))
        StagedImport.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.confirm(waiting.version).status_code, 404)
        self.assertEqual(self.get(STATE).json()["report"], None, "a visit removes it")
        self.assertFalse(StagedFile.objects.exists())

    def test_the_nightly_command_removes_only_the_expired(self):
        self.stage("questions.csv", two_questions())
        StagedImport.objects.create(user=self.staff, expires_at=timezone.now() - timedelta(hours=1))
        out = io.StringIO()
        call_command("clear_staged_imports", stdout=out)
        self.assertEqual(out.getvalue().strip(), "Removed 1 waiting practice import(s).")
        self.assertEqual(list(StagedImport.objects.values_list("user", flat=True)), [self.boss.pk])


class UndoTests(StagingSetUp):
    def run_import(self, files):
        self.post(CLEAR, {})
        for name, data in files:
            self.stage(name, data)
        response = self.confirm()
        self.assertEqual(response.status_code, 200, response.content)
        return QuestionImport.objects.get(pk=response.json()["imported"]["id"])

    def test_undo_removes_that_imports_questions_and_pictures_and_nothing_else(self):
        by_hand = question("biology", n=99)
        first = self.run_import([("pictures.zip", zipped(GOOD_ZIP)), ("questions.csv", two_questions())])
        second = self.run_import([
            ("other.zip", zipped({"cell.png": picture_tests.png(colour=(1, 1, 1))})),
            ("other.csv", (COLUMNS + row(options=("a", "b", "c", "d"), stem="Another?", stem_image="cell.png",
                                         stem_alt="Another cell")).encode()),
        ])
        first_keys, second_keys = set(first.picture_keys), set(second.picture_keys)
        self.assertEqual((len(first_keys), len(second_keys)), (3, 1))
        history = self.get(STATE).json()["history"]
        self.assertEqual([h["id"] for h in history], [second.pk, first.pk])
        self.assertTrue(history[1]["can_undo"])
        response = self.post(IMPORT + f"history/{first.pk}/undo/", {})
        self.assertEqual(response.status_code, 200, response.content)
        connection.set_schema_to_public()
        self.assertEqual(response.json()["undone"]["removed"], 2)
        self.assertEqual(set(PracticeQuestion.objects.values_list("pk", flat=True)),
                         {by_hand.pk, *second.questions.values_list("pk", flat=True)})
        self.assertEqual(set(StoredFile.objects.values_list("key", flat=True)), second_keys)
        first.refresh_from_db()
        self.assertEqual((first.undone_by, first.removed), (self.boss, 2))
        listed = {h["id"]: h for h in response.json()["history"]}
        self.assertFalse(listed[first.pk]["can_undo"])
        self.assertIn("Undone on", listed[first.pk]["why_not"])
        self.assertEqual(self.post(IMPORT + f"history/{first.pk}/undo/", {}).status_code, 409, "once only")

    def test_undo_is_refused_once_a_question_has_been_put_in_a_paper(self):
        record = self.run_import([("pictures.zip", zipped(GOOD_ZIP)), ("questions.csv", two_questions())])
        self.assertFalse(PracticeQuestion.objects.filter(first_served_on__isnull=False).exists())
        paper = self.client.get(PAPER, HTTP_HOST=SITE)
        self.assertEqual(paper.status_code, 200)
        connection.set_schema_to_public()
        live = PracticeQuestion.objects.get(status="live")
        self.assertEqual(live.first_served_on, timezone.localdate(), "the paper keeps the day, and nothing else")
        self.assertIsNone(PracticeQuestion.objects.get(status="draft").first_served_on)
        (listed,) = self.get(STATE).json()["history"]
        self.assertFalse(listed["can_undo"])
        self.assertIn("1 of its questions has been put in a practice paper, so a candidate may have answered it.",
                      listed["why_not"])
        response = self.post(IMPORT + f"history/{record.pk}/undo/", {})
        self.assertEqual(response.status_code, 409)
        self.assertIn("This import cannot be undone.", response.json()["detail"])
        connection.set_schema_to_public()
        self.assertEqual(PracticeQuestion.objects.count(), 2)
        self.assertEqual(StoredFile.objects.count(), 3)
        self.assertIsNone(QuestionImport.objects.get().undone_at)

    def test_a_question_there_before_imports_were_recorded_has_no_import(self):
        old = question()
        self.assertIsNone(old.source_import)
        self.assertIsNone(old.first_served_on)


class StaffSuperusersOnlyTests(StagingSetUp):
    ROUTES = (
        ("get", IMPORT), ("get", STATE), ("post", UPLOAD), ("post", IMPORT + "files/1/remove/"), ("post", CLEAR),
        ("post", CONFIRM), ("get", PICTURE + "?name=cell.png"), ("get", PROBLEMS), ("post", IMPORT + "history/1/undo/"),
        ("post", IMPORT + "mode/"),
    )

    def setUp(self):
        super().setUp()
        self.stage("questions.csv", two_questions())
        self.plain = User.objects.create_user("plain", "a-long-password-2", full_name="Plain Person")

    def call(self, method, path):
        return getattr(self.client, method)(path, HTTP_HOST=PORTAL)

    def test_everyone_else_signed_in_is_refused_403_on_every_route(self):
        for who in (self.staff, self.plain):
            self.client.force_login(who)
            for method, path in self.ROUTES:
                with self.subTest(who=who.username, path=path):
                    self.assertEqual(self.call(method, path).status_code, 403)
        self.assertEqual(StagedImport.objects.count(), 1, "nothing of the superuser's was touched")

    def test_signed_out_the_page_asks_to_sign_in_and_every_other_route_is_403(self):
        self.client.logout()
        for method, path in self.ROUTES:
            with self.subTest(path=path):
                response = self.call(method, path)
                if path == IMPORT:
                    self.assertEqual(response.status_code, 302)
                    self.assertIn("/admin/login/", response["Location"])
                else:
                    self.assertEqual(response.status_code, 403)

    def test_every_post_needs_the_csrf_token(self):
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.boss)
        for method, path in self.ROUTES:
            if method == "post":
                with self.subTest(path=path):
                    self.assertEqual(strict.post(path, {}, HTTP_HOST=PORTAL).status_code, 403)
        page = strict.get(IMPORT, HTTP_HOST=PORTAL)
        self.assertEqual(page.status_code, 200)
        token = page.context["csrf_token"]
        answer = strict.post(CLEAR, {}, HTTP_HOST=PORTAL, HTTP_X_CSRFTOKEN=str(token), HTTP_REFERER=f"https://{PORTAL}/")
        self.assertEqual(answer.status_code, 200)

    def test_the_page_carries_its_modules_and_no_other_host(self):
        page = self.get(IMPORT).content.decode()
        self.assertIn('<script type="importmap">', page)
        self.assertIn("practice-import/app.js", page)
        self.assertIn('name="csrfmiddlewaretoken"', page)
        self.assertIn("Choose files", page)
        self.assertEqual(self.get(IMPORT, host=SITE).status_code, 404)
