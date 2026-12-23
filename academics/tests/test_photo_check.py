"""The photo check on the student page: missing, too small, not portrait or square.

Two schools in every test, on the details fixture (`test_student_details`),
imported by module.
"""

import io

from PIL import Image

from academics import details
from academics.models import StudentDetails
from schools.tests.tenants import connected_to

from . import test_student_details as student_details

THEIR_HOST = student_details.THEIR_HOST


class PhotoSetUp(student_details.DetailsSetUp):
    def flags(self, child=None, who=None, host=student_details.HOST):
        return self.get(who or self.admin, child or self.ada, host=host).json()["photo_flags"]

    def their_flags(self):
        """Grace's child, who is never sent a photo here, is missing one."""
        return self.flags(self.grace_child, who=self.their_admin, host=THEIR_HOST)

    def sent(self, size, **kwargs):
        response = self.send_photo(self.admin, self.ada, student_details.picture(size=size, **kwargs))
        assert response.status_code == 200, response.content
        return response.json()["photo_flags"]


class ThePhotoCheckTests(PhotoSetUp):
    def test_a_child_with_no_photo_is_flagged(self):
        self.assertEqual(self.flags(), ["Photo missing."])
        self.assertEqual(self.their_flags(), ["Photo missing."])

    def test_a_good_portrait_and_a_square_are_accepted(self):
        for size in ((900, 1200), (600, 600), (300, 300), (3000, 4000)):
            with self.subTest(size=size):
                self.assertEqual(self.sent(size), [])
                self.assertEqual(self.flags(), [])
        self.assertEqual(self.their_flags(), ["Photo missing."])

    def test_a_small_photo_is_flagged(self):
        for size in ((200, 250), (299, 400)):
            with self.subTest(size=size):
                flags = self.sent(size)
                self.assertEqual(len(flags), 1)
                self.assertIn(f"too small ({size[0]} x {size[1]} pixels)", flags[0])
        self.assertEqual(self.their_flags(), ["Photo missing."])

    def test_a_landscape_photo_is_flagged(self):
        self.assertEqual(self.sent((1600, 1200)), [details.PHOTO_NOT_PORTRAIT])
        self.assertEqual(self.their_flags(), ["Photo missing."])

    def test_a_small_landscape_photo_is_flagged_for_both(self):
        flags = self.sent((280, 200))

        self.assertEqual(len(flags), 2)
        self.assertEqual(flags[1], details.PHOTO_NOT_PORTRAIT)
        self.assertEqual(self.their_flags(), ["Photo missing."])

    def test_a_phone_photo_on_its_side_is_judged_the_way_up_it_is_shown(self):
        exif = Image.Exif()
        exif[0x0112] = 6  # "Rotate 90": stored 1600 wide, shown 1200 wide.

        self.assertEqual(self.sent((1600, 1200), exif=exif.tobytes()), [])
        self.assertEqual(self.their_flags(), ["Photo missing."])

    def test_a_file_over_the_upload_limit_is_refused_with_a_sentence(self):
        raw = student_details.picture() + b"\0" * (15 * 1024 * 1024)

        response = self.send_photo(self.admin, self.ada, raw)

        self.assertEqual(response.status_code, 422, response.content)
        self.assertIn("at most 15 MB", response.json()["detail"])
        self.assertEqual(self.flags(), ["Photo missing."])
        self.assertEqual(self.their_flags(), ["Photo missing."])

    def test_a_photo_kept_only_as_the_cards_crop_is_not_judged(self):
        out = io.BytesIO()
        Image.new("RGB", details.PHOTO_SIZE, (1, 2, 3)).save(out, format="JPEG")
        with connected_to(self.stmarys):
            StudentDetails.objects.create(student_membership_id=self.ada.pk, photo=out.getvalue())

        self.assertEqual(self.flags(), [])
        self.assertEqual(self.their_flags(), ["Photo missing."])

    def test_the_other_school_cannot_read_the_check(self):
        response = self.get(self.their_admin, self.ada, host=THEIR_HOST)

        self.assertEqual(response.status_code, 404, response.content)
