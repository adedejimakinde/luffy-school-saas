"""Pictures in the practice's questions (`docs/cbt-practice.md`, "Pictures").

- **The import**: a file without the picture columns imports exactly as before; with them,
  each picture comes from the zip beside it, by file name, and is kept by the one upload
  service as a school's CBT question picture is. One problem anywhere (a picture not in
  the zip, one with no description, a wrong type, too large, a folder or `..`, a file in
  the zip that is not a picture) saves nothing, and the page says which row and why.
- **SVG** is drawn as a PNG, cleaned first, and never kept or served as SVG: a script in
  one reaches no page.
- **An option with a picture may have no words**; one with neither is refused, by the
  import, the model and the database.
- **The paper** carries each picture with its question and its option, through the
  shuffle; **only a live question's picture is ever sent**; the admin previews any.
"""

import io
import json
import zipfile
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection, transaction

from files.models import State, StoredFile
from files import svg
from practice import importing, pictures
from practice.models import PracticeQuestion
from practice.tests.fixtures import PORTAL, SITE, question

# The modules, not the classes: a class in this module's namespace is collected here too.
from . import test_admin as admin_tests

LIST = admin_tests.LIST
IMPORT = admin_tests.IMPORT
PAPER = "/tools/cbt-practice/paper/?mode=subject&subjects=biology"

COLUMNS = (
    "subject,topic,stem,option_a,option_b,option_c,option_d,answer,explanation,reviewer,reviewed_on,status,"
    "stem_image,stem_image_alt,option_a_image,option_a_image_alt,option_b_image,option_b_image_alt,"
    "option_c_image,option_c_image_alt,option_d_image,option_d_image_alt\n"
)

SCRIPTED_SVG = b"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="300" height="150"
     viewBox="0 0 300 150" onload="alert('svg-onload')">
  <script>alert('svg-script')</script>
  <foreignObject width="100" height="100"><body xmlns="http://www.w3.org/1999/xhtml">
    <script>alert('svg-foreign')</script></body></foreignObject>
  <a xlink:href="javascript:alert('svg-link')"><text x="10" y="40" onclick="alert('svg-click')">Cell</text></a>
  <image href="http://evil.example/track.png" width="10" height="10"/>
  <rect x="20" y="60" width="120" height="60" fill="#2a7" style="stroke:url(http://evil.example/s)"/>
  <circle cx="220" cy="90" r="40" fill="#c33"/>
</svg>
"""


def png(size=(120, 80), colour=(200, 40, 40), fmt="PNG"):
    from PIL import Image, ImageDraw

    image = Image.new("RGB", size, colour)
    ImageDraw.Draw(image).ellipse([4, 4, size[0] // 2, size[1] // 2], fill=(20, 40, 160))
    out = io.BytesIO()
    image.save(out, format=fmt)
    return out.getvalue()


def noise(size=(520, 520)):
    """A real PNG that compresses badly: bigger than 500 KB."""
    import os

    from PIL import Image

    out = io.BytesIO()
    Image.frombytes("RGB", size, os.urandom(size[0] * size[1] * 3)).save(out, format="PNG")
    return out.getvalue()


def zipped(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return out.getvalue()


def row(stem="Which part of the cell is shown?", options=("nucleus", "", "ribosome", "vacuole"), answer="B",
        stem_image="", stem_alt="", option_images=("", "", "", ""), option_alts=("", "", "", ""), status="live"):
    """A CSV row with the picture columns; `options` may leave an option's words blank."""
    cells = ["Biology", "Cells", stem, *options, answer, "The cell membrane.", "Mrs Adeyemi", "02/12/2026", status,
             stem_image, stem_alt]
    for image, alt in zip(option_images, option_alts):
        cells += [image, alt]
    return ",".join(f'"{c}"' for c in cells) + "\n"


def pictured_row(**more):
    """A good row: a stem picture, B a picture with no words, D a picture beside its words."""
    fields = {
        "stem_image": "cell.png", "stem_alt": "A cell with its parts labelled",
        "option_images": ("", "membrane.png", "", "vacuole.png"),
        "option_alts": ("", "The thin line around the cell", "", "A large clear space"),
    }
    fields.update(more)
    return row(**fields)


