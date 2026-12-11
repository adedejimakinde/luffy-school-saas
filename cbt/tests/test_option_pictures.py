"""Pictures in options: `docs/cbt.md`, "Pictures in options".

Two schools on their own hosts (`results.tests.fixtures.ChainSetUp`), whose first class,
term, subject, question, test and student share ids, and here whose questions carry
option pictures at both. The claims, each with a control in `docs/cbt.md` ("Built",
pictures in options):

- **An option has words, a picture, or both, and a picture is described**: the service
  says so in a sentence, and the database refuses either all the same, in the bank and
  in a test's copy.
- **One question's pictures come to at most `MAX_QUESTION_PICTURE_BYTES`**, the
  question's and its options' together: refused in one sentence when it is saved, and
  again when a test copies it in.
- **Editing an option's picture is an edit**: a new version, and a test already set keeps
  the picture it was set with.
- **A test freezes its options' pictures** with the rest of its copy; an item without
  any keeps the shape every old paper has (`[]`), and the migration rewrote no row.
- **A picture travels with its option** through every shuffle, to the sitting page and
  the preview alike, and an option without one is sent exactly as before.
- **An option's picture answers to the question picture's rules exactly**: the staff who
  read the bank or the test, a student during their own open attempt, never the
  administrator, never another school (with the same ids, and with a key from there).
- **Marking does not change**: a test with option pictures marks, sends to CA and
  releases exactly as one without.
"""

import json
from io import BytesIO
from unittest import mock

from django.db import connection, transaction
from django.test import Client

from cbt import banks, paper, sitting
from cbt.models import Question, QuestionOption, Test, TestItem
# The modules, not the classes: a class in this module's namespace is collected here too.
from cbt.tests import test_banks_and_tests, test_marking, test_sitting
from results.tests.fixtures import HOST, THEIR_HOST
from schools.tests.tenants import connected_to

BASE = test_banks_and_tests.BASE


def picture_file(colour=(200, 30, 30), name="option.png"):
    from PIL import Image

    out = BytesIO()
    Image.new("RGB", (60, 40), colour).save(out, "PNG")
    out.seek(0)
    out.name = name
    return out


class OptionPicturesSetUp(test_marking.MarkingSetUp):
    """`MarkingSetUp`'s First CA test, its questions written with option pictures.

    Each question's B has a picture beside its words and its C is a picture alone; A,
    the key, has words alone, and D both. So every option that `MarkingSetUp.CHOICES`
    chooses has the same original index it always had.
    """

    def upload(self, who=None, host=HOST, subject_id=None, colour=(200, 30, 30)):
        subject_id = subject_id or self.maths_id
        response = self.as_(who or self.teacher).post(
            f"{BASE}banks/{subject_id}/1/pictures/", {"picture": picture_file(colour)}, HTTP_HOST=host
        )
        connection.set_schema_to_public()
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["state"], "ready")
        return response.json()["key"]

    def pictured(self, n, keys):
        """Question `n`, its options' pictures as the editor sends them."""
        body = self.question(n)
        body["options"][2] = ""
        body["option_pictures"] = [
            {"image_key": "", "image_alt": ""},
            {"image_key": keys[0], "image_alt": f"A bar chart for question {n}"},
            {"image_key": keys[1], "image_alt": f"A pie chart for question {n}"},
            {"image_key": keys[2], "image_alt": f"A line graph for question {n}"},
        ]
        return body

    def fill(self, who=None, count=6, host=HOST, subject_id=None):
        who = who or self.teacher
        subject_id = subject_id or self.maths_id
        keys = [self.upload(who, host, subject_id, colour) for colour in ((200, 30, 30), (30, 200, 30), (30, 30, 200))]
        if host == HOST:
            self.option_keys = keys
        else:
            self.their_option_keys = keys
        ids = []
        for n in range(1, count + 1):
            response = self.post(who, f"banks/{subject_id}/1/questions/", self.pictured(n, keys), host=host)
            self.assertEqual(response.status_code, 200, response.content)
            ids.append(response.json()["id"])
        return ids

    def item_rows(self, test_id=None, school=None):
        with connected_to(school or self.stmarys):
            return list(TestItem.objects.filter(test_id=test_id or self.test_id).order_by("position"))


