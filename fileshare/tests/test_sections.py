"""The file share where a school runs more than secondary (`docs/sections.md`).

St Mary's runs every section here and Grace runs primary and junior secondary, so each
rule has a real class, teacher and parent of the same kind at another school beside it.
No class teacher below has a Subject teachers row: being the class's teacher is what is
under test.
"""

from django.db import connection

from academics import sections
from academics.models import ClassGroup, Term
from academics.services import assign_class_teacher
from accounts.models import Membership, Role
from accounts.services import link_guardian
from schools.models import School
from schools.sections import JUNIOR, NURSERY, PRIMARY, SENIOR
from schools.tests.tenants import connected_to

from . import base


class SectionsSetUp(base.FileShareSetUp):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for school, runs in ((cls.stmarys, [NURSERY, PRIMARY, JUNIOR, SENIOR]), (cls.grace, [PRIMARY, JUNIOR])):
            School.objects.filter(pk=school.pk).update(sections=runs)
            school.refresh_from_db()
        cls.nursery2 = cls.group("Nursery 2", level=-96, section=NURSERY)
        cls.primary3a = cls.group("Primary 3A", level=-47, section=PRIMARY)
        cls.primary3b = cls.group("Primary 3B", level=-47, section=PRIMARY)
        cls.ss1 = cls.group("SS 1", level=4, section=SENIOR)
        cls.their_primary3 = cls.group("Primary 3A", cls.grace, level=-47, section=PRIMARY)

        cls.nursery_teacher = cls.keeps("nneka", cls.nursery2)
        cls.primary_teacher = cls.keeps("kelechi", cls.primary3a)
        cls.other_primary_teacher = cls.keeps("bilkisu", cls.primary3b)
        cls.their_primary_teacher = cls.keeps("kelechi", cls.their_primary3, cls.grace)

        cls.emeka = cls.child("emeka", "Emeka Obi", cls.primary3a)
        cls.fola = cls.child("fola", "Fola Bello", cls.primary3b)
        cls.gozie = cls.child("gozie", "Gozie Nwosu", cls.nursery2)
        cls.their_pupil = cls.child("hauwa", "Hauwa Sani", cls.their_primary3, cls.grace)
        # Mrs Obi has Emeka in Primary 3A and Ada in JSS 2A.
        link_guardian(cls.ada_mother, cls.emeka)
        cls.fola_father = cls.parent("fola_father", "Mr Bello", cls.fola)
        cls.gozie_mother = cls.parent("gozie_mother", "Mrs Nwosu", cls.gozie)
        cls.their_pupils_mother = cls.parent("hauwa_mother", "Mrs Sani", cls.their_pupil, cls.grace)

    @classmethod
    def keeps(cls, username, group_id, school=None):
        """A teacher who is class teacher of this class, and has no Subject teachers row."""
        school = school or cls.stmarys
        user = cls.staff(username, Role.TEACHER, school)
        cls.make_class_teacher(user, group_id, school)
        return user

    @classmethod
    def make_class_teacher(cls, user, group_id, school=None):
        school = school or cls.stmarys
        with connected_to(school):
            assign_class_teacher(
                ClassGroup.objects.get(pk=group_id), Term.objects.get(is_current=True),
                Membership.objects.get(user=user, school=school, role=Role.TEACHER),
            )

    def setting(self, section, school=None, **wanted):
        school = school or self.stmarys
        with connected_to(school):
            sections.change_as(self.admin, school, section, **wanted)

    def switch(self, section, on, confirmed=None):
        with connected_to(self.stmarys):
            sections.switch_as(self.admin, self.stmarys, section, on, confirmed=confirmed)

    def look_at(self, user, choice, school=None):
        self.as_(user)
        answer = self.client.post("/section/", {"section": choice, "next": "/shared/"},
                                  HTTP_HOST=self.host(school or self.stmarys))
        connection.set_schema_to_public()
        self.assertEqual((answer.status_code, answer["Location"]), (302, "/shared/"))

    def overview(self, user, school=None):
        answer = self.ask("get", "", user, school=school)
        self.assertEqual(answer.status_code, 200, answer.content)
        return answer.json()

    def offered(self, user, school=None):
        return [(c["section"], c["name"]) for c in self.overview(user, school)["classes"]]

    def sent(self, user, school=None):
        return {s["title"] for s in self.ask("get", "sent/", user, school=school).json()["shares"]}


