"""What a pupil may send, how much of it a school may keep, and when it goes."""

from datetime import timedelta

from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone

from files import service
from files.kinds import SUBMISSIONS_POOL, Kind
from homework import retention, uploads
from homework.models import Submission, SubmissionFile
from schools.models import School
from schools.tests.tenants import connected_to

from . import base

MB = 1024 * 1024
FULL = service.SUBMISSIONS_FULL


class WhatAPupilMaySendTests(base.HomeworkSetUp):
    def test_photos_and_pdfs_by_their_own_bytes_and_nothing_else(self):
        for school, user in ((self.stmarys, self.ada_mother), (self.grace, self.their_parent)):
            for raw in (base.a_picture(), base.a_picture("PNG"), base.a_pdf()):
                self.ok(self.photo(user, raw, school=school), 201)
            for raw in (base.HTML, base.shares.an_office_file(), base.a_picture("GIF"), b"hello"):
                answer = self.photo(user, raw, school=school)
                self.assertEqual(answer.status_code, 422)
                self.assertIn("Send a photo (JPG or PNG) or a PDF", answer.json()["detail"])
            self.assertEqual(self.stored(school=school), 3)

    def test_a_file_too_big_is_refused_before_it_is_read(self):
        big = base.a_pdf().ljust(21 * MB, b"\x00")
        with base.shares.mock.patch("django.core.handlers.wsgi.WSGIRequest.read", side_effect=AssertionError("read")):
            for school, user in ((self.stmarys, self.ada_mother), (self.grace, self.their_parent)):
                answer = self.photo(user, big, school=school)
                self.assertEqual((answer.status_code, answer.json()["detail"]), (413, uploads.WORK.too_big))

    def test_an_upload_is_its_senders_alone_until_it_is_submitted(self):
        key = self.photos(self.ada_mother)[0]["key"]
        for user, school in ((self.bola_father, None), (self.their_parent, self.grace)):
            for method in ("get", "delete"):
                self.assertEqual(self.home_ask(method, f"uploads/{key}/", user, school=school).status_code, 404)
        self.assertEqual(self.home_ask("get", f"files/{key}/", self.ada_mother).status_code, 404)
        self.assertEqual(self.staff_ask("get", f"files/{key}/", self.principal).status_code, 404)
        self.client.logout()
        self.assertEqual(self.photo(None).status_code, 401, "nobody signed in")
        self.ok(self.home_ask("delete", f"uploads/{key}/", self.ada_mother), 204)

    def test_ten_waiting_is_the_most(self):
        self.photos(self.ada_mother, 10)
        self.assertEqual(self.photo(self.ada_mother).json()["detail"], uploads.WORK.too_many)
        self.ok(self.photo(self.their_parent, school=self.grace), 201)


