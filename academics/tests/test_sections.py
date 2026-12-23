"""The sections a school runs: switching them, who may, and who sees what. `docs/sections.md`.

Three schools, and at least two in every test: **Hilltop** runs nursery, primary and both
halves of secondary; **Little Stars** runs primary only; **St Mary's** runs junior and senior
secondary and has never heard of sections, as every school before them.

The controls (each reverted, seen red, and put back) are listed in `docs/sections.md`.
"""

from datetime import date

from django.db import connection
from django.test import TestCase

from academics import sections
from academics import services as academics
from academics.models import ClassGroup, ClassPlacement, SectionChoice, Term, TermName
from accounts.models import Membership, MembershipStatus, Role, User
from accounts.services import enroll_student, grant_membership
from gradebook.models import Assessment, Score, Subject
from gradebook.services import set_score
from schools import sections as vocabulary
from schools.models import Domain, School
from schools.sections import JUNIOR, NURSERY, PRIMARY, SENIOR
from schools.tests.tenants import connected_to, make_school

PASSWORD = "correct-horse-battery"
HILLTOP, STARS, MARYS = "hilltop.testserver", "stars.testserver", "marys.testserver"

#: `school -> its sections, its classes as (name, level, section)`.
SCHOOLS = {
    "hilltop": (
        "Hilltop School", [NURSERY, PRIMARY, JUNIOR, SENIOR],
        (("Nursery 2", -96, NURSERY), ("Primary 1", -49, PRIMARY), ("Primary 3A", -47, PRIMARY),
         ("Primary 3B", -47, PRIMARY), ("Primary 6", -44, PRIMARY), ("JSS 1", 1, JUNIOR), ("SS 3", 6, SENIOR)),
    ),
    "stars": ("Little Stars", [PRIMARY], (("Primary 1", -49, PRIMARY), ("Primary 6", -44, PRIMARY))),
    "marys": ("St Marys", None, (("JSS 1", 1, JUNIOR), ("SS 3", 6, SENIOR))),
}
#: Who works at every one of them: `key -> role`.
STAFF = {
    "admin": Role.ADMIN, "head": Role.PRINCIPAL, "vp": Role.VICE_PRINCIPAL_ACADEMIC,
    "bursar": Role.BURSAR, "form": Role.TEACHER, "other": Role.TEACHER, "subject": Role.TEACHER,
}