# -- the bank ----------------------------------------------------------------------------


class AnOptionHasWordsOrAPictureTests(OptionPicturesSetUp):
    def test_a_question_keeps_its_options_pictures_and_shows_them_to_its_teacher(self):
        with connected_to(self.stmarys):
            question = Question.objects.order_by("id").first()
            options = list(question.options.order_by("position").values_list("text", "image_key", "image_alt"))
        self.assertEqual(options[0], ("2", "", ""))
        self.assertEqual(options[1], ("3", self.option_keys[0], "A bar chart for question 1"))
        self.assertEqual(options[2], ("", self.option_keys[1], "A pie chart for question 1"))
        shown = self.get(self.teacher, f"questions/{question.pk}/").json()
        self.assertEqual([p["picture"] and p["picture"]["key"] for p in shown["option_pictures"]], [None, *self.option_keys])
        self.assertEqual(shown["option_pictures"][2]["picture"]["url"], f"/api/cbt/pictures/{self.option_keys[1]}/full.webp")
        self.assertEqual(shown["option_pictures"][2]["image_alt"], "A pie chart for question 1")
        # The bank's page reads every picture it shows in one query, not one a picture.
        bank = self.get(self.teacher, f"banks/{self.maths_id}/1/").json()
        self.assertEqual(len(bank["questions"]), 6)
        self.assertTrue(all(len(q["option_pictures"]) == 4 for q in bank["questions"]))

    def test_an_option_with_neither_words_nor_a_picture_is_refused_in_a_sentence(self):
        body = self.question(9)
        body["options"][1] = "  "
        refused = self.post(self.teacher, f"banks/{self.maths_id}/1/questions/", body)
        self.assertEqual(refused.status_code, 422)
        self.assertEqual(refused.json()["detail"], "Option B cannot be empty: give it words, a picture, or both.")

    def test_an_options_picture_needs_a_description(self):
        body = self.pictured(9, self.option_keys)
        body["option_pictures"][2]["image_alt"] = " "
        refused = self.post(self.teacher, f"banks/{self.maths_id}/1/questions/", body)
        self.assertEqual(refused.status_code, 422)
        self.assertEqual(refused.json()["detail"], "Describe option C's picture for a student who cannot see it.")

    def test_two_options_the_same_picture_and_words_are_refused_and_differing_ones_are_not(self):
        body = self.pictured(9, self.option_keys)
        body["options"][3] = ""
        body["option_pictures"][3] = {"image_key": self.option_keys[1], "image_alt": "The same pie chart"}
        refused = self.post(self.teacher, f"banks/{self.maths_id}/1/questions/", body)
        self.assertEqual(refused.status_code, 422)
        self.assertIn("Options C and D say the same thing", refused.json()["detail"])
        body["option_pictures"][3] = {"image_key": self.option_keys[2], "image_alt": "A line graph"}
        self.assertEqual(self.post(self.teacher, f"banks/{self.maths_id}/1/questions/", body).status_code, 200)

    def test_the_database_refuses_an_option_with_nothing_or_an_undescribed_picture(self):
        with connected_to(self.stmarys):
            question = Question.objects.order_by("id").first()
            with self.assertRefusedBy("an_option_has_text_or_a_picture"), transaction.atomic():
                QuestionOption.objects.filter(question=question, position=0).update(text="")
            with self.assertRefusedBy("an_option_picture_is_described"), transaction.atomic():
                QuestionOption.objects.filter(question=question, position=1).update(image_alt="")
            # Words alone, a picture alone and both are each an option.
            QuestionOption.objects.filter(question=question, position=3).update(text="")
            QuestionOption.objects.filter(question=question, position=2).update(text="Pie")

    def test_another_schools_picture_cannot_be_named_in_an_option(self):
        theirs = self.upload(self.grace_teacher, THEIR_HOST, self.grace_maths_id)
        body = self.pictured(9, [theirs, *self.option_keys[1:]])
        refused = self.post(self.teacher, f"banks/{self.maths_id}/1/questions/", body)
        self.assertEqual(refused.status_code, 422)
        self.assertEqual(refused.json()["detail"], "That picture is not here. Add it again.")

    def test_editing_an_options_picture_is_a_new_version_and_a_set_test_keeps_the_old_one(self):
        with connected_to(self.stmarys):
            question = Question.objects.order_by("id").first()
        before = [i.option_images for i in self.item_rows() if i.origin_question_id == question.pk]
        replacement = self.upload(colour=(90, 90, 90))
        body = {**self.pictured(1, self.option_keys), "version": question.version}
        body["option_pictures"][1] = {"image_key": replacement, "image_alt": "A new pie chart"}
        edited = self.post(self.teacher, f"questions/{question.pk}/", body)
        self.assertEqual(edited.status_code, 200, edited.content)
        self.assertEqual(edited.json()["version"], question.version + 1)
        self.assertEqual(edited.json()["option_pictures"][1]["picture"]["key"], replacement)
        # Removed: the option keeps its words, and the picture goes.
        body = {**self.question(1), "version": question.version + 1}
        removed = self.post(self.teacher, f"questions/{question.pk}/", body)
        self.assertEqual(removed.status_code, 200, removed.content)
        self.assertEqual(removed.json()["version"], question.version + 2)
        self.assertEqual([p["picture"] for p in removed.json()["option_pictures"]], [None] * 4)
        after = [i.option_images for i in self.item_rows() if i.origin_question_id == question.pk]
        self.assertEqual(after, before)
        if before:
            self.assertEqual(before[0][2]["key"], self.option_keys[1])


