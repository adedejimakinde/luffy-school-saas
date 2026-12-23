"""Results that are approved or released do not move when the school's settings do.

`results/rules.py`, migration 0045, `docs/grades.md`. One class, 88, 61, 61 and 50, on
each report card: Standard, Ogun State and an Oyo State third term. The bands go from
A1 to F9 to A, B and C, and what follows a tie from 3rd to 4th.

**What is compared is everything a school is shown**: the staff broadsheet, the master
broadsheet, each card's payload and the whole of each printed card, so a new place that
grades or ranks from the live settings fails here without having been named.

**Two schools in every test.** Grace Academy has the same four marks and no approval, so
it is read by the live settings throughout: a change that leaked would show there first.
"""

import re
from decimal import Decimal
from pathlib import Path

from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor

from academics.models import ClassGroup
from accounts.models import Membership, Role
from audit.models import Change
from gradebook.models import Assessment, Score
from results import broadsheet, cards, class_print, cumulative, grades, pdf, revision, rules, services
from results.models import ReleasedCard, ReportCardSettings, ResultSheet, SheetState
from schools.tests.tenants import connected_to

from . import test_card_api as card_api
from . import test_ogun_card as ogun_card
from . import test_oyo_sheet as oyo_sheet

FIRST, SECOND, THIRD = oyo_sheet.FIRST, oyo_sheet.SECOND, oyo_sheet.THIRD

MARKS = (88, 61, 61, 50)
NEW_BANDS = [("80", "A", "Top"), ("60", "B", "Good"), ("0", "C", "Try again")]
OLD_KEY = "A1 75 to 100"
NEW_KEY = "A 80 to 100"


class _FourChildren:
    """Four children at each school, marked `MARKS` in mathematics and nothing else."""

    term = FIRST

    def setUp(self):
        super().setUp()
        for school in (self.stmarys, self.grace):
            with connected_to(school):
                # Only these marks, and no paper left over that nobody has marked.
                # The Oyo sheet's own papers are its template's, and stay.
                Score.objects.all().delete()
                Assessment.objects.filter(part="").delete()
                ReportCardSettings.objects.update_or_create(pk=1, defaults={"show_position": True})
        self.ours = [self.ada, self.bola, *(self._child(self.stmarys, n, f"{n.title()} N") for n in ("chika", "dele"))]
        self.theirs = [self.ngozi, *(self._child(self.grace, n, f"{n.title()} G") for n in ("efe", "femi", "gozie"))]
        for child, mark in zip(self.ours, MARKS):
            self.mark_ours(child, mark)
        for child, mark in zip(self.theirs, MARKS):
            self._mark(self.grace, FIRST, child, "maths", "Exam", mark)

    def mark_ours(self, child, mark):
        self._mark(self.stmarys, FIRST, child, "maths", "Exam", mark)

    # -- the chain ---------------------------------------------------------------

    def approve(self):
        with connected_to(self.stmarys):
            sheet = services.open_sheet(self.group_of(self.stmarys), self.term_of(self.stmarys, self.term), self.principal)
            count = card_api.unmarked.count(sheet.class_group, sheet.term)
            services.submit(sheet, self.teacher, unmarked=count)
            services.check(sheet, self.vp, unmarked=count)
            services.approve(sheet, self.principal, unmarked=count)
            return ResultSheet.objects.get(pk=sheet.pk)

    def change_the_settings(self):
        with connected_to(self.stmarys):
            grades.set_scale_as(self.principal, NEW_BANDS)
            grades.set_tie_rule_as(self.principal, "skipped")

    # -- everything the school is shown --------------------------------------------

    def staff_page(self, school, term_name):
        self.client.force_login(self.staff_of(school)[Role.PRINCIPAL])
        with connected_to(school):
            group, term = self.group_of(school).pk, self.term_of(school, term_name).pk
        answer = self.client.get(
            f"/api/results/classes/{group}/broadsheet/?term_id={term}",
            HTTP_HOST=card_api.HOST if school == self.stmarys else card_api.THEIR_HOST,
        )
        self.assertEqual(answer.status_code, 200, answer.content)
        return answer.json()

    def broadsheets(self, school=None, term_name=None):
        school, term_name = school or self.stmarys, term_name or self.term
        staff = self.staff_page(school, term_name)
        with connected_to(school):
            master = broadsheet.build(self.group_of(school), self.term_of(school, term_name))
        return {
            "staff": {
                r["student_membership_id"]: (r["current_rank"], r["subjects"][0]["current_subject_rank"])
                for r in staff["rows"]
            },
            "ranked": staff["ranked"],
            "master": {r.student_id: (r.position, r.grades, [str(v) for v in r.values]) for r in master.rows},
            "letters": master.letters,
        }

    def printed(self):
        """Each released card as it prints, made afresh as a PDF that was never stored is."""
        out = {}
        with connected_to(self.stmarys):
            for child in self.ours:
                card = cards.card_for(child, self.term_of(self.stmarys, self.term))
                out[child.pk] = (card.position, pdf.html_for(ReleasedCard.objects.get(pk=card.pk)))
        for child in self.ours:
            answer = self.fetch(self.principal, self.stmarys, child, self.term)
            out[child.pk] += (answer.json(),)
        return out

    def previewed(self):
        with connected_to(self.stmarys):
            return class_print.preview_html(
                self.group_of(self.stmarys), self.term_of(self.stmarys, self.term),
                sheet=ResultSheet.objects.get(class_group_id=self.group_id, term_id=self.terms[self.term]),
                by_id=self.principal.pk,
            )

    def letters_of(self, child):
        """Every grade the child's card carries, the year's included."""
        with connected_to(self.stmarys):
            card = cards.card_for(child, self.term_of(self.stmarys, self.term))
            line = card.subject_results.get(subject_id=self.subjects["maths"])
            found = [line.grade_letter, line.grade_remark, line.subject_position, card.position]
        if self.term == THIRD:
            body = self.fetch(self.principal, self.stmarys, child, self.term).json()
            found += [line.cumulative_letter, body["oyo"]["cumulative_grade"]]
        return found

    def assertPlaces(self, sheets, last):
        dele = self.ours[-1].pk
        self.assertEqual(sheets["staff"][dele], (last, last))
        self.assertEqual(sheets["master"][dele][0], last)