class SectionsSetUp(TestCase):
    """The three schools, with a term, classes, two children a class and staff in each.

    `form` is class teacher of the school's first primary (or secondary) arm: Primary 3A at
    Hilltop, Primary 1 at Little Stars, JSS 1 at St Mary's. `other` keeps Hilltop's Primary
    3B, Little Stars' Primary 6, St Mary's SS 3. `subject` keeps no class.
    """

    FORM = {"hilltop": "Primary 3A", "stars": "Primary 1", "marys": "JSS 1"}
    OTHER = {"hilltop": "Primary 3B", "stars": "Primary 6", "marys": "SS 3"}
    TERM = TermName.FIRST

    @classmethod
    def setUpTestData(cls):
        portal = School(name="Portal", slug="portal", schema_name="public")
        portal.auto_create_schema = False
        portal.save()
        Domain.objects.create(tenant=portal, domain="testserver", is_primary=True)
        cls.schools, cls.staff, cls.groups, cls.children, cls.terms = {}, {}, {}, {}, {}
        cls.subjects, cls.papers = {}, {}
        for slug, (name, runs, classes) in SCHOOLS.items():
            school = make_school(name, slug, slug)
            if runs is not None:
                School.objects.filter(pk=school.pk).update(sections=runs)
                school.refresh_from_db()
            Domain.objects.create(tenant=school, domain=f"{slug}.testserver", is_primary=True)
            cls.schools[slug] = school
            for key, role in STAFF.items():
                cls.staff[slug, key] = grant_membership(
                    User.objects.create_user(f"{slug}-{key}", PASSWORD, full_name=f"{key.title()} {name}"),
                    school, role,
                )
            for group_name, _, _ in classes:
                cls.children[slug, group_name] = [
                    enroll_student(
                        User.objects.create_user(
                            f"{slug}-{group_name}-{n}".replace(" ", ""), None,
                            full_name=f"{first} {slug.title()} {group_name.replace(' ', '')}",
                        ),
                        school,
                    )
                    for n, first in enumerate(("Ada", "Bayo"))
                ]
            with connected_to(school):
                term = Term.objects.create(
                    session="2025/2026", name=cls.TERM, starts_on=date(2025, 9, 15), ends_on=date(2025, 12, 12),
                    is_current=True,
                )
                cls.terms[slug] = term
                for group_name, level, section in classes:
                    group = academics.create_class_group(group_name, level, section=section)
                    cls.groups[slug, group_name] = group
                    for child in cls.children[slug, group_name]:
                        academics.place_student(group, term, child)
                academics.assign_class_teacher(cls.groups[slug, cls.FORM[slug]], term, cls.staff[slug, "form"])
                academics.assign_class_teacher(cls.groups[slug, cls.OTHER[slug]], term, cls.staff[slug, "other"])
                for group in vocabulary.groups(school):
                    if group == NURSERY:
                        continue
                    for subject_name, code in (("English Language", "ENG"), ("Mathematics", "MTH")):
                        subject = Subject.objects.create(name=subject_name, code=code, section=group)
                        cls.subjects[slug, group, code] = subject
                        cls.papers[slug, group, code] = [
                            Assessment.objects.create(
                                term=term, subject=subject, name=paper, max_score=out_of, position=n
                            )
                            for n, (paper, out_of) in enumerate((("CA", 30), ("Exam", 70)), 1)
                        ]
        connection.set_schema_to_public()

    def tearDown(self):
        connection.set_schema_to_public()

    # -- asking ----------------------------------------------------------------

    def user(self, slug, key):
        return self.staff[slug, key].user

    def as_(self, slug, key):
        self.client.force_login(self.user(slug, key))
        return self.client

    def get(self, slug, key, path, host=None):
        response = self.as_(slug, key).get(path, HTTP_HOST=host or f"{slug}.testserver")
        connection.set_schema_to_public()
        return response

    def post(self, slug, key, path, data, host=None):
        response = self.as_(slug, key).post(path, data, HTTP_HOST=host or f"{slug}.testserver")
        connection.set_schema_to_public()
        return response

    def look_at(self, slug, key, choice):
        """What the switcher does, and where it goes."""
        return self.post(slug, key, "/section/", {"section": choice, "next": "/home/"})

    def school(self, slug):
        return School.objects.get(pk=self.schools[slug].pk)

    def switch(self, slug, key, section, on, **more):
        return self.post(slug, key, "/setup/sections/", {"section": section, "on": "1" if on else "", **more})

    def class_names(self, slug, key, path="/api/attendance/where/"):
        body = self.get(slug, key, path).json()
        return [c["name"] for c in body["classes"]]


class ASchoolThatRanBeforeSectionsTests(SectionsSetUp):
    """St Mary's: nothing on any page changes, beside Hilltop, where it does."""

    PAGES = ("/home/", "/register/", "/marking/", "/results/", "/fees/", "/roll/", "/tests/", "/timetable/")

    def test_no_page_mentions_a_section(self):
        for path in self.PAGES:
            with self.subTest(page=path):
                ours = self.get("marys", "head", path).content.decode()
                self.assertNotIn("section-switch", ours)
                for word in ("Nursery", "Primary", "All sections"):
                    self.assertNotIn(word, ours)
        self.assertIn("section-switch", self.get("hilltop", "head", "/home/").content.decode())

    def test_it_runs_junior_and_senior_and_its_view_filters_nothing(self):
        school = self.school("marys")
        self.assertEqual(vocabulary.running(school), (JUNIOR, SENIOR))
        with connected_to(school):
            for key in STAFF:
                view = sections.view_of(self.user("marys", key), school, {STAFF[key].value})
                self.assertIs(view, sections.PLAIN)
        with connected_to(self.schools["hilltop"]):
            view = sections.view_of(self.user("hilltop", "head"), self.school("hilltop"), {Role.PRINCIPAL.value})
            self.assertFalse(view.plain)

    def test_its_view_costs_no_query(self):
        with connected_to(self.schools["marys"]), self.assertNumQueries(0):
            sections.view_of(self.user("marys", "form"), self.schools["marys"], {Role.TEACHER.value})
        with connected_to(self.schools["hilltop"]):
            with self.assertRaises(AssertionError), self.assertNumQueries(0):
                sections.view_of(self.user("hilltop", "form"), self.schools["hilltop"], {Role.TEACHER.value})

    def test_its_menu_is_the_whole_menu(self):
        ours = self.get("marys", "head", "/home/").content.decode()
        for href in ("/results/national-ca/", "/tests/", "/marking/"):
            self.assertIn(f'href="{href}"', ours)


