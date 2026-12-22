"""Changing the pictures of questions already in the bank (`docs/cbt-practice.md`).

- **On the question's page**: Replace picture and Remove picture under each one, with the
  import's own checks; a replaced picture keeps its description, a removed one takes its
  description with it, and an option left with no words and no picture is refused.
- **By an import that updates**: each row matched by subject and exact current stem; only
  the columns filled in change; an unmatched or doubly matched row keeps Update off; all or
  none; and undo puts the old pictures and descriptions back. Its words are
  `test_update_questions.py`.
- **Staff superusers only.**
"""

import csv
import io
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection

from accounts.models import User
from files.models import StoredFile
from practice import importing, pictures
from practice.models import PracticeQuestion, QuestionImport, StagedImport
from practice.tests.fixtures import PORTAL, SITE, question

# The modules, not the classes: a class in this module's namespace is collected here too.
from . import test_admin as admin_tests
from . import test_import_staging as staging_tests
from . import test_pictures as picture_tests

LIST = admin_tests.LIST
IMPORT = admin_tests.IMPORT
STATE = admin_tests.STATE
CONFIRM = admin_tests.CONFIRM
MODE = IMPORT + "mode/"
FIELDS = ("stem_image", "option_a_image", "option_b_image", "option_c_image", "option_d_image")

png = picture_tests.png
zipped = picture_tests.zipped

OLD = png()
NEW = png(colour=(40, 200, 40))
OTHER = png(colour=(40, 40, 200))


def upload(data, name="new.png"):
    return SimpleUploadedFile(name, data)


def sheet(columns, *rows):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(columns)
    writer.writerows(rows)
    return out.getvalue().encode()


def undo_path(pk):
    return IMPORT + f"history/{pk}/undo/"


class ChangeSetUp(staging_tests.StagingSetUp):
    def picture(self, data=OLD):
        key = pictures.store(pictures.Picture(name="old.png", data=data), by=self.boss)
        connection.set_schema_to_public()
        return key

    def pictured(self, stem="Which part of the cell is shown?", **more):
        """A draft with a stem picture, and option B a picture with no words."""
        fields = {
            "stem": stem, "status": "draft",
            "stem_image": self.picture(), "stem_image_alt": "A labelled cell",
            "option_b": "", "option_b_image": self.picture(OTHER), "option_b_image_alt": "The membrane",
        }
        fields.update(more)
        return question(**fields)

    def values(self, q):
        """What a question holds, everything but the day it was last saved."""
        row = PracticeQuestion.objects.values().get(pk=q.pk)
        row.pop("updated_at")
        return row

    def kept_keys(self):
        return set(StoredFile.objects.values_list("key", flat=True))


class ChangePageSetUp(ChangeSetUp):
    def path(self, q):
        return f"{LIST}{q.pk}/change/"

    def data(self, q, **changes):
        """The change form as the page posts it, with nothing altered but `changes`."""
        data = {
            name: getattr(q, name) or ""
            for name in (
                "subject", "topic", "stem", "option_a", "option_b", "option_c", "option_d", "answer", "explanation",
                "reviewer", "reviewed_on", "status", *(f"{f}_alt" for f in FIELDS),
            )
        }
        data.update(changes)
        return data

    def save(self, q, **changes):
        response = self.post(self.path(q), self.data(q, **changes))
        connection.set_schema_to_public()
        return response

    def refused(self, q, message, **changes):
        before, kept = self.values(q), self.kept_keys()
        response = self.save(q, **changes)
        self.assertContains(response, message)
        self.assertEqual(self.values(q), before, "nothing saved")
        self.assertEqual(self.kept_keys(), kept, "no picture kept or removed")
        return response