class AQuestionsPicturesHaveACapTests(OptionPicturesSetUp):
    def full_bytes(self, key):
        with connected_to(self.stmarys):
            return banks.picture_bytes([key], counting_pending=True)

    def test_a_question_over_the_cap_is_refused_in_one_sentence_when_it_is_saved(self):
        each = self.full_bytes(self.option_keys[0])
        self.assertGreater(each, 0)
        # Three pictures of this size, and a cap two of them fill.
        cap = 2 * (each + 4)
        with mock.patch("cbt.banks.MAX_QUESTION_PICTURE_BYTES", cap):
            refused = self.post(self.teacher, f"banks/{self.maths_id}/1/questions/", self.pictured(9, self.option_keys))
            body = self.pictured(9, self.option_keys)
            body["options"][2] = "Pie"
            body["option_pictures"][2] = {"image_key": "", "image_alt": ""}
            fits = self.post(self.teacher, f"banks/{self.maths_id}/1/questions/", body)
        self.assertEqual(refused.status_code, 422)
        detail = refused.json()["detail"]
        self.assertRegex(detail, r"^The pictures in this question come to [\d,]+ KB, and one question may carry at most [\d,]+ KB, so use smaller ones\.$")
        self.assertEqual(detail.count("."), 1, "one sentence")
        self.assertEqual(fits.status_code, 200, fits.content)

    def test_the_question_picture_counts_with_the_options(self):
        question_picture = self.upload(colour=(1, 2, 3))
        body = {**self.pictured(9, self.option_keys), "image_key": question_picture, "image_alt": "A diagram"}
        total = sum(self.full_bytes(k) for k in (*self.option_keys, question_picture))
        with mock.patch("cbt.banks.MAX_QUESTION_PICTURE_BYTES", total - 1):
            self.assertEqual(self.post(self.teacher, f"banks/{self.maths_id}/1/questions/", body).status_code, 422)
        with mock.patch("cbt.banks.MAX_QUESTION_PICTURE_BYTES", total):
            self.assertEqual(self.post(self.teacher, f"banks/{self.maths_id}/1/questions/", body).status_code, 200)

    def test_sending_a_test_counts_again_and_a_picture_still_being_drawn_counts_as_sent(self):
        test_id = self.set_test(count=6)
        with connected_to(self.stmarys):
            from files.models import StoredFile

            StoredFile.objects.filter(key=self.option_keys[0]).update(state="pending", incoming_bytes=5 * 1024 * 1024)
        refused = self.post(self.teacher, f"tests/{test_id}/submit/")
        self.assertEqual(refused.status_code, 422)
        self.assertRegex(
            refused.json()["detail"],
            r"^The pictures in the question “What is \d \+ \d\?” come to [\d,]+ KB, and one question may carry "
            r"at most 600 KB, so make them smaller in the bank before sending this test\.$",
        )
        with connected_to(self.stmarys):
            self.assertFalse(TestItem.objects.filter(test_id=test_id).exists(), "nothing is copied")
            self.assertEqual(Test.objects.get(pk=test_id).state, "draft")


