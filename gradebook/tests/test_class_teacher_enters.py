"""The setting "Class teacher enters every subject": who may mark what in nursery and primary.

The schools, staff and papers are `academics.tests.test_sections`'. At Hilltop `form` keeps
Primary 3A and `other` keeps Primary 3B; nobody has been given a subject, so every mark here
is the class teacher's rule and nothing else. `docs/sections.md`, "Who enters scores".
"""

from django.db import connection

from academics.tests import test_sections as t
from gradebook import assignments
from gradebook.models import Score, Subject
from results import services as chain
from results.models import SheetState
from schools.models import School
from schools.sections import PRIMARY
from schools.tests.tenants import connected_to


class EntersSetUp(t.SectionsSetUp):
    def save(self, slug, key, paper, child, value=20, host=None):
        response = self.as_(slug, key).put(
            f"/api/gradebook/assessments/{paper.pk}/scores/{child.pk}/",
            data={"value": value, "expected_version": None}, content_type="application/json",
            HTTP_HOST=host or f"{slug}.testserver",
        )
        connection.set_schema_to_public()
        return response

    def scores(self, slug):
        with connected_to(self.schools[slug]):
            return Score.objects.count()

    def every_paper(self, slug, group=PRIMARY):
        return [p for code in ("ENG", "MTH") for p in self.papers[slug, group, code]]

    def subject_teachers_enter(self, slug):
        school = self.school(slug)
        school.section_setup = {PRIMARY: {"class_teacher": False}}
        School.objects.filter(pk=school.pk).update(section_setup=school.section_setup)


class TheClassTeacherTests(EntersSetUp):
    def test_enters_every_subject_of_their_own_arm(self):
        for slug, name in (("hilltop", "Primary 3A"), ("stars", "Primary 1")):
            for paper in self.every_paper(slug):
                for child in self.children[slug, name]:
                    with self.subTest(school=slug, paper=str(paper), child=child.pk):
                        self.assertEqual(self.save(slug, "form", paper, child).status_code, 200)
            self.assertEqual(self.scores(slug), 8)

    def test_enters_nothing_for_another_arm_or_section(self):
        paper = self.papers["hilltop", PRIMARY, "MTH"][0]
        for name in ("Primary 3B", "Primary 1"):
            with self.subTest(name):
                self.assertEqual(self.save("hilltop", "form", paper, self.children["hilltop", name][0]).status_code, 403)
        secondary = self.papers["hilltop", "secondary", "MTH"][0]
        self.assertEqual(
            self.save("hilltop", "form", secondary, self.children["hilltop", "Primary 3A"][0]).status_code, 403,
            "a JSS paper is not one Primary 3A takes",
        )
        self.assertEqual(self.scores("hilltop"), 0)
        # The control: the same teacher, paper and value, in the arm that is theirs.
        self.assertEqual(self.save("hilltop", "form", paper, self.children["hilltop", "Primary 3A"][0]).status_code, 200)

    def test_a_teacher_who_keeps_no_class_enters_nothing(self):
        for slug, name in (("hilltop", "Primary 3A"), ("stars", "Primary 1")):
            for key in ("other", "subject"):
                with self.subTest(school=slug, who=key):
                    answer = self.save(slug, key, self.papers[slug, PRIMARY, "ENG"][0], self.children[slug, name][0])
                    self.assertEqual(answer.status_code, 403)
            self.assertEqual(self.scores(slug), 0)

    def test_the_marks_page_lists_their_arm_and_every_subject(self):
        where = self.get("hilltop", "form", "/api/gradebook/where/").json()
        self.assertEqual({a["class_group"] for a in where["assessments"]}, {"Primary 3A"})
        self.assertEqual({a["subject"] for a in where["assessments"]}, {"English Language", "Mathematics"})
        sheet = f"/api/gradebook/assessments/{self.papers['hilltop', PRIMARY, 'ENG'][0].pk}/sheet/?class_group_id="
        self.assertEqual(self.get("hilltop", "form", sheet + str(self.groups["hilltop", "Primary 3A"].pk)).status_code, 200)
        self.assertEqual(self.get("hilltop", "form", sheet + str(self.groups["hilltop", "Primary 3B"].pk)).status_code, 403)

    def test_submits_their_own_arm_and_no_other(self):
        for slug, own, not_own in (("hilltop", "Primary 3A", "Primary 3B"), ("stars", "Primary 1", "Primary 6")):
            head = self.user(slug, "head")
            with connected_to(self.schools[slug]):
                sheets = {
                    name: chain.open_sheet(self.groups[slug, name], self.terms[slug], head) for name in (own, not_own)
                }
                with self.assertRaises(chain.NotAllowedToActOnResults):
                    chain.submit(sheets[not_own], self.user(slug, "form"), unmarked=8)
                with self.assertRaises(chain.NotAllowedToActOnResults):
                    chain.submit(sheets[own], self.user(slug, "subject"), unmarked=8)
                chain.submit(sheets[own], self.user(slug, "form"), unmarked=8)
                sheets[own].refresh_from_db()
                self.assertEqual(sheets[own].state, SheetState.SUBMITTED)

    def test_a_specialist_marks_the_subject_they_are_given_and_no_other(self):
        with connected_to(self.schools["hilltop"]):
            assignments.assign_as(
                self.user("hilltop", "head"), self.schools["hilltop"], self.terms["hilltop"],
                self.groups["hilltop", "Primary 3A"], self.subjects["hilltop", PRIMARY, "MTH"],
                self.staff["hilltop", "subject"],
            )
        child = self.children["hilltop", "Primary 3A"][0]
        maths, english = (self.papers["hilltop", PRIMARY, code][0] for code in ("MTH", "ENG"))
        self.assertEqual(self.save("hilltop", "subject", maths, child).status_code, 200)
        self.assertEqual(self.save("hilltop", "subject", english, child).status_code, 403)
        # The class teacher still has the rest of the arm, and Little Stars is as it was.
        self.assertEqual(self.save("hilltop", "form", english, child).status_code, 200)
        self.assertEqual(
            self.save("stars", "subject", self.papers["stars", PRIMARY, "MTH"][0], self.children["stars", "Primary 1"][0]).status_code,
            403,
        )


