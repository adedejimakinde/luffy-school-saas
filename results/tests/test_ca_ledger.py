"""The CA ledger: what it reads, what its sheets say, what a submission locks (`docs/ca-ledger.md`).

Two schools throughout. St Mary's has three sessions, JSS 1 to JSS 3; Grace has a class
of the same name with a child and approved CA of its own, so every read here can fail
by reaching the wrong school. Each figure is one nothing else on the sheet is.
"""

import csv
import io
import pathlib
from datetime import date
from decimal import Decimal
from fractions import Fraction

from django.conf import settings
from django.db import connection, transaction
from django.test import SimpleTestCase
from openpyxl import load_workbook

from academics import services as academics
from academics.models import ClassGroup, ClassPlacement, Term, TermName
from accounts.models import Role
from accounts.services import enroll_student, grant_membership
from accounts.models import User
from audit.models import Change
from gradebook import services as gradebook
from gradebook.models import Assessment, Score, Subject
from results import ca_ledger, ca_sheets, national_ca, unmarked
from results import services as results_services
from results.models import (
    CaExam,
    CaSheetReopen,
    CaSheetSubmission,
    CaSheetTerm,
    CaYearChoice,
    NationalCaRecordIsKept,
    PriorSchoolCa,
)
from schools.tests.tenants import connected_to

from . import test_national_ca as national
from . import test_oyo_sheet as oyo_sheet

WAEC, NECO = CaExam.WAEC.value, CaExam.NECO.value
FIRST, SECOND, THIRD = TermName.FIRST.value, TermName.SECOND.value, TermName.THIRD.value
S1, S2, S3 = "2023/2024", "2024/2025", "2025/2026"
#: Each term's dates in a session starting in year `y`. All of them are past.
DATES = {
    FIRST: lambda y: (date(y, 9, 15), date(y, 12, 12)),
    SECOND: lambda y: (date(y + 1, 1, 12), date(y + 1, 4, 2)),
    THIRD: lambda y: (date(y + 1, 4, 20), date(y + 1, 7, 24)),
}
CA = "First CA"


class LedgerSetUp(national.NationalSetUp):
    """Ada and Emeka from JSS 1A to JSS 2A, a CA out of 40 each term, and Grace beside them."""

    def setUp(self):
        super().setUp()
        with connected_to(self.stmarys):
            # The timeline below is this module's own, so the shared one's is cleared.
            ClassPlacement.objects.all().delete()
            Assessment.objects.all().delete()
            self.groups = {"JSS 1A": self.jss1a, "JSS 1B": self.jss1b}
            for name, level in (("JSS 2A", 2), ("JSS 3A", 3), ("SS 1A", 4), ("SS 2A", 5), ("SS 3A", 6)):
                self.groups[name] = ClassGroup.objects.create(name=name, level=level)
            for session in (S1, S2):
                for name in DATES:
                    self.a_term(session, name)
            self.a_term(S3, THIRD)
            self.english = Subject.objects.create(name="English Language", code="ENG")
        with connected_to(self.grace):
            gradebook.set_score(
                self.grace_ca, self.grace_child, 13, expected_version=gradebook.ANY_VERSION, by=self.grace_teacher.user
            )
            self.walk(self.grace_group, self.grace_term, self.grace_teacher, self.their_vp, self.their_head)

    # -- building a history ----------------------------------------------------------

    def a_term(self, session, name):
        starts, ends = DATES[name](int(session[:4]))
        return Term.objects.create(session=session, name=name, starts_on=starts, ends_on=ends)

    def term_at(self, session, name) -> Term:
        return Term.objects.get(session=session, name=name)

    def seat(self, children, class_name, session, *names):
        with connected_to(self.stmarys):
            for name in names or DATES:
                for child in children:
                    academics.place_student(self.groups[class_name], self.term_at(session, name), child)

    def sit_down(self, child, class_name, session, *names):
        """A placement written straight in, as one made before the class was approved."""
        with connected_to(self.stmarys):
            for name in names or DATES:
                ClassPlacement.objects.create(
                    class_group=self.groups[class_name], term=self.term_at(session, name), student_membership_id=child.pk
                )

    def paper(self, session, name, subject=None, paper=CA, out_of=40):
        term, subject = self.term_at(session, name), subject or self.maths
        return Assessment.objects.get_or_create(term=term, subject=subject, name=paper, defaults={"max_score": out_of})[0]

    def ca(self, session, name, marks, *, subject=None, paper=CA, out_of=40):
        """`{child: mark}` on one paper, through the marking service."""
        with connected_to(self.stmarys):
            on = self.paper(session, name, subject, paper, out_of)
            for child, value in marks.items():
                gradebook.set_score(on, child, value, expected_version=gradebook.ANY_VERSION, by=self.teacher.user)

    def walk(self, group, term, teacher, vp, head, release=False):
        academics.assign_class_teacher(group, term, teacher, by=head)
        sheet = results_services.open_sheet(group, term, head.user)
        results_services.submit(sheet, teacher.user, unmarked=unmarked.count(group, term))
        results_services.check(sheet, vp.user, unmarked=unmarked.count(group, term))
        results_services.approve(sheet, head.user, unmarked=unmarked.count(group, term))
        if release:
            results_services.release(sheet, head.user)
        return sheet

    def approved(self, class_name, session, *names, release=False):
        with connected_to(self.stmarys):
            return [
                self.walk(self.groups[class_name], self.term_at(session, name), self.teacher, self.vp, self.head, release)
                for name in names or DATES
            ]

    def two_years(self):
        """JSS 1 in S1 and JSS 2 in S2, every term approved, a mark of its own in each."""
        pair = (self.ada, self.emeka)
        self.seat(pair, "JSS 1A", S1)
        self.seat(pair, "JSS 2A", S2)
        for session, marks in ((S1, ((21, 11), (22, 12), (23, 13))), (S2, ((31, 14), (32, 15), (33, 16)))):
            for name, (ada, emeka) in zip(DATES, marks):
                self.ca(session, name, {self.ada: ada, self.emeka: emeka})
        self.approved("JSS 1A", S1)
        self.approved("JSS 2A", S2)

    def prior(self, child, session, name, total, out_of, class_year="jss1", subject=None, school="Hope College"):
        with connected_to(self.stmarys):
            return national_ca.add_prior_ca_as(
                self.head.user, self.stmarys, child, session=session, term_name=name, subject_id=(subject or self.maths).pk,
                ca_total=total, ca_maximum=out_of, previous_school_name=school, previous_school_nsin="NS-HOPE",
                class_year=class_year,
            )

    # -- reading it --------------------------------------------------------------------

    def built(self, class_name="JSS 2A", session=S2, exam=NECO, **more):
        with connected_to(self.stmarys):
            return ca_ledger.build(exam, self.groups[class_name], session, **more)

    def line(self, child, subject=None, sheets=None, **more):
        sheets = sheets or self.built(**more)
        sheet = next((s for s in sheets.sheets if s.subject_id == (subject or self.maths).pk), None)
        return next((x for x in sheet.lines if x.student_id == child.pk), None) if sheet else None

    def scores(self, line):
        """`{(year, term): "score/maximum"}` as the sheet holds them."""
        return {k: f"{e.score}/{e.maximum}" for k, e in line.terms.items()} if line else {}

    def problems(self, sheets):
        with connected_to(self.stmarys):
            return {p.key: p for p in ca_ledger.readiness(sheets)}

    def items(self, sheets, key):
        problem = self.problems(sheets).get(key)
        return [i["text"] for i in problem.items] if problem else []

    def about(self, sheets):
        with connected_to(self.stmarys):
            return ca_sheets.about(sheets, self.stmarys, "Ngozi Eze")

    def table(self, sheets=None):
        """The first subject's rows as dicts under their headings."""
        sheets = sheets or self.built()
        table = ca_sheets.tables(sheets, self.about(sheets))[0]
        return [dict(zip(table.headings, row)) for row in table.rows]

    def submit(self, actor=None, class_name="JSS 2A", session=S2, exam=NECO, subject=None, **more):
        with connected_to(self.stmarys):
            return ca_ledger.submit_as(
                (actor or self.head).user, self.stmarys, exam, self.groups[class_name], session,
                (subject or self.maths).pk, **more,
            )

    def reopen(self, actor=None, reason="One mark was keyed wrong.", class_name="JSS 2A", session=S2, exam=NECO):
        with connected_to(self.stmarys):
            return ca_ledger.reopen_as(
                (actor or self.head).user, self.stmarys, exam, self.groups[class_name], session, self.maths_id, reason
            )

    def which(self, **over):
        return {"exam": NECO, "session": S2, "class_group_id": self.groups["JSS 2A"].pk, "jss3_terms": 0, **over}


