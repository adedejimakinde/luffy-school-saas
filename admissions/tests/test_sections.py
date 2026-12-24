"""Admissions and the sections a school runs. `docs/admissions.md`, `docs/sections.md`.

Main's own three schools (`academics.tests.test_sections`): Hilltop runs every section, Little
Stars primary only, St Mary's junior and senior secondary only.
"""

import csv
import io
from datetime import timedelta

from django.utils import timezone

from academics import sections
from academics.models import ClassPlacement
from academics.tests import test_sections as three_schools
from accounts.models import Membership, Role
from admissions import letter, levels, notice, services
from admissions.models import Application, ApplicationEvent
from schools.models import School
from schools.sections import JUNIOR, NURSERY, PRIMARY, SENIOR
from schools.tests.tenants import connected_to

from . import base

NURSERY_2, PRIMARY_1, PRIMARY_3, JSS_1, SS_3 = -96, -49, -47, 1, 6


class AdmittingSetUp(base.Asking, three_schools.SectionsSetUp):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.hilltop, self.stars, self.marys = (self._at(slug) for slug in ("hilltop", "stars", "marys"))

    def _at(self, slug):
        at = base.At()
        at.slug, at.host, at.school = slug, f"{slug}.testserver", self.school(slug)
        at.admin, at.principal = self.user(slug, "admin"), self.user(slug, "head")
        at.term = self.terms[slug]
        at.groups = {name: group for (where, name), group in self.groups.items() if where == slug}
        with connected_to(at.school):
            notice.save_as(at.principal, at.school, base.NOTICE)
        self.open(at, [level.number for level in levels.offered(at.school)])
        return at

    def open(self, at, numbers):
        with connected_to(at.school):
            return services.save_settings_as(
                at.admin, School.objects.get(pk=at.school.pk), is_on=True, open_levels=numbers, closes_on=None,
                reference_letters="", form_fee="", offer_text="",
            )

    def turn(self, at, section, on):
        with connected_to(at.school):
            there = sections.children_in(section)
            sections.switch_as(at.admin, School.objects.get(pk=at.school.pk), section, on, confirmed=there)

    def apply(self, at, level, n=0, **answers):
        return self.an_application(
            at, class_applied_for=str(level), guardian_phone=f"0803 111 {2000 + n}", guardian_email="", **answers
        )

    def offer(self, at, application, level):
        response = self.call(at.principal, at, f"{application.pk}/offer/", {
            "offered_level": level, "resumes_on": (self.today + timedelta(days=60)).isoformat(),
        })
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def listed(self, at, query="", user=None):
        response = self.call(user or at.principal, at, query)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def classes_listed(self, at, query=""):
        return sorted(row["class_applied_for"] for row in self.listed(at, query)["rows"])