GOOD_ZIP = {"cell.png": png(), "membrane.png": png(colour=(40, 200, 40)), "vacuole.png": png(colour=(40, 40, 200))}


class PicturesSetUp(admin_tests.AdminSetUp):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.boss)

    def send(self, text, files=None, *, raw_zip=None):
        data = {"file": SimpleUploadedFile("questions.csv", text.encode("utf-8"), content_type="text/csv")}
        if files is not None or raw_zip is not None:
            data["pictures"] = SimpleUploadedFile("pictures.zip", raw_zip if raw_zip is not None else zipped(files),
                                                  content_type="application/zip")
        response = self.post(IMPORT, data)
        connection.set_schema_to_public()
        return response

    def refused(self, response, *lines):
        self.assertEqual(response.status_code, 200)
        page = response.content.decode()
        for line in lines:
            self.assertIn(line, page)
        self.assertFalse(PracticeQuestion.objects.exists(), "nothing saved")
        self.assertFalse(StoredFile.objects.exists(), "no picture kept")
        return page


class WithoutThePictureColumnsTests(PicturesSetUp):
    def test_the_twelve_columns_import_exactly_as_before_with_or_without_a_zip(self):
        text = admin_tests.HEADER + admin_tests.csv_row()
        self.assertEqual(self.send(text).status_code, 302)
        q = PracticeQuestion.objects.get()
        self.assertEqual((q.option_a, q.option_b, q.status), ("plasma", "red blood cells", "live"))
        for name in ("stem_image", "option_a_image", "option_b_image", "option_c_image", "option_d_image"):
            self.assertEqual((getattr(q, name), getattr(q, f"{name}_alt")), ("", ""))
        self.assertEqual(PracticeQuestion.objects.get().picture_keys, [])
        # A zip beside a file that names no picture changes nothing.
        second = admin_tests.HEADER + admin_tests.csv_row(stem="Which organ pumps blood?")
        self.assertEqual(self.send(second, GOOD_ZIP).status_code, 302)
        self.assertEqual(PracticeQuestion.objects.count(), 2)
        self.assertFalse(StoredFile.objects.exists())

    def test_a_blank_option_with_no_picture_is_still_refused(self):
        text = admin_tests.HEADER + admin_tests.csv_row().replace("plasma", "")
        self.refused(self.send(text), "Row 2: option_a is blank: give the option words, a picture, or both.")


class WithPicturesTests(PicturesSetUp):
    def test_the_pictures_are_kept_by_the_upload_service_and_named_by_the_question(self):
        response = self.send(COLUMNS + pictured_row(), GOOD_ZIP)
        self.assertEqual(response.status_code, 302, response.content.decode()[:3000])
        q = PracticeQuestion.objects.get()
        self.assertEqual(q.option_b, "", "an option with a picture may have no words")
        self.assertEqual(q.stem_image_alt, "A cell with its parts labelled")
        self.assertEqual(q.option_pictures[1][1], "The thin line around the cell")
        self.assertEqual((q.option_a_image, q.option_c_image), ("", ""))
        keys = q.picture_keys
        self.assertEqual(len(keys), 3)
        for stored in StoredFile.objects.filter(key__in=keys):
            self.assertEqual((stored.schema_name, stored.kind, stored.state, stored.public), ("public", "question_image", State.READY, False))
            self.assertEqual(set(stored.variants), {"full.webp", "small.webp"})
            self.assertEqual(stored.uploaded_by_id, self.boss.pk)
        self.assertEqual(StoredFile.objects.count(), 3)
        q.full_clean()
        messages = [str(m) for m in response.wsgi_request._messages]
        self.assertIn("Imported 1 question(s) with 3 picture(s).", messages)

    def test_one_picture_named_by_two_rows_is_kept_once_and_names_match_ignoring_case(self):
        text = COLUMNS + pictured_row() + pictured_row(stem="Which part controls the cell?", stem_image="CELL.PNG")
        self.assertEqual(self.send(text, GOOD_ZIP).status_code, 302)
        first, second = PracticeQuestion.objects.order_by("id")
        self.assertEqual(first.stem_image, second.stem_image)
        self.assertEqual(StoredFile.objects.count(), 3)

    def test_the_byte_order_mark_and_the_naira_sign_are_kept(self):
        text = "﻿" + COLUMNS + row(
            stem="Capital is ₦50,000. Which chart shows it?", options=("₦50,000", "", "₦45,000", "₦70,000"),
            option_images=("", "chart.jpg", "", ""), option_alts=("", "A bar at ₦50,000", "", ""),
        )
        response = self.send(text, {"chart.jpg": png(fmt="JPEG")})
        self.assertEqual(response.status_code, 302, response.content.decode()[:3000])
        q = PracticeQuestion.objects.get()
        self.assertEqual((q.stem, q.option_a, q.option_b_image_alt), ("Capital is ₦50,000. Which chart shows it?", "₦50,000", "A bar at ₦50,000"))

    def test_png_jpg_webp_and_svg_are_all_taken(self):
        files = {"a.png": png(), "b.jpg": png(fmt="JPEG", colour=(1, 2, 3)), "c.webp": png(fmt="WEBP", colour=(9, 9, 9)), "d.svg": SCRIPTED_SVG}
        text = COLUMNS + row(options=("", "", "", ""), option_images=tuple(files), option_alts=("Red", "Black", "Grey", "Shapes"))
        self.assertEqual(self.send(text, files).status_code, 302)
        q = PracticeQuestion.objects.get()
        self.assertEqual(len(set(q.picture_keys)), 4)
        self.assertEqual(q.options, ["", "", "", ""])