class _KeptRules(_FourChildren):
    prints_a_key = True

    def test_the_control_results_not_approved_do_take_the_new_settings(self):
        """Without this the rest could pass because the change changes nothing."""
        grace = self.broadsheets(self.grace, FIRST)
        before = self.broadsheets()
        self.assertPlaces(before, 3)
        self.assertEqual(before["letters"][0], "A1")

        self.change_the_settings()

        after = self.broadsheets()
        self.assertPlaces(after, 4)
        self.assertEqual(after["letters"], ["A", "B", "C"])
        self.assertEqual(self.broadsheets(self.grace, FIRST), grace)

    def test_approved_results_do_not_move_and_go_home_as_they_were_approved(self):
        grace = self.broadsheets(self.grace, FIRST)
        sheet = self.approve()
        before, preview = self.broadsheets(), self.previewed()
        self.assertPlaces(before, 3)

        self.change_the_settings()

        self.assertEqual(self.broadsheets(), before)
        self.assertEqual(self.previewed(), preview)
        with connected_to(self.stmarys):
            services.release(sheet, self.principal)
        self.assertEqual(self.letters_of(self.ours[-1])[:4], ["C6", "Credit", 3, 3])
        self.assertPlaces(self.broadsheets(), 3)
        self.assertEqual(self.broadsheets(self.grace, FIRST), grace)

    def test_released_results_do_not_move(self):
        grace = self.broadsheets(self.grace, FIRST)
        self.release(term_name=self.term)
        before, printed = self.broadsheets(), self.printed()
        self.assertPlaces(before, 3)
        if self.prints_a_key:
            self.assertIn(OLD_KEY, printed[self.ada.pk][1])

        self.change_the_settings()

        self.assertEqual(self.broadsheets(), before)
        self.assertEqual(self.printed(), printed)
        self.assertEqual(self.broadsheets(self.grace, FIRST), grace)

    def test_a_reissue_that_corrects_a_name_moves_nothing_else(self):
        grace = self.broadsheets(self.grace, FIRST)
        self.release(term_name=self.term)
        dele = self.ours[-1]
        before, letters = self.broadsheets(), self.letters_of(dele)
        self.change_the_settings()
        user = Membership.objects.get(pk=dele.pk).user
        user.full_name = "Dele Corrected"
        user.save()

        with connected_to(self.stmarys):
            card = revision.revise(dele, self.term_of(self.stmarys, self.term), self.principal, "The name was misspelt.")
            html = pdf.html_for(card)

        self.assertEqual((card.version, card.student_name), (2, "Dele Corrected"))
        self.assertEqual(self.letters_of(dele), letters)
        self.assertEqual(letters[2:4], [3, 3])
        self.assertEqual(self.broadsheets(), before)
        if self.prints_a_key:
            self.assertIn(OLD_KEY, html)
        self.assertNotIn(NEW_KEY, html)
        self.assertEqual(self.broadsheets(self.grace, FIRST), grace)

    def test_the_migration_moves_no_released_card(self):
        """Back to 0044, where a released class was read by the live bands and the one
        rule there was, and forward again: nothing a family or the school reads moves.

        St Mary's has bands of its own by then, set before anything was approved, so the
        copy it is given has to be its school's and not the ones everybody starts with.
        """
        own = [("70", "A", "Very good"), ("60", "B", "Good"), ("0", "F", "Fail")]
        with connected_to(self.stmarys):
            grades.set_scale_as(self.principal, own)
        self.release(term_name=self.term)
        self.release(self.grace)
        with connected_to(self.stmarys):
            # A second class, approved and not released, and a third still in draft.
            draft = ResultSheet.objects.create(
                class_group=ClassGroup.objects.create(name="JSS 2A", level=2), term_id=self.terms[FIRST]
            ).pk
            approved = ResultSheet.objects.create(
                class_group=ClassGroup.objects.create(name="JSS 3A", level=3), term_id=self.terms[FIRST],
                state=SheetState.APPROVED,
            ).pk
        sheets, printed, letters = self.broadsheets(), self.printed(), [self.letters_of(c) for c in self.ours]
        grace = self.broadsheets(self.grace, FIRST)

        was = {}
        for school in (self.stmarys, self.grace):
            with connected_to(school):
                self.migrate("0044_the_ca_ledger")
                # As the code before 0045 read a released card: its own stored figures,
                # and the key and the year's grade from the school's bands of the day.
                was[school.pk] = [
                    (
                        card.pk, card.position, ", ".join(pdf.grade_key(grades.scale())),
                        getattr(cumulative.grade(card.cumulative_average, bands=grades.scale()), "letter", None),
                        list(card.subject_results.order_by("pk").values_list(
                            "grade_letter", "grade_remark", "subject_position", "cumulative_letter")),
                    )
                    for card in ReleasedCard.objects.order_by("pk")
                ]
                self.migrate_to_the_newest()  # today's code reads what came after 0045 too

        with connected_to(self.stmarys):
            kept = {s.pk: ([b["letter"] for b in s.grade_bands or []], s.tie_rule) for s in ResultSheet.objects.all()}
        for sheet_id, (bands, rule) in kept.items():
            with self.subTest(sheet=sheet_id):
                self.assertEqual((bands, rule), ([], "") if sheet_id == draft else (["A", "B", "F"], "follows_on"))
        self.assertIn(approved, kept)
        with connected_to(self.grace):
            theirs = ResultSheet.objects.get()
            self.assertEqual([b["letter"] for b in theirs.grade_bands][:2], ["A1", "B2"])
        for school in (self.stmarys, self.grace):
            with connected_to(school):
                self.assertTrue(was[school.pk])
                for card_id, position, key, year, lines in was[school.pk]:
                    card = ReleasedCard.objects.get(pk=card_id)
                    bands = rules.of(card.sheet).bands
                    self.assertEqual(card.position, position)
                    self.assertEqual(", ".join(pdf.grade_key(bands)), key)
                    self.assertEqual(
                        getattr(cumulative.grade(card.cumulative_average, bands=bands), "letter", None), year
                    )
                    self.assertEqual(list(card.subject_results.order_by("pk").values_list(
                        "grade_letter", "grade_remark", "subject_position", "cumulative_letter")), lines)
        self.assertEqual(self.broadsheets(), sheets)
        self.assertEqual(self.printed(), printed)
        self.assertEqual([self.letters_of(c) for c in self.ours], letters)
        self.assertEqual(self.broadsheets(self.grace, FIRST), grace)

    def migrate(self, name):
        # The rows this test wrote are in the same transaction as the migration, which
        # Postgres will not alter a table over while their foreign keys are unchecked.
        with connection.cursor() as cursor:
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        MigrationExecutor(connection).migrate([("results", name)])

    def migrate_to_the_newest(self):
        [(_, newest)] = MigrationExecutor(connection).loader.graph.leaf_nodes("results")
        self.migrate(newest)