# -- which year a class is ---------------------------------------------------------------


class TheYearIsReadFromTheClassNameTests(SimpleTestCase):
    def test_how_schools_write_a_year(self):
        for name, year in (
            ("JSS 1A", "jss1"), ("JSS1 Gold", "jss1"), ("J.S.S. 2", "jss2"), ("JS 3B", "jss3"), ("Junior Secondary 2", "jss2"),
            ("Basic 7", "jss1"), ("Basic 9A", "jss3"), ("SS 1A", "ss1"), ("SSS 2 Science", "ss2"), ("S.S.3", "ss3"),
            ("Senior Secondary School 3", "ss3"), ("Year 7", "jss1"), ("Grade 12", "ss3"), ("Year 10 Red", "ss1"),
            ("Primary 4", None), ("Basic 4", None), ("JSS", None), ("JSS 4", None), ("SS 12", None), ("Year 1", None), ("", None),
        ):
            with self.subTest(name=name):
                self.assertEqual(ca_ledger.year_of(name), year)


# -- the arithmetic -----------------------------------------------------------------------


class EveryTermCountsEquallyTests(LedgerSetUp):
    def test_the_average_of_the_term_percentages_and_not_the_pooled_total(self):
        """Three terms out of 30, 40 and 100: 25.5 of 30 is 85, 20 of 40 is 50, 60 of 100 is 60."""
        self.seat([self.ada], "JSS 1A", S1)
        self.ca(S1, FIRST, {self.ada: 27}, out_of=30)  # 90
        self.ca(S1, SECOND, {self.ada: 20})  # 50
        self.ca(S1, THIRD, {self.ada: 60}, out_of=100)  # 60
        self.approved("JSS 1A", S1)

        line = self.line(self.ada, class_name="JSS 1A", session=S1)
        jss1 = line.years["jss1"]

        self.assertEqual((jss1.score, jss1.maximum), (Decimal(107), Decimal(170)))
        self.assertEqual(ca_ledger.shown(jss1.percentage), Decimal("66.67"))
        self.assertNotEqual(ca_ledger.shown(jss1.percentage), Decimal("62.94"), "the pooled total")

    def test_the_overall_is_the_average_of_every_term_and_not_of_the_years(self):
        self.seat([self.ada], "JSS 1A", S1)
        self.seat([self.ada], "JSS 2A", S2)
        for name in DATES:
            self.ca(S1, name, {self.ada: 40})  # 100 each
        self.ca(S2, FIRST, {self.ada: 0})  # a real zero
        self.approved("JSS 1A", S1)
        self.approved("JSS 2A", S2, FIRST)

        line = self.line(self.ada)

        self.assertEqual(line.years["jss1"].percentage, 100)
        self.assertEqual(line.years["jss2"].percentage, 0)
        self.assertEqual(line.overall, 75, "100, 100, 100 and 0; the average of the years would be 50")

    def test_a_percentage_is_exact_until_it_is_shown_and_then_half_up(self):
        for score, out_of, shown in ((52, 60, "86.67"), (1, 3, "33.33"), (1, 800, "0.13"), (1, 1600, "0.06"), (40, 40, "100.00")):
            with self.subTest(score=score, out_of=out_of):
                value = ca_ledger.shown(Fraction(score) * 100 / out_of)
                self.assertEqual((type(value), str(value)), (Decimal, shown))
        # A hair under a half stays down; one over goes up. No float is asked.
        self.assertEqual(str(ca_ledger.shown(Fraction(125, 1000) - Fraction(1, 10**9))), "0.12")
        self.assertEqual(str(ca_ledger.shown(Fraction(125, 1000) + Fraction(1, 10**9))), "0.13")
        self.assertIsNone(ca_ledger.shown(None))

    def test_the_sheet_shows_the_raw_total_beside_the_percentage(self):
        self.two_years()

        ada = next(r for r in self.table() if r["Student name"] == "Ada Obi")

        self.assertEqual((ada["JSS 1 total"], ada["JSS 1 out of"], ada["JSS 1 %"]), (66, 120, Decimal("55.00")))
        self.assertEqual((ada["JSS 2 total"], ada["JSS 2 out of"], ada["JSS 2 %"]), (96, 120, Decimal("80.00")))
        self.assertEqual((ada["Overall %"], ada["Terms counted"]), (Decimal("67.50"), "6 of 6"))
        # Two places wherever it is read, and no spare zeros on a score.
        sheets = self.built()
        text = ca_sheets.write_csv(ca_sheets.tables(sheets, self.about(sheets))).decode("utf-8-sig")
        self.assertIn(",66,120,55.00,", text)
        answer = self.get(self.head, f"/api/results/ca-ledger/sheet/?exam={NECO}&session={S2}"
                                     f"&class_group_id={self.groups['JSS 2A'].pk}&subject_id={self.maths_id}")
        self.assertEqual(answer.json()["rows"][0][9:12], ["66", "120", "55.00"])


# -- approved records only ---------------------------------------------------------------------


class OnlyApprovedRecordsTests(LedgerSetUp):
    def test_a_draft_score_never_appears_at_any_step_before_approval(self):
        self.two_years()
        self.seat([self.ada], "JSS 3A", S3, FIRST)
        self.ca(S3, FIRST, {self.ada: 39})
        term = self.term

        def ada():
            sheets = self.built("JSS 3A", S3, jss3_terms=2)
            return self.scores(self.line(self.ada, sheets=sheets)), " ".join(
                str(v) for v in self.table(sheets)[0].values()
            )

        with connected_to(self.stmarys):
            academics.assign_class_teacher(self.groups["JSS 3A"], term, self.teacher, by=self.head)
            sheet = results_services.open_sheet(self.groups["JSS 3A"], term, self.head.user)
        steps = (
            ("draft", lambda: None),
            ("submitted", lambda: results_services.submit(sheet, self.teacher.user, unmarked=0)),
            ("checked", lambda: results_services.check(sheet, self.vp.user, unmarked=0)),
        )
        for state, move in steps:
            with connected_to(self.stmarys):
                move()
            with self.subTest(state=state):
                scores, text = ada()
                self.assertNotIn(("jss3", FIRST), scores)
                self.assertNotIn("39", text)
        with connected_to(self.stmarys):
            results_services.approve(sheet, self.head.user, unmarked=0)
        self.assertEqual(ada()[0][("jss3", FIRST)], "39/40")

        with connected_to(self.stmarys):
            results_services.send_back(sheet, self.head.user, "A mark is wrong.")
        self.assertNotIn(("jss3", FIRST), ada()[0], "sent back to draft, it is not approved any more")

    def test_draft_marks_brought_into_a_released_class_are_not_approved(self):
        """Tunde is placed into JSS 1A after its cards went home. Nobody approved his mark."""
        self.seat([self.ada], "JSS 1A", S1, FIRST)
        self.seat([self.tunde], "JSS 1B", S1, FIRST)
        self.ca(S1, FIRST, {self.ada: 21, self.tunde: 37})
        self.approved("JSS 1A", S1, FIRST, release=True)
        with connected_to(self.stmarys):
            ClassPlacement.objects.filter(student_membership_id=self.tunde.pk).update(class_group=self.jss1a)

        sheets = self.built("JSS 1A", S1)

        self.assertEqual(self.scores(self.line(self.ada, sheets=sheets)), {("jss1", FIRST): "21/40"})
        self.assertIsNone(self.line(self.tunde, sheets=sheets))

    def test_a_released_term_is_read_off_the_card_and_not_the_live_marks(self):
        self.seat([self.ada], "JSS 1A", S1, FIRST)
        self.ca(S1, FIRST, {self.ada: 21})
        self.approved("JSS 1A", S1, FIRST, release=True)
        with connected_to(self.stmarys):
            # A paper added after the cards went home is on nobody's card.
            self.paper(S1, FIRST, paper="Late test", out_of=10)

        self.assertEqual(
            self.scores(self.line(self.ada, class_name="JSS 1A", session=S1)), {("jss1", FIRST): "21/40"}
        )

    def test_nothing_here_writes_and_the_statements_do_not_grow_with_the_class(self):
        self.two_years()
        few = self.statements(self.built)
        more = (self.bisi, self.tunde)
        self.seat(more, "JSS 1B", S1)
        for child in more:
            self.sit_down(child, "JSS 2A", S2, THIRD)
        self.assertEqual(len(self.built().roster), 4)
        self.assertEqual(self.statements(self.built), few)

    def statements(self, work):
        from django.test.utils import CaptureQueriesContext

        with connected_to(self.stmarys), CaptureQueriesContext(connection) as seen:
            work()
        wrote = [q["sql"] for q in seen if q["sql"].startswith(("INSERT", "UPDATE", "DELETE"))]
        self.assertEqual(wrote, [])
        return len(seen)