class AClassTeacherWhoEntersEverySubjectTests(SectionsSetUp):
    def test_a_primary_class_teacher_sends_to_their_own_arms_parents_and_no_other_arms(self):
        self.assertEqual(self.offered(self.primary_teacher), [("Primary", "Primary 3A")])
        share, _ = self.shared(self.primary_teacher, classes=[self.primary3a])
        self.assertEqual(self.listed(share), {self.ada_mother.pk})

        for classes in ([self.primary3b], [self.primary3a, self.primary3b], [self.nursery2], [self.jss2a]):
            with self.subTest(classes=classes):
                self.assertEqual(self.send(self.primary_teacher, classes=classes).status_code, 403)
        self.assertEqual(self.received(self.fola_father), [])

        # The same at Grace, where the same person's name and class are somebody else's.
        theirs, _ = self.shared(self.their_primary_teacher, school=self.grace, classes=[self.their_primary3])
        self.assertEqual(self.listed(theirs, self.grace), {self.their_pupils_mother.pk})
        self.assertEqual(
            self.send(self.their_primary_teacher, school=self.grace, classes=[self.their_class]).status_code, 403
        )

    def test_a_nursery_class_teacher_sends_though_nursery_has_no_subjects(self):
        self.assertEqual(self.offered(self.nursery_teacher), [("Nursery", "Nursery 2")])
        share, _ = self.shared(self.nursery_teacher, classes=[self.nursery2])
        self.assertEqual(self.listed(share), {self.gozie_mother.pk})
        self.assertEqual(self.send(self.nursery_teacher, classes=[self.primary3a]).status_code, 403)
        self.assertEqual(self.received(self.their_pupils_mother, self.grace), [])

    def test_where_subject_teachers_enter_primary_a_row_is_needed_again(self):
        self.setting(PRIMARY, class_teacher=False)
        self.assertEqual(self.offered(self.primary_teacher), [])
        self.assertEqual(self.send(self.primary_teacher, classes=[self.primary3a]).status_code, 403)
        self.shared(self.their_primary_teacher, school=self.grace, classes=[self.their_primary3])

        self.teaches(self.primary_teacher, self.primary3a)
        self.shared(self.primary_teacher, classes=[self.primary3a])

    def test_a_secondary_class_teacher_still_needs_a_row_whatever_the_marks_setting(self):
        self.make_class_teacher(self.other_teacher, self.jss2b)
        for on in (False, True):
            with self.subTest(class_teacher_enters_junior=on):
                self.setting(JUNIOR, class_teacher=on)
                self.assertEqual(self.offered(self.other_teacher), [])
                self.assertEqual(self.send(self.other_teacher, classes=[self.jss2b]).status_code, 403)
        self.shared(self.their_teacher, school=self.grace, classes=[self.their_class])


