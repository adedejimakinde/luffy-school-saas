"""Primary's report card, and the pages that are for JSS and SS only. `docs/sections.md`.

The schools are `academics.tests.test_sections`'. Primary's cards are the Standard card with
the school's own subjects and split; a position is printed only where primary's own switch
is on; and national CA, the CA ledger and the state templates never hold a nursery or
primary pupil.
"""

from django.db import connection

from academics.models import Term
from academics.tests import test_sections as t
from gradebook.models import Assessment
from gradebook.services import set_score
from results import ca_ledger, look, national_ca, ogun, pdf
from results import services as chain
from results.models import CaExam, CardTemplate, ReleasedCard
from schools.sections import PRIMARY
from schools.tests.tenants import connected_to


class ResultsSetUp(t.SectionsSetUp):
    def release(self, slug, name, group, marks=(25, 50)):
        """Mark a class and walk it to its families. The first child does better."""
        with connected_to(self.schools[slug]):
            for code in ("ENG", "MTH"):
                for place, child in enumerate(self.children[slug, name]):
                    papers = Assessment.objects.filter(subject=self.subjects[slug, group, code]).order_by("position")
                    for paper, value in zip(papers, marks):
                        set_score(paper, child, value - 10 * place, by=self.user(slug, "head"))
            sheet = chain.open_sheet(self.groups[slug, name], self.terms[slug], self.user(slug, "head"))
            by = {k: self.user(slug, k) for k in ("admin", "vp", "head")}
            from results import unmarked

            seen = unmarked.count(sheet.class_group, sheet.term)
            chain.submit(sheet, by["admin"], unmarked=seen)
            chain.check(sheet, by["vp"], unmarked=seen)
            chain.approve(sheet, by["head"], unmarked=seen)
            chain.release(sheet, by["head"])
            return [
                ReleasedCard.objects.get(student_membership_id=c.pk) for c in self.children[slug, name]
            ]

    def card_html(self, slug, card):
        with connected_to(self.schools[slug]):
            return pdf.html_for(ReleasedCard.objects.get(pk=card.pk))


class ThePrimaryCardTests(ResultsSetUp):
    def test_it_prints_the_schools_subjects_and_split_on_the_standard_card(self):
        for slug, name in (("hilltop", "Primary 3A"), ("stars", "Primary 1")):
            with self.subTest(school=slug):
                best, _ = self.release(slug, name, PRIMARY)
                self.assertEqual(best.template, CardTemplate.STANDARD)
                self.assertEqual((best.total_scored, best.total_available), (150, 200))
                page = self.card_html(slug, best)
                for printed in ("English Language", "Mathematics", "/30", "/70", name):
                    self.assertIn(printed, page)

    def test_a_school_on_the_state_sheet_still_sends_primary_the_standard_card(self):
        with connected_to(self.schools["hilltop"]):
            ogun.set_template_as(self.user("hilltop", "head"), self.school("hilltop"), CardTemplate.OGUN)
            # The state sheet's four papers replace secondary's two; primary keeps its own.
            for group, kept in ((PRIMARY, True), ("secondary", False)):
                papers = Assessment.objects.filter(subject=self.subjects["hilltop", group, "MTH"])
                names = list(papers.order_by("position").values_list("name", flat=True))
                self.assertEqual(names == ["CA", "Exam"], kept, names)
        primary, _ = self.release("hilltop", "Primary 3A", PRIMARY)
        self.assertEqual(primary.template, CardTemplate.STANDARD)
        self.assertNotIn("Position", self.card_html("hilltop", primary))

    def test_a_school_with_no_secondary_cannot_choose_a_state_sheet(self):
        for template in (CardTemplate.OGUN, CardTemplate.OYO):
            with self.subTest(template), connected_to(self.schools["stars"]):
                with self.assertRaises(ogun.TemplateRefused):
                    ogun.set_template_as(self.user("stars", "head"), self.school("stars"), template)
        with connected_to(self.schools["marys"]):
            row, _ = ogun.set_template_as(self.user("marys", "head"), self.school("marys"), CardTemplate.OGUN)
            self.assertEqual(row.template, CardTemplate.OGUN)