# -- the student and the session, never the class today -----------------------------------------


class ArmsAndRepeatsTests(LedgerSetUp):
    def change_arm(self):
        """Ada: JSS 1A for the first term, whose card went home, then JSS 1B."""
        self.seat([self.ada], "JSS 1A", S1, FIRST)
        self.seat([self.ada], "JSS 1B", S1, SECOND, THIRD)
        self.seat([self.emeka], "JSS 1A", S1)
        for name, mark in zip(DATES, (21, 22, 23)):
            self.ca(S1, name, {self.ada: mark, self.emeka: mark - 10})
        self.approved("JSS 1A", S1, FIRST, release=True)
        self.approved("JSS 1B", S1, SECOND, THIRD)
        self.approved("JSS 1A", S1, SECOND, THIRD)

    def test_a_student_who_changed_arm_keeps_every_term_on_one_sheet(self):
        self.change_arm()

        line = self.line(self.ada, class_name="JSS 1B", session=S1)

        self.assertEqual(
            self.scores(line), {("jss1", FIRST): "21/40", ("jss1", SECOND): "22/40", ("jss1", THIRD): "23/40"}
        )
        self.assertIsNone(self.line(self.ada, class_name="JSS 1A", session=S1), "on one class's sheet, not two")
        self.assertEqual(len(self.scores(self.line(self.emeka, class_name="JSS 1A", session=S1))), 3)

    def test_a_term_whose_card_went_home_is_kept_when_that_very_term_is_moved(self):
        self.change_arm()
        with connected_to(self.stmarys):
            # The move rewrites the term's one placement. JSS 1B's first term is a draft.
            ClassPlacement.objects.filter(
                student_membership_id=self.ada.pk, term=self.term_at(S1, FIRST)
            ).update(class_group=self.jss1b)

        line = self.line(self.ada, class_name="JSS 1B", session=S1)

        self.assertEqual(self.scores(line)[("jss1", FIRST)], "21/40")
        self.assertEqual(line.terms[("jss1", FIRST)].class_name, "JSS 1A")

    def repeat(self):
        """Emeka does JSS 1 in S1, again in S2, then JSS 2 in S3."""
        self.seat([self.emeka], "JSS 1A", S1)
        self.seat([self.emeka], "JSS 1B", S2)
        self.seat([self.emeka], "JSS 2A", S3)
        for session, marks in ((S1, (11, 12, 13)), (S2, (24, 25, 26))):
            for name, mark in zip(DATES, marks):
                self.ca(session, name, {self.emeka: mark})
        self.approved("JSS 1A", S1)
        self.approved("JSS 1B", S2, FIRST, SECOND)

    def test_a_repeated_year_shows_both_sessions_and_uses_the_latest(self):
        self.repeat()

        sheets = self.built("JSS 2A", S3)
        with connected_to(self.stmarys):
            rows = ca_ledger.read([self.emeka.pk]).rows()
            found = ca_ledger.repeats(sheets)
        line = self.line(self.emeka, sheets=sheets)

        self.assertEqual(
            [(r.year, r.session, r.term_name, r.score) for r in rows],
            [("jss1", S1, FIRST, 11), ("jss1", S1, SECOND, 12), ("jss1", S1, THIRD, 13),
             ("jss1", S2, FIRST, 24), ("jss1", S2, SECOND, 25)],
        )
        # The latest session, and its missing third term is not filled from the first time round.
        self.assertEqual(self.scores(line), {("jss1", FIRST): "24/40", ("jss1", SECOND): "25/40"})
        self.assertEqual([(r.sessions, r.used) for r in found], [([S1, S2], S2)])
        self.assertEqual(
            line.notes,
            [f"Repeated JSS 1: {S2} used. In {S1}: first term 11/40, second term 12/40, third term 13/40"],
        )
        self.assertIn(f"{S1} and {S2}", self.items(sheets, "repeated")[0])

    def test_the_school_chooses_the_other_session_with_a_reason_that_is_logged(self):
        self.repeat()
        with connected_to(self.stmarys):
            for reason in ("", "   "):
                with self.assertRaises(ca_ledger.CaLedgerRefused):
                    ca_ledger.choose_session_as(self.head.user, self.stmarys, self.emeka.pk, "jss1", S1, reason)
            with self.assertRaises(ca_ledger.NotAllowed):
                ca_ledger.choose_session_as(self.admin.user, self.stmarys, self.emeka.pk, "jss1", S1, "Why.")
            for year, session in (("jss2", S1), ("jss1", S3), ("jss9", S1), ("jss1", S2)):
                with self.subTest(year=year, session=session), self.assertRaises(ca_ledger.CaLedgerRefused):
                    ca_ledger.choose_session_as(self.head.user, self.stmarys, self.emeka.pk, year, session, "Why.")
            self.assertFalse(CaYearChoice.objects.exists())

            ca_ledger.choose_session_as(
                self.head.user, self.stmarys, self.emeka.pk, "jss1", S1, "He was ill for most of the second."
            )
            logged = Change.objects.get(kind="ca-ledger", action="session-chosen")

        self.assertEqual(
            self.scores(self.line(self.emeka, class_name="JSS 2A", session=S3)),
            {("jss1", FIRST): "11/40", ("jss1", SECOND): "12/40", ("jss1", THIRD): "13/40"},
        )
        self.assertIn("He was ill for most of the second.", logged.summary)
        self.assertEqual((logged.before["session"], logged.after["session"]), (S2, S1))
        self.assertEqual(logged.by_name, "Ngozi Eze")

    def test_a_choice_is_append_only_and_another_schools_student_is_refused(self):
        self.repeat()
        with connected_to(self.stmarys):
            row = ca_ledger.choose_session_as(self.head.user, self.stmarys, self.emeka.pk, "jss1", S1, "Why.")
            with self.assertRaises(NationalCaRecordIsKept):
                row.delete()
            with self.assertRefusedBy("append-only"), transaction.atomic():
                CaYearChoice.objects.filter(pk=row.pk).update(session=S2)
            with self.assertRaisesRegex(ca_ledger.CaLedgerRefused, "not a student of this school"):
                ca_ledger.choose_session_as(self.head.user, self.stmarys, self.grace_child.pk, "jss1", S1, "Why.")


# -- missing terms -----------------------------------------------------------------------------------