class TheClassesOnTheFormTests(AdmittingSetUp):
    def test_a_school_with_only_primary_cannot_receive_a_jss_application(self):
        page = self.page(self.stars).content.decode()
        self.assertIn(">Primary 3</option>", page)
        for word in ("JSS", "SS 1", "Nursery 1"):
            self.assertNotIn(word, page)
        # Whatever the page showed, and whatever its settings say.
        for level in (JSS_1, SS_3, NURSERY_2):
            refused = self.send(self.stars, class_applied_for=str(level))
            self.assertEqual(refused.status_code, 400)
            self.assertContains(refused, 'id="class_applied_for-error"', status_code=400)
            with connected_to(self.stars.school), self.assertRaises(services.Closed):
                services.submit(
                    self.stars.school, {"level": level, "guardian_phone": "+2348031112222"}, nonce=f"n{level}",
                    privacy_notice=notice.current(),
                )
        self.change_settings(self.stars, open_levels=[JSS_1, PRIMARY_3])
        self.assertEqual(self.send(self.stars, class_applied_for=str(JSS_1)).status_code, 400)
        self.assertEqual(self.applications(self.stars), [])
        # The same form is received where secondary is on, and a primary one here.
        self.assertEqual(self.apply(self.marys, JSS_1).section, JUNIOR)
        self.assertEqual(self.apply(self.stars, PRIMARY_3).section, PRIMARY)

    def test_the_settings_offer_the_levels_of_the_sections_that_are_on(self):
        def names(at):
            return [level["label"] for level in self.call(at.admin, at, "settings/").json()["levels"]]

        self.assertEqual(names(self.stars), [f"Primary {n}" for n in range(1, 7)])
        self.assertEqual(names(self.marys), ["JSS 1", "JSS 2", "JSS 3", "SS 1", "SS 2", "SS 3"])
        every = names(self.hilltop)
        for name in ("Nursery 1", "Primary 3", "JSS 1", "SS 3"):
            self.assertIn(name, every)
        saved = self.call(self.stars.admin, self.stars, "settings/", {"is_on": True, "open_levels": [JSS_1]})
        self.assertEqual(saved.status_code, 422, saved.content)

    def test_a_level_is_called_what_the_school_calls_it(self):
        for at in (self.hilltop, self.stars):
            with self.subTest(school=at.school.name):
                with connected_to(at.school):
                    sections.change_as(at.admin, School.objects.get(pk=at.school.pk), PRIMARY, basic=True)
                self.assertContains(self.page(at), f'<option value="{PRIMARY_3}">Basic 3</option>', html=True)
                self.assertEqual(self.apply(at, PRIMARY_3).class_applied_for, "Basic 3")
        self.assertNotContains(self.page(self.marys), "Basic")

    def test_a_form_left_open_while_its_section_is_switched_off_is_refused(self):
        token = self.token(self.hilltop)
        self.turn(self.hilltop, JUNIOR, False)
        self.assertNotContains(self.page(self.hilltop), "JSS 1")
        self.assertEqual(self.send(self.hilltop, token=token, class_applied_for=str(JSS_1)).status_code, 400)
        self.assertEqual(self.applications(self.hilltop), [])
        self.apply(self.marys, JSS_1)
        # Saving the settings meanwhile does not lose what was open, and it is open again after.
        self.open(self.hilltop, [PRIMARY_3])
        self.turn(self.hilltop, JUNIOR, True)
        self.assertEqual(self.apply(self.hilltop, JSS_1).section, JUNIOR)