class PrimaryPositionsTests(ResultsSetUp):
    def test_off_until_switched_on_and_apart_from_secondarys(self):
        with connected_to(self.schools["hilltop"]):
            look.set_show_position_as(self.user("hilltop", "head"), self.school("hilltop"), True)
        primary, _ = self.release("hilltop", "Primary 3A", PRIMARY)
        secondary, _ = self.release("hilltop", "JSS 1", "secondary")
        self.assertEqual((primary.position, primary.position_printed), (1, False))
        self.assertTrue(secondary.position_printed)
        self.assertNotIn("1st of 2", self.card_html("hilltop", primary))
        self.assertIn("1st of 2", self.card_html("hilltop", secondary))

        answer = self.post("hilltop", "head", "/setup/sections/primary/", {"form": "positions", "show": "1"})
        self.assertEqual(answer.status_code, 302)
        after, _ = self.release("hilltop", "Primary 3B", PRIMARY)
        self.assertTrue(after.position_printed)
        self.assertIn("1st of 2", self.card_html("hilltop", after))
        # The card already home is as it went, and Little Stars never switched anything.
        self.assertNotIn("1st of 2", self.card_html("hilltop", primary))
        theirs, _ = self.release("stars", "Primary 1", PRIMARY)
        self.assertFalse(theirs.position_printed)


class SecondaryOnlyTests(ResultsSetUp):
    """National CA, the CA ledger and the state sheets: no nursery or primary pupil, ever."""

    def test_national_ca_holds_secondary_pupils_only(self):
        self.release("hilltop", "Primary 3A", PRIMARY)
        self.release("hilltop", "JSS 1", "secondary")
        self.release("marys", "JSS 1", "secondary")
        for slug in ("hilltop", "marys"):
            with self.subTest(school=slug), connected_to(self.schools[slug]):
                term = Term.objects.get(is_current=True)
                classes = national_ca.classes_for()
                self.assertEqual({c.name for c in classes}, {"JSS 1", "SS 3"})
                export = national_ca.build_export(term, classes)
                self.assertEqual(export.included, ["JSS 1"])
                names = {row[export.columns.index("Class")] for row in export.rows}
                self.assertEqual(names, {"JSS 1"})
                said = " ".join(str(vars(p)) for p in national_ca.readiness(term, classes))
                self.assertNotIn("Primary", said)
                self.assertNotIn("Nursery", said)
        with connected_to(self.schools["hilltop"]), self.assertRaises(national_ca.NationalCaRefused):
            national_ca.classes_for(self.groups["hilltop", "Primary 3A"].pk)

    def test_the_ca_ledger_offers_and_takes_secondary_classes_only(self):
        with connected_to(self.schools["hilltop"]):
            # Named as a school might, so the class's own name would let it through.
            from academics import services as academics

            basic = academics.create_class_group("Basic 7", -45, section=PRIMARY)
            self.assertEqual([g.name for g, _ in ca_ledger.classes_offered()], ["JSS 1", "SS 3"])
            for group in (basic, self.groups["hilltop", "Nursery 2"]):
                with self.assertRaises(ca_ledger.CaLedgerRefused):
                    ca_ledger.class_for(CaExam.NECO, group.pk)
            self.assertEqual(ca_ledger.class_for(CaExam.NECO, self.groups["hilltop", "JSS 1"].pk).name, "JSS 1")
        with connected_to(self.schools["marys"]):
            self.assertEqual([g.name for g, _ in ca_ledger.classes_offered()], ["JSS 1", "SS 3"])

    def test_a_school_with_no_secondary_is_refused_the_pages_data(self):
        for path in ("/api/results/national-ca/", "/api/results/ca-ledger/"):
            with self.subTest(path=path):
                self.assertEqual(self.get("stars", "head", path).status_code, 403)
                self.assertEqual(self.get("marys", "head", path).status_code, 200)

    def test_wassce_and_utme_practice_are_offered_to_secondary_levels_only(self):
        from cbt import modes
        from schools.sections import levels_offered

        for slug, expected in (("hilltop", {"junior", "senior"}), ("stars", set()), ("marys", {"junior", "senior"})):
            offered = {lv.section for lv in levels_offered(self.school(slug)) if modes.offers_exam_modes(lv.number)}
            self.assertEqual(offered, expected, slug)

    def test_the_question_bank_lists_primary_and_never_nursery(self):
        from gradebook import assignments
        from gradebook.models import Subject

        school = self.schools["hilltop"]
        with connected_to(school):
            rhymes = Subject.objects.create(name="Rhymes", code="RHY", section="nursery")
            for subject, group in (
                (rhymes, "Nursery 2"), (self.subjects["hilltop", "primary", "MTH"], "Primary 3A"),
            ):
                assignments.assign_as(
                    self.user("hilltop", "head"), school, self.terms["hilltop"], self.groups["hilltop", group],
                    subject, self.staff["hilltop", "subject"],
                )
        connection.set_schema_to_public()
        self.look_at("hilltop", "head", "all")
        listed = {b["subject"] for b in self.get("hilltop", "head", "/api/cbt/banks/").json()["banks"]}
        self.assertIn("Mathematics", listed)
        self.assertNotIn("Rhymes", listed)
        self.assertEqual(self.get("stars", "head", "/api/cbt/banks/").json()["banks"], [])