# -- the paper ---------------------------------------------------------------------------


class ATestFreezesItsOptionsPicturesTests(OptionPicturesSetUp):
    def test_the_copy_carries_each_options_picture_in_the_banks_order(self):
        for item in self.item_rows():
            with self.subTest(item=item.position):
                self.assertEqual(item.options[2], "")
                self.assertEqual(
                    item.option_images,
                    [
                        {"key": "", "alt": ""},
                        {"key": self.option_keys[0], "alt": f"A bar chart for question {item.stem.split()[2]}"},
                        {"key": self.option_keys[1], "alt": f"A pie chart for question {item.stem.split()[2]}"},
                        {"key": self.option_keys[2], "alt": f"A line graph for question {item.stem.split()[2]}"},
                    ],
                )

    def test_a_question_without_option_pictures_is_copied_as_every_old_paper_is(self):
        ids = test_banks_and_tests.BanksSetUp.fill(self, count=4)
        test_id = self.set_test(count=4)
        with connected_to(self.stmarys):
            test = Test.objects.get(pk=test_id)
            test.sections.update(selection="hand")
            from cbt.models import TestPick

            for qid in ids:
                TestPick.objects.create(section=test.sections.get(), question_id=qid, version=1)
        self.assertEqual(self.post(self.teacher, f"tests/{test_id}/submit/").status_code, 200)
        rows = self.item_rows(test_id)
        self.assertEqual([i.option_images for i in rows], [[]] * 4)
        shown = self.get(self.teacher, f"tests/{test_id}/").json()["items"]
        self.assertEqual([p["url"] for p in shown[0]["option_pictures"]], [None] * 4)

    def test_the_database_refuses_a_changed_or_malformed_copy(self):
        item = self.item_rows()[0]
        with connected_to(self.stmarys):
            with self.assertRefusedBy("a_published_item_is_frozen: a test carries its own copy"), transaction.atomic():
                TestItem.objects.filter(pk=item.pk).update(option_images=[])
        test_id = self.set_test(count=4)
        with connected_to(self.stmarys):
            section = Test.objects.get(pk=test_id).sections.get()
            base = dict(
                test_id=test_id, section=section, stem="S", options=["a", "b", "c", "d"], correct_index=0, marks=1,
                origin_question_id=item.origin_question_id, origin_version=1,
            )
            cases = {
                "one entry short": ([{"key": "", "alt": ""}] * 3, "one entry for each option"),
                "a picture with no description": (
                    [{"key": "", "alt": ""}, {"key": self.option_keys[0], "alt": ""}, {"key": "", "alt": ""}, {"key": "", "alt": ""}],
                    "a picture in an option is described",
                ),
            }
            for position, (why, (images, said)) in enumerate(cases.items()):
                with self.subTest(why):
                    with self.assertRefusedBy(said), transaction.atomic():
                        TestItem.objects.create(position=position, option_images=images, **base)
            with self.subTest("an option with neither"):
                with self.assertRefusedBy("each option of a test question has words, a picture, or both"), transaction.atomic():
                    TestItem.objects.create(position=9, **{**base, "options": ["a", "", "c", "d"]})

    def test_the_migration_rewrites_no_paper_and_an_old_row_reads_none(self):
        from django.db.migrations.loader import MigrationLoader

        with connected_to(self.stmarys):
            loader = MigrationLoader(connection)
            migration = loader.get_migration("cbt", "0009_an_option_can_carry_a_picture")
            state = loader.project_state(("cbt", "0008_a_draft_keeps_how_its_questions_are_chosen"))
            with connection.schema_editor(collect_sql=True, atomic=False) as editor:
                migration.apply(state, editor, collect_sql=True)
            sql = "\n".join(editor.collected_sql)
        self.assertRegex(sql, r'ADD COLUMN "option_images" jsonb DEFAULT \'\[\]\'(::jsonb)? NOT NULL')
        # No statement rewrites a row (the trigger's own `TG_OP = 'UPDATE'` is not one), and
        # the default stays, so a row written without the column reads `[]` too.
        self.assertNotRegex(sql, r"(?im)^\s*UPDATE\s")
        self.assertNotIn('ALTER COLUMN "option_images" DROP DEFAULT', sql)
        # A row written by code that never named the column, as every row before it was.
        test_id = self.set_test(count=4)
        with connected_to(self.stmarys):
            section = Test.objects.get(pk=test_id).sections.get()
            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO cbt_testitem (test_id, section_id, position, stem, image_key, image_alt, options, "
                    "correct_index, marks, explanation, topic, attribution, origin_question_id, origin_version) "
                    "VALUES (%s, %s, 0, 'Old', '', '', %s, 0, 1, '', '', '', %s, 1) RETURNING id",
                    [test_id, section.pk, json.dumps(["a", "b", "c", "d"]), self.item_rows()[0].origin_question_id],
                )
                old_id = cursor.fetchone()[0]
            old = TestItem.objects.get(pk=old_id)
            self.assertEqual(old.option_images, [])
            self.assertEqual(old.option_pictures(), [{"key": "", "alt": ""}] * 4)
            shown = paper.for_device(Test.objects.get(pk=test_id), [old], "seed")
        self.assertEqual([sorted(o) for o in shown["items"][0]["options"]], [["index", "text"]] * 4)