class MissingTermsTests(LedgerSetUp):
    def test_a_missing_term_is_blank_never_zero_and_is_listed(self):
        self.two_years()
        self.sit_down(self.bisi, "JSS 2A", S2, SECOND, THIRD)
        sheets = self.built()
        self.assertIsNone(self.line(self.bisi, sheets=sheets), "no CA in the subject, not on its sheet")

        self.prior(self.bisi, S1, FIRST, 30, 40)
        sheets = self.built()
        bisi = next(r for r in self.table(sheets) if r["Student name"] == "Bisi Ade")

        self.assertEqual((bisi["JSS 1 first term CA"], bisi["JSS 1 first term out of"]), (30, 40))
        for heading in ("JSS 1 second term CA", "JSS 1 second term out of", "JSS 2 first term CA", "JSS 2 total", "JSS 2 out of", "JSS 2 %"):
            self.assertIsNone(bisi[heading], heading)
        # One term of 75: the five gaps are not zeros in any average.
        self.assertEqual((bisi["JSS 1 %"], bisi["Overall %"], bisi["Terms counted"]),
                         (Decimal("75.00"), Decimal("75.00"), "1 of 6"))
        text = " ".join(self.items(sheets, "missing-terms"))
        self.assertIn("Bisi Ade: no record for JSS 1 second term, JSS 1 third term, JSS 2 first term", text)
        self.assertIn("Mathematics, JSS 2, Second term 2024/2025: approved with no full CA for Bisi Ade", text)
        self.assertIn("never zero", self.problems(sheets)["missing-terms"].title)

    def test_a_blank_is_empty_in_every_file(self):
        self.seat([self.ada], "JSS 1A", S1, FIRST)
        self.ca(S1, FIRST, {self.ada: 21})
        self.approved("JSS 1A", S1, FIRST)
        sheets = self.built("JSS 1A", S1)
        about = self.about(sheets)
        some = ca_sheets.tables(sheets, about)

        cells = [r for r in csv.reader(io.StringIO(ca_sheets.write_csv(some).decode("utf-8-sig"))) if r and r[0] == "Ada Obi"][0]
        book = load_workbook(io.BytesIO(ca_sheets.write_xlsx(some, title="t"))).active
        row = next(r for r in book.iter_rows(values_only=True) if r[0] == "Ada Obi")

        self.assertEqual(cells[3:9], ["21", "40", "", "", "", ""])
        self.assertEqual(row[3:9], (21, 40, None, None, None, None))
        self.assertIn('<td class="term"></td>', ca_sheets.html_for(sheets, about))
        self.assertNotIn(">0/", ca_sheets.html_for(sheets, about))

    def test_a_ca_with_a_paper_unmarked_is_missing_and_the_check_names_the_child(self):
        self.seat([self.ada, self.emeka], "JSS 1A", S1, FIRST)
        self.ca(S1, FIRST, {self.ada: 21, self.emeka: 22}, out_of=30)
        self.ca(S1, FIRST, {self.emeka: 8}, paper="Second CA", out_of=10)
        self.approved("JSS 1A", S1, FIRST)
        sheets = self.built("JSS 1A", S1)

        self.assertEqual(self.scores(self.line(self.ada, sheets=sheets)), {})
        self.assertEqual(self.scores(self.line(self.emeka, sheets=sheets)), {("jss1", FIRST): "30/40"})
        self.assertIn("approved with no full CA for Ada Obi", " ".join(self.items(sheets, "missing-terms")))

    def test_a_term_with_no_mark_in_any_subject_is_said_once_and_not_once_a_subject(self):
        self.seat([self.ada], "JSS 1A", S1, FIRST, SECOND)
        for subject in (self.maths, self.english):
            self.ca(S1, FIRST, {self.ada: 21}, subject=subject)
            with connected_to(self.stmarys):
                self.paper(S1, SECOND, subject)
        self.approved("JSS 1A", S1, FIRST, SECOND)

        items = self.items(self.built("JSS 1A", S1), "missing-terms")

        self.assertEqual(
            items, ["Ada Obi: approved with no CA in any subject for JSS 1 second term.",
                    "Ada Obi: no record for JSS 1 third term. If they were at another school, add that CA on their record."],
        )

    def test_a_class_not_yet_approved_is_said_once_and_a_term_not_reached_is_not_said(self):
        self.two_years()
        self.seat([self.ada, self.emeka], "JSS 3A", S3, FIRST)
        with connected_to(self.stmarys):
            far = date(2099, 1, 1)
            Term.objects.filter(session=S3, name=SECOND).update(starts_on=far, ends_on=date(2099, 4, 1))
        items = self.items(self.built("JSS 3A", S3, jss3_terms=2), "missing-terms")

        self.assertEqual(len([i for i in items if "JSS 3A, First term 2025/2026" in i and "2 students" in i]), 1, items)
        self.assertNotIn("Second term 2025/2026", " ".join(items))

    def test_a_class_with_every_term_has_nothing_missing(self):
        self.two_years()
        self.assertEqual(self.items(self.built(), "missing-terms"), [])


# -- CA from a previous school -------------------------------------------------------------------------


class TransferInTests(LedgerSetUp):
    def came_in(self, **more):
        """Tunde joins for JSS 2; his JSS 1 CA is Hope College's."""
        self.two_years()
        self.sit_down(self.tunde, "JSS 2A", S2)
        for name, total in zip(DATES, (71, 72, 73)):
            self.prior(self.tunde, S1, name, total, 100, **more)

    def test_it_appears_with_its_source_school_in_every_file_and_the_check(self):
        self.came_in()
        sheets = self.built()
        line, about = self.line(self.tunde, sheets=sheets), self.about(sheets)
        some = ca_sheets.tables(sheets, about)

        self.assertEqual(self.scores(line)[("jss1", SECOND)], "72/100")
        self.assertEqual(line.terms[("jss1", SECOND)].source_school, "Hope College")
        said = "From Hope College (NSIN NS-HOPE): JSS 1 first term, JSS 1 second term, JSS 1 third term"
        self.assertEqual(line.notes, [said])
        printed = ca_sheets.html_for(sheets, about)
        self.assertIn("72/100*", printed)
        self.assertIn("* CA from a previous school.", printed)
        for text in (printed, ca_sheets.write_csv(some).decode("utf-8-sig")):
            self.assertIn(said, text)
        book = load_workbook(io.BytesIO(ca_sheets.write_xlsx(some, title="t"))).active
        self.assertIn(said, [c for row in book.iter_rows(values_only=True) for c in row])
        self.assertEqual(
            self.items(sheets, "transfer-in"), [f"Tunde Cole: JSS 1 ({S1}) CA from Hope College in Mathematics."]
        )

    def test_it_cannot_be_edited(self):
        self.came_in()
        with connected_to(self.stmarys):
            row = PriorSchoolCa.objects.first()
            row.ca_total = 99
            with self.assertRaises(NationalCaRecordIsKept):
                row.save()
            with self.assertRefusedBy("append-only"), transaction.atomic():
                PriorSchoolCa.objects.update(ca_total=99)
            with self.assertRefusedBy("append-only"), transaction.atomic():
                PriorSchoolCa.objects.all().delete()

    def test_a_row_that_does_not_say_its_class_is_counted_back_and_the_check_says_so(self):
        self.came_in(class_year="")
        sheets = self.built()

        self.assertEqual(self.scores(self.line(self.tunde, sheets=sheets))[("jss1", FIRST)], "71/100")
        self.assertIn("JSS 1 was counted back from their class here", self.items(sheets, "transfer-in")[0])

        # A newer row that says the class replaces it.
        self.prior(self.tunde, S1, FIRST, 74, 100, class_year="jss1")
        line = self.line(self.tunde)
        self.assertEqual(self.scores(line)[("jss1", FIRST)], "74/100")
        self.assertFalse(line.terms[("jss1", FIRST)].counted_back)

    def test_the_schools_own_approved_ca_comes_first(self):
        self.two_years()
        self.prior(self.ada, S1, FIRST, 99, 100)

        self.assertEqual(self.scores(self.line(self.ada))[("jss1", FIRST)], "21/40")

    def test_a_row_the_ledger_cannot_place_is_named_and_not_dropped_in_silence(self):
        self.two_years()
        with connected_to(self.stmarys):
            national_ca.add_prior_ca_as(
                self.head.user, self.stmarys, self.ada, session=S1, term_name=FIRST, subject_name="Yoruba Culture",
                ca_total=8, ca_maximum=10, previous_school_name="Hope College", class_year="jss1",
            )
        self.assertIn("Yoruba Culture CA from Hope College", " ".join(self.items(self.built(), "transfer-in")))

    def test_the_form_takes_the_class_and_refuses_one_that_is_not_a_year(self):
        url = f"/api/results/national-ca/students/{self.ada.pk}/prior-ca/"
        payload = {
            "session": S1, "term_name": FIRST, "subject_id": self.maths_id, "ca_total": 31, "ca_maximum": 40,
            "previous_school_name": "Hope College", "class_year": "jss1",
        }
        good = self.send(self.head, "post", url, payload)
        bad = self.send(self.head, "post", url, {**payload, "class_year": "primary 4"})

        self.assertEqual((good.status_code, good.json()["rows"][0]["class_year"]), (200, "JSS 1"))
        self.assertEqual(bad.status_code, 422)