class StandardCardTests(_KeptRules, card_api.ReportCardApiSetUp):
    pass


class OgunCardTests(_KeptRules, ogun_card.OgunCardSetUp):
    #: The Ogun sheet prints no grade and no key to one.
    prints_a_key = False

    def mark_ours(self, child, mark):
        self.ogun_papers(FIRST, child, "maths", 5, 5, 5, mark - 15 if mark < 80 else 70)
        if mark >= 80:
            with connected_to(self.stmarys):
                Score.objects.filter(student_membership_id=child.pk, assessment__max_score=10).update(value=6)


class OyoThirdTermTests(_KeptRules, oyo_sheet.OyoSetUp):
    """Every term the same, so the year's average is the term's and the tie is in both."""

    term = THIRD

    def setUp(self):
        super().setUp()
        self.release(term_name=FIRST)
        self.release(term_name=SECOND)

    def mark_ours(self, child, mark):
        for term in (FIRST, SECOND, THIRD):
            self.marks(term, child, "maths", oyo_sheet.six(40), mark - 20)

    def test_the_cumulative_position_follows_both_rules(self):
        with connected_to(self.stmarys):
            grades.set_tie_rule_as(self.principal, "skipped")
        self.release(term_name=THIRD)

        with connected_to(self.stmarys):
            third, first = (
                [cards.card_for(c, self.term_of(self.stmarys, t)).position for c in self.ours] for t in (THIRD, FIRST)
            )
        self.assertEqual(third, [1, 2, 2, 4])
        self.assertEqual(first, [1, 2, 2, 3], "released before the change")
        self.assertPlaces(self.broadsheets(), 4)
        # Grace has the same marks and has never chosen.
        self.assertEqual(self.broadsheets(self.grace, FIRST)["staff"][self.theirs[-1].pk], (3, 3))