class TheChangePageTests(ChangePageSetUp):
    def test_each_picture_is_shown_with_replace_and_remove_under_it(self):
        q = self.pictured()
        response = self.get(self.path(q))
        page = response.content.decode()
        self.assertIn('enctype="multipart/form-data"', page)
        for name in FIELDS:
            self.assertIn(f'name="{name}_upload"', page)
            self.assertEqual(f'name="{name}_remove"' in page, bool(getattr(q, name)), f"{name}: nothing to remove")
        preview = page.index(f"/picture/{q.stem_image}/")
        self.assertLess(preview, page.index('name="stem_image_upload"'))
        self.assertLess(page.index('name="stem_image_upload"'), page.index('name="stem_image_remove"'))
        self.assertLess(page.index('name="stem_image_remove"'), page.index('name="stem_image_alt"'))
        self.assertIn('accept=".png,.jpg,.jpeg,.webp,.svg,', page)
        self.assertRegex(page, r'<script type="module" src="/static/practice-change/app\.[^"]*js">')
        self.assertNotIn('name="stem_image_upload"', self.get(f"{LIST}add/").content.decode())

    def test_replace_keeps_the_description_which_stays_editable_and_drops_the_old_picture(self):
        q = self.pictured()
        old, other = q.stem_image, q.option_b_image
        response = self.save(q, stem_image_upload=upload(NEW))
        self.assertEqual(response.status_code, 302, response.content)
        q.refresh_from_db()
        self.assertNotEqual(q.stem_image, old)
        self.assertEqual((q.stem_image_alt, q.option_b_image), ("A labelled cell", other))
        self.assertEqual(self.kept_keys(), {q.stem_image, other})
        response = self.save(q, stem_image_upload=upload(OTHER), stem_image_alt="A cell, drawn again")
        self.assertEqual(response.status_code, 302)
        q.refresh_from_db()
        self.assertEqual(q.stem_image_alt, "A cell, drawn again")

    def test_a_picture_another_question_names_is_not_removed_with_the_replaced_one(self):
        q = self.pictured()
        sharing = question(n=2, stem_image=q.stem_image, stem_image_alt="The same cell")
        self.save(q, stem_image_upload=upload(NEW))
        self.assertIn(sharing.stem_image, self.kept_keys())

    def test_an_svg_is_drawn_as_a_png_as_an_import_draws_it(self):
        q = self.pictured()
        with mock.patch.object(pictures, "store", wraps=pictures.store) as store:
            response = self.save(q, stem_image_upload=upload(picture_tests.SCRIPTED_SVG, "cell.svg"))
        self.assertEqual(response.status_code, 302, response.content)
        sent = store.call_args.args[0].data
        self.assertEqual(sent[:8], b"\x89PNG\r\n\x1a\n")

    def test_a_replacement_passes_the_imports_checks_or_nothing_is_saved(self):
        q = self.pictured()
        for name, data, words in (
            ("notes.txt", b"hello", "notes.txt is not a PNG, JPG, WebP or SVG picture."),
            ("fake.png", b"hello", "fake.png is not a PNG, JPG, WebP or SVG picture."),
            ("big.png", picture_tests.noise(), "a picture may be at most 500 KB."),
            ("a..png", NEW, "a..png has &quot;..&quot; in its name."),
            ("drawing.png", b'<svg xmlns="http://www.w3.org/2000/svg"/>', "Name it .svg."),
        ):
            with self.subTest(name=name):
                response = self.refused(q, words, stem_image_upload=upload(data, name), topic="Changed")
                self.assertContains(response, "Choose the new picture again before you save.")
                self.assertContains(response, f"/picture/{q.stem_image}/")

    def test_a_picture_needs_a_description_of_at_most_200_characters(self):
        q = self.pictured()
        blank = "Describe the picture for a candidate who cannot see it."
        self.refused(q, blank, stem_image_upload=upload(NEW), stem_image_alt="")
        self.refused(q, "at most 200 characters (it has 201)", stem_image_upload=upload(NEW), stem_image_alt="A" * 201)
        response = self.refused(q, blank, option_c_image_upload=upload(NEW))
        self.assertNotContains(response, "/picture//")
        self.assertEqual(self.save(q, option_c_image_upload=upload(NEW), option_c_image_alt="A nucleus").status_code, 302)
        q.refresh_from_db()
        self.assertEqual((bool(q.option_c_image), q.option_c_image_alt), (True, "A nucleus"))

    def test_remove_clears_the_picture_and_its_description(self):
        q = self.pictured()
        old, other = q.stem_image, q.option_b_image
        response = self.save(q, stem_image_remove="on")
        self.assertEqual(response.status_code, 302, response.content)
        q.refresh_from_db()
        self.assertEqual((q.stem_image, q.stem_image_alt), ("", ""))
        self.assertEqual(self.kept_keys(), {other})
        self.assertNotIn(old, self.kept_keys())

    def test_an_option_left_with_no_words_and_no_picture_is_refused(self):
        q = self.pictured()
        response = self.refused(q, "Option B needs words, a picture, or both.", option_b_image_remove="on")
        self.assertContains(response, f"/picture/{q.option_b_image}/", msg_prefix="the preview still shows it")
        self.assertEqual(self.save(q, option_b_image_remove="on", option_b="ribosome").status_code, 302)
        q.refresh_from_db()
        self.assertEqual((q.option_b, q.option_b_image, q.option_b_image_alt), ("ribosome", "", ""))

    def test_a_new_picture_and_remove_together_are_refused(self):
        q = self.pictured()
        self.refused(q, "Choose a new picture or tick Remove picture, not both.",
                     stem_image_upload=upload(NEW), stem_image_remove="on")

    def test_two_options_with_the_same_words_and_the_same_new_picture_are_refused(self):
        q = self.pictured()
        self.refused(q, "The four options must all be different.", option_a="x", option_c="x",
                     option_a_image_upload=upload(NEW), option_a_image_alt="one",
                     option_c_image_upload=upload(NEW), option_c_image_alt="two")

    def test_a_picture_that_cannot_be_kept_saves_nothing(self):
        q = self.pictured()
        before, kept = self.values(q), self.kept_keys()
        real, calls = pictures.store, []

        def store(picture, *, by):
            calls.append(picture)
            if len(calls) == 2:
                raise ValueError("new.png: the disk is full")
            return real(picture, by=by)

        with mock.patch.object(pictures, "store", store):
            response = self.post(self.path(q), self.data(
                q, topic="Changed", stem_image_upload=upload(NEW), option_b_image_upload=upload(OLD),
            ), follow=True)
        connection.set_schema_to_public()
        self.assertContains(response, "Nothing was saved. A picture could not be kept: new.png: the disk is full")
        self.assertEqual((self.values(q), self.kept_keys()), (before, kept))

    def test_only_a_staff_superuser_may_change_a_picture(self):
        q = self.pictured()
        before = self.values(q)
        school_user = User.objects.create_user("plain", "a-long-password-2")
        for who, codes in ((self.staff, (403,)), (school_user, (302, 403))):
            self.client.force_login(who)
            with self.subTest(who=who.username):
                if who == self.staff:
                    self.assertEqual(self.get(self.path(q)).status_code, 403)
                answer = self.save(q, stem_image_upload=upload(NEW), option_b="x", option_b_image_remove="on")
                self.assertIn(answer.status_code, codes)
                self.assertEqual(self.values(q), before)