# -- the Oyo State template ------------------------------------------------------------------------------


class OyoTests(oyo_sheet.OyoSetUp):
    """St Mary's on the Oyo State sheet, Grace on the Standard card."""

    def lines(self, school=None, group=None):
        school = school or self.stmarys
        with connected_to(school):
            group = self.group_of(school)
            session = Term.objects.values_list("session", flat=True).first()
            sheets = ca_ledger.build(NECO, group, session)
            about = ca_sheets.about(sheets, school, "The Principal")
            return sheets, about

    def test_ca_is_out_of_30_with_half_marks_exact_and_never_out_of_200(self):
        self.marks(FIRST, self.ada, "maths", oyo_sheet.six(51), 49)  # 25.5; 149 of 200
        self.marks(FIRST, self.bola, "maths", oyo_sheet.six(38), 52)  # 19; 142 of 200
        self.marks(FIRST, self.ada, "english", oyo_sheet.six(47), 63)
        self.marks(FIRST, self.bola, "english", oyo_sheet.six(44), 58)
        for released in (False, True):
            with self.subTest(released=released):
                with connected_to(self.stmarys):
                    if not released:
                        from results import unmarked as counted

                        group, term = self.group_of(self.stmarys), self.term_of(self.stmarys, FIRST)
                        sheet = results_services.open_sheet(group, term, self.principal)
                        results_services.submit(sheet, self.teacher, unmarked=counted.count(group, term))
                        results_services.check(sheet, self.vp, unmarked=counted.count(group, term))
                        results_services.approve(sheet, self.principal, unmarked=counted.count(group, term))
                    else:
                        results_services.release(sheet, self.principal)
                sheets, about = self.lines()
                maths = next(s for s in sheets.sheets if s.subject_name == "Mathematics")
                ada = next(x for x in maths.lines if x.name == "Ada Obi").terms[("jss1", FIRST)]

                self.assertEqual((ada.score, ada.maximum), (Decimal("25.5"), Decimal(30)))
                self.assertIsInstance(ada.score, Decimal)
                self.assertEqual(ada.percentage, 85)
                some = ca_sheets.tables(sheets, about)
                text = ca_sheets.write_csv(some).decode("utf-8-sig")
                printed = ca_sheets.html_for(sheets, about)
                self.assertIn("25.5,30", text)
                self.assertIn(">25.5/30<", printed)
                for where in (text, printed.split("</style>")[1]):
                    self.assertNotRegex(where, r"(?<![\d.])(149|142|200|51|60)(?![\d.])")
                book = load_workbook(io.BytesIO(ca_sheets.write_xlsx(some, title="t")))
                self.assertIn(25.5, [c for row in book["Mathematics"].iter_rows(values_only=True) for c in row])

    def test_a_part_unmarked_is_a_missing_term_and_an_open_day_mark_alone_is_no_subject(self):
        parts = oyo_sheet.six(51)
        parts[3] = None
        self.marks(FIRST, self.ada, "maths", parts, 49)
        self.marks(FIRST, self.ada, "english", [None, None, 8, None, None, None], None)
        self.marks(FIRST, self.bola, "maths", oyo_sheet.six(38), 52)
        self.release()

        sheets, _ = self.lines()

        self.assertEqual([s.subject_name for s in sheets.sheets], ["Mathematics"])
        ada = next(x for x in sheets.sheets[0].lines if x.name == "Ada Obi")
        self.assertEqual((ada.terms, ada.overall), ({}, None))

    def test_the_other_school_reads_its_own_papers(self):
        self.marks(FIRST, self.ada, "maths", oyo_sheet.six(51), 49)
        self.release()
        self.release(self.grace)
        sheets, _ = self.lines(self.grace)
        # Grace has an exam and no CA paper: nothing to put on a sheet, and none of St Mary's.
        self.assertEqual([x.name for s in sheets.sheets for x in s.lines if x.terms], [])


# -- the files -----------------------------------------------------------------------------------------------