class EverythingIsCheckedFirstTests(PicturesSetUp):
    def test_a_picture_missing_from_the_zip_saves_nothing_and_says_which_row(self):
        files = dict(GOOD_ZIP)
        del files["membrane.png"]
        text = COLUMNS + pictured_row() + pictured_row(stem="A second question?")
        self.refused(
            self.send(text, files),
            "Row 2: option_b_image &#x27;membrane.png&#x27; is not in the zip.",
            "Row 3: option_b_image &#x27;membrane.png&#x27; is not in the zip.",
        )

    def test_a_picture_with_no_description_saves_nothing(self):
        text = COLUMNS + pictured_row(stem_alt="")
        self.refused(self.send(text, GOOD_ZIP), "Row 2: stem_image_alt is blank: describe the picture for a candidate who cannot see it.")

    def test_a_description_with_no_picture_is_a_mistake_and_says_so(self):
        text = COLUMNS + row(options=("a", "b", "c", "d"), stem_alt="A cell")
        self.refused(self.send(text, GOOD_ZIP), "Row 2: stem_image_alt is filled but stem_image names no picture.")

    def test_a_file_that_names_pictures_with_no_zip_saves_nothing(self):
        self.refused(self.send(COLUMNS + pictured_row()), "stem_image names &#x27;cell.png&#x27;, but no zip of pictures was uploaded with the file")

    def test_a_wrong_type_of_file_is_refused_by_its_name_and_by_its_bytes(self):
        from PIL import Image

        gif = io.BytesIO()
        Image.new("RGB", (20, 20)).save(gif, format="GIF")
        files = {
            **GOOD_ZIP,
            "notes.txt": b"Not a picture at all.",
            "fake.png": b"Not a picture, whatever its name says.",
            "moving.png": gif.getvalue(),
            "drawing.png": SCRIPTED_SVG,
            "readme.txt": b"No row names this one.",
        }
        text = (
            COLUMNS
            + pictured_row(stem_image="notes.txt")
            + pictured_row(stem="Q2?", stem_image="fake.png")
            + pictured_row(stem="Q3?", stem_image="moving.png")
            + pictured_row(stem="Q4?", stem_image="drawing.png")
        )
        self.refused(
            self.send(text, files),
            "Row 2: stem_image &#x27;notes.txt&#x27; is not a PNG, JPG, WebP or SVG picture.",
            "Row 3: stem_image &#x27;fake.png&#x27; is not a PNG, JPG, WebP or SVG picture.",
            "Row 4: stem_image &#x27;moving.png&#x27; is not a PNG, JPG, WebP or SVG picture.",
            "Row 5: stem_image &#x27;drawing.png&#x27; is an SVG picture with a .png name. Name it .svg.",
            "In the zip, &#x27;readme.txt&#x27; is not a PNG, JPG, WebP or SVG picture.",
        )

    def test_a_picture_too_large_and_a_zip_too_large_are_refused(self):
        big = noise()
        self.assertGreater(len(big), pictures.MAX_PICTURE_BYTES)
        self.refused(
            self.send(COLUMNS + pictured_row(stem_image="big.png"), {**GOOD_ZIP, "big.png": big}),
            f"Row 2: stem_image &#x27;big.png&#x27; is {-(-len(big) // 1024):,} KB, and a picture may be at most 500 KB.",
        )
        with mock.patch.object(pictures, "MAX_ZIP_BYTES", 1024):
            self.refused(self.send(COLUMNS + pictured_row(), GOOD_ZIP), "The zip of pictures is bigger than")
        self.assertEqual(pictures.MAX_ZIP_BYTES, 20 * 1024 * 1024)

    def test_a_path_with_dots_or_a_folder_is_refused_in_the_file_and_in_the_zip(self):
        self.refused(
            self.send(COLUMNS + pictured_row(stem_image="../cell.png"), GOOD_ZIP),
            "Row 2: stem_image &#x27;../cell.png&#x27; has &quot;..&quot; in its name.",
        )
        self.refused(
            self.send(COLUMNS + pictured_row(), {**GOOD_ZIP, "../escape.png": png()}),
            "In the zip, &#x27;../escape.png&#x27; has &quot;..&quot; in its name.",
        )
        self.refused(
            self.send(COLUMNS + pictured_row(stem_image="pics/cell.png"), {**GOOD_ZIP, "pics/cell.png": png()}),
            "Row 2: stem_image &#x27;pics/cell.png&#x27; is in a folder.",
            "In the zip, &#x27;pics/cell.png&#x27; is in a folder.",
        )

    def test_a_file_that_is_not_a_zip_is_refused(self):
        self.refused(self.send(COLUMNS + pictured_row(), raw_zip=b"PK? no"), "The pictures file is not a zip.")

    def test_two_options_with_the_same_picture_and_no_words_are_the_same_option(self):
        text = COLUMNS + row(options=("a", "", "", "d"), option_images=("", "cell.png", "cell.png", ""),
                             option_alts=("", "A cell", "A cell", ""))
        self.refused(self.send(text, GOOD_ZIP), "Row 2: option_d: The four options must all be different.")