class UpdateSetUp(ChangeSetUp):
    def choose(self, mode="update"):
        return self.post_json(MODE, {"mode": mode})

    def offer(self, text, files=None):
        """Choose update, send the CSV and a zip of `files`, and give the check."""
        self.post(staging_tests.CLEAR, {})
        self.choose()
        if files is not None:
            self.stage("pictures.zip", zipped(files))
        self.stage("pictures.csv", text)
        report = self.report()
        connection.set_schema_to_public()
        return report

    def update(self, text, files=None):
        report = self.offer(text, files)
        self.assertTrue(report["ready"], self.texts(report))
        response = self.confirm(report["version"])
        self.assertEqual(response.status_code, 200, response.content)
        return QuestionImport.objects.get(pk=response.json()["imported"]["id"])

    def undo(self, record):
        response = self.post(undo_path(record.pk), {})
        connection.set_schema_to_public()
        return response

    def listed(self, record):
        (entry,) = [h for h in self.get(STATE).json()["history"] if h["id"] == record.pk]
        connection.set_schema_to_public()
        return entry

    def stem_update(self, q, name="new.png", data=NEW, alt=None):
        columns, cells = ["subject", "current_stem", "stem_image"], ["biology", q.stem, name]
        if alt is not None:
            columns.append("stem_image_alt")
            cells.append(alt)
        return self.update(sheet(columns, cells), {name: data})