class TheSheetsTests(LedgerSetUp):
    def test_the_labels_claim_no_official_form(self):
        self.assertEqual(ca_sheets.PREPARED[WAEC], "Prepared for entry on the WAEC CASS portal")
        self.assertEqual(ca_sheets.PREPARED[NECO], "Prepared for NECO BECE CA entry")
        self.assertEqual(ca_sheets.NOTE, "Each term counts equally, whatever it was marked out of.")

    def test_the_header_says_whose_it_is_and_who_made_it_when(self):
        self.two_years()
        with connected_to(self.stmarys):
            national.national.set_school_numbers_as(
                self.head.user, self.stmarys, nsin="NSIN-SM-1", waec_centre_number="WAEC-77", neco_centre_number="NECO-88"
            )
        sheets = self.built()
        table = ca_sheets.tables(sheets, self.about(sheets))[0]
        header = dict(table.header)

        self.assertEqual(table.title, "Prepared for NECO BECE CA entry")
        self.assertEqual(
            {k: v for k, v in header.items() if k != "Prepared by"},
            {"School": "St Mary's", "NSIN": "NSIN-SM-1", "NECO centre number": "NECO-88",
             "Subject": "Mathematics", "Class": "JSS 2A", "Session": S2},
        )
        self.assertRegex(header["Prepared by"], r"^Ngozi Eze on \S+")

    def test_the_waec_sheet_is_nine_terms_with_the_waec_number(self):
        for class_name, session, marks in (("SS 1A", S1, (21, 22, 23)), ("SS 2A", S2, (24, 25, 26)), ("SS 3A", S3, (27, 28, 29))):
            self.seat([self.ada], class_name, session)
            for name, mark in zip(DATES, marks):
                self.ca(session, name, {self.ada: mark})
            self.approved(class_name, session)
        with connected_to(self.stmarys):
            national.national.set_school_numbers_as(self.head.user, self.stmarys, waec_centre_number="WAEC-77")
        sheets = self.built("SS 3A", S3, WAEC)
        table = ca_sheets.tables(sheets, self.about(sheets))[0]
        row = dict(zip(table.headings, table.rows[0]))

        self.assertEqual(table.title, "Prepared for entry on the WAEC CASS portal")
        self.assertIn(("WAEC centre number", "WAEC-77"), table.header)
        self.assertEqual((row["SS 3 total"], row["SS 3 out of"], row["Terms counted"]), (84, 120, "9 of 9"))
        self.assertEqual(row["Overall %"], Decimal("62.50"))
        self.assertEqual(
            [h for h in table.headings if h.endswith(" CA")],
            [f"SS {y} {t} term CA" for y in (1, 2, 3) for t in ("first", "second", "third")],
        )

    def test_the_column_order_is_one_list_and_every_file_follows_it(self):
        self.two_years()
        sheets = self.built()
        about = self.about(sheets)
        before = ca_sheets.LAYOUT
        self.assertEqual(before, ("name", "nlin", "admission", "years", "overall", "count", "notes"))
        try:
            ca_sheets.LAYOUT = ("admission", "name", "overall", "years")
            table = ca_sheets.tables(sheets, about)[0]
            printed = ca_sheets.html_for(sheets, about)
        finally:
            ca_sheets.LAYOUT = before

        self.assertEqual(table.headings[:4], ["Admission no.", "Student name", "Overall %", "JSS 1 first term CA"])
        self.assertEqual(table.headings[-1], "JSS 2 %")
        self.assertEqual(table.rows[0][:3], ["SM001", "Ada Obi", Decimal("67.50")])
        self.assertLess(printed.index(">SM001<"), printed.index(">Ada Obi<"))

    def test_the_jss_3_terms_are_there_only_when_asked_for_and_never_the_third(self):
        for asked, last in ((0, ("jss2", THIRD)), (1, ("jss3", FIRST)), (2, ("jss3", SECOND)), (3, ("jss3", SECOND))):
            with self.subTest(asked=asked):
                self.assertEqual(ca_ledger.term_slots(NECO, asked)[-1], last)
        self.assertEqual(len(ca_ledger.term_slots(WAEC, 2)), 9)

    def test_one_subject_a_worksheet_one_class_a_file_and_no_nin(self):
        self.two_years()
        self.ids(self.ada, nin=national.ADA_NIN, nlin="NL-ADA")
        for session in (S1, S2):
            for name in DATES:
                with connected_to(self.stmarys):
                    on = self.paper(session, name, self.english)
                    # Entered before approval in real life; written straight in, as an import would be.
                    Score.objects.create(assessment=on, student_membership_id=self.ada.pk, value=38)
        for fmt in ("xlsx", "csv", "pdf"):
            answer = self.send(self.head, "post", "/api/results/ca-ledger/export/", self.which(format=fmt))
            with self.subTest(fmt=fmt):
                self.assertEqual(answer.status_code, 200, answer.content[:300])
                self.assertEqual(answer["Content-Type"], ca_sheets.CONTENT_TYPES[fmt])
                self.assertIn(f'filename="neco-bece-jss-2a-2024-2025.{fmt}"', answer["Content-Disposition"])
                self.assertEqual(answer["Cache-Control"], "private, no-store")
                self.assertNotIn(national.ADA_NIN.encode(), answer.content)
                if fmt == "xlsx":
                    book = load_workbook(io.BytesIO(answer.content))
                    self.assertEqual(book.sheetnames, ["English Language", "Mathematics"])
                    names = [r[0] for r in book["English Language"].iter_rows(values_only=True)]
                    self.assertIn("Ada Obi", names)
                    self.assertNotIn("Emeka Nwosu", names, "he has no English CA")
                    self.assertIn(ca_sheets.NOTE, names)
                if fmt == "csv":
                    text = answer.content.decode("utf-8-sig")
                    self.assertEqual(text.count(ca_sheets.PREPARED[NECO]), 2)
                    self.assertIn("NL-ADA", text)
                    self.assertEqual(text.count(ca_sheets.NOTE), 2)
                if fmt == "pdf":
                    self.assertTrue(answer.content.startswith(b"%PDF"))
        one = self.send(self.head, "post", "/api/results/ca-ledger/export/", self.which(format="csv", subject_id=self.maths_id))
        self.assertNotIn("English", one.content.decode("utf-8-sig"))
        with connected_to(self.stmarys):
            self.assertEqual(Change.objects.filter(kind="ca-ledger", action="exported").count(), 4)
            self.assertNotIn(national.ADA_NIN, str(list(Change.objects.values_list("summary", "after"))))

    def test_a_name_that_begins_like_a_formula_is_text(self):
        self.two_years()
        type(self.ada).objects.filter(pk=self.ada.pk).update(display_name="=1+1")
        sheets = self.built()
        some = ca_sheets.tables(sheets, self.about(sheets))
        book = load_workbook(io.BytesIO(ca_sheets.write_xlsx(some, title="t"))).active
        cell = next(c for row in book.iter_rows() for c in row if c.value == "=1+1")
        self.assertEqual(cell.data_type, "s")
        self.assertNotIn("\n=1+1", ca_sheets.write_csv(some).decode("utf-8-sig").replace("\r", ""))


# -- the readiness check ---------------------------------------------------------------------------------------


class ReadinessTests(LedgerSetUp):
    def test_it_is_the_briefs_list_in_order_and_empty_when_all_is_well(self):
        self.two_years()
        self.assertEqual(list(self.problems(self.built())), ["nsin", "centre", "no-nlin"])
        with connected_to(self.stmarys):
            national.national.set_school_numbers_as(self.head.user, self.stmarys, nsin="N", neco_centre_number="C")
        self.ids(self.ada, nlin="NL-1")
        self.assertEqual(self.items(self.built(), "no-nlin"), ["Emeka Nwosu"])
        self.ids(self.emeka, nlin="NL-2")
        self.assertEqual(self.problems(self.built()), {})

    def test_the_same_ca_for_a_whole_class_is_asked_about(self):
        self.seat([self.ada, self.emeka], "JSS 1A", S1, FIRST, SECOND)
        self.ca(S1, FIRST, {self.ada: 21, self.emeka: 21})
        self.ca(S1, SECOND, {self.ada: 21, self.emeka: 22})
        self.approved("JSS 1A", S1, FIRST, SECOND)

        items = self.items(self.built("JSS 1A", S1), "identical")

        self.assertEqual(len(items), 1)
        self.assertIn("Mathematics, JSS 1 first term: all 2 students have the same CA, 21 out of 40", items[0])

    def test_a_mark_above_its_paper_is_named(self):
        self.seat([self.ada, self.emeka], "JSS 1A", S1, FIRST)
        self.ca(S1, FIRST, {self.ada: 35, self.emeka: 12})
        self.approved("JSS 1A", S1, FIRST)
        with connected_to(self.stmarys):
            # No service lets this through; a paper cut down by hand after marking does.
            Assessment.objects.filter(name=CA, term=self.term_at(S1, FIRST)).update(max_score=30)

        self.assertEqual(
            self.items(self.built("JSS 1A", S1), "out-of-range"),
            ["Ada Obi, Mathematics, JSS 1 first term: First CA is 35, more than it is out of (30)."],
        )


# -- the locks ------------------------------------------------------------------------------------------------------