class AcceptingIntoASectionTests(AdmittingSetUp):
    def form(self, at, a):
        return self.call(at.admin, at, f"{a.pk}/accept/").json()

    def accepted(self, at, a, group):
        return self.call(at.admin, at, f"{a.pk}/accept/", {"class_group_id": at.groups[group].pk, "term_id": at.term.pk})

    def test_a_combined_school_accepts_into_nursery_primary_and_jss(self):
        at = self.hilltop
        cases = (
            (NURSERY_2, "Nursery 2", "Nursery", ["Nursery 2"], "pupil"),
            (PRIMARY_3, "Primary 3B", "Primary", ["Primary 3A", "Primary 3B", "Primary 1", "Primary 6"], "pupil"),
            (JSS_1, "JSS 1", "Junior secondary", ["JSS 1"], "student"),
        )
        for n, (level, group, section, classes, word) in enumerate(cases):
            with self.subTest(section=section):
                a = self.apply(at, level, n, first_name=f"Child{'abc'[n]}")
                self.assertEqual(self.offer(at, a, level)["child_word"], word)
                form = self.form(at, a)
                self.assertEqual((form["section"], [g["label"] for g in form["groups"]]), (section, classes))
                said = self.accepted(at, a, group)
                self.assertEqual(said.status_code, 200, said.content)
                child = Membership.objects.get(pk=said.json()["student_membership_id"])
                self.assertEqual((child.school_id, child.role), (at.school.pk, Role.STUDENT))
                with connected_to(at.school):
                    placed = ClassPlacement.objects.get(student_membership_id=child.pk)
                    self.assertEqual((placed.class_group.name, placed.term_id), (group, at.term.pk))
                again = self.accepted(at, a, group).json()
                self.assertEqual(again["notes"], [f"This applicant was accepted already. No second {word} was made."])
        # And the school that runs one section, into that one.
        a = self.apply(self.stars, PRIMARY_1)
        self.offer(self.stars, a, PRIMARY_1)
        self.assertEqual(self.accepted(self.stars, a, "Primary 1").status_code, 200)

    def test_a_class_of_another_section_is_refused_and_nothing_is_made(self):
        for at, level, wrong, section in (
            (self.hilltop, PRIMARY_3, "JSS 1", "Primary"), (self.hilltop, JSS_1, "Primary 1", "Junior secondary"),
            (self.marys, JSS_1, "SS 3", "Junior secondary"),
        ):
            with self.subTest(school=at.school.name, level=level):
                a = self.apply(at, level, abs(level))
                self.offer(at, a, level)
                before = Membership.objects.count()
                refused = self.accepted(at, a, wrong)
                self.assertEqual(refused.status_code, 422)
                self.assertIn(f"Choose a class in {section}", refused.json()["detail"])
                self.assertEqual(Membership.objects.count(), before)
                self.assertEqual(self.again(at, a).status, "offered")

    def test_a_place_offered_in_another_section_moves_the_application_there(self):
        at = self.hilltop
        a = self.apply(at, NURSERY_2)
        self.offer(at, a, PRIMARY_1)
        a = self.again(at, a)
        self.assertEqual((a.section, a.level, a.class_applied_for, a.offered_class),
                         (PRIMARY, NURSERY_2, "Nursery 2", "Primary 1"))
        self.assertEqual(self.form(at, a)["groups"][0]["label"], "Primary 1")
        for to in ("declined", "new"):
            self.call(at.principal, at, f"{a.pk}/close/", {"to": to})
        self.assertEqual(self.again(at, a).section, NURSERY)
        # A school cannot offer a place in a section it does not run.
        b = self.apply(self.stars, PRIMARY_3)
        refused = self.call(self.stars.principal, self.stars, f"{b.pk}/offer/", {
            "offered_level": JSS_1, "resumes_on": self.today.isoformat(),
        })
        self.assertEqual(refused.status_code, 422)

    def test_the_letter_has_the_levels_name(self):
        for at, level, name in ((self.hilltop, NURSERY_2, "Nursery 2"), (self.stars, PRIMARY_3, "Primary 3"),
                                (self.marys, JSS_1, "JSS 1")):
            with self.subTest(level=name):
                a = self.apply(at, level)
                self.offer(at, a, level)
                with connected_to(at.school):
                    self.assertIn(name, letter.html_for(self.again(at, a), at.school))