class MatchingTests(UpdateSetUp):
    def test_the_choice_defaults_to_adding_and_is_kept_with_the_files(self):
        self.assertEqual(self.get(STATE).json()["mode"], "add")
        page = self.get(IMPORT).content.decode()
        self.assertIn("Add new questions", page)
        self.assertIn("Update questions already in the bank", page)
        self.assertEqual(self.choose("add").json()["mode"], "add")
        self.assertFalse(StagedImport.objects.exists(), "the default needs nothing kept")
        self.assertEqual(self.choose().json()["mode"], "update")
        self.assertEqual(self.get(STATE).json()["mode"], "update")
        self.assertEqual(self.choose("delete").status_code, 400)

    def test_changing_the_choice_checks_the_files_again_and_the_old_check_cannot_be_confirmed(self):
        q = self.pictured()
        report = self.offer(sheet(["subject", "current_stem", "stem_image"], ["biology", q.stem, "new.png"]), {"new.png": NEW})
        added = self.choose("add").json()["report"]
        self.assertEqual(added["mode"], "add")
        self.assertIn("The header row is missing: topic", self.texts(added))
        self.assertEqual(self.confirm(report["version"]).status_code, 409)

    def test_a_row_is_matched_by_subject_and_exact_stem_but_for_the_spaces_around_it(self):
        q = self.pictured()
        elsewhere = self.pictured(subject="chemistry")
        before = self.values(elsewhere)
        report = self.offer(
            sheet(["subject", "current_stem", "stem_image"], ["Biology", f"  {q.stem}  ", "new.png"]), {"new.png": NEW},
        )
        self.assertEqual([(u["row"], u["id"]) for u in report["updates"]], [(2, q.pk)], self.texts(report))
        self.assertEqual(self.confirm(report["version"]).status_code, 200)
        self.assertEqual(self.values(elsewhere), before)
        report = self.offer(sheet(["subject", "current_stem", "stem_image"], ["biology", q.stem.upper(), "new.png"]),
                            {"new.png": NEW})
        self.assertIn("Row 2, current_stem: matches no question in Biology", self.texts(report))

    def test_unmatched_and_doubly_matched_rows_are_listed_by_row_and_update_stays_off(self):
        q = self.pictured()
        self.pictured(stem="Asked twice?")
        self.pictured(stem="Asked twice?")
        before = list(PracticeQuestion.objects.order_by("pk").values())
        kept = self.kept_keys()
        report = self.offer(sheet(
            ["subject", "current_stem", "stem_image"],
            ["biology", q.stem, "new.png"],
            ["biology", "Never asked?", "new.png"],
            ["biology", "Asked twice?", "new.png"],
            ["physics", q.stem, "new.png"],
            ["biology", q.stem, "new.png"],
            ["Knitting", q.stem, "new.png"],
        ), {"new.png": NEW})
        texts = self.texts(report)
        for line in (
            "Row 3, current_stem: matches no question in Biology",
            "Row 4, current_stem: matches 2 questions in Biology",
            "Row 5, current_stem: matches no question in Physics",
            "Row 6, current_stem: is the same question as row 2",
            "Row 7, subject: 'Knitting' is not one of the practice subjects",
        ):
            self.assertIn(line, texts)
        self.assertFalse(report["ready"])
        self.assertEqual(self.confirm(report["version"]).status_code, 422)
        self.assertEqual(list(PracticeQuestion.objects.order_by("pk").values()), before)
        self.assertEqual(self.kept_keys(), kept)
        self.assertFalse(QuestionImport.objects.exists())

    def test_the_header_needs_subject_current_stem_and_a_column_to_change(self):
        for columns, words in (
            (["current_stem", "stem_image"], "The header row is missing: subject."),
            (["subject", "stem", "stem_image"], "The header row is missing: current_stem."),
            (["subject", "current_stem", "reviewer"], "The header row names no column to change."),
        ):
            with self.subTest(columns=columns):
                report = self.offer(sheet(columns, ["x"] * len(columns)))
                self.assertIn(words, self.texts(report))
                self.assertFalse(report["ready"])

    def test_the_pictures_are_checked_as_an_add_checks_them(self):
        q = self.pictured()
        report = self.offer(sheet(
            ["subject", "current_stem", "stem_image", "stem_image_alt", "option_a_image", "option_c_image",
             "option_c_image_alt", "option_d_image_alt"],
            ["biology", q.stem, "missing.png", "A" * 201, "new.png", "bad.png", "A clear space", "No picture here"],
        ), {"new.png": NEW, "bad.png": b"not a picture"})
        texts = self.texts(report)
        for line in (
            "Row 2, stem_image: 'missing.png' is not in the zip",
            "Row 2, option_c_image: 'bad.png' is not a PNG, JPG, WebP or SVG picture",
            "Row 2, option_a_image_alt: is blank: describe the picture",
            "Row 2, option_d_image_alt: is filled but the question has no picture there",
        ):
            self.assertIn(line, texts)
        self.assertFalse(report["ready"])
        report = self.offer(sheet(["subject", "current_stem", "stem_image_alt"], ["biology", q.stem, "A" * 201]))
        self.assertIn("Row 2, stem_image_alt: 201 characters, the limit is 200", self.texts(report))

    def test_an_option_with_a_new_picture_must_still_differ_from_the_others(self):
        q = self.pictured()
        report = self.offer(sheet(
            ["subject", "current_stem", "option_a_image", "option_a_image_alt", "option_c_image", "option_c_image_alt"],
            ["biology", q.stem, "new.png", "one", "new.png", "two"],
        ), {"new.png": NEW})
        self.assertTrue(report["ready"], "their words differ")
        PracticeQuestion.objects.filter(pk=q.pk).update(option_a="same", option_c="same")
        report = self.offer(sheet(
            ["subject", "current_stem", "option_a_image", "option_a_image_alt", "option_c_image", "option_c_image_alt"],
            ["biology", q.stem, "new.png", "one", "new.png", "two"],
        ), {"new.png": NEW})
        self.assertIn("The four options must all be different.", self.texts(report))