class AnOptionHasWordsOrAPictureTests(PicturesSetUp):
    def test_the_model_and_the_database_refuse_an_option_with_neither(self):
        q = question()
        q.option_b = ""
        with self.assertRaises(Exception) as caught:
            q.full_clean()
        self.assertIn("Option B needs words, a picture, or both.", str(caught.exception))
        with self.assertRaises(IntegrityError), transaction.atomic():
            PracticeQuestion.objects.filter(pk=q.pk).update(option_c="")

    def test_the_database_refuses_a_picture_with_no_description(self):
        q = question()
        with self.assertRaises(IntegrityError), transaction.atomic():
            PracticeQuestion.objects.filter(pk=q.pk).update(stem_image="a" * 32, stem_image_alt="")


class SvgIsNeverServedTests(PicturesSetUp):
    def test_the_svg_is_cleaned_before_it_is_drawn(self):
        cleaned = svg.clean(SCRIPTED_SVG).decode()
        for gone in ("script", "onload", "onclick", "foreignObject", "javascript", "evil.example", "<image", "<a ", "DOCTYPE"):
            self.assertNotIn(gone, cleaned)
        self.assertIn("<circle", cleaned)
        self.assertIn(">Cell</text>", cleaned)
        with self.assertRaises(Exception):
            svg.clean(b'<!DOCTYPE svg [<!ENTITY x "y">]><svg xmlns="http://www.w3.org/2000/svg">&x;</svg>')

    def test_an_svg_with_a_script_reaches_no_page_and_is_sent_only_as_webp(self):
        text = COLUMNS + row(
            stem="Which shape is red?", options=("square", "circle", "line", "dot"),
            stem_image="shapes.svg", stem_alt="A green square and a red circle",
        )
        response = self.send(text, {"shapes.svg": SCRIPTED_SVG})
        self.assertEqual(response.status_code, 302, response.content.decode()[:3000])
        q = PracticeQuestion.objects.get()
        stored = StoredFile.objects.get(key=q.stem_image)
        self.assertEqual(set(stored.variants), {"full.webp", "small.webp"})
        self.assertGreaterEqual(stored.variants["full.webp"]["width"], 300, "drawn at least as wide as it says it is")
        paper = self.client.get(PAPER, HTTP_HOST=SITE)
        self.assertNotIn("alert", paper.content.decode())
        (item,) = paper.json()["sections"][0]["items"]
        for src in (item["picture"]["src"], item["picture"]["small"]):
            sent = self.client.get(src, HTTP_HOST=SITE)
            self.assertEqual(sent.status_code, 200)
            self.assertEqual(sent["Content-Type"], "image/webp")
            body = b"".join(sent.streaming_content)
            self.assertEqual((body[:4], body[8:12]), (b"RIFF", b"WEBP"))
            for gone in (b"script", b"alert", b"<svg", b"javascript"):
                self.assertNotIn(gone, body)
        page = self.client.get("/tools/cbt-practice/biology/", HTTP_HOST=SITE).content.decode()
        self.assertNotIn("alert(", page)