class SwitchingTests(SectionsSetUp):
    def test_only_the_administrator_can_switch(self):
        for key in ("head", "vp", "bursar", "form"):
            with self.subTest(who=key):
                answer = self.switch("hilltop", key, PRIMARY, False, confirmed="8")
                self.assertEqual(answer.status_code, 403)
                self.assertIn(PRIMARY, self.school("hilltop").sections)
        # Another school's administrator is nobody here.
        self.client.force_login(self.user("stars", "admin"))
        answer = self.client.post("/setup/sections/", {"section": NURSERY, "on": ""}, HTTP_HOST=HILLTOP)
        self.assertEqual(answer.status_code, 403)
        self.assertIn(NURSERY, self.school("hilltop").sections)
        # The control: the same press by the administrator goes through.
        self.assertEqual(self.switch("hilltop", "admin", NURSERY, False, confirmed="2").status_code, 302)
        self.assertNotIn(NURSERY, self.school("hilltop").sections)

    def test_off_says_how_many_and_asks_first(self):
        asked = self.switch("hilltop", "admin", PRIMARY, False)
        self.assertEqual(asked.status_code, 409)
        self.assertIn("8", asked.content.decode())
        self.assertIn("pupils", asked.content.decode())
        self.assertIn(PRIMARY, self.school("hilltop").sections)
        # A number that is no longer right is asked again.
        self.assertEqual(self.switch("hilltop", "admin", PRIMARY, False, confirmed="7").status_code, 409)
        self.assertEqual(self.switch("hilltop", "admin", PRIMARY, False, confirmed="8").status_code, 302)
        self.assertNotIn(PRIMARY, self.school("hilltop").sections)
        self.assertEqual(self.school("stars").sections, [PRIMARY], "the other school's own is untouched")

    def _records(self, slug):
        """Everything a switch must not touch, counted."""
        from attendance.models import Register

        with connected_to(self.schools[slug]):
            return {
                "classes": sorted(ClassGroup.objects.values_list("name", flat=True)),
                "placements": ClassPlacement.objects.count(),
                "scores": list(Score.objects.order_by("pk").values_list("pk", "value")),
                "registers": Register.objects.count(),
                "subjects": Subject.objects.count(),
                "papers": Assessment.objects.count(),
                "members": Membership.objects.filter(school=self.schools[slug]).exclude(
                    status=MembershipStatus.ENDED
                ).count(),
            }

    def test_off_hides_and_keeps_and_on_brings_it_all_back(self):
        from attendance.services import take_register

        with connected_to(self.schools["hilltop"]):
            for child in self.children["hilltop", "Primary 3A"]:
                set_score(self.papers["hilltop", PRIMARY, "MTH"][0], child, 20, by=self.user("hilltop", "form"))
            take_register(
                self.groups["hilltop", "Primary 3A"], self.terms["hilltop"], on=date(2025, 9, 17),
                absent_ids=[], by=self.user("hilltop", "form"),
            )
            # A class the school closed itself stays closed when the section comes back.
            academics.create_class_group("Primary 2", -48, section=PRIMARY, is_active=False)
        before, theirs = self._records("hilltop"), self._records("stars")
        self.look_at("hilltop", "head", "all")
        self.assertIn("Primary 3A", self.class_names("hilltop", "head"))

        self.switch("hilltop", "admin", PRIMARY, False, confirmed="8")

        self.assertEqual(self._records("hilltop"), before)
        self.assertEqual(self._records("stars"), theirs)
        self.assertFalse([n for n in self.class_names("hilltop", "head") if n.startswith("Primary")])
        page = self.get("hilltop", "head", "/home/").content.decode()
        self.assertNotIn('value="primary"', page)
        self.assertIn("Primary 1", self.class_names("stars", "head"))

        self.switch("hilltop", "admin", PRIMARY, True)

        self.assertEqual(self._records("hilltop"), before)
        self.assertEqual(
            [n for n in self.class_names("hilltop", "head") if n.startswith("Primary")],
            ["Primary 1", "Primary 3A", "Primary 3B", "Primary 6"],
        )
        with connected_to(self.schools["hilltop"]):
            self.assertFalse(ClassGroup.objects.get(name="Primary 2").is_active)

    def test_a_school_left_with_secondary_only_is_shown_nothing_of_the_others(self):
        """Its nursery and primary are kept, so it is not a school that never had them:
        their classes, papers and subjects must still be left out of every list."""
        self.switch("hilltop", "admin", NURSERY, False, confirmed="2")
        self.switch("hilltop", "admin", PRIMARY, False, confirmed="8")
        self.assertEqual(self.school("hilltop").sections, ["junior", "senior"])

        self.assertEqual(self.class_names("hilltop", "head"), self.class_names("hilltop", "head", "/api/gradebook/where/"))
        self.assertFalse([n for n in self.class_names("hilltop", "head") if n.startswith(("Primary", "Nursery"))])
        with connected_to(self.schools["hilltop"]):
            hidden = ClassGroup.objects.filter(section__in=[NURSERY, PRIMARY])
            self.assertTrue(hidden.exists())
            # Closed as well as filtered: the lists that ask only for open classes follow too.
            self.assertFalse(hidden.filter(is_active=True).exists())
        primary = {p.pk for (slug, group, _), papers in self.papers.items() if slug == "hilltop" and group == PRIMARY for p in papers}
        secondary = {p.pk for (slug, group, _), papers in self.papers.items() if slug == "hilltop" and group == "secondary" for p in papers}
        offered = {a["id"] for a in self.get("hilltop", "head", "/api/gradebook/where/").json()["assessments"]}
        self.assertEqual(offered & (primary | secondary), secondary)
        taught = [s["subject_id"] for s in self.get("hilltop", "head", "/api/teaching/").json()["subjects"]]
        self.assertNotIn(self.subjects["hilltop", PRIMARY, "MTH"].pk, taught)
        self.assertIn(self.subjects["hilltop", "secondary", "MTH"].pk, taught)
        self.assertNotIn("section-switch", self.get("hilltop", "head", "/home/").content.decode())
        # Marys never had another section, and is still not filtered at all.
        self.assertTrue(vocabulary.as_before(self.school("marys")))

    def test_every_switch_is_written_down_with_who_and_when(self):
        from audit.models import Change

        self.switch("hilltop", "admin", NURSERY, False, confirmed="2")
        self.switch("hilltop", "admin", NURSERY, True)
        with connected_to(self.schools["hilltop"]):
            rows = list(Change.objects.filter(kind="section").order_by("pk"))
            self.assertEqual([r.action for r in rows], ["switched-off", "switched-on"])
            self.assertEqual({r.by_id for r in rows}, {self.user("hilltop", "admin").pk})
            self.assertTrue(all(r.at for r in rows))
        with connected_to(self.schools["stars"]):
            self.assertFalse(Change.objects.filter(kind="section").exists())

    def test_the_last_section_cannot_be_switched_off(self):
        answer = self.switch("stars", "admin", PRIMARY, False, confirmed="4")
        self.assertEqual(answer.status_code, 422)
        self.assertEqual(self.school("stars").sections, [PRIMARY])
        self.assertEqual(len(self.school("hilltop").sections), 4)