class UpdatingTests(UpdateSetUp):
    def test_the_preview_shows_each_matched_question_now_and_as_it_will_be(self):
        q = self.pictured()
        rows = [self.pictured(stem=f"Question {n}?") for n in range(importing.PEEK_ROWS + 1)]
        report = self.offer(sheet(
            ["subject", "current_stem", "stem_image", "stem_image_alt"],
            ["biology", q.stem, "new.png", "A new drawing"],
            *(["biology", other.stem, "new.png", ""] for other in rows),
        ), {"new.png": NEW})
        self.assertEqual(len(report["updates"]), len(rows) + 1, "every matched question, not only the first rows")
        (part,) = report["updates"][0]["parts"]
        self.assertEqual(part, {
            "field": "stem_image", "label": "Stem picture", "old": q.stem_image, "old_alt": "A labelled cell",
            "new": "new.png", "new_alt": "A new drawing", "thumb": True,
        })
        self.assertEqual(report["updates"][-1]["parts"][0]["new_alt"], "A labelled cell", "the description is kept")
        self.assertEqual(self.get(f"{LIST}picture/{q.stem_image}/").status_code, 200)
        self.assertEqual(self.get(staging_tests.PICTURE + "?name=NEW.png").content[8:12], b"WEBP")
        q.refresh_from_db()
        self.assertEqual(q.stem_image_alt, "A labelled cell", "a check saves nothing")

    def test_only_the_columns_filled_in_change_and_others_are_ignored(self):
        q = self.pictured(status="live")
        second = self.pictured(stem="Second?")
        before, second_before = self.values(q), self.values(second)
        record = self.update(sheet(
            ["subject", "current_stem", "topic", "reviewer", "status", "stem_image", "stem_image_alt",
             "option_b_image", "option_b_image_alt"],
            ["biology", q.stem, "", "Someone else", "live", "new.png", "", "", "Better words"],
            ["biology", second.stem, second.topic, "Someone else", "retired", "", "A labelled cell", "", ""],
        ), {"new.png": NEW})
        after = self.values(q)
        changed = {name for name in after if after[name] != before[name]}
        self.assertEqual(changed, {"stem_image", "option_b_image_alt"})
        self.assertEqual((after["stem_image_alt"], after["option_b_image_alt"]), ("A labelled cell", "Better words"))
        self.assertEqual(self.values(second), second_before)
        self.assertEqual((record.kind, record.updated, record.skipped, record.pictures, record.created), ("update", 1, 1, 1, 0))

    def test_all_the_questions_and_the_record_are_saved_together_and_listed(self):
        first, second = self.pictured(), self.pictured(stem="Second?")
        old = {first.stem_image, second.stem_image}
        record = self.update(sheet(
            ["subject", "current_stem", "stem_image"], ["biology", first.stem, "new.png"], ["biology", second.stem, "new.png"],
        ), {"new.png": NEW})
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.stem_image, second.stem_image, "one file, kept once")
        self.assertEqual(record.picture_keys, [first.stem_image])
        self.assertLessEqual(old, self.kept_keys(), "the old pictures wait for an undo")
        self.assertEqual((record.by, record.file_names, record.updated), (self.boss, ["pictures.zip", "pictures.csv"], 2))
        self.assertFalse(StagedImport.objects.exists())
        entry = self.listed(record)
        self.assertEqual((entry["kind"], entry["updated"], entry["left"], entry["can_undo"]), ("update", 2, 2, True))
        self.assertEqual(self.get(STATE).json()["mode"], "add", "the next import starts from the default")

    def test_all_or_none(self):
        first, second = self.pictured(), self.pictured(stem="Second?")
        before, kept = [self.values(first), self.values(second)], self.kept_keys()
        report = self.offer(sheet(
            ["subject", "current_stem", "stem_image"], ["biology", first.stem, "new.png"], ["biology", second.stem, "other.png"],
        ), {"new.png": NEW, "other.png": OTHER})
        real, calls = pictures.store, []

        def store(picture, *, by):
            calls.append(picture)
            if len(calls) == 2:
                raise ValueError(f"{picture.name}: the disk is full")
            return real(picture, by=by)

        with mock.patch.object(pictures, "store", store):
            response = self.confirm(report["version"])
        self.assertEqual(response.status_code, 422)
        self.assertIn("Nothing was saved. A picture could not be kept", response.json()["detail"])
        real_save, saved = PracticeQuestion.save, []

        def save(instance, *args, **kwargs):
            saved.append(instance.pk)
            if len(saved) == 2:
                raise IntegrityError("refused")
            return real_save(instance, *args, **kwargs)

        with mock.patch.object(PracticeQuestion, "save", save):
            response = self.confirm(report["version"])
        self.assertEqual(response.status_code, 422)
        self.assertIn("The database refused a row", response.json()["detail"])
        self.assertEqual([self.values(first), self.values(second)], before)
        self.assertEqual(self.kept_keys(), kept)
        self.assertFalse(QuestionImport.objects.exists())
        self.assertEqual(self.confirm(report["version"]).status_code, 200, "and the same files update afterwards")

    def test_a_question_changed_since_the_check_is_not_overwritten(self):
        q = self.pictured()
        report = self.offer(sheet(["subject", "current_stem", "stem_image"], ["biology", q.stem, "new.png"]), {"new.png": NEW})
        PracticeQuestion.objects.filter(pk=q.pk).update(stem_image_alt="Edited meanwhile")
        response = self.confirm(report["version"])
        self.assertEqual(response.status_code, 409)
        self.assertIn("The questions changed after they were checked.", response.json()["detail"])
        self.assertFalse(QuestionImport.objects.exists())
        self.assertEqual(self.confirm(self.report(fresh=True)["version"]).status_code, 200)