class APictureTravelsWithItsOptionTests(OptionPicturesSetUp):
    def test_every_shuffle_keeps_each_picture_with_its_option(self):
        with connected_to(self.stmarys):
            test = Test.objects.get(pk=self.test_id)
            self.assertTrue(test.shuffle_options)
            items = list(TestItem.objects.filter(test=test))
            by_id = {i.pk: i for i in items}
            orders = set()
            for n in range(25):
                for shown in paper.for_device(test, items, f"seed{n}", image_url=sitting.picture_url)["items"]:
                    item = by_id[shown["id"]]
                    orders.add(tuple(o["index"] for o in shown["options"]))
                    for o in shown["options"]:
                        picture = item.option_pictures()[o["index"]]
                        self.assertEqual(o["text"], item.options[o["index"]])
                        if picture["key"]:
                            self.assertEqual((o["image"], o["image_alt"]), (sitting.picture_url(picture["key"]), picture["alt"]))
                        else:
                            self.assertEqual(sorted(o), ["index", "text"])
        self.assertGreater(len(orders), 1, "the options were shuffled")

    def test_the_sitting_page_and_the_preview_get_the_same_shape_and_no_key(self):
        started = self.started()
        preview = self.get(self.teacher, f"tests/{self.test_id}/preview/")
        self.assertEqual(preview.status_code, 200)
        for body, prefix in ((started["paper"], "/sit/pictures/"), (preview.json(), "/api/cbt/pictures/")):
            text = json.dumps(body)
            self.assertNotRegex(text, test_sitting.KEYS)
            for item in body["items"]:
                pictured = [o for o in item["options"] if "image" in o]
                self.assertEqual(len(pictured), 3)
                for o in pictured:
                    self.assertTrue(o["image"].startswith(prefix) and o["image"].endswith("/full.webp"))
                    self.assertTrue(o["image_alt"])


# -- who is sent a picture ---------------------------------------------------------------


