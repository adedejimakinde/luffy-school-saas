"""Entering the Oyo State sheet: Open Day, the register fill, the papers, promotion.

`docs/oyo-template.md`. Two schools in every test, on `test_oyo_sheet.OyoSetUp`:
St Mary's on the Oyo State template, Grace on the Standard card.
"""

import json
from datetime import date, timedelta

from academics.models import Term
from accounts.models import Role
from gradebook import attendance_fill, curriculum, open_day
from gradebook import services as gradebook
from gradebook.models import Assessment, PaperPart, Score
from results import cards, sessions
from results.models import PromotionDecision, PromotionStatus
from schools.tests.tenants import connected_to

from . import test_card_api as card_api
from . import test_oyo_sheet as oyo_sheet

FIRST, THIRD = oyo_sheet.FIRST, oyo_sheet.THIRD


def weekdays(start, count):
    day, out = start, []
    while len(out) < count:
        if day.weekday() < 5:
            out.append(day)
        day += timedelta(days=1)
    return out


class OpenDayTests(oyo_sheet.OyoSetUp):
    def open_day_papers(self, school=None, term_name=FIRST):
        school = school or self.stmarys
        with connected_to(school):
            return list(Assessment.objects.filter(term=self.term_of(school, term_name), part=PaperPart.OPEN_DAY))

    def test_the_class_teacher_enters_it_once_and_it_is_copied_to_every_subject(self):
        with connected_to(self.stmarys):
            written = open_day.set_as(self.teacher, self.ada, self.term_of(self.stmarys, FIRST), 8)
            marks = dict(
                Score.objects.filter(
                    assessment__part=PaperPart.OPEN_DAY, student_membership_id=self.ada.pk
                ).values_list("assessment__subject_id", "value")
            )
        self.assertEqual(written, 2)
        self.assertEqual(marks, {self.subjects["maths"]: 8, self.subjects["english"]: 8})
        # Grace's term is on the Standard card: it has no Open Day to enter.
        with connected_to(self.grace):
            with self.assertRaises(open_day.OpenDayError):
                open_day.set_as(
                    self.their_staff[Role.TEACHER], self.ngozi, self.term_of(self.grace, FIRST), 8
                )

    def test_the_subject_teacher_cannot_change_it_by_the_service_or_the_api(self):
        with connected_to(self.stmarys):
            open_day.set_as(self.teacher, self.ada, self.term_of(self.stmarys, FIRST), 8)
        paper = self.open_day_papers()[0]
        with connected_to(self.stmarys):
            current = Score.objects.get(assessment=paper, student_membership_id=self.ada.pk)
            with self.assertRaises(gradebook.OpenDayIsTheClassTeachers):
                gradebook.set_score_as(self.principal, paper, self.ada, 3, expected_version=current.version)
            with self.assertRaises(gradebook.OpenDayIsTheClassTeachers):
                gradebook.clear_score_as(self.principal, paper, self.ada, expected_version=current.version)

        self.client.force_login(self.teacher)
        put = self.client.put(
            f"/api/gradebook/assessments/{paper.pk}/scores/{self.ada.pk}/",
            data=json.dumps({"value": 3, "expected_version": current.version}),
            content_type="application/json", HTTP_HOST=card_api.HOST,
        )
        sheet = self.client.get(
            f"/api/gradebook/assessments/{paper.pk}/sheet/?class_group_id={self.group_id}",
            HTTP_HOST=card_api.HOST,
        ).json()

        self.assertEqual(put.status_code, 403, put.content)
        self.assertTrue(sheet["locked"])
        self.assertIn("class teacher", sheet["locked_reason"])
        with connected_to(self.stmarys):
            self.assertEqual(Score.objects.get(assessment=paper, student_membership_id=self.ada.pk).value, 8)
        # A Grace paper is an ordinary paper: its teacher still marks it.
        with connected_to(self.grace):
            theirs = Assessment.objects.get(term=self.term_of(self.grace, FIRST))
            score = Score.objects.get(assessment=theirs, student_membership_id=self.ngozi.pk)
            gradebook.set_score_as(self.their_staff[Role.TEACHER], theirs, self.ngozi, 91, expected_version=score.version)

    def test_only_the_class_teacher_enters_it(self):
        other = self._one_staff(self.stmarys, "other-teacher", Role.TEACHER)
        with connected_to(self.stmarys):
            with self.assertRaises(open_day.NotTheClassTeacher):
                open_day.set_as(other, self.ada, self.term_of(self.stmarys, FIRST), 8)
            with self.assertRaises(open_day.NotTheClassTeacher):
                open_day.set_as(self.principal, self.ada, self.term_of(self.stmarys, FIRST), 8)
            self.assertFalse(Score.objects.filter(assessment__part=PaperPart.OPEN_DAY).exists())

    def test_the_comments_page_serves_and_saves_it(self):
        with connected_to(self.stmarys):
            Term.objects.filter(pk=self.terms[FIRST]).update(open_day=date(2025, 11, 14))
        self.client.force_login(self.teacher)
        saved = self.client.put(
            f"/api/results/open-day/{self.ada.pk}/", data=json.dumps({"value": 0}),
            content_type="application/json", HTTP_HOST=card_api.HOST,
        )
        child = self.client.get(f"/api/results/comments/{self.ada.pk}/", HTTP_HOST=card_api.HOST).json()

        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertEqual(child["open_day"], {"value": 0, "may_edit": True, "date": "2025-11-14"})
        with connected_to(self.grace):
            Term.objects.filter(pk=self.their_terms[FIRST]).update(is_current=True)
        self.client.force_login(self.their_staff[Role.TEACHER])
        theirs = self.client.get(f"/api/results/comments/{self.ngozi.pk}/", HTTP_HOST=card_api.THEIR_HOST).json()
        self.assertIsNone(theirs["open_day"])

    def test_a_child_with_an_open_day_mark_in_a_subject_they_do_not_take(self):
        """Nobody in the class takes English this term, and Open Day copies each
        child's mark into it all the same. English must not count: not on the sheet,
        not in the number of subjects, the average or the position, not on the
        broadsheet and not in the national CA export or its check. If the copy
        counted, English would be a subject half marked for both children and
        neither would be ranked."""
        from results import broadsheet, national_ca

        with connected_to(self.stmarys):
            term = self.term_of(self.stmarys, FIRST)
            open_day.set_as(self.teacher, self.ada, term, 8)
            open_day.set_as(self.teacher, self.bola, term, 8)
            self.assertEqual(
                Score.objects.filter(assessment__part=PaperPart.OPEN_DAY, assessment__subject_id=self.subjects["english"]).count(),
                2,
            )
        # 51 of 60 with an Open Day of 8, which `marks()` enters again as it is.
        self.marks(FIRST, self.ada, "maths", [9, 9, 8, 9, 8, 8], 49)
        self.marks(FIRST, self.bola, "maths", [7, 7, 8, 7, 7, 7], 40)
        with connected_to(self.stmarys):
            problems = national_ca.readiness(term, [self.group_of(self.stmarys)])
        self.release()
        self.release(self.grace)

        sheet = self.fetch(self.principal, self.stmarys, self.ada).json()["oyo"]
        ada, bola = self.card(self.ada), self.card(self.bola)
        with connected_to(self.stmarys):
            built = broadsheet.build(self.group_of(self.stmarys), term)
            export = national_ca.build_export(term, [self.group_of(self.stmarys)])

        self.assertEqual([s["name"] for s in sheet["subjects"]], ["Mathematics"])
        self.assertEqual(sheet["subject_count"], 1)
        self.assertEqual(ada.own_average, oyo_sheet.Decimal("74.50"))
        self.assertEqual((ada.position, bola.position), (1, 2), "both ranked, on Mathematics alone")
        self.assertEqual({c.subject for c in built.columns}, {"Mathematics"})
        self.assertEqual({r[8] for r in export.rows}, {"Mathematics"})
        told = " ".join(str(i) for p in problems for i in p.items)
        self.assertNotIn("English", told)
        total = export.columns.index("CA total")
        ada_maths = next(r for r in export.rows if r[7] == "Ada Obi")
        self.assertEqual((ada_maths[total], ada_maths[total + 1]), (oyo_sheet.Decimal("25.5"), 30))
        self.assertEqual(self.card(self.ngozi, FIRST, self.grace).position, 1)