class SubjectTeachersInsteadTests(EntersSetUp):
    def test_switched_off_primary_is_marked_as_secondary_is(self):
        """The first assignment of the term narrows it; until then any teacher marks."""
        self.subject_teachers_enter("hilltop")
        maths = self.papers["hilltop", PRIMARY, "MTH"][0]
        child = self.children["hilltop", "Primary 3A"][0]
        with connected_to(self.schools["hilltop"]):
            assignments.assign_as(
                self.user("hilltop", "head"), self.schools["hilltop"], self.terms["hilltop"],
                self.groups["hilltop", "Primary 3A"], self.subjects["hilltop", PRIMARY, "MTH"],
                self.staff["hilltop", "subject"],
            )
        self.assertEqual(self.save("hilltop", "form", maths, child).status_code, 403)
        self.assertEqual(self.save("hilltop", "subject", maths, child).status_code, 200)
        self.assertEqual(
            self.save("stars", "form", self.papers["stars", PRIMARY, "MTH"][0], self.children["stars", "Primary 1"][0]).status_code,
            200, "Little Stars still has its class teachers entering",
        )


class SubjectsBelongToASectionTests(EntersSetUp):
    def test_a_level_takes_only_its_own_subjects(self):
        with connected_to(self.schools["hilltop"]):
            Subject.objects.filter(pk=self.subjects["hilltop", PRIMARY, "ENG"].pk).update(levels=[-44])
        english, maths = (self.papers["hilltop", PRIMARY, code][0] for code in ("ENG", "MTH"))
        child = self.children["hilltop", "Primary 3A"][0]
        self.assertEqual(self.save("hilltop", "form", english, child).status_code, 403, "Primary 6 only")
        self.assertEqual(self.save("hilltop", "form", maths, child).status_code, 200)
        where = self.get("hilltop", "form", "/api/gradebook/where/").json()
        self.assertEqual({a["subject"] for a in where["assessments"]}, {"Mathematics"})
        self.assertEqual(
            {a["subject"] for a in self.get("stars", "form", "/api/gradebook/where/").json()["assessments"]},
            {"English Language", "Mathematics"},
        )