class ClassesInEachSectionTests(SectionsSetUp):
    def test_a_class_is_added_in_each_section_the_school_runs(self):
        for section, number, arm, name in (
            (NURSERY, -98, "", "Pre-nursery"), (PRIMARY, -46, "A", "Primary 4A"),
            (JUNIOR, 2, "B", "JSS 2B"), (SENIOR, 4, "", "SS 1"),
        ):
            with self.subTest(section=section):
                answer = self.post(
                    "hilltop", "head", f"/setup/sections/{section}/", {"form": "class", "level": number, "arm": arm}
                )
                self.assertEqual(answer.status_code, 302, answer.content[:400])
                with connected_to(self.schools["hilltop"]):
                    self.assertEqual(ClassGroup.objects.get(name=name).section, section)
        with connected_to(self.schools["stars"]):
            self.assertFalse(ClassGroup.objects.filter(name="Primary 4A").exists())

    def test_a_section_that_is_off_takes_no_class(self):
        answer = self.post("stars", "head", "/setup/sections/nursery/", {"form": "class", "level": -98, "arm": ""})
        self.assertEqual(answer.status_code, 302)
        self.assertEqual(answer["Location"], "/setup/sections/")
        with connected_to(self.schools["stars"]):
            self.assertFalse(ClassGroup.objects.filter(section=NURSERY).exists())
        with connected_to(self.schools["hilltop"]):
            self.assertTrue(ClassGroup.objects.filter(section=NURSERY).exists())

    def test_the_school_names_its_nursery_levels_and_primary_as_basic(self):
        self.post("hilltop", "head", "/setup/sections/nursery/", {
            "form": "levels", "name-0": "Creche", "name-1": "Playgroup", "on-1": "1", "name-2": "Nursery 1",
            "on-2": "1", "name-3": "Nursery 2", "on-3": "1", "name-4": "Reception", "on-4": "1",
        })
        self.post("hilltop", "head", "/setup/sections/primary/", {"form": "names", "names": "basic"})
        ours, theirs = self.school("hilltop"), self.school("stars")
        self.assertEqual(
            [lv.name for lv in vocabulary.levels_offered(ours)][:6],
            ["Playgroup", "Nursery 1", "Nursery 2", "Reception", "Basic 1", "Basic 2"],
        )
        self.assertEqual([lv.name for lv in vocabulary.levels_offered(theirs)], [f"Primary {n}" for n in range(1, 7)])
        self.assertEqual(
            [lv.name for lv in vocabulary.levels_offered(self.school("marys"))],
            ["JSS 1", "JSS 2", "JSS 3", "SS 1", "SS 2", "SS 3"],
        )