class CumulativePositionTests(card_api.ReportCardApiSetUp):
    def test_both_rules_with_the_tie_at_the_top_the_middle_and_the_bottom(self):
        """On the figure as printed: 74.996 and 75.00 both print 75.00 and tie."""
        d = Decimal
        for values, follows_on, skipped in (
            ((d("75"), d("74.996"), d("60"), d("50")), [1, 1, 2, 3], [1, 1, 3, 4]),
            ((d("80"), d("75"), d("74.996"), d("50")), [1, 2, 2, 3], [1, 2, 2, 4]),
            ((d("80"), d("76"), d("75"), d("74.996")), [1, 2, 3, 3], [1, 2, 3, 3]),
        ):
            with self.subTest(values=values):
                overall = dict(enumerate(values)) | {9: None}
                self.assertEqual(list(cumulative.rank(overall, "follows_on").values()), follows_on)
                self.assertEqual(list(cumulative.rank(overall, "skipped").values()), skipped)


class TheDatabaseKeepsTheCopyTests(_FourChildren, card_api.ReportCardApiSetUp):
    """Migration 0045's trigger, met without going through the service."""

    def assertRefused(self, **changes):
        with self.assertRaisesMessage(IntegrityError, "the_rules_stay_with_the_sheet"):
            with transaction.atomic():
                ResultSheet.objects.filter(pk=self.sheet.pk).update(**changes)

    def kept(self):
        sheet = ResultSheet.objects.get(pk=self.sheet.pk)
        return sheet.state, sheet.tie_rule, [b["letter"] for b in sheet.grade_bands or []]

    def grace_keeps_nothing(self):
        with connected_to(self.grace):
            self.assertFalse(ResultSheet.objects.exists())
            self.assertFalse(Change.objects.exists())

    def test_nothing_changes_the_copy_of_an_approved_or_a_released_sheet(self):
        self.sheet = self.approve()
        for state in ("approved", "released"):
            with connected_to(self.stmarys):
                before = self.kept()
                self.assertEqual((before[0], before[1], before[2][0]), (state, "follows_on", "A1"))
                for changes in (
                    {"tie_rule": "skipped"},
                    {"tie_rule": ""},
                    {"grade_bands": None},
                    {"grade_bands": []},
                    {"grade_bands": None, "tie_rule": ""},
                ):
                    with self.subTest(state=state, changes=changes):
                        self.assertRefused(**changes)
                self.assertEqual(self.kept(), before)
                if state == "approved":
                    services.release(self.sheet, self.principal)
        self.grace_keeps_nothing()

    def test_only_a_recorded_send_back_clears_it(self):
        self.sheet = self.approve()
        with connected_to(self.stmarys):
            for state in ("draft", "submitted", "checked"):
                with self.subTest(state=state):
                    # No transition row says who did this, so it did not happen.
                    self.assertRefused(state=state)
                    self.assertRefused(state=state, grade_bands=None, tie_rule="")
            self.assertEqual(self.kept()[0], "approved")

            services.send_back(self.sheet, self.principal, "Dele's exam was entered twice.")

            self.assertEqual(self.kept(), ("draft", "", []))
            step = services.history(self.sheet).last()
            log = Change.objects.get(kind="result-rules")
        self.assertEqual((step.to_state, step.actor_id), ("draft", self.principal.pk))
        self.assertEqual((log.action, log.by_id, log.item_id), ("cleared", self.principal.pk, self.sheet.pk))
        self.assertIsNotNone(log.at)
        self.assertEqual(log.before["tie_rule"], "follows_on")
        self.assertEqual(log.before["grade_bands"][0]["letter"], "A1")
        self.assertIn("JSS 1A", log.summary)
        self.grace_keeps_nothing()

    def test_approved_again_it_takes_the_settings_of_that_day(self):
        self.sheet = self.approve()
        self.change_the_settings()
        with connected_to(self.stmarys):
            services.send_back(self.sheet, self.principal, "To use the new grades.")
        self.assertPlaces(self.broadsheets(), 4)
        self.approve()

        with connected_to(self.stmarys):
            self.assertEqual(self.kept(), ("approved", "skipped", ["A", "B", "C"]))
        with connected_to(self.grace):
            self.assertEqual(grades.scale()[0].letter, "A1")

    def test_a_send_back_before_approval_clears_nothing_and_logs_nothing(self):
        with connected_to(self.stmarys):
            sheet = services.open_sheet(self.group_of(self.stmarys), self.term_of(self.stmarys, FIRST), self.principal)
            services.submit(sheet, self.teacher, unmarked=card_api.unmarked.count(sheet.class_group, sheet.term))
            services.send_back(sheet, self.vp, "Check Dele's exam.")
            self.assertFalse(Change.objects.filter(kind="result-rules").exists())
        self.grace_keeps_nothing()

    def test_the_copy_is_the_databases_own_and_not_the_writers(self):
        """A bulk update, or a writer with its own idea, still gets the school's."""
        with connected_to(self.stmarys):
            self.sheet = ResultSheet.objects.create(class_group_id=self.group_id, term_id=self.terms[FIRST])
            ResultSheet.objects.filter(pk=self.sheet.pk).update(
                state="approved", tie_rule="skipped", grade_bands=[{"minimum": "0", "letter": "Z", "remark": ""}]
            )
            self.assertEqual(self.kept()[1:], ("follows_on", [b.letter for b in grades.scale()]))
        self.grace_keeps_nothing()

    def test_a_sheet_not_approved_cannot_carry_a_copy(self):
        with connected_to(self.stmarys):
            self.sheet = ResultSheet.objects.create(class_group_id=self.group_id, term_id=self.terms[FIRST])
            with self.assertRaisesMessage(IntegrityError, "a_sheet_keeps_its_rules_from_approval"):
                with transaction.atomic():
                    ResultSheet.objects.filter(pk=self.sheet.pk).update(tie_rule="skipped")
        self.grace_keeps_nothing()


class NothingReleasedReadsTheLiveSettingsTests(card_api.ReportCardApiSetUp):
    def test_no_module_in_any_app_asks_for_the_live_bands_itself(self):
        """The scale has two readers, the rules module and its own, in the whole project.

        Every app is read and not only this one, so a new page elsewhere (the CA ledger
        was the first) cannot grade by the live settings without failing here.
        """
        root = Path(grades.__file__).parent.parent
        found = {
            str(path.relative_to(root))
            for path in root.glob("*/**/*.py")
            if not {"tests", "migrations", "node_modules"} & set(path.relative_to(root).parts)
            and re.search(r"grades\.scale\(|GradeBand\.objects", path.read_text(encoding="utf-8"))
        }
        self.assertEqual(found, {"results/grades.py", "results/rules.py"})