class UndoingAnUpdateTests(UpdateSetUp):
    def test_undo_puts_the_old_pictures_and_descriptions_back(self):
        q = self.pictured(status="live", first_served_on="2026-12-01")
        before, kept = self.values(q), self.kept_keys()
        record = self.update(sheet(
            ["subject", "current_stem", "stem_image", "stem_image_alt", "option_b_image", "option_c_image", "option_c_image_alt"],
            ["biology", q.stem, "new.png", "Drawn again", "new.png", "new.png", "A nucleus"],
        ), {"new.png": NEW})
        self.assertNotEqual(self.values(q), before)
        response = self.undo(record)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["undone"], {"id": record.pk, "kind": "update", "removed": 1})
        self.assertEqual(self.values(q), before)
        self.assertEqual(self.kept_keys(), kept, "the pictures the update brought are gone")
        record.refresh_from_db()
        self.assertEqual((record.undone_by, record.removed), (self.boss, 1))
        self.assertIn("1 question(s) put back as they were", self.listed(record)["why_not"])
        self.assertEqual(self.undo(record).status_code, 409, "once only")

    def test_two_updates_are_undone_newest_first(self):
        q = self.pictured()
        original = q.stem_image
        first = self.stem_update(q)
        second = self.stem_update(q, name="other.png", data=OTHER)
        self.assertFalse(self.listed(first)["can_undo"])
        response = self.undo(first)
        self.assertEqual(response.status_code, 409)
        self.assertIn("were changed again since. Undo the later update first", response.json()["detail"])
        self.assertEqual(self.undo(second).status_code, 200)
        self.assertEqual(self.undo(first).status_code, 200)
        q.refresh_from_db()
        self.assertEqual(q.stem_image, original)

    def test_a_change_made_by_hand_since_is_not_overwritten(self):
        q = self.pictured()
        record = self.stem_update(q)
        PracticeQuestion.objects.filter(pk=q.pk).update(stem_image_alt="Corrected", stem_image="", option_a="x")
        self.assertEqual(self.undo(record).status_code, 409)
        q.refresh_from_db()
        self.assertEqual(q.stem_image, "")

    def test_undo_is_refused_if_it_would_leave_an_option_empty(self):
        q = question(status="draft")
        record = self.update(sheet(
            ["subject", "current_stem", "option_a_image", "option_a_image_alt"], ["biology", q.stem, "new.png", "A nucleus"],
        ), {"new.png": NEW})
        PracticeQuestion.objects.filter(pk=q.pk).update(option_a="")
        response = self.undo(record)
        self.assertEqual(response.status_code, 409)
        self.assertIn("Option A needs words, a picture, or both.", response.json()["detail"])

    def test_the_pictures_an_update_replaced_are_kept_until_it_can_no_longer_be_undone(self):
        q = self.pictured()
        original = q.stem_image
        record = self.stem_update(q)
        q.refresh_from_db()
        self.assertIn(original, self.kept_keys())
        self.post(f"{LIST}{q.pk}/delete/", {"post": "yes"})
        connection.set_schema_to_public()
        entry = self.listed(record)
        self.assertEqual((entry["can_undo"], entry["why_not"]), (False, "None of its questions is in the bank any more."))

    def test_undoing_the_import_that_added_a_question_takes_a_replaced_picture_with_it(self):
        self.stage("pictures.zip", zipped(picture_tests.GOOD_ZIP))
        self.stage("questions.csv", staging_tests.two_questions())
        added = QuestionImport.objects.get(pk=self.confirm().json()["imported"]["id"])
        q = PracticeQuestion.objects.get(status="draft")
        other = PracticeQuestion.objects.get(status="live")
        PracticeQuestion.objects.filter(pk=other.pk).update(stem_image="", stem_image_alt="")
        self.stem_update(q)
        self.assertEqual(self.undo(added).status_code, 200)
        self.assertEqual(self.kept_keys(), set())


class StaffSuperusersOnlyTests(UpdateSetUp):
    def test_nobody_else_chooses_the_update_or_runs_or_undoes_it(self):
        q = self.pictured()
        record = self.stem_update(q)
        for who in (self.staff, User.objects.create_user("plain", "a-long-password-2")):
            self.client.force_login(who)
            for path, body in ((MODE, {"mode": "update"}), (CONFIRM, {"version": 1}), (undo_path(record.pk), {})):
                with self.subTest(who=who.username, path=path):
                    self.assertEqual(self.post_json(path, body).status_code, 403)
        self.assertFalse(StagedImport.objects.exists())
        self.assertIsNone(QuestionImport.objects.get().undone_at)
        self.client.logout()
        self.assertEqual(self.post_json(MODE, {"mode": "update"}).status_code, 403)
        self.assertEqual(self.client.post(MODE, {}, HTTP_HOST=SITE).status_code, 404)
        self.assertEqual(self.client.get(f"{LIST}{q.pk}/change/", HTTP_HOST=PORTAL).status_code, 302)