class ASectionSwitchedOffTests(SectionsSetUp):
    def test_nobody_sends_to_a_section_that_is_off_and_it_comes_back_with_it(self):
        self.teaches(self.other_teacher, self.primary3a)
        self.shared(self.primary_teacher, classes=[self.primary3a])
        self.switch(PRIMARY, False, confirmed=2)

        for user in (self.primary_teacher, self.other_teacher):
            with self.subTest(user=user.username):
                self.assertEqual(self.offered(user), [])
                self.assertEqual(self.send(user, classes=[self.primary3a]).status_code, 403)
        self.look_at(self.principal, "all")
        self.assertEqual(
            {s for s, _ in self.offered(self.principal)}, {"Nursery", "Junior secondary", "Senior secondary"}
        )
        refused = self.send(self.principal, classes=[self.primary3a])
        self.assertEqual((refused.status_code, "not open any more" in refused.json()["detail"]), (422, True))
        # An open class there, which switching off never leaves, is refused by its section.
        with connected_to(self.stmarys):
            ClassGroup.objects.filter(pk=self.primary3a).update(is_active=True, hidden_by_section=False)
        self.assertEqual(self.send(self.primary_teacher, classes=[self.primary3a]).status_code, 403)
        self.assertEqual(self.send(self.principal, classes=[self.primary3a]).status_code, 422)
        # Grace's primary is its own.
        self.shared(self.their_primary_teacher, school=self.grace, classes=[self.their_primary3])

        self.switch(PRIMARY, True)
        self.shared(self.primary_teacher, classes=[self.primary3a])

    def test_what_was_sent_there_before_is_still_the_familys_and_can_be_withdrawn(self):
        share, (url,) = self.shared(self.primary_teacher, classes=[self.primary3a], title="Reading list")
        self.switch(PRIMARY, False, confirmed=2)

        self.assertEqual([s["title"] for s in self.received(self.ada_mother)], ["Reading list"])
        self.assertEqual(self.open(self.ada_mother, url).status_code, 200)
        for choice in ("secondary", "nursery", "all"):
            self.look_at(self.principal, choice)
            self.assertEqual(self.sent(self.principal), {"Reading list"}, f"found while looking at {choice}")
        self.assertEqual(self.ask("post", f"sent/{share}/withdraw/", self.principal, {}).status_code, 200)
        self.assertEqual(self.open(self.ada_mother, url).status_code, 404)
        self.assertEqual(self.sent(self.their_principal, self.grace), set())


class TheSwitcherTests(SectionsSetUp):
    def test_the_picker_groups_by_section_and_follows_the_switcher(self):
        nursery = [("Nursery", "Nursery 2")]
        primary = [("Primary", "Primary 3A"), ("Primary", "Primary 3B")]
        secondary = [("Junior secondary", "JSS 2A"), ("Junior secondary", "JSS 2B"), ("Senior secondary", "SS 1")]
        for choice, classes in (
            ("nursery", nursery), ("primary", primary), ("secondary", secondary), ("all", nursery + primary + secondary)
        ):
            with self.subTest(choice=choice):
                self.look_at(self.principal, choice)
                self.assertEqual(self.offered(self.principal), classes)
        # What is chosen there says nothing at Grace, nor for a colleague.
        self.assertEqual(self.offered(self.vice), secondary)
        self.look_at(self.their_principal, "all", self.grace)
        self.assertEqual(self.offered(self.their_principal, self.grace), [("Primary", "Primary 3A"), ("Junior secondary", "JSS 2A")])

    def test_it_is_a_filter_and_not_a_permission(self):
        self.look_at(self.principal, "nursery")
        share, _ = self.shared(self.principal, classes=[self.jss2a])
        self.assertEqual(self.ask("get", f"sent/{share}/", self.principal).status_code, 200)
        self.assertEqual(self.ask("get", f"sent/{share}/", self.their_principal, school=self.grace).status_code, 404)

    def test_a_teacher_in_two_sections_is_offered_the_one_they_look_at(self):
        self.teaches(self.primary_teacher, self.jss2a)
        self.look_at(self.primary_teacher, "secondary")
        self.assertEqual(self.offered(self.primary_teacher), [("Junior secondary", "JSS 2A")])
        self.look_at(self.primary_teacher, "primary")
        self.assertEqual(self.offered(self.primary_teacher), [("Primary", "Primary 3A")])
        self.assertEqual(self.offered(self.their_primary_teacher, self.grace), [("Primary", "Primary 3A")])

    def test_an_empty_section_says_so_and_a_teacher_of_nothing_is_told_why(self):
        with connected_to(self.stmarys):
            ClassGroup.objects.filter(pk=self.nursery2).update(is_active=False)
        self.look_at(self.vice, "nursery")
        self.assertIn("no class in Nursery", self.overview(self.vice)["no_class"])
        self.assertIn("you need a class you teach", self.overview(self.other_teacher)["no_class"])
        self.assertEqual(self.overview(self.their_teacher, self.grace)["no_class"], "")

    def test_sent_follows_it_and_a_share_to_staff_is_in_every_section(self):
        self.shared(self.principal, title="Staff meeting")
        self.shared(self.primary_teacher, classes=[self.primary3a], title="Reading list")
        self.shared(self.teacher, classes=[self.jss2a], title="Holiday practice")
        self.shared(self.principal, classes=[self.primary3a, self.jss2a], title="Mid term break")
        self.shared(self.their_primary_teacher, school=self.grace, classes=[self.their_primary3], title="Grace's own")

        for choice, titles in (
            ("nursery", {"Staff meeting"}),
            ("primary", {"Staff meeting", "Reading list", "Mid term break"}),
            ("secondary", {"Staff meeting", "Holiday practice", "Mid term break"}),
            ("all", {"Staff meeting", "Reading list", "Holiday practice", "Mid term break"}),
        ):
            with self.subTest(choice=choice):
                self.look_at(self.principal, choice)
                self.assertEqual(self.sent(self.principal), titles)
        self.look_at(self.their_principal, "primary", self.grace)
        self.assertEqual(self.sent(self.their_principal, self.grace), {"Grace's own"})

    def test_what_staff_were_sent_is_listed_whatever_they_look_at(self):
        self.shared(self.principal, title="Staff meeting")
        self.look_at(self.vice, "nursery")
        self.assertEqual([s["title"] for s in self.received(self.vice)], ["Staff meeting"])
        self.assertEqual(self.received(self.their_principal, self.grace), [])


