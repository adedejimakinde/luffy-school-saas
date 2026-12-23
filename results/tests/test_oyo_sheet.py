"""The Oyo State sheet's arithmetic, frozen at release: CA /30, the total, the year.

`docs/oyo-template.md`. Two schools in every test: St Mary's on the Oyo State
template and Grace on the Standard card, which must come out as it always has.

`OyoSetUp` is the shared setup for every Oyo test module. Other modules import
this module (`from . import test_oyo_sheet as oyo_sheet`), never the class, so
the runner does not collect these tests twice.
"""

from decimal import Decimal

from academics.models import Term, TermName
from gradebook.models import Assessment, PaperPart, Score
from results import cards, ogun, oyo
from results.models import CardTemplate, PromotionStatus, TermScheme
from schools.tests.tenants import connected_to

from . import test_card_api as card_api

FIRST, SECOND, THIRD = TermName.FIRST.value, TermName.SECOND.value, TermName.THIRD.value

#: The six CA parts in print order, then the exam: the order `marks()` takes them in.
PARTS = (
    PaperPart.ATTENDANCE,
    PaperPart.NOTEBOOK,
    PaperPart.OPEN_DAY,
    PaperPart.TEXTBOOK,
    PaperPart.SCHOOL_TEST,
    PaperPart.TEACHER_TEST,
)