class SubmittedTests(LedgerSetUp):
    def setUp(self):
        super().setUp()
        self.two_years()

    def rewrite(self, value=5, child=None, session=S1, name=FIRST, paper=CA, subject=None):
        with connected_to(self.stmarys):
            on = self.paper(session, name, subject, paper)
            with transaction.atomic():
                return gradebook.set_score(
                    on, child or self.ada, value, expected_version=gradebook.ANY_VERSION, by=self.teacher.user
                )

    def unapprove(self):
        """Both classes back to draft, so that only the sheet's own lock is left to refuse."""
        from results.models import ResultSheet

        with connected_to(self.stmarys):
            for sheet in ResultSheet.objects.all():
                results_services.send_back(sheet, self.head.user, "Checking.")

    def test_it_records_who_when_and_what_went(self):
        row = self.submit()
        with connected_to(self.stmarys):
            terms = {(t.student_name, t.class_year, t.term_name): (t.score, t.maximum) for t in row.terms.all()}
            logged = Change.objects.get(kind="ca-ledger", action="submitted")

        self.assertEqual((row.marked_by_name, row.class_group_name, row.subject_name), ("Ngozi Eze", "JSS 2A", "Mathematics"))
        self.assertIsNotNone(row.at)
        self.assertEqual(len(terms), 12)
        self.assertEqual(terms[("Ada Obi", "jss2", THIRD)], (33, 40))
        self.assertIn("as submitted", logged.summary)

    def test_every_term_on_the_sheet_is_locked_in_the_service_and_in_the_database(self):
        self.submit()
        self.unapprove()

        for session, name in ((S1, FIRST), (S2, THIRD)):
            with self.subTest(session=session, name=name):
                with self.assertRaises(gradebook.MarksLocked) as caught:
                    self.rewrite(session=session, name=name)
                self.assertEqual(caught.exception.state, "ca-sheet")
                self.assertIn("marked as submitted", str(caught.exception))
                self.assertIn("principal can reopen", str(caught.exception))
        with connected_to(self.stmarys):
            mine = Score.objects.filter(student_membership_id=self.ada.pk, assessment=self.paper(S1, FIRST))
            with self.assertRefusedBy("submitted CA sheet"), transaction.atomic():
                mine.update(value=5)
            with self.assertRefusedBy("submitted CA sheet"), transaction.atomic():
                mine.delete()
            extra = self.paper(S1, FIRST, paper="Extra CA", out_of=10)
            with self.assertRefusedBy("submitted CA sheet"), transaction.atomic():
                Score.objects.create(assessment=extra, student_membership_id=self.ada.pk, value=5)
            self.assertEqual(mine.get().value, 21)

    def test_what_was_not_on_the_sheet_stays_open(self):
        self.submit()
        self.unapprove()

        self.rewrite(35, paper="Exam")
        self.rewrite(9, subject=self.english)
        self.rewrite(9, child=self.bisi_in_jss1())
        self.rewrite(21)  # The same mark again changes nothing, so nothing is refused.

    def bisi_in_jss1(self):
        self.seat([self.bisi], "JSS 1A", S1, FIRST)
        return self.bisi

    def test_the_lock_follows_the_sheet_and_not_the_students_class_today(self):
        self.submit()
        self.unapprove()
        with connected_to(self.stmarys):
            ClassPlacement.objects.filter(student_membership_id=self.ada.pk).update(class_group=self.jss1b)

        with self.assertRaises(gradebook.MarksLocked):
            self.rewrite()
        with connected_to(self.stmarys), self.assertRefusedBy("submitted CA sheet"), transaction.atomic():
            Score.objects.filter(student_membership_id=self.ada.pk).update(value=5)

    def test_only_the_principal_reopens_and_only_with_a_reason_that_is_logged(self):
        self.name_officer()
        self.submit(self.officer)
        self.unapprove()
        for member in (self.officer, self.admin, self.vp, self.teacher):
            with self.subTest(member=member.user.username), self.assertRaises(ca_ledger.NotAllowed):
                self.reopen(member)
        for reason in ("", "  \n"):
            with self.assertRaises(ca_ledger.CaLedgerRefused):
                self.reopen(reason=reason)
        with connected_to(self.stmarys):
            self.assertFalse(CaSheetReopen.objects.exists())
            with self.assertRefusedBy("a_ca_sheet_reopen_says_why"), transaction.atomic():
                CaSheetReopen.objects.create(submission=CaSheetSubmission.objects.get(), by_id=1, by_name="x", reason=" ")
        with self.assertRaises(gradebook.MarksLocked):
            self.rewrite()

        self.reopen()

        self.rewrite(25)
        with connected_to(self.stmarys):
            logged = Change.objects.get(kind="ca-ledger", action="reopened")
        self.assertIn("One mark was keyed wrong.", logged.summary)
        self.assertEqual((logged.by_name, logged.after["reason"]), ("Ngozi Eze", "One mark was keyed wrong."))
        with self.assertRaisesRegex(ca_ledger.CaLedgerRefused, "already open"):
            self.reopen()

    def test_who_marks_it_and_that_twice_is_refused(self):
        for member in (self.admin, self.vp, self.teacher, self.officer):
            with self.subTest(member=member.user.username), self.assertRaises(ca_ledger.NotAllowed):
                self.submit(member)
        self.submit()
        with self.assertRaisesRegex(ca_ledger.CaLedgerRefused, "already marked as submitted"):
            self.submit()

    def test_a_later_term_can_be_marked_and_the_earlier_lock_stays(self):
        self.submit()
        self.seat([self.ada, self.emeka], "JSS 3A", S3, FIRST)
        self.ca(S3, FIRST, {self.ada: 30, self.emeka: 31})
        self.submit(class_name="JSS 3A", session=S3)
        with self.assertRaisesRegex(ca_ledger.CaLedgerRefused, "already marked"):
            self.submit(class_name="JSS 3A", session=S3, jss3_terms=1)
        self.approved("JSS 3A", S3, FIRST)
        sheets = self.built("JSS 3A", S3, jss3_terms=1)
        with connected_to(self.stmarys):
            self.assertTrue(ca_ledger.status_of(sheets)[self.maths_id]["more"])

        self.submit(class_name="JSS 3A", session=S3, jss3_terms=1)
        self.reopen(class_name="JSS 3A", session=S3)
        self.unapprove()

        self.rewrite(9, session=S3)
        with self.assertRaises(gradebook.MarksLocked):
            self.rewrite()  # JSS 2A's own sheet still holds JSS 1.

    def test_ca_from_a_previous_school_and_the_session_choice_are_locked_too(self):
        self.sit_down(self.tunde, "JSS 2A", S2)
        self.prior(self.tunde, "2022/2023", FIRST, 60, 100)
        self.prior(self.tunde, S1, FIRST, 71, 100)
        self.submit()

        with self.assertRaisesRegex(ca_ledger.CaLedgerRefused, "previous school cannot be added"):
            self.prior(self.tunde, S1, SECOND, 72, 100)
        with connected_to(self.stmarys):
            with self.assertRefusedBy("submitted CA sheet"), transaction.atomic():
                PriorSchoolCa.objects.create(
                    student_membership_id=self.tunde.pk, student_name="Tunde Cole", session=S1, term_name=SECOND,
                    subject_id=self.maths_id, subject_name="Mathematics", class_year="jss1", ca_total=1, ca_maximum=2,
                    previous_school_name="Hope College", recorded_by_id=self.head.user.pk, recorded_by_name="Ngozi Eze",
                )
            with self.assertRaisesRegex(ca_ledger.CaLedgerRefused, "cannot change"):
                ca_ledger.choose_session_as(self.head.user, self.stmarys, self.tunde.pk, "jss1", "2022/2023", "Why.")
            with self.assertRefusedBy("submitted CA sheet"), transaction.atomic():
                CaYearChoice.objects.create(
                    student_membership_id=self.tunde.pk, student_name="Tunde Cole", class_year="jss1",
                    session="2022/2023", reason="Why.", by_id=1, by_name="x",
                )
        self.prior(self.tunde, S1, SECOND, 72, 100, subject=self.english)  # Another subject is open.
        self.reopen()
        self.prior(self.tunde, S1, SECOND, 72, 100)
        with connected_to(self.stmarys):
            ca_ledger.choose_session_as(self.head.user, self.stmarys, self.tunde.pk, "jss1", "2022/2023", "Why.")

    def test_the_records_are_never_rewritten(self):
        row = self.submit()
        self.reopen()
        with connected_to(self.stmarys):
            with self.assertRaises(NationalCaRecordIsKept):
                row.delete()
            for model, change in (
                (CaSheetSubmission, {"marked_by_name": "x"}), (CaSheetTerm, {"score": 1}), (CaSheetReopen, {"reason": "x"}),
            ):
                with self.subTest(model=model.__name__):
                    with self.assertRefusedBy("append-only"), transaction.atomic():
                        model.objects.all().update(**change)
                    with self.assertRefusedBy("append-only"), transaction.atomic():
                        model.objects.all()._raw_delete(using="default")

    def test_a_sheet_at_one_school_locks_nothing_at_the_other(self):
        self.submit()
        with connected_to(self.grace):
            self.assertFalse(CaSheetSubmission.objects.exists())
            from results.models import ResultSheet

            results_services.send_back(ResultSheet.objects.get(), self.their_head.user, "One mark is wrong.")
            gradebook.set_score(
                self.grace_ca, self.grace_child, 14, expected_version=gradebook.ANY_VERSION, by=self.grace_teacher.user
            )

    def test_a_setup_cannot_start_again_over_a_submitted_sheet(self):
        from onboarding import again

        self.submit()
        said = "CA has been uploaded to the national portal or recorded from a child's previous school"
        sql = next(sql for sql, words in again._BLOCKERS if words == said)
        with connected_to(self.stmarys), connection.cursor() as cursor:
            cursor.execute(sql)
            self.assertGreater(cursor.fetchone()[0], 0)