class RegisterFillTests(oyo_sheet.OyoSetUp):
    def setUp(self):
        super().setUp()
        from attendance.services import take_register

        with connected_to(self.stmarys):
            term = self.term_of(self.stmarys, FIRST)
            Term.objects.filter(pk=term.pk).update(school_days=60)
            term.refresh_from_db()
            group = self.group_of(self.stmarys)
            days = weekdays(term.starts_on, 60)
            # Ada present 57 of 60, Bola 55 of 60.
            for n, day in enumerate(days):
                absent = []
                if n < 3:
                    absent.append(self.ada.pk)
                if n < 5:
                    absent.append(self.bola.pk)
                take_register(group, term, on=day, absent_ids=absent)

    def attendance(self):
        return self.paper(FIRST, "maths", PaperPart.ATTENDANCE)

    def test_57_of_60_days_gives_10_and_55_of_60_gives_9(self):
        from results import look

        self.assertEqual(attendance_fill.mark_for(57, 60), 10)
        self.assertEqual(attendance_fill.mark_for(55, 60), 9)
        self.assertEqual(attendance_fill.mark_for(51, 60), 9, "8.5 rounds half up")
        with connected_to(self.stmarys):
            row = look.settings()
            row.fill_attendance_from_register = True
            row.save()
            filled, kept = attendance_fill.fill_as(self.teacher, self.stmarys, self.attendance(), self.group_of(self.stmarys))
            marks = dict(Score.objects.filter(assessment=self.attendance()).values_list("student_membership_id", "value"))
        self.assertEqual((filled, kept), (2, 0))
        self.assertEqual(marks, {self.ada.pk: 10, self.bola.pk: 9})

    def test_it_is_off_by_default_keeps_a_mark_already_there_and_stays_editable(self):
        from results import look

        with connected_to(self.stmarys):
            self.assertFalse(look.settings().fill_attendance_from_register)
            with self.assertRaisesMessage(attendance_fill.FillRefused, "not switched on"):
                attendance_fill.fill_as(self.teacher, self.stmarys, self.attendance(), self.group_of(self.stmarys))
            row = look.settings()
            row.fill_attendance_from_register = True
            row.save()
            gradebook.set_score_as(self.teacher, self.attendance(), self.ada, 6)
            filled, kept = attendance_fill.fill_as(self.teacher, self.stmarys, self.attendance(), self.group_of(self.stmarys))
            bola = Score.objects.get(assessment=self.attendance(), student_membership_id=self.bola.pk)
            gradebook.set_score_as(self.teacher, self.attendance(), self.bola, 7, expected_version=bola.version)
            marks = dict(Score.objects.filter(assessment=self.attendance()).values_list("student_membership_id", "value"))
        self.assertEqual((filled, kept), (1, 1))
        self.assertEqual(marks, {self.ada.pk: 6, self.bola.pk: 7})
        with connected_to(self.grace):
            self.assertFalse(look.settings().fill_attendance_from_register)