class WhoSeesWhatTests(SectionsSetUp):
    #: What nursery and primary never show.
    SECONDARY_ONLY = ("/results/national-ca/",)

    def test_a_primary_only_school_sees_no_secondary_feature_and_no_switcher(self):
        page = self.get("stars", "head", "/home/").content.decode()
        self.assertNotIn("section-switch", page)
        for href in self.SECONDARY_ONLY:
            self.assertNotIn(f'href="{href}"', page)
        self.assertEqual(self.get("stars", "head", "/api/results/national-ca/").status_code, 403)
        setup = self.get("stars", "head", "/api/academics/setup/").json()
        self.assertFalse(setup["secondary"])
        # The control: Hilltop's principal, looking at secondary, has both.
        ours = self.get("hilltop", "head", "/home/").content.decode()
        for href in self.SECONDARY_ONLY:
            self.assertIn(f'href="{href}"', ours)

    def test_the_menu_follows_the_chosen_section(self):
        for choice, hidden in ((PRIMARY, self.SECONDARY_ONLY), (NURSERY, (*self.SECONDARY_ONLY, "/marking/", "/tests/"))):
            with self.subTest(choice=choice):
                self.look_at("hilltop", "head", choice)
                page = self.get("hilltop", "head", "/home/").content.decode()
                for href in hidden:
                    self.assertNotIn(f'href="{href}"', page)
        self.look_at("hilltop", "head", "secondary")
        page = self.get("hilltop", "head", "/home/").content.decode()
        self.assertIn('href="/results/national-ca/"', page)
        self.assertIn('href="/results/national-ca/"', self.get("marys", "head", "/home/").content.decode())

    def test_the_switcher_remembers_each_persons_last_choice(self):
        self.look_at("hilltop", "head", PRIMARY)
        self.look_at("hilltop", "bursar", NURSERY)
        self.assertEqual(set(self.class_names("hilltop", "head")), {"Primary 1", "Primary 3A", "Primary 3B", "Primary 6"})
        with connected_to(self.schools["hilltop"]):
            self.assertEqual(
                dict(SectionChoice.objects.values_list("user_id", "choice")),
                {self.user("hilltop", "head").pk: PRIMARY, self.user("hilltop", "bursar").pk: NURSERY},
            )
        with connected_to(self.schools["stars"]):
            self.assertFalse(SectionChoice.objects.exists())

    def test_all_sections_is_the_administrators_and_the_principals_and_is_totals_only(self):
        for key, offered in (("admin", True), ("head", True), ("vp", False), ("bursar", False)):
            with self.subTest(who=key):
                page = self.get("hilltop", key, "/home/").content.decode()
                self.assertEqual("All sections" in page, offered)
                self.look_at("hilltop", key, "all")
                with connected_to(self.schools["hilltop"]):
                    saved = SectionChoice.objects.filter(user_id=self.user("hilltop", key).pk, choice="all").exists()
                self.assertEqual(saved, offered)
        page = self.get("hilltop", "head", "/home/").content.decode()
        self.assertIn("Pupils", page)
        self.assertNotIn("Results by class", page)
        self.assertNotIn("All sections", self.get("stars", "admin", "/home/").content.decode())

    def test_a_teacher_sees_only_the_classes_they_teach_and_no_switcher(self):
        page = self.get("hilltop", "form", "/home/").content.decode()
        self.assertNotIn("section-switch", page)
        self.assertEqual(self.class_names("hilltop", "form"), ["Primary 3A"])
        # A choice posted by hand is not theirs to make.
        self.look_at("hilltop", "form", "secondary")
        self.assertEqual(self.class_names("hilltop", "form"), ["Primary 3A"])
        for name in ("Primary 3B", "JSS 1", "Nursery 2"):
            with self.subTest(asked_for=name):
                group = self.groups["hilltop", name]
                answer = self.get("hilltop", "form", f"/api/attendance/classes/{group.pk}/terms/{self.terms['hilltop'].pk}/2025-09-17/")
                self.assertEqual(answer.status_code, 403)
        self.assertEqual(self.class_names("stars", "form"), ["Primary 1"])

    def test_a_teacher_in_two_sections_gets_the_switcher_for_those_two(self):
        from gradebook import assignments

        with connected_to(self.schools["hilltop"]):
            assignments.assign_as(
                self.user("hilltop", "head"), self.schools["hilltop"], self.terms["hilltop"],
                self.groups["hilltop", "JSS 1"], self.subjects["hilltop", "secondary", "MTH"],
                self.staff["hilltop", "form"],
            )
        page = self.get("hilltop", "form", "/home/").content.decode()
        self.assertIn('value="primary"', page)
        self.assertIn('value="secondary"', page)
        self.assertNotIn('value="nursery"', page)
        self.assertNotIn("section-switch", self.get("stars", "form", "/home/").content.decode())

    def test_another_schools_classes_and_pupils_are_never_shown(self):
        self.look_at("hilltop", "head", "all")
        for path in ("/api/attendance/where/", "/api/enrolment/roll/", "/api/results/chain/", "/api/fees/classes/"):
            with self.subTest(path=path):
                mine = self.get("hilltop", "head", path)
                self.assertNotIn("Stars", mine.content.decode())
                self.assertEqual(self.get("hilltop", "head", path, host=STARS).status_code, 403)

    def test_the_section_shows_in_the_page_head_where_scores_are_entered(self):
        self.assertEqual(
            self.get("hilltop", "form", "/api/gradebook/where/").json()["term"],
            f"Primary · {self.terms['hilltop']}",
        )
        self.assertEqual(self.get("marys", "form", "/api/gradebook/where/").json()["term"], str(self.terms["marys"]))

    def test_nursery_says_its_report_is_coming(self):
        self.look_at("hilltop", "head", NURSERY)
        chain = self.get("hilltop", "head", "/api/results/chain/").json()
        self.assertTrue(chain["nursery"])
        self.assertEqual(chain["rows"], [])
        self.assertFalse(self.get("stars", "head", "/api/results/chain/").json()["nursery"])
        for slug, name, nursery in (("hilltop", "Nursery 2", True), ("hilltop", "Primary 1", False), ("stars", "Primary 1", False)):
            child = self.children[slug, name][0]
            self.client.force_login(child.user)
            answer = self.client.get("/api/results/cards/", HTTP_HOST=f"{slug}.testserver")
            connection.set_schema_to_public()
            self.assertEqual([c["nursery"] for c in answer.json()["children"]], [nursery], name)

    def test_a_nursery_teachers_first_steps_do_not_ask_for_marks(self):
        school = self.schools["hilltop"]
        with connected_to(school):
            academics.assign_class_teacher(
                self.groups["hilltop", "Nursery 2"], self.terms["hilltop"], self.staff["hilltop", "subject"]
            )
        connection.set_schema_to_public()
        for key, marks in (("subject", False), ("form", True)):
            page = self.get("hilltop", key, "/home/").content.decode()
            self.assertIn("tap each pupil present or absent", page, key)
            (self.assertIn if marks else self.assertNotIn)("Pick a class and a paper", page)
        self.assertIn("tap each student present or absent", self.get("marys", "form", "/home/").content.decode())