# -- who sees it, and whose it is --------------------------------------------------------------------------------------


class WhoAndWhoseTests(LedgerSetUp):
    def setUp(self):
        super().setUp()
        self.two_years()
        self.query = f"exam={NECO}&session={S2}&class_group_id={self.groups['JSS 2A'].pk}"

    def reads(self):
        return (
            "/api/results/ca-ledger/", f"/api/results/ca-ledger/check/?{self.query}",
            f"/api/results/ca-ledger/sheet/?{self.query}&subject_id={self.maths_id}",
        )

    def test_the_principal_the_administrator_and_the_officer_and_nobody_else(self):
        self.name_officer()
        for member in (self.head, self.admin, self.officer):
            for url in self.reads():
                with self.subTest(member=member.user.username, url=url):
                    self.assertEqual(self.get(member, url).status_code, 200)
            answer = self.send(member, "post", "/api/results/ca-ledger/export/", self.which(format="csv"))
            self.assertEqual(answer.status_code, 200)
        for member in (self.teacher, self.vp, self.bursar, self.mama, self.ada):
            name = getattr(member, "username", None) or member.user.username
            for url in self.reads():
                with self.subTest(member=name, url=url):
                    answer = self.get(member, url)
                    self.assertIn(answer.status_code, (401, 403))
                    self.assertNotIn("Emeka", answer.content.decode())
            for path, more in (
                ("export/", {"format": "csv"}), ("submitted/", {"subject_id": self.maths_id}),
                ("reopen/", {"subject_id": self.maths_id, "reason": "x"}),
                ("session/", {"student_membership_id": self.ada.pk, "year": "jss1", "use_session": S1, "reason": "x"}),
            ):
                with self.subTest(member=name, path=path):
                    answer = self.send(member, "post", f"/api/results/ca-ledger/{path}", self.which(**more))
                    self.assertIn(answer.status_code, (401, 403))
        self.client.logout()
        self.assertEqual(self.client.get(self.reads()[0], HTTP_HOST=national.HOST).status_code, 401)

    def test_the_frame_names_nobody_and_the_page_is_reached_from_national_ca(self):
        frame = self.get(self.head, "/results/ca-ledger/")
        self.assertEqual(frame.status_code, 200)
        self.assertNotIn("Ada Obi", frame.content.decode())
        source = (pathlib.Path(settings.BASE_DIR) / "static/national-ca/states.js").read_text(encoding="utf-8")
        self.assertIn('href="/results/ca-ledger/"', source)

    def test_another_schools_records_never_appear(self):
        """Grace's JSS 1A has its own Chidi with 13 of 20, and St Mary's never shows him."""
        with connected_to(self.grace):
            theirs = ca_ledger.build(NECO, self.grace_group, S3)
            text = ca_sheets.write_csv(ca_sheets.tables(theirs, ca_sheets.about(theirs, self.grace, "Hope Eze")))
        self.assertIn(b"Chidi Eze", text)
        self.assertNotIn(b"Ada Obi", text)

        # St Mary's reads its own even when asked for Grace's student by number.
        with connected_to(self.stmarys):
            self.assertEqual(ca_ledger.read([self.grace_child.pk]).rows(), [])
        for fmt in ("csv", "xlsx"):
            answer = self.send(self.head, "post", "/api/results/ca-ledger/export/", self.which(format=fmt))
            self.assertNotIn(b"Chidi", answer.content)
        for url in self.reads():
            self.assertNotIn("Chidi", self.get(self.head, url).content.decode())

        # A principal of one is nobody at the other, by any route.
        for url in self.reads():
            with self.subTest(url=url):
                self.assertIn(self.get(self.their_head, url).status_code, (401, 403))
                self.assertIn(self.get(self.head, url, host=national.THEIR_HOST).status_code, (401, 403))

    def test_the_door_offers_only_classes_that_say_their_year(self):
        with connected_to(self.stmarys):
            ClassGroup.objects.create(name="Primary 5", level=9)
        door = self.get(self.head, "/api/results/ca-ledger/").json()

        self.assertEqual({c["name"]: c["exam"] for c in door["classes"]}["SS 1A"], WAEC)
        self.assertNotIn("Primary 5", [c["name"] for c in door["classes"]])
        self.assertEqual((door["sessions"], door["current_session"]), ([S3, S2, S1], S3))
        self.assertTrue(door["may_reopen"])
        self.assertFalse(self.get(self.admin, "/api/results/ca-ledger/").json()["may_submit"])

    def test_a_refusal_is_a_sentence(self):
        for over in (
            {"exam": "jamb"}, {"class_group_id": 10**9}, {"class_group_id": self.groups["SS 1A"].pk},
            {"session": "1999/2000"}, {"format": "docx"}, {"session": S1},
        ):
            with self.subTest(over=over):
                answer = self.send(self.head, "post", "/api/results/ca-ledger/export/", self.which(**{"format": "csv", **over}))
                self.assertEqual(answer.status_code, 422, answer.content[:200])
                self.assertTrue(answer.json()["detail"].endswith("."))

    def test_submit_and_reopen_over_http_answer_with_the_check_read_again(self):
        post = lambda path, **more: self.send(self.head, "post", f"/api/results/ca-ledger/{path}", self.which(**more))  # noqa: E731

        marked = post("submitted/", subject_id=self.maths_id).json()["subjects"][0]
        self.assertTrue(marked["locked"])
        self.assertEqual((marked["submitted"]["by"], marked["may_submit"]), ("Ngozi Eze", False))
        self.assertEqual(post("reopen/", subject_id=self.maths_id, reason=" ").status_code, 422)
        opened = post("reopen/", subject_id=self.maths_id, reason="Wrong mark.").json()["subjects"][0]
        self.assertFalse(opened["locked"])
        self.assertEqual((opened["reopened"]["reason"], opened["may_submit"]), ("Wrong mark.", True))

    def test_a_student_who_left_during_the_session_is_named_and_not_on_the_sheet(self):
        from academics.models import Departure
        from accounts.services import release_student

        with connected_to(self.stmarys):
            # What `academics.leaving` writes; it refuses a day before the fixture's own joining day.
            release_student(self.emeka, on=date(2025, 5, 6), keep_family_access=True)
            Departure.objects.create(
                student_membership_id=self.emeka.pk, left_on=date(2025, 5, 6), reason="Moved to Ibadan.",
                decided_by_id=self.head.user.pk, student_name="Emeka Nwosu", classes_left="JSS 2A",
            )
            other = ca_ledger.build(NECO, self.jss1a, S1)
        sheets = self.built()

        self.assertIsNone(self.line(self.emeka, sheets=sheets))
        self.assertEqual(sheets.left, [("Emeka Nwosu", date(2025, 5, 6))])
        # He was there for the whole of the session before.
        self.assertIsNotNone(self.line(self.emeka, sheets=other))

    def test_nothing_new_writes_a_dash_a_person_reads_as_punctuation(self):
        base = pathlib.Path(settings.BASE_DIR)
        for path in (
            "results/ca_ledger.py", "results/ca_sheets.py", "results/ca_ledger_api.py", "results/tests/test_ca_ledger.py",
            "results/migrations/0044_the_ca_ledger.py", "results/templates/results/ca_ledger_page.html",
            "results/templates/results/ca_sheet_print.html", "static/ca-ledger/states.js", "static/ca-ledger/app.js",
            "static/ca-ledger/api.js", "static/ca-ledger/ca-ledger.css", "docs/ca-ledger.md",
        ):
            text = (base / path).read_text(encoding="utf-8")
            with self.subTest(path=path):
                self.assertNotIn("\u2014", text)
                self.assertNotIn("\u2013", text)