class AFamilyTests(SectionsSetUp):
    def test_a_parent_with_a_child_in_primary_3_and_one_in_jss_2_sees_both(self):
        _, (reading,) = self.shared(self.primary_teacher, classes=[self.primary3a], title="Reading list")
        _, (practice,) = self.shared(self.teacher, classes=[self.jss2a], title="Holiday practice")
        self.shared(self.their_primary_teacher, school=self.grace, classes=[self.their_primary3], title="Grace's own")

        self.assertEqual(
            [(s["title"], s["about"], s["unread"]) for s in self.received(self.ada_mother)],
            [("Holiday practice", "Ada Obi", True), ("Reading list", "Emeka Obi", True)],
        )
        for url in (reading, practice):
            self.assertEqual(self.open(self.ada_mother, url).status_code, 200)
        self.assertEqual([s["title"] for s in self.received(self.bola_father)], ["Holiday practice"])
        self.assertEqual([s["title"] for s in self.received(self.their_pupils_mother, self.grace)], ["Grace's own"])
        self.assertEqual(self.open(self.their_pupils_mother, reading, school=self.grace).status_code, 404)

    def test_a_child_is_a_pupil_in_primary_and_a_student_in_secondary(self):
        self.child("p1", "Pupil One", self.primary3a)
        for n in ("s1", "s2"):
            self.child(n, f"Student {n}", self.jss2a)
        for classes, words in (
            ([self.primary3a], "1 pupil has no parent"),
            ([self.jss2a], "2 students have no parent"),
            ([self.primary3a, self.jss2a], "1 pupil and 2 students have no parent"),
        ):
            with self.subTest(words=words):
                self.assertIn(words, self.send(self.principal, classes=classes).json()["detail"])
        theirs = self.send(self.their_primary_teacher, school=self.grace, classes=[self.their_primary3])
        self.assertEqual(theirs.json()["detail"], "Shared with 1 parent.")
