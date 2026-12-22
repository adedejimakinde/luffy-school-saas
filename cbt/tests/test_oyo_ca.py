"""Send to CA on the Oyo State sheet: School test and Teacher test only, and a confirm to replace.

`docs/oyo-template.md`. On `test_marking.MarkingSetUp` (imported by module): St Mary's
JSS 1A test, four one-mark questions; Ada gets 4, Emeka 2, Bisi 0, Tunde does not sit.
St Mary's papers are given their Oyo parts here; Grace's are left as they are.
"""

from gradebook import services as gradebook
from gradebook.models import Assessment, PaperPart, Score
from schools.tests.tenants import connected_to

from . import test_marking as marking


class OyoPartsTests(marking.MarkingSetUp):
    def setUp(self):
        super().setUp()
        with connected_to(self.stmarys):
            first = Assessment.objects.get(pk=self.first_ca_id)
            Assessment.objects.filter(pk=first.pk).update(part=PaperPart.NOTEBOOK, max_score=10)
            self.school_test = Assessment.objects.create(
                term_id=first.term_id, subject_id=first.subject_id, name="School test", max_score=10,
                part=PaperPart.SCHOOL_TEST, position=first.position + 10,
            )

    def column(self):
        with connected_to(self.stmarys):
            return dict(Score.objects.filter(assessment=self.school_test).values_list("student_membership_id", "value"))

    def test_only_the_school_test_and_the_teacher_test_take_a_cbt_score(self):
        self.sat()
        with self.after():
            refused = self.preview(assessment=self.first_ca_id)
            preview = self.preview(assessment=self.school_test.pk)
            body = preview.json()
            sent = self.send(body, assessment=self.school_test.pk)
            forced = self.post(
                self.teacher, f"tests/{self.test_id}/ca/",
                {"assessment_id": self.first_ca_id, "existing": "keep", "shown": {}, "confirm_replace": True},
            )

        self.assertEqual(refused.status_code, 422, refused.content)
        self.assertIn("School test or the Teacher test", refused.json()["detail"])
        self.assertEqual(forced.status_code, 422, forced.content)
        self.assertEqual(preview.status_code, 200, preview.content)
        self.assertTrue(body["oyo_part"])
        self.assertEqual(sent.status_code, 200, sent.content)
        c = self.children
        self.assertEqual(self.column(), {c["ada"].pk: 10, c["emeka"].pk: 5, c["bisi"].pk: 0})
        self.assertEqual(self.scores_in_column(), {}, "nothing reached the Notebook")
        with connected_to(self.grace):
            self.assertFalse(Assessment.objects.exclude(part="").exists(), "Grace's papers are its own")

    def test_a_mark_already_in_the_part_shows_old_and_new_and_needs_confirming(self):
        self.sat()
        with connected_to(self.stmarys):
            gradebook.set_score_as(self.teacher.user, self.school_test, self.children["ada"], 6)
        with self.after():
            body = self.preview(existing="replace", assessment=self.school_test.pk).json()
            ada = next(x for x in body["lines"] if x["name"] == "Ada Obi")
            refused = self.send(body, existing="replace", assessment=self.school_test.pk)
            kept = self.column()[self.children["ada"].pk]
            done = self.send(body, existing="replace", confirm_replace=True, assessment=self.school_test.pk)

        self.assertEqual((ada["current"], ada["mark"], ada["will"]), (6, 10, "replace"))
        self.assertEqual(body["replaces"], 1)
        self.assertEqual(refused.status_code, 422, refused.content)
        self.assertIn("old and the new mark", refused.json()["detail"])
        self.assertEqual(kept, 6)
        self.assertEqual(done.status_code, 200, done.content)
        self.assertEqual(self.column()[self.children["ada"].pk], 10)