class ThePaperAndThePictureRouteTests(PicturesSetUp):
    def setUp(self):
        super().setUp()
        response = self.send(COLUMNS + pictured_row() + pictured_row(stem="A draft with a picture?", status="draft",
                                                                     stem_image="draft.png", stem_alt="A draft's picture"),
                             {**GOOD_ZIP, "draft.png": png(colour=(9, 99, 9))})
        self.assertEqual(response.status_code, 302, response.content.decode()[:3000])
        self.live = PracticeQuestion.objects.get(status="live")
        self.draft = PracticeQuestion.objects.get(status="draft")

    def test_each_picture_travels_with_its_question_and_its_option_through_the_shuffle(self):
        for _ in range(8):
            body = self.client.get(PAPER, HTTP_HOST=SITE).json()
            (item,) = body["sections"][0]["items"]
            self.assertEqual(item["id"], self.live.id, "only the live question")
            self.assertEqual(item["picture"]["alt"], "A cell with its parts labelled")
            self.assertEqual(item["picture"]["src"], f"/tools/cbt-practice/pictures/{self.live.stem_image}.webp")
            self.assertEqual(item["picture"]["small"], f"/tools/cbt-practice/pictures/{self.live.stem_image}-small.webp")
            self.assertEqual((item["picture"]["width"], item["picture"]["height"]), (120, 80))
            by_letter = {o["index"]: o for o in item["options"]}
            self.assertNotIn("picture", by_letter[0], "an option with no picture is sent as before")
            self.assertEqual(by_letter[1]["text"], "")
            self.assertEqual(by_letter[1]["picture"]["alt"], "The thin line around the cell")
            self.assertIn(self.live.option_b_image, by_letter[1]["picture"]["src"])
            self.assertEqual(by_letter[3]["text"], "vacuole")
            self.assertIn(self.live.option_d_image, by_letter[3]["picture"]["src"])

    def test_only_a_live_questions_picture_is_sent(self):
        url = pictures.url(self.live.stem_image)
        self.assertEqual(self.client.get(url, HTTP_HOST=SITE).status_code, 200)
        self.assertEqual(self.client.get(pictures.url(self.live.option_b_image, small=True), HTTP_HOST=SITE).status_code, 200)
        self.assertEqual(self.client.get(pictures.url(self.draft.stem_image), HTTP_HOST=SITE).status_code, 404, "a draft's")
        self.assertEqual(self.client.get(pictures.url("0" * 32), HTTP_HOST=SITE).status_code, 404, "nobody's")
        self.assertEqual(self.client.get(url, HTTP_HOST=PORTAL).status_code, 404, "the site's route only")
        self.live.status = PracticeQuestion.Status.RETIRED
        self.live.save()
        self.assertEqual(self.client.get(url, HTTP_HOST=SITE).status_code, 404, "a retired question's")
        self.assertEqual(self.client.get(PAPER, HTTP_HOST=SITE).status_code, 404)

    def test_the_picture_is_kept_by_a_browser_an_hour_and_sets_no_cookie(self):
        self.client.logout()
        sent = self.client.get(pictures.url(self.live.stem_image), HTTP_HOST=SITE)
        self.assertEqual(sent["Cache-Control"], "public, max-age=3600")
        self.assertEqual(sent["X-Content-Type-Options"], "nosniff")
        self.assertEqual(list(sent.cookies), [])

    def test_a_question_whose_picture_is_gone_is_not_drawn_into_a_paper(self):
        StoredFile.objects.filter(key=self.live.option_d_image).update(state=State.FAILED, error="Could not be drawn.")
        response = self.client.get(PAPER, HTTP_HOST=SITE)
        self.assertEqual(response.status_code, 404)
        question("biology", n=7)
        (item,) = self.client.get(PAPER, HTTP_HOST=SITE).json()["sections"][0]["items"]
        self.assertEqual(item["stem"], "biology question 7")
        self.assertNotIn("picture", item)
        self.assertNotIn("picture", json.dumps(item["options"]))

    def test_the_question_page_in_the_admin_previews_every_picture_and_only_staff_superusers_see_them(self):
        page = self.get(f"{LIST}{self.live.pk}/change/").content.decode()
        for key, alt in ((self.live.stem_image, "A cell with its parts labelled"),
                         (self.live.option_b_image, "The thin line around the cell"),
                         (self.live.option_d_image, "A large clear space")):
            src = f"{LIST}picture/{key}/"
            self.assertIn(f'src="{src}" alt="{alt}"', page)
            sent = self.get(src)
            self.assertEqual((sent.status_code, sent["Content-Type"]), (200, "image/webp"))
            self.assertIn("private, no-store", sent["Cache-Control"])
        self.assertEqual(page.count("No picture"), 2, "options A and C")
        self.assertEqual(self.get(f"{LIST}picture/{self.draft.stem_image}/").status_code, 200, "a draft's too, here")
        self.assertEqual(self.get(f"{LIST}picture/{'0' * 32}/").status_code, 404)
        self.client.force_login(self.staff)
        self.assertIn(self.get(f"{LIST}picture/{self.live.stem_image}/").status_code, (302, 403, 404))
        self.client.logout()
        self.assertEqual(self.get(f"{LIST}picture/{self.live.stem_image}/").status_code, 302)

    def test_a_description_is_edited_in_the_admin_and_may_not_be_emptied(self):
        q = self.live
        data = {
            "subject": q.subject, "topic": q.topic, "stem": q.stem, "stem_image_alt": "A plant cell",
            "option_a": q.option_a, "option_a_image_alt": "", "option_b": "", "option_b_image_alt": "",
            "option_c": q.option_c, "option_c_image_alt": "", "option_d": q.option_d, "option_d_image_alt": q.option_d_image_alt,
            "answer": q.answer, "explanation": q.explanation, "reviewer": q.reviewer, "reviewed_on": "2026-12-02", "status": "live",
        }
        response = self.post(f"{LIST}{q.pk}/change/", data)
        self.assertContains(response, "Describe the picture for a candidate who cannot see it.")
        data["option_b_image_alt"] = "The membrane"
        self.assertEqual(self.post(f"{LIST}{q.pk}/change/", data).status_code, 302)
        q.refresh_from_db()
        self.assertEqual((q.stem_image_alt, q.option_b_image_alt), ("A plant cell", "The membrane"))
        self.assertEqual(len(q.picture_keys), 3, "the pictures themselves are not edited here")


class ImportingWithoutTheAdminTests(PicturesSetUp):
    def test_import_csv_is_the_same_with_no_zip_given(self):
        outcome = importing.import_csv(admin_tests.HEADER + admin_tests.csv_row())
        self.assertEqual((outcome.created, outcome.pictures, outcome.errors), (1, 0, []))

    def test_read_zip_checks_every_file_and_says_why(self):
        found = pictures.read_zip(zipped({"ok.png": png(), "empty.png": b"", "dir/x.png": png()}))
        self.assertIsNotNone(found.get("OK.PNG"))
        self.assertEqual(found.problem("empty.png"), "is empty")
        self.assertEqual(found.errors, ["In the zip, 'dir/x.png' is in a folder. Zip the pictures themselves, not a folder, and name each by its file name alone."])