class PromotionBetweenSectionsTests(SectionsSetUp):
    TERM = TermName.THIRD

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for slug, school in cls.schools.items():
            with connected_to(school):
                Term.objects.create(
                    session="2026/2027", name=TermName.FIRST, starts_on=date(2026, 9, 14), ends_on=date(2026, 12, 11)
                )

    def suggested(self, slug):
        """`class -> where its children go`, as the promotion page suggests it."""
        body = self.get(slug, "head", "/api/academics/promotion/").json()
        self.assertIsNone(body["problem"])
        names = {t["class_group_id"]: t["name"] for t in body["targets"]}
        return {
            c["name"]: "graduate" if c["graduate"] else names.get(c["destination_id"]) for c in body["classes"]
        }

    def test_nursery_2_to_primary_1_and_primary_6_to_jss_1_in_a_combined_school(self):
        suggested = self.suggested("hilltop")
        self.assertEqual(suggested["Nursery 2"], "Primary 1")
        self.assertEqual(suggested["Primary 6"], "JSS 1")
        self.assertEqual(suggested["SS 3"], "graduate")
        self.assertEqual(self.suggested("marys"), {"JSS 1": "SS 3", "SS 3": "graduate"}, "as it always was")

    def test_primary_6_graduates_in_a_primary_only_school(self):
        self.assertEqual(self.suggested("stars"), {"Primary 1": None, "Primary 6": "graduate"})
        self.assertNotEqual(self.suggested("hilltop")["Primary 6"], "graduate")

    def test_the_principals_decision_moves_them(self):
        """Primary 6 to JSS 1 at Hilltop, and out as graduates at Little Stars."""
        from academics import promotion
        from results import sessions

        for slug, graduate in (("hilltop", False), ("stars", True)):
            school, head = self.schools[slug], self.user(slug, "head")
            pupils = self.children[slug, "Primary 6"]
            with connected_to(school):
                term = Term.objects.get(is_current=True)
                for row in promotion.review().classes:
                    # A class whose next one the school has not opened stays where it is.
                    decided = (
                        "graduated" if row.suggested_graduate else "promoted" if row.suggested_class else "repeated"
                    )
                    for child in row.children:
                        member = Membership.objects.get(pk=child.membership_id)
                        sessions.decide(member, term.session, decided, note="Decided", by=head)
            body = self.get(slug, "head", "/api/academics/promotion/").json()
            plan = [
                {
                    "class_group_id": c["class_group_id"],
                    # The page asks for a class even where nobody moves up; any will do.
                    "destination_id": c["destination_id"] or (
                        None if c["graduate"]
                        else next(x["class_group_id"] for x in body["targets"] if x["class_group_id"] != c["class_group_id"])
                    ),
                    "graduate": c["graduate"],
                    "children": {str(k["membership_id"]): k["action"] for k in c["children"]},
                }
                for c in body["classes"]
            ]
            answer = self.as_(slug, "head").post(
                "/api/academics/promotion/", data={"classes": plan}, content_type="application/json",
                HTTP_HOST=f"{slug}.testserver",
            )
            connection.set_schema_to_public()
            with self.subTest(school=slug):
                if answer.status_code != 200:
                    self.fail(answer.content.decode()[:600])
                ended = {Membership.objects.get(pk=p.pk).status == MembershipStatus.ENDED for p in pupils}
                self.assertEqual(ended, {graduate})
                with connected_to(school):
                    landed = set(
                        ClassPlacement.objects.filter(
                            term__session="2026/2027", student_membership_id__in=[p.pk for p in pupils]
                        ).values_list("class_group__name", flat=True)
                    )
                self.assertEqual(landed, set() if graduate else {"JSS 1"})


class TheLevelNumbersTests(TestCase):
    """Plain functions, no school needed: the numbers sections, groups and names agree on."""

    def test_each_level_number_is_its_own_sections(self):
        school = School(name="X", sections=list(vocabulary.SECTIONS))
        for section in vocabulary.SECTIONS:
            for level in vocabulary.levels(school, section):
                self.assertEqual(vocabulary.group_of_level(level.number), vocabulary.group_of(section), level)
        numbers = [lv.number for lv in vocabulary.levels_offered(school)]
        self.assertEqual(numbers, sorted(set(numbers)))

    def test_a_secondary_class_is_junior_or_senior_by_its_name(self):
        for name, level, section in (
            ("JSS 1A", 0, JUNIOR), ("Basic 8", 0, JUNIOR), ("SS 2 Science", 0, SENIOR), ("SSS 3", 9, SENIOR),
            ("Year 12", 6, SENIOR), ("Year 7", 1, JUNIOR),
        ):
            self.assertEqual(vocabulary.secondary_section(name, level), section, name)