class TheWholeSchoolsPagesTests(ResultsSetUp):
    """Money reports and the grade scale are the school's, not a section's."""

    def switch_primary_off(self):
        self.assertEqual(
            self.post(
                "hilltop", "admin", "/setup/sections/", {"section": PRIMARY, "on": "", "confirmed": "8"}
            ).status_code,
            302,
        )

    def test_a_debt_in_a_section_that_is_off_is_still_counted_and_its_class_is_not_named(self):
        from fees import services as fees

        for slug, name in (("hilltop", "Primary 3A"), ("stars", "Primary 1")):
            with connected_to(self.schools[slug]):
                fees.charge(
                    self.children[slug, name][0], self.terms[slug], 500_00, narration="School fees",
                    effective_on=self.terms[slug].starts_on,
                )
            connection.set_schema_to_public()
        before = self.get("hilltop", "admin", "/api/money/debtors/").json()
        self.assertEqual([s["title"] for s in before["sections"]], ["Primary 3A"])
        self.switch_primary_off()
        after = self.get("hilltop", "admin", "/api/money/debtors/").json()
        self.assertEqual(after["totals"]["owed_kobo"], before["totals"]["owed_kobo"])
        self.assertEqual([s["key"] for s in after["sections"]], ["none"])
        self.assertFalse([c for c in after["classes"] if c["name"].startswith("Primary")])
        self.assertEqual(
            [s["title"] for s in self.get("stars", "admin", "/api/money/debtors/").json()["sections"]], ["Primary 1"]
        )

    def test_the_grade_settings_name_no_nursery_class_and_none_that_is_off(self):
        from results.settings_api import _open_classes

        def named(slug):
            with connected_to(self.schools[slug]):
                return " ".join(_open_classes())

        self.assertIn("Primary 3A", named("hilltop"))
        self.assertNotIn("Nursery", named("hilltop"))
        self.switch_primary_off()
        self.assertNotIn("Primary", named("hilltop"))
        self.assertIn("JSS 1", named("hilltop"))
        self.assertIn("Primary 1", named("stars"))

    def test_they_carry_no_switcher(self):
        for path in ("/money/", "/results/settings/"):
            self.assertNotIn("section-switch", self.get("hilltop", "admin", path).content.decode(), path)
        self.assertIn("section-switch", self.get("hilltop", "admin", "/home/").content.decode())