class TheAllowanceTests(base.HomeworkSetUp):
    def used(self, pool, school=None):
        with connected_to(school or self.stmarys):
            return service.usage(pool)["bytes"]

    def test_full_submissions_refuse_photos_and_block_nothing_else(self):
        upload, typed = self.posted(answer_by="upload"), self.posted()
        self.ok(self.send_in(self.ada_mother, self.ada, upload, files=self.photos(self.ada_mother)), 201)
        used = self.used(SUBMISSIONS_POOL)
        self.assertGreater(used, 0)
        self.assertEqual(self.used("school"), 0, "a pupil's work is not in the school's own 2 GB")
        with override_settings(FILES_SUBMISSIONS_QUOTA_BYTES=used):
            for user in (self.ada_mother, self.bola_father):
                answer = self.photo(user)
                self.assertEqual((answer.status_code, answer.json()["detail"]), (422, FULL))
            # Typed answers, a teacher's file and a shared file all go on.
            self.ok(self.send_in(self.bola_father, self.bola, typed), 201)
            self.ok(self.lesson_file(self.teacher), 201)
            self.uploaded(self.teacher)
            # Grace has an allowance of its own, with nothing in it but what it keeps.
            self.assertEqual(self.used(SUBMISSIONS_POOL, self.grace), 0)
        self.ok(self.photo(self.their_parent, school=self.grace), 201)

    def test_a_full_school_still_takes_pupils_work(self):
        self.ok(self.lesson_file(self.teacher), 201)
        School.objects.filter(pk=self.stmarys.pk).update(storage_quota_bytes=self.used("school"))
        self.assertEqual(self.lesson_file(self.teacher).status_code, 422, "a teacher's files are in the school's 2 GB")
        self.assertEqual(self.upload(self.teacher).status_code, 422)
        self.ok(self.photo(self.ada_mother), 201)
        self.ok(self.lesson_file(self.their_teacher, school=self.grace), 201)

    def test_it_is_checked_again_once_the_file_is_made(self):
        """Two photos at once can both be let in by the first look; only what fits is kept."""
        with base.shares.mock.patch.object(service, "_refuse_when_full"), override_settings(FILES_SUBMISSIONS_QUOTA_BYTES=10):
            for school, user in ((self.stmarys, self.ada_mother), (self.grace, self.their_parent)):
                answer = self.ok(self.photo(user, school=school), 201)
                self.assertEqual((answer["state"], answer["problem"]), ("refused", FULL))

    def test_the_principal_alone_is_told_at_eighty_percent(self):
        self.photos(self.ada_mother)
        self.photos(self.their_parent, school=self.grace)
        used = self.used(SUBMISSIONS_POOL)

        def told(user, school=None):
            return self.ok(self.staff_ask("get", "", user, school=school))["storage"]

        with override_settings(FILES_SUBMISSIONS_QUOTA_BYTES=int(used / 0.79)):
            self.assertEqual(told(self.principal), "")
        with override_settings(FILES_SUBMISSIONS_QUOTA_BYTES=int(used / 0.81)):
            self.assertIn("81% full" if used * 100 // int(used / 0.81) == 81 else "80% full", told(self.principal))
            self.assertIn("% full", told(self.their_principal, self.grace))
            for user in (self.teacher, self.admin, self.vice):
                self.assertEqual(told(user), "")
        with override_settings(FILES_SUBMISSIONS_QUOTA_BYTES=used):
            self.assertIn("being refused. Typed answers still come in", told(self.principal))
        self.assertEqual(told(self.principal), "")


class WhenItGoesTests(base.HomeworkSetUp):
    def sweep(self, after, school=None):
        with connected_to(school or self.stmarys), self.captureOnCommitCallbacks(execute=True):
            return retention.sweep(timezone.now() + after)

    def test_thirty_days_after_it_is_returned_and_never_before_that(self):
        for school, user, parent, child in (
            (self.stmarys, self.teacher, self.ada_mother, self.ada),
            (self.grace, self.their_teacher, self.their_parent, self.ngozi),
        ):
            with self.subTest(school=school.name):
                post_id = self.posted(school=school, answer_by="upload")
                for n in (1, 2):
                    self.ok(self.send_in(parent, child, post_id, school=school, files=self.photos(parent, n, school=school)), 201)
                year = timedelta(days=365)
                self.assertEqual(self.sweep(year, school)["work_returned"], 0, "not marked")
                self.ok(self.mark(user, post_id, child, 8, "Good.", school=school))
                self.assertEqual(self.sweep(year, school)["work_returned"], 0, "marked, and not returned")
                self.ok(self.give_back(user, post_id, school=school))
                self.assertEqual(self.sweep(timedelta(days=29, hours=23), school)["work_returned"], 0)
                self.assertEqual(self.stored(school=school), 3)
                self.assertEqual(self.sweep(timedelta(days=30, minutes=1), school)["work_returned"], 3, "every version's")
                self.assertEqual(self.stored(school=school), 0)

                # Who sent what, the mark and the comment are all still there, and the page says so.
                self.assertEqual(len(self.versions(post_id, child, school)), 2)
                self.assertEqual(len(self.rows(SubmissionFile, school)), 3)
                seen = self.ok(self.seen(parent, child, post_id, school=school))
                self.assertEqual((seen["result"]["mark"], seen["result"]["comment"]), (8, "Good."))
                self.assertEqual([f["url"] for f in seen["work"]["files"]], ["", ""])
                key = self.rows(SubmissionFile, school)[0].file_key
                self.assertEqual(self.staff_ask("get", f"files/{key}/", user, school=school).status_code, 404)

    def test_work_that_needs_marking_or_returning_again_keeps_every_photo(self):
        resent, changed = self.posted(answer_by="upload"), self.posted(answer_by="upload")
        self.posted(school=self.grace)
        for post_id in (resent, changed):
            self.ok(self.send_in(self.ada_mother, self.ada, post_id, files=self.photos(self.ada_mother)), 201)
            self.ok(self.mark(self.teacher, post_id, self.ada, 5))
            self.ok(self.give_back(self.teacher, post_id))
        self.ok(self.send_in(self.ada_mother, self.ada, resent, files=self.photos(self.ada_mother)), 201)
        self.ok(self.mark(self.teacher, changed, self.ada, 6))
        self.assertEqual(self.sweep(timedelta(days=90))["work_returned"], 0)
        self.assertEqual(self.stored(), 3)
        self.ok(self.give_back(self.teacher, changed))
        self.assertEqual(self.sweep(timedelta(days=90))["work_returned"], 1)
        self.assertEqual(self.stored(), 2, "the new version is still to be marked")

    def test_an_upload_nothing_took_goes_after_a_day(self):
        self.photos(self.ada_mother)
        self.ok(self.lesson_file(self.teacher), 201)
        self.photos(self.their_parent, school=self.grace)
        post_id = self.posted(answer_by="upload")
        self.ok(self.send_in(self.bola_father, self.bola, post_id, files=self.photos(self.bola_father)), 201)
        self.assertEqual(self.sweep(timedelta(hours=23))["work_unsent"], 0)
        self.assertEqual(self.sweep(timedelta(hours=25))["work_unsent"], 2)
        self.assertEqual((self.stored(), self.stored(Kind.LESSON_FILE)), (1, 0))
        self.assertEqual(self.stored(school=self.grace), 1, "a school's sweep is its own")
        self.assertEqual(len(self.rows(Submission)), 1)

    def test_the_hourly_check_does_it(self):
        import io

        post_id = self.posted(answer_by="upload")
        self.ok(self.send_in(self.ada_mother, self.ada, post_id, files=self.photos(self.ada_mother)), 201)
        self.ok(self.mark(self.teacher, post_id, self.ada, 5))
        self.ok(self.give_back(self.teacher, post_id))
        self.photos(self.their_parent, school=self.grace)
        out = io.StringIO()
        with self.at(timezone.now() + timedelta(days=31)), base.shares.mock.patch(
            "files.storage.disk_usage", return_value=(10, 100)
        ), self.captureOnCommitCallbacks(execute=True):
            call_command("check_storage", stdout=out)
        self.assertIn("1 of pupils' work returned 30 days ago and 1 never submitted", out.getvalue())
        self.assertEqual((self.stored(), self.stored(school=self.grace)), (0, 0))