def six(total):
    """Six whole marks of 0 to 10 that add up to `total`, as a school would enter them."""
    marks = []
    left = total
    for remaining in range(6, 0, -1):
        # Spread evenly, rounding up, so no part is over 10 and none is negative.
        mark = min(10, -(-left // remaining))
        marks.append(mark)
        left -= mark
    assert sum(marks) == total and all(0 <= m <= 10 for m in marks), marks
    return marks


class OyoSetUp(card_api.ReportCardApiSetUp):
    """St Mary's on the Oyo State template with the sheet's seven papers in every term.

    The base setup marks a first term exam out of 100 at St Mary's before any
    template is chosen; those marks are taken away here so the whole session is on
    the Oyo scheme from the start, which is how a school that chose it before its
    first term is set up. Grace keeps the base setup's Standard card and marks.
    """

    def setUp(self):
        super().setUp()
        with connected_to(self.stmarys):
            Score.objects.all().delete()
            Assessment.objects.all().delete()
            # The first term is current, so the template's papers reach the whole
            # session (`ogun.terms_from_now()`).
            Term.objects.filter(pk=self.terms[FIRST]).update(is_current=True)
            ogun.set_template_as(self.principal, self.stmarys, CardTemplate.OYO)

    # -- marks ------------------------------------------------------------------

    def paper(self, term_name, subject_key, part, school=None):
        school = school or self.stmarys
        with connected_to(school):
            return Assessment.objects.get(
                term=self.term_of(school, term_name),
                subject_id=self.subjects_of(school)[subject_key],
                part=part,
            )

    def marks(self, term_name, child, subject_key, parts, exam):
        """Enter `parts` (six marks, or None to leave one unmarked) and the exam."""
        values = list(parts) + [exam]
        for part, value in zip(list(PARTS) + [PaperPart.EXAM], values):
            if value is None:
                continue
            paper = self.paper(term_name, subject_key, part)
            with connected_to(self.stmarys):
                Score.objects.update_or_create(
                    assessment=paper, student_membership_id=child.pk, defaults={"value": value}
                )

    def card(self, child, term_name=FIRST, school=None):
        school = school or self.stmarys
        with connected_to(school):
            return cards.card_for(child, self.term_of(school, term_name))

    def line(self, child, subject_key, term_name=FIRST):
        with connected_to(self.stmarys):
            card = cards.card_for(child, self.term_of(self.stmarys, term_name))
            return card.subject_results.get(subject_id=self.subjects[subject_key])


class TheTemplateTests(OyoSetUp):
    def test_the_oyo_school_has_the_seven_papers_and_the_other_school_none(self):
        with connected_to(self.stmarys):
            papers = list(
                Assessment.objects.filter(
                    term_id=self.terms[FIRST], subject_id=self.subjects["maths"]
                ).order_by("position").values_list("name", "part", "max_score", "weight")
            )
        with connected_to(self.grace):
            theirs = set(Assessment.objects.values_list("part", flat=True))

        self.assertEqual(papers, [(n, p.value, o, w) for n, p, o, w in oyo.PAPERS])
        self.assertEqual(theirs, {""})


class CaOutOf30Tests(OyoSetUp):
    def test_51_of_60_is_25_5_and_74_5_grades_b2_while_75_grades_a1(self):
        self.marks(FIRST, self.ada, "maths", six(51), 49)
        self.marks(FIRST, self.bola, "maths", six(52), 49)
        self.marks(FIRST, self.ada, "english", six(60), 70)
        self.marks(FIRST, self.bola, "english", six(30), 35)
        self.release()
        self.release(self.grace)

        ada, bola = self.line(self.ada, "maths"), self.line(self.bola, "maths")

        self.assertEqual(ada.ca_out_of_30, Decimal("25.5"))
        self.assertEqual(ada.total_out_of_100, Decimal("74.5"))
        self.assertEqual(ada.percentage, Decimal("74.50"))
        self.assertEqual(ada.grade_letter, "B2")
        self.assertEqual(bola.ca_out_of_30, Decimal("26"))
        self.assertEqual(bola.total_out_of_100, Decimal("75"))
        self.assertEqual(bola.grade_letter, "A1")
        # Grace's Standard card carries none of the Oyo figures.
        with connected_to(self.grace):
            theirs = cards.card_for(self.ngozi, self.term_of(self.grace, FIRST))
            line = theirs.subject_results.get()
        self.assertIsNone(line.ca_out_of_30)
        self.assertIsNone(line.total_out_of_100)
        self.assertEqual(line.percentage, Decimal("90.00"))

    def test_a_ca_with_a_part_unmarked_has_no_ca_out_of_30_and_no_total(self):
        parts = six(51)
        parts[3] = None
        self.marks(FIRST, self.ada, "maths", parts, 49)
        self.release()

        line = self.line(self.ada, "maths")

        self.assertIsNone(line.ca_out_of_30)
        self.assertIsNone(line.total_out_of_100)
        self.assertEqual(line.grade_letter, "")

    def test_the_frozen_cells_say_which_part_they_are(self):
        self.marks(FIRST, self.ada, "maths", six(51), 49)
        self.release()

        with connected_to(self.stmarys):
            card = cards.card_for(self.ada, self.term_of(self.stmarys, FIRST))
            cells = list(
                card.assessment_scores.filter(subject_id=self.subjects["maths"])
                .order_by("position").values_list("part", "weight", "score")
            )

        self.assertEqual([c[0] for c in cells], [p.value for p in PARTS] + ["exam"])
        self.assertEqual([c[1] for c in cells], [1] * 6 + [2])
        self.assertEqual(sum(c[2] for c in cells[:6]), 51)


class OpenDayAloneTests(OyoSetUp):
    def test_an_open_day_mark_alone_never_makes_a_subject_count(self):
        """Ada takes maths only. Her Open Day mark is in English too, as it is in
        every subject; English must not count for her anywhere."""
        self.marks(FIRST, self.ada, "maths", six(51), 49)
        self.marks(FIRST, self.ada, "english", [None, None, 8, None, None, None], None)
        self.marks(FIRST, self.bola, "maths", six(40), 40)
        self.marks(FIRST, self.bola, "english", six(40), 40)
        self.release()
        self.release(self.grace)

        card = self.card(self.ada)
        english = self.line(self.ada, "english")

        self.assertFalse(english.is_complete)
        self.assertIsNone(english.percentage)
        # As a subject with no mark at all: (0, 0), which prints blank.
        self.assertEqual((english.total_scored, english.total_available), (0, 0))
        # Her average is her one subject's, not dragged down by an English with 8.
        self.assertEqual(card.own_average, Decimal("74.50"))


class ThirdTermTests(OyoSetUp):
    def setUp(self):
        super().setUp()
        # Ada: maths 74.5, 80, 90 ; english 60, (none), 70
        # Bola: maths 90, 90, 80 ; english 90, 90, 60
        self.marks(FIRST, self.ada, "maths", six(51), 49)
        self.marks(FIRST, self.ada, "english", six(40), 40)
        self.marks(FIRST, self.bola, "maths", six(50), 65)
        self.marks(FIRST, self.bola, "english", six(50), 65)
        self.release(term_name=FIRST)
        self.marks(SECOND, self.ada, "maths", six(50), 55)
        self.marks(SECOND, self.ada, "english", six(40), None)
        self.marks(SECOND, self.bola, "maths", six(50), 65)
        self.marks(SECOND, self.bola, "english", six(50), 65)
        self.release(term_name=SECOND)
        self.marks(THIRD, self.ada, "maths", six(60), 60)
        self.marks(THIRD, self.ada, "english", six(40), 50)
        self.marks(THIRD, self.bola, "maths", six(50), 55)
        self.marks(THIRD, self.bola, "english", six(40), 40)

    def test_the_cumulative_average_with_three_terms_and_with_a_missing_term(self):
        self.release(term_name=THIRD)
        self.release(self.grace)

        maths = self.line(self.ada, "maths", THIRD)
        english = self.line(self.ada, "english", THIRD)

        self.assertEqual(maths.first_term_total, Decimal("74.50"))
        self.assertEqual(maths.second_term_total, Decimal("80.00"))
        self.assertEqual(maths.percentage, Decimal("90.00"))
        # (74.5 + 80 + 90) / 3 = 81.5 exactly.
        self.assertEqual(maths.cumulative_average, Decimal("81.5"))
        self.assertEqual(maths.cumulative_terms, 3)
        self.assertEqual(maths.cumulative_letter, "A1")
        # The second term's English was not whole: the average is of two terms.
        self.assertIsNone(english.second_term_total)
        self.assertEqual(english.cumulative_average, Decimal("65"))
        self.assertEqual(english.cumulative_terms, 2)
        # Overall: (81.5 + 65) / 2 = 73.25.
        self.assertEqual(self.card(self.ada, THIRD).cumulative_average, Decimal("73.25"))
        # Grace's card has none of it.
        self.assertIsNone(self.card(self.ngozi, FIRST, self.grace).cumulative_average)

    def test_the_overall_is_kept_exact_shown_half_up_and_graded_from_the_exact_value(self):
        from results import cumulative, grades

        # 74.5 + 75 + 75.49 = 224.99 over 3 = 74.99666..., shown 75.00, graded B2.
        # (`cumulative.grade()` is what the card and the sheet grade with.)
        line = cumulative.subject_cumulative(
            {FIRST: Decimal("74.50"), SECOND: Decimal("75.00"), THIRD: Decimal("75.49")}
        )
        with connected_to(self.stmarys):
            band = cumulative.grade(line.average, bands=grades.scale())
            overall = cumulative.grade(
                cumulative.overall_cumulative([line, Decimal("74.99")]), bands=grades.scale()
            )
        self.assertEqual(cumulative.shown(line.average), Decimal("75.00"))
        self.assertLess(line.average, Decimal("75"))
        self.assertEqual(band.letter, "B2")
        self.assertEqual(overall.letter, "B2")
        # Half up at the second place: 70.125 shows 70.13.
        self.assertEqual(cumulative.shown(Decimal("70.125")), Decimal("70.13"))
        with connected_to(self.grace):
            self.assertEqual(grades.grade_for(Decimal("74.99")).letter, "B2")

    def test_third_term_position_ranks_by_the_overall_cumulative_average(self):
        """Ada is first on the third term alone (90 and 70 against 80 and 60) and
        second on the year (73.25 against 83.33)."""
        self.release(term_name=THIRD)
        self.release(self.grace)

        ada, bola = self.card(self.ada, THIRD), self.card(self.bola, THIRD)

        self.assertGreater(ada.own_average, bola.own_average)
        # (86.666... + 80) / 2 = 83.333...: within 10^-20 of it, shown 83.33.
        from results import cumulative

        self.assertLess(abs(bola.cumulative_average - Decimal(250) / 3), Decimal("1E-19"))
        self.assertEqual(cumulative.shown(bola.cumulative_average), Decimal("83.33"))
        self.assertEqual((ada.position, bola.position), (2, 1))
        self.assertEqual(ada.roster_size, 2)
        # The first term ranks on its own term, as every card does.
        self.assertEqual(self.card(self.ada, FIRST).position, 2)
        self.assertEqual(self.card(self.ngozi, FIRST, self.grace).position, 1)

    def test_the_promotion_decision_is_frozen_and_none_reads_not_stated(self):
        from results import sessions

        with connected_to(self.stmarys):
            sessions.decide_many_as(
                self.principal, card_api.SESSION, {self.ada: PromotionStatus.ON_TRIAL},
                reason="Needs to catch up in English.",
            )
        self.release(term_name=THIRD)
        self.release(self.grace)

        ada, bola = self.card(self.ada, THIRD), self.card(self.bola, THIRD)

        self.assertEqual((ada.promotion_status, ada.promotion_frozen), ("on_trial", True))
        self.assertEqual((bola.promotion_status, bola.promotion_frozen), ("", True))
        self.assertFalse(self.card(self.ada, FIRST).promotion_frozen)
        self.assertFalse(self.card(self.ngozi, FIRST, self.grace).promotion_frozen)


class TheSchemeStaysWithTheMarksTests(OyoSetUp):
    def test_a_template_change_is_refused_for_a_term_that_already_has_scores(self):
        self.marks(FIRST, self.ada, "maths", six(51), 49)
        with connected_to(self.grace):
            Term.objects.filter(pk=self.their_terms[FIRST]).update(is_current=True)

        with connected_to(self.stmarys):
            row, applied = ogun.set_template_as(self.principal, self.stmarys, CardTemplate.STANDARD)
            first = self.term_of(self.stmarys, FIRST)
            second = self.term_of(self.stmarys, SECOND)
            kept = [str(t) for t in applied.terms_kept]
            schemes = (oyo.scheme_of(first), oyo.scheme_of(second))
        with connected_to(self.grace):
            ogun.set_template_as(self.their_principal, self.grace, CardTemplate.OYO)
            theirs = oyo.scheme_of(self.term_of(self.grace, FIRST))

        self.assertEqual(row.template, CardTemplate.STANDARD)
        self.assertEqual(kept, [str(first)])
        self.assertEqual(schemes, (CardTemplate.OYO, CardTemplate.STANDARD))
        # Grace's first term had marks under the Standard card and keeps it.
        self.assertEqual(theirs, CardTemplate.STANDARD)

    def test_the_database_refuses_moving_the_scheme_of_a_term_with_marks(self):
        from django.db import IntegrityError, transaction

        self.marks(FIRST, self.ada, "maths", six(51), 49)
        with connected_to(self.stmarys):
            ogun.set_template_as(self.principal, self.stmarys, CardTemplate.STANDARD)
            pin = TermScheme.objects.get(term_id=self.terms[FIRST])
            with self.assertRaisesMessage(IntegrityError, "term_scheme_stays_with_its_marks"):
                with transaction.atomic():
                    TermScheme.objects.filter(pk=pin.pk).update(scheme=CardTemplate.STANDARD)
            with self.assertRaisesMessage(IntegrityError, "term_scheme_stays_with_its_marks"):
                with transaction.atomic():
                    TermScheme.objects.filter(pk=pin.pk).delete()
        with connected_to(self.grace):
            self.assertFalse(TermScheme.objects.exists())