class TheSwitcherTests(AdmittingSetUp):
    def setUp(self):
        super().setUp()
        for n, level in enumerate((NURSERY_2, PRIMARY_3, JSS_1, SS_3)):
            self.apply(self.hilltop, level, n)
        self.look_at("hilltop", "head", "all")
        self.apply(self.stars, PRIMARY_3)
        self.apply(self.marys, JSS_1)

    def test_the_list_its_counts_and_its_file_follow_the_switcher(self):
        at = self.hilltop
        for choice, expected, label in (
            ("primary", ["Primary 3"], "Primary"), ("nursery", ["Nursery 2"], "Nursery"),
            ("secondary", ["JSS 1", "SS 3"], "Secondary"), ("all", ["JSS 1", "Nursery 2", "Primary 3", "SS 3"], ""),
        ):
            with self.subTest(choice=choice):
                self.look_at("hilltop", "head", choice)
                found = self.listed(at)
                self.assertEqual(sorted(r["class_applied_for"] for r in found["rows"]), expected)
                self.assertEqual(sum(s["count"] for s in found["statuses"]), len(expected))
                self.assertEqual(sorted(c["value"] for c in found["classes"]), expected)
                self.assertEqual(found["looking_at"], label)
                text = self.call(at.principal, at, "csv/").content.decode("utf-8-sig")
                self.assertEqual(len(list(csv.reader(io.StringIO(text)))), len(expected) + 1)
        # Youngest first in the class list, and one person's choice is not another's.
        self.assertEqual([c["value"] for c in self.listed(at)["classes"]], ["Nursery 2", "Primary 3", "JSS 1", "SS 3"])
        self.look_at("hilltop", "admin", "nursery")
        self.assertEqual(len(self.listed(at)["rows"]), 4)
        # A filter for the eye: the link to one applicant opens whatever is chosen.
        jss = next(a for a in self.applications(at) if a.section == JUNIOR)
        self.assertEqual(self.call(at.principal, at, f"{jss.pk}/").status_code, 200)
        self.assertEqual(self.classes_listed(self.marys), ["JSS 1"])

    def test_the_page_is_in_the_menu_and_only_a_school_of_several_sections_has_a_switcher(self):
        self.look_at("hilltop", "head", "secondary")
        for at, drawn in ((self.hilltop, True), (self.stars, False), (self.marys, False)):
            with self.subTest(school=at.school.name):
                page = self.get(at.slug, "head", "/applicants/").content.decode()
                self.assertIn('href="/applicants/"', page)
                self.assertIs("section-switch" in page, drawn)
                self.assertEqual(self.listed(at)["looking_at"], "Secondary" if drawn else "")

    def test_switching_a_section_off_hides_its_applications_and_deletes_none(self):
        at, other = self.hilltop, self.marys
        jss = next(a for a in self.applications(at) if a.section == JUNIOR)
        self.offer(at, jss, JSS_1)

        def kept():
            with connected_to(at.school):
                return list(Application.objects.order_by("pk").values()), ApplicationEvent.objects.count()

        before = kept()
        self.turn(at, JUNIOR, False)
        self.assertEqual(self.classes_listed(at), ["Nursery 2", "Primary 3", "SS 3"])
        self.assertEqual(self.classes_listed(at, "?class_name=JSS 1"), [])
        self.assertEqual(self.classes_listed(at, f"?q={jss.reference}"), [])
        self.assertNotIn(jss.reference, self.call(at.principal, at, "csv/").content.decode())
        for path, payload in (
            ("", None), ("letter/", None), ("accept/", None), ("papers/photo/", None),
            ("close/", {"to": "withdrawn"}), ("offer/", {"offered_level": SS_3, "resumes_on": self.today.isoformat()}),
            ("fee/", {"received": True, "method": "cash"}),
            ("accept/", {"class_group_id": at.groups["JSS 1"].pk, "term_id": at.term.pk}),
        ):
            with self.subTest(path=path, post=payload is not None):
                self.assertEqual(self.call(at.admin, at, f"{jss.pk}/{path}", payload).status_code, 404)
        self.assertEqual(kept(), before, "Every application and its history is still there.")
        self.assertEqual(self.classes_listed(other), ["JSS 1"])

        self.turn(at, JUNIOR, True)
        self.assertEqual(self.classes_listed(at), ["JSS 1", "Nursery 2", "Primary 3", "SS 3"])
        self.assertEqual(self.call(at.principal, at, f"{jss.pk}/letter/").status_code, 200)
        self.assertEqual(self.call(at.admin, at, f"{jss.pk}/accept/").json()["groups"][0]["label"], "JSS 1")
        self.assertEqual(kept(), before)

    def test_senior_and_junior_are_switched_apart(self):
        self.turn(self.hilltop, SENIOR, False)
        self.assertEqual(self.classes_listed(self.hilltop), ["JSS 1", "Nursery 2", "Primary 3"])
        self.turn(self.marys, SENIOR, False)
        self.assertEqual(self.classes_listed(self.marys), ["JSS 1"])
