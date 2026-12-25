"""What may be shared, read from the bytes; how big; and how much a school may keep."""

import io
import struct
from datetime import timedelta

from django.core.management import call_command
from django.test import SimpleTestCase

from fileshare import retention, uploads
from fileshare.models import Share, ShareFile
from files import service, shared
from files.images import Refused
from files.kinds import Kind, profile_for
from files.models import StoredFile
from schools.models import School
from schools.tests.tenants import connected_to

from . import base

PROFILE = profile_for(Kind.SHARED_FILE)
MB = 1024 * 1024


class WhatItReallyIsTests(SimpleTestCase):
    def kind(self, raw):
        return shared.identify(raw, PROFILE)["type"]

    def refused(self, raw):
        with self.assertRaises(Refused) as caught:
            shared.identify(raw, PROFILE)
        return str(caught.exception)

    def test_each_allowed_type_is_known_by_its_contents(self):
        cases = {
            "pdf": base.a_pdf(), "jpg": base.a_picture(), "png": base.a_picture("PNG"),
            "docx": base.an_office_file("docx"), "xlsx": base.an_office_file("xlsx"), "pptx": base.an_office_file("pptx"),
            "doc": base.an_old_office_file("WordDocument", "1Table"), "xls": base.an_old_office_file("Workbook"),
            "ppt": base.an_old_office_file("PowerPoint Document", "Current User"),
        }
        for kind, raw in cases.items():
            with self.subTest(kind=kind):
                self.assertEqual(self.kind(raw), kind)

    def test_a_real_workbook_from_openpyxl_is_one(self):
        import openpyxl

        out = io.BytesIO()
        openpyxl.Workbook().save(out)
        self.assertEqual(self.kind(out.getvalue()), "xlsx")

    def test_a_document_with_another_inside_it_is_the_outer_one(self):
        self.assertEqual(self.kind(base.an_old_office_file("Workbook", inside=("WordDocument",))), "xls")
        self.assertEqual(self.refused(base.an_old_office_file("Contents", inside=("WordDocument",))), shared.NOT_ALLOWED)

    def test_everything_else_is_refused(self):
        import zipfile

        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as made:
            made.writestr("readme.txt", "hello")
        cases = {
            "html": base.HTML,
            "html with a PDF header inside": b"<html><!-- %PDF-1.7 -->" + base.HTML,
            "svg": b'<svg xmlns="http://www.w3.org/2000/svg"><script>1</script></svg>',
            "script": b"#!/bin/sh\nrm -rf /\n", "text": b"hello", "rtf": b"{\\rtf1 hello}",
            "zip": archive.getvalue(), "rar": b"Rar!\x1a\x07\x01\x00" + b"\x00" * 64, "gzip": b"\x1f\x8b\x08" + b"\x00" * 64,
            "exe": b"MZ" + b"\x00" * 200, "gif": base.a_picture("GIF"), "webp": base.a_picture("WEBP"),
            "an installer": base.an_old_office_file("Property", "Binary.exe"),
            "a page in a document": base.an_office_file(extra=[("word/run.hta", "x")]),
            "a template": base.an_office_file(
                content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.template.main+xml"),
        }
        for what, raw in cases.items():
            with self.subTest(what=what):
                self.assertEqual(self.refused(raw), shared.NOT_ALLOWED)

    def test_macros_are_refused_in_every_format(self):
        in_a_ppt = base.an_old_office_file("PowerPoint Document")
        in_a_ppt += struct.pack("<HHIIII", 2, 0x0400, 12, 7, 1, 2).ljust(512, b"\x00")
        cases = {
            "docm": base.an_office_file(content_type="application/vnd.ms-word.document.macroEnabled.main+xml"),
            "a project in a docx": base.an_office_file(extra=[("word/vbaProject.bin", b"x")]),
            "doc": base.an_old_office_file("WordDocument", "Macros", inside=("_VBA_PROJECT",)),
            "xls": base.an_old_office_file("Workbook", "_VBA_PROJECT_CUR"),
            "ppt": in_a_ppt,
        }
        for what, raw in cases.items():
            with self.subTest(what=what):
                self.assertEqual(self.refused(raw), shared.MACROS)

    def test_a_locked_or_broken_file_says_so_and_never_raises_anything_else(self):
        self.assertEqual(self.refused(base.an_old_office_file("EncryptedPackage", "EncryptionInfo")), shared.LOCKED)
        for whole in (base.an_office_file(), base.an_old_office_file("WordDocument", *map(str, range(20)))):
            for cut in range(8, len(whole), 97):
                try:
                    shared.identify(whole[:cut], PROFILE)
                except Refused:
                    pass
        # A directory that points at itself is a refusal, not a loop.
        looped = bytearray(base.an_old_office_file("WordDocument", *map(str, range(9))))
        looped[512 + 4 * 2: 512 + 4 * 3] = struct.pack("<I", 1)
        self.assertEqual(self.refused(bytes(looped)), shared.DAMAGED)

    def test_the_name_it_is_saved_under(self):
        cases = {
            ("Exam timetable.pdf", "pdf"): "Exam timetable.pdf",
            ("timetable.pdf.html", "pdf"): "timetable.pdf.pdf",
            ("../../etc/passwd", "docx"): "passwd.docx",
            ("C:\\Users\\me\\list.xls", "xlsx"): "list.xlsx",
            ('a"b\r\nSet-Cookie: x.pdf', "pdf"): "a b Set-Cookie x.pdf",
            ("invoice\u202egpj.exe", "png"): "invoice gpj.png",
            ("", "jpg"): "File.jpg", ("...", "jpg"): "File.jpg",
            ("x" * 300 + ".pdf", "pdf"): "x" * 110 + ".pdf",
        }
        for (given, kind), wanted in cases.items():
            with self.subTest(given=given):
                self.assertEqual(uploads.safe_name(given, kind), wanted)


class UploadingTests(base.FileShareSetUp):
    def stored(self, school=None):
        with connected_to(school or self.stmarys):
            return StoredFile.objects.filter(kind=Kind.SHARED_FILE).count()

    def test_html_named_pdf_is_refused_at_both_schools(self):
        for school, user in ((self.stmarys, self.teacher), (self.grace, self.their_teacher)):
            answer = self.upload(user, base.HTML, school=school)
            self.assertEqual((answer.status_code, answer.json()["detail"]), (422, shared.NOT_ALLOWED))
            self.assertEqual(self.stored(school), 0)

    def test_a_21_mb_file_is_refused_before_any_of_it_is_read(self):
        big = base.a_pdf().ljust(21 * MB, b"\x00")
        with base.mock.patch("django.core.handlers.wsgi.WSGIRequest.read", side_effect=AssertionError("read")):
            answer = self.upload(self.teacher, big)
        self.assertEqual((answer.status_code, answer.json()["detail"]), (413, uploads.TOO_BIG))
        self.assertEqual(self.upload(self.their_teacher, big, school=self.grace).status_code, 413)
        self.assertEqual((self.stored(), self.stored(self.grace)), (0, 0))

    def test_a_file_of_just_20_mb_is_taken(self):
        padded = base.an_office_file(extra=[("word/media/scan.bin", b"")])
        # Stored, not compressed, so the file is as big as what is in it.
        import zipfile

        out = io.BytesIO(padded)
        with zipfile.ZipFile(out, "a") as made:
            made.writestr("word/media/big.bin", b"\x00" * (20 * MB - len(padded) - 1000))
        self.assertLessEqual(len(out.getvalue()), 20 * MB)
        self.assertGreater(len(out.getvalue()), 19.9 * MB)
        self.uploaded(self.teacher, out.getvalue())
        self.uploaded(self.their_teacher, base.a_pdf(), school=self.grace)

    def test_a_header_that_lies_about_the_size_does_not_get_more_in(self):
        big = base.a_pdf().ljust(21 * MB, b"\x00")
        request = base.mock.Mock(META={"CONTENT_LENGTH": "1000"}, read=io.BytesIO(big).read)
        for school, user in ((self.stmarys, self.teacher), (self.grace, self.their_teacher)):
            with connected_to(school), self.assertRaises(uploads.UploadTooBig):
                uploads.receive(request, user)
            request.read = io.BytesIO(big).read
        self.assertEqual(self.upload(self.teacher, b"").status_code, 422)
        self.assertEqual(self.stored(), 0)

    def test_a_school_over_its_quota_cannot_upload_and_another_still_can(self):
        School.objects.filter(pk=self.stmarys.pk).update(storage_quota_bytes=100)
        for user in (self.principal, self.teacher):
            answer = self.upload(user)
            self.assertEqual(answer.status_code, 422, answer.content)
            self.assertIn("of storage", answer.json()["detail"])
        self.assertEqual(self.stored(), 0)
        self.uploaded(self.their_teacher, school=self.grace)

        # And it is counted: what is kept is what fills it.
        School.objects.filter(pk=self.stmarys.pk).update(storage_quota_bytes=len(base.a_pdf()) + 200)
        self.uploaded(self.teacher)
        self.assertEqual(self.upload(self.teacher).status_code, 422)

    def test_the_principal_alone_is_shown_the_space_used_of_2_gb(self):
        self.uploaded(self.teacher, base.an_office_file(extra=[("word/media/x.bin", base.os.urandom(3 * MB))]))
        shown = self.ask("get", "", self.principal).json()["storage"]
        self.assertEqual(shown["quota_bytes"], 2 * 1024 * MB)
        self.assertIn("Your school has used 3 MB of its 2.0 GB of storage.", shown["sentence"])
        theirs = self.ask("get", "", self.their_principal, school=self.grace).json()["storage"]
        self.assertEqual(theirs["used_bytes"], 0)
        for user in (self.teacher, self.admin, self.vice, self.ada_mother):
            self.assertIsNone(self.ask("get", "", user).json()["storage"])

    def test_an_upload_is_its_senders_alone_until_it_is_shared(self):
        key = self.uploaded(self.teacher)
        for user, school in ((self.principal, None), (self.ada_mother, None), (self.their_teacher, self.grace)):
            for method in ("get", "delete"):
                self.assertEqual(self.ask(method, f"uploads/{key}/", user, school=school).status_code, 404)
            self.assertEqual(self.open(user, f"/api/shared/files/{key}/", school=school).status_code, 404)
        self.assertEqual(self.open(self.teacher, f"/api/shared/files/{key}/").status_code, 404)
        self.assertEqual(self.ask("get", f"uploads/{key}/", self.teacher).json()["state"], "ready")

        self.shared(self.teacher, keys=[key], classes=[self.jss2a])
        self.assertEqual(self.ask("delete", f"uploads/{key}/", self.teacher).status_code, 404, "a sent file stays")
        self.assertEqual(self.stored(), 1)
        spare = self.uploaded(self.teacher)
        self.assertEqual(self.ask("delete", f"uploads/{spare}/", self.teacher).status_code, 204)
        self.assertEqual(self.stored(), 1)

    def test_ten_may_wait_and_no_more(self):
        with base.mock.patch.object(uploads.DESK, "max_waiting", 2):
            keys = [self.uploaded(self.teacher) for _ in range(2)]
            self.assertEqual(self.upload(self.teacher).json()["detail"], uploads.TOO_MANY)
            self.uploaded(self.other_teacher)
            self.uploaded(self.their_teacher, school=self.grace)
            self.shared(self.teacher, keys=keys)
            self.uploaded(self.teacher)

    def test_a_photo_is_kept_without_where_it_was_taken(self):
        from PIL import Image

        exif = Image.Exif()
        exif[0x010F] = "SecretPhone"
        key = self.uploaded(self.teacher, base.a_picture(size=(3000, 1000), exif=exif))
        with connected_to(self.stmarys):
            kept = service.read(service.find(key), "picture.jpg")
        self.assertNotIn(b"SecretPhone", kept)
        with Image.open(io.BytesIO(kept)) as picture:
            self.assertEqual(picture.size, (2400, 800))
        self.uploaded(self.their_teacher, base.a_picture("PNG"), school=self.grace)

    def test_a_pdf_that_cannot_be_checked_is_refused_and_one_with_a_script_loses_it(self):
        import pikepdf

        def pdf(encryption=False, script=False):
            out = io.BytesIO()
            made = pikepdf.new()
            made.add_blank_page()
            if script:
                made.Root.OpenAction = made.make_indirect(
                    pikepdf.Dictionary(S=pikepdf.Name.JavaScript, JS=pikepdf.String("app.alert(1)"))
                )
            made.save(out, encryption=encryption)
            return out.getvalue()

        locked = self.upload(self.teacher, pdf(encryption=pikepdf.Encryption(owner="a", user="b"))).json()
        self.assertEqual(locked["state"], "refused")
        self.assertIn("has a password", locked["problem"])
        self.assertEqual(self.send(self.teacher, keys=[locked["key"]]).status_code, 422)
        with base.mock.patch.object(shared, "SHARED_PDF_MAX_PAGES", 2):
            long = self.upload(self.their_teacher, base.a_pdf(pages=3), school=self.grace).json()
        self.assertIn("at most 2 pages", long["problem"])

        key = self.uploaded(self.teacher, pdf(script=True))
        with connected_to(self.stmarys):
            with pikepdf.open(io.BytesIO(service.read(service.find(key), "document.pdf"))) as kept:
                self.assertNotIn("/OpenAction", kept.Root)

    def test_a_put_without_the_csrf_token_is_refused(self):
        from django.test import Client

        strict = Client(enforce_csrf_checks=True)
        for user, host in ((self.teacher, base.HOST), (self.their_teacher, base.THEIR_HOST)):
            strict.force_login(user)
            answer = strict.generic("PUT", "/api/shared/uploads/", base.a_pdf(), HTTP_HOST=host)
            self.assertEqual(answer.status_code, 403)
            token = strict.get("/api/csrf/", HTTP_HOST=host).json()["csrf_token"]
            answer = strict.generic("PUT", "/api/shared/uploads/", base.a_pdf(), HTTP_HOST=host, HTTP_X_CSRFTOKEN=token)
            self.assertEqual(answer.status_code, 201, answer.content)


class RetentionTests(base.FileShareSetUp):
    def sweep(self, school, after):
        with connected_to(school):
            return retention.sweep(base.timezone.now() + after)

    def test_a_withdrawn_shares_files_go_after_30_days_and_its_history_stays(self):
        share, (url,) = self.shared(self.teacher, classes=[self.jss2a])
        _, (kept,) = self.shared(self.teacher, classes=[self.jss2a], title="Still out")
        _, (theirs,) = self.shared(self.their_teacher, school=self.grace, classes=[self.their_class])
        self.open(self.ada_mother, url)
        self.ask("post", f"sent/{share}/withdraw/", self.teacher, {})
        path = base.storage.path_of("st_marys", url.split("/")[-2], "document.pdf")

        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.sweep(self.stmarys, timedelta(days=29))["shares_withdrawn"], 0)
        self.assertTrue(path.exists())
        with self.captureOnCommitCallbacks(execute=True):
            for school, gone in ((self.stmarys, 1), (self.grace, 0)):
                self.assertEqual(self.sweep(school, timedelta(days=30, minutes=1))["shares_withdrawn"], gone)
        self.assertFalse(path.exists())

        with connected_to(self.stmarys):
            self.assertEqual((Share.objects.count(), ShareFile.objects.count()), (2, 2))
        seen = self.ask("get", f"sent/{share}/", self.teacher).json()
        self.assertEqual((seen["opened"], seen["withdrawn"], len(seen["files"])), (1, True, 1))
        self.assertEqual(self.open(self.ada_mother, kept).status_code, 200)
        self.assertEqual(self.open(self.their_parent, theirs, school=self.grace).status_code, 200)

    def test_an_upload_nobody_sent_goes_after_a_day_and_a_sent_one_never_does(self):
        _, (url,) = self.shared(self.teacher, classes=[self.jss2a])
        self.uploaded(self.teacher)
        self.uploaded(self.their_teacher, school=self.grace)
        self.assertEqual(self.sweep(self.stmarys, timedelta(hours=23))["shares_unsent"], 0)
        self.assertEqual(self.sweep(self.stmarys, timedelta(days=400)), {"shares_withdrawn": 0, "shares_unsent": 1})
        with connected_to(self.grace):
            self.assertEqual(service.kept(Kind.SHARED_FILE).count(), 1, "one school's sweep is its own")
        self.assertEqual(self.open(self.ada_mother, url).status_code, 200)

    def test_the_hourly_check_does_it_for_every_school(self):
        self.uploaded(self.teacher)
        self.uploaded(self.their_teacher, school=self.grace)
        for school in (self.stmarys, self.grace):
            with connected_to(school):
                StoredFile.objects.update(created_at=base.timezone.now() - timedelta(days=2))
        out = io.StringIO()
        with base.mock.patch.object(base.storage, "disk_usage", return_value=(1, 100)):
            call_command("check_storage", stdout=out)
        self.assertIn("0 withdrawn and 2 never sent", out.getvalue())