class ThePapersAreTheMinistrysTests(oyo_sheet.OyoSetUp):
    def test_an_oyo_term_takes_no_new_paper_and_its_papers_are_not_reshaped(self):
        from gradebook.models import Subject

        with connected_to(self.stmarys):
            maths = Subject.objects.get(pk=self.subjects["maths"])
            exam = Assessment.objects.get(term_id=self.terms[FIRST], subject=maths, part=PaperPart.EXAM)
            with self.assertRaises(curriculum.CurriculumRefused):
                curriculum.create_paper_as(self.principal, self.stmarys, maths, "Project", 10)
            with self.assertRaises(curriculum.CurriculumRefused):
                curriculum.update_paper_as(self.principal, self.stmarys, exam, "Exam", 100)
            with self.assertRaises(curriculum.CurriculumRefused):
                curriculum.delete_paper_as(self.principal, self.stmarys, exam)
        with connected_to(self.grace):
            Term.objects.filter(pk=self.their_terms[FIRST]).update(is_current=True)
            theirs = Subject.objects.get(pk=self.their_subjects["maths"])
            paper = curriculum.create_paper_as(self.their_principal, self.grace, theirs, "Project", 10)
        self.assertEqual(paper.name, "Project")


class PromotionTests(oyo_sheet.OyoSetUp):
    def setUp(self):
        super().setUp()
        for term_name in (THIRD,):
            self.marks(term_name, self.ada, "maths", oyo_sheet.six(51), 49)
            self.marks(term_name, self.bola, "maths", oyo_sheet.six(40), 40)

    def test_only_the_principal_sets_promotion_status(self):
        for who in (self.teacher, self.vp, self.staff[Role.ADMIN]):
            with connected_to(self.stmarys):
                with self.assertRaises(sessions.NotAllowedToDecidePromotion):
                    sessions.decide_many_as(who, card_api.SESSION, {self.ada: PromotionStatus.PROMOTED})
        with connected_to(self.stmarys):
            sessions.decide_many_as(self.principal, card_api.SESSION, {self.ada: PromotionStatus.PROMOTED})
            self.assertEqual(PromotionDecision.objects.count(), 1)
        with connected_to(self.grace):
            self.assertFalse(PromotionDecision.objects.exists())

    def test_it_is_locked_at_release_and_a_later_different_decision_needs_a_reason_and_is_recorded(self):
        with connected_to(self.stmarys):
            sessions.decide_many_as(self.principal, card_api.SESSION, {self.ada: PromotionStatus.PROMOTED})
        self.release(term_name=THIRD)
        self.release(self.grace)

        with connected_to(self.stmarys):
            with self.assertRaisesMessage(sessions.ReasonRequired, 'the released sheet says "Promoted"'):
                sessions.decide_many_as(self.principal, card_api.SESSION, {self.ada: PromotionStatus.REPEATED})
            row = sessions.decide_many_as(
                self.principal, card_api.SESSION, {self.ada: PromotionStatus.REPEATED},
                reason="Failed the resit in August.",
            )[0]
            # Bola's sheet went home with none: a decision now differs from "Not stated".
            with self.assertRaisesMessage(sessions.ReasonRequired, '"Not stated"'):
                sessions.decide_many_as(self.principal, card_api.SESSION, {self.bola: PromotionStatus.PROMOTED})
            card = cards.card_for(self.ada, self.term_of(self.stmarys, THIRD))

        self.assertEqual((row.status, row.released_status, row.note), ("repeated", "promoted", "Failed the resit in August."))
        self.assertEqual(card.promotion_status, "promoted", "the released sheet never changes")
        sheet = self.fetch(self.principal, self.stmarys, self.ada, THIRD).json()
        self.assertEqual(sheet["oyo"]["promotion"], "Promoted")
        self.assertEqual(sheet["promotion"]["status_label"], "Promoted")
        with connected_to(self.grace):
            self.assertFalse(PromotionDecision.objects.exists())