class AnOptionsPictureFollowsTheQuestionPicturesRulesTests(OptionPicturesSetUp):
    def staff_picture(self, who, key, host=HOST):
        return self.get(who, f"pictures/{key}/full.webp", host=host)

    def student_picture(self, key, device):
        response = device.get(f"/sit/pictures/{key}/full.webp", HTTP_HOST=HOST)
        connection.set_schema_to_public()
        return response

    def test_staff_who_read_the_bank_or_the_test_and_nobody_else(self):
        key = self.option_keys[1]
        self.assertEqual(self.staff_picture(self.teacher, key).status_code, 200)
        self.assertEqual(self.staff_picture(self.vp, key).status_code, 200)
        self.assertEqual(self.staff_picture(self.head, key).status_code, 200)
        self.assertEqual(self.staff_picture(self.tayo, key).status_code, 404)
        self.assertEqual(self.staff_picture(self.admin, key).status_code, 403)
        for who in (self.bursar, self.parent_user, self.student):
            with self.subTest(who=str(who)):
                self.assertIn(self.staff_picture(who, key).status_code, (401, 403, 404))
        # Nor on the generic files route, to anybody.
        for who in (self.head, self.admin):
            response = self.as_(who).get(f"/files/{key}/full.webp", HTTP_HOST=HOST)
            connection.set_schema_to_public()
            self.assertEqual(response.status_code, 404)

    def test_a_picture_only_a_test_still_names_is_read_by_who_reads_the_test(self):
        """Removed from the bank's question, it stays in the paper: the test's readers keep it."""
        with connected_to(self.stmarys):
            question = Question.objects.order_by("id").first()
            in_paper = TestItem.objects.filter(test_id=self.test_id, origin_question=question).exists()
        removed = self.post(self.teacher, f"questions/{question.pk}/", {**self.question(1), "version": question.version})
        self.assertEqual(removed.status_code, 200)
        with connected_to(self.stmarys):
            QuestionOption.objects.filter(image_key=self.option_keys[1]).delete()
            Question.objects.exclude(pk=question.pk).update(retired_at=None)
        if in_paper:
            self.assertEqual(self.staff_picture(self.vp, self.option_keys[1]).status_code, 200)
        self.assertEqual(self.staff_picture(self.admin, self.option_keys[1]).status_code, 403)

    def test_a_student_only_during_their_own_open_attempt(self):
        device = Client()
        before = self.student_picture(self.option_keys[1], device)
        self.assertEqual(before.status_code, 404, "no attempt, no picture")
        self.started(device=device)
        with self.at(self.in_window(7)):
            during = self.student_picture(self.option_keys[1], device)
            stranger = self.student_picture(self.option_keys[1], Client())
            unknown = self.student_picture("0" * 32, device)
        self.assertEqual(during.status_code, 200)
        self.assertIn("no-store", during["Cache-Control"])
        self.assertEqual((stranger.status_code, unknown.status_code), (404, 404))
        with self.at(self.in_window(8)):
            self.assertEqual(self.sit("submit/", {"answers": []}, device=device).status_code, 200)
            self.assertEqual(self.student_picture(self.option_keys[1], device).status_code, 404, "submitted: no more")

    def test_two_schools_with_the_same_ids_and_a_key_guessed_from_the_other(self):
        grace_test = test_sitting.TheDoorTests.grace_published(self)
        self.assertEqual(grace_test, self.test_id)
        theirs, mine = self.their_option_keys[1], self.option_keys[1]
        self.assertNotEqual(theirs, mine)
        # Staff: each school's own, and the other's key at either host is nothing.
        self.assertEqual(self.staff_picture(self.grace_teacher, theirs, THEIR_HOST).status_code, 200)
        self.assertEqual(self.staff_picture(self.grace_teacher, mine, THEIR_HOST).status_code, 404)
        self.assertEqual(self.staff_picture(self.their_head, mine, THEIR_HOST).status_code, 404)
        self.assertEqual(self.staff_picture(self.head, theirs).status_code, 404)
        self.assertEqual(self.staff_picture(self.teacher, theirs).status_code, 404)
        # Students: a St Mary's attempt is not sent Grace's picture, though the ids match.
        device = Client()
        self.started(device=device)
        with self.at(self.in_window(7)):
            self.assertEqual(self.student_picture(mine, device).status_code, 200)
            self.assertEqual(self.student_picture(theirs, device).status_code, 404)
        # And a Grace attempt, at Grace, not St Mary's.
        grace_device = Client()
        with self.at(self.in_window()):
            door = self.door("SM/001", pin=self.grace_pins["SM/001"], code=test_sitting.GRACE_CODE, device=grace_device, host=THEIR_HOST)
            self.assertEqual(door.status_code, 200, door.content)
            start = self.sit("start/", {"ticket": door.json()["ticket"], "seat": "Seat 1"}, device=grace_device, host=THEIR_HOST)
            self.assertEqual(start.status_code, 200, start.content)
        with self.at(self.in_window(7)):
            ok = grace_device.get(f"/sit/pictures/{theirs}/full.webp", HTTP_HOST=THEIR_HOST)
            connection.set_schema_to_public()
            guessed = grace_device.get(f"/sit/pictures/{mine}/full.webp", HTTP_HOST=THEIR_HOST)
            connection.set_schema_to_public()
        self.assertEqual((ok.status_code, guessed.status_code), (200, 404))


# -- marking does not change --------------------------------------------------------------


class SameOutcome:
    """Sat, marked, sent to CA and released, read back as one value. Mixed into a class with
    option pictures and one without, both asserting the same value: the one `test_marking`
    asserts piece by piece. `MarkingSetUp.CHOICES`: Ada A to everything, Emeka A, B, A, C,
    Bisi B to everything, Tunde does not sit; every key is A."""

    EXPECTED = {
        "scores": {"Ada Obi": (4, 4, 4, 4), "Emeka Nwosu": (2, 4, 2, 4), "Bisi Ade": (0, 4, 0, 4), "Tunde Cole": (None, None, None, None)},
        "chose": {1: [2, 1, 0, 0], 2: [1, 2, 0, 0], 3: [2, 1, 0, 0], 4: [1, 1, 1, 0]},
        "facility": {1: 67, 2: 33, 3: 67, 4: 33},
        "ca": {"Ada Obi": 20, "Emeka Nwosu": 10, "Bisi Ade": 0},
        "released": {"SM/001": (4, 4, 4), "SM/002": (2, 4, 2), "SM/003": (0, 4, 0)},
        "right_letters": {"SM/001": 4, "SM/002": 4, "SM/003": 4},
    }

    def outcome(self):
        self.sat()
        with self.after():
            results = self.results().json()
            preview = self.preview().json()
            self.assertEqual(self.send(preview).status_code, 200)
            self.assertEqual(self.release().status_code, 200)
            doors = {n: self.student_door(n).json()["this"] for n in ("SM/001", "SM/002", "SM/003")}
        names = {self.children[k].pk: name for k, name in (("ada", "Ada Obi"), ("emeka", "Emeka Nwosu"), ("bisi", "Bisi Ade"))}
        return results, doors, {
            "scores": {n: (r["score"], r["out_of"], r["right"], r["answered"]) for n, r in self.by_name(results).items()},
            "chose": {i["number"]: i["chose"] for i in results["items"]},
            "facility": {i["number"]: i["facility"] for i in results["items"]},
            "ca": {names[k]: v for k, v in self.scores_in_column().items()},
            "released": {n: (d["score"], d["out_of"], d["right"]) for n, d in doors.items()},
            "right_letters": {n: sum(1 for c in d["corrections"] if c["right_letter"]) for n, d in doors.items()},
        }

    def test_it_marks_sends_to_ca_and_releases_the_same(self):
        results, doors, got = self.outcome()
        self.assertEqual(got, self.EXPECTED)
        self.check_pictures(results, doors)


class WithoutOptionPicturesTests(SameOutcome, test_marking.MarkingSetUp):
    def check_pictures(self, results, doors):
        for item in results["items"]:
            self.assertEqual([p["url"] for p in item["option_pictures"]], [None] * len(item["options"]))
        for this in doors.values():
            for c in this["corrections"]:
                self.assertNotIn("right_image_alt", c)
                self.assertEqual([sorted(o) for o in c["options"]], [["letter", "text"]] * len(c["options"]))


class WithOptionPicturesTests(SameOutcome, OptionPicturesSetUp):
    def check_pictures(self, results, doors):
        for item in results["items"]:
            urls = [p["url"] for p in item["option_pictures"]]
            self.assertEqual(urls[0], None)
            self.assertEqual(urls[1:], [f"/api/cbt/pictures/{k}/full.webp" for k in self.option_keys])
        # Bisi chose B everywhere: her corrections say the picture she chose, by its description.
        bisi = doors["SM/003"]["corrections"]
        self.assertTrue(all(c["chosen_image_alt"].startswith("A bar chart") for c in bisi))
        self.assertTrue(all("right_image_alt" not in c for c in bisi), "A, the key, has words alone")
        for c in bisi:
            pictured = [o for o in c["options"] if "image_alt" in o]
            self.assertEqual(len(pictured), 3)
        # The administrator's results have no item, so no picture.
        with self.after():
            office = self.get(self.admin, f"tests/{self.test_id}/results/").json()
        self.assertEqual(office.get("items", []), [])
        self.assertNotIn("pictures/", json.dumps(office))
