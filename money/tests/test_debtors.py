"""The debtor list adds up to the ledger, to the kobo, and drops nobody."""

import io
from datetime import date

from django.db.models import Sum

from accounts.models import Membership
from fees import services as fees
from fees.models import FeeLedgerEntry
from money import debtors, periods, printing
from money.tests import schools
from schools.tests.tenants import connected_to

N = schools.N


class TheListAddsUpTests(schools.MoneySetUp):
    def listed(self, term=None, **filters):
        with connected_to(self.stmarys):
            return debtors.build(self.stmarys, term or self.second, debtors.Filters(**filters))

    def test_the_total_is_billed_less_discounts_less_payments_plus_reversals(self):
        found = self.listed()
        w = found.working

        self.assertEqual(found.totals["owed_kobo"], schools.OWED)
        self.assertEqual(sum(row.owed_kobo for row in found.rows), schools.OWED)
        # The second term's own rows, gross, as the ledger holds them.
        self.assertEqual(w.brought_forward_kobo, 160_000 * N)  # Ada 40,000 and Bisi 120,000
        self.assertEqual(w.billed_kobo, 373_000 * N)
        self.assertEqual(w.discounts_kobo, 20_000 * N)
        self.assertEqual(w.payments_kobo, 210_000_50)
        self.assertEqual(w.refunds_kobo, 2_000 * N)
        self.assertEqual(w.reversals_kobo, -3_000 * N)
        self.assertEqual(w.credit_kobo, schools.CHIDI_CREDIT)
        balance = (
            w.brought_forward_kobo + w.billed_kobo - w.discounts_kobo - w.payments_kobo
            + w.refunds_kobo + w.reversals_kobo
        )
        self.assertEqual(balance, w.owed_kobo - w.credit_kobo)
        # And that is the ledger's own plain sum, counted by nothing in `money`.
        self.assertEqual(balance, self.ledger())

    def test_it_holds_for_the_earlier_term_too(self):
        found = self.listed(self.first)
        w = found.working

        self.assertEqual({r.student: r.owed_kobo for r in found.rows}, {"Ada Obi": 40_000 * N, "Bisi Ade": 120_000 * N})
        self.assertEqual((w.brought_forward_kobo, w.reversals_kobo), (0, 5_000 * N))
        self.assertEqual(
            w.billed_kobo - w.discounts_kobo - w.payments_kobo + w.reversals_kobo, found.totals["owed_kobo"]
        )
        self.assertEqual(found.totals["owed_kobo"], self.ledger(term=self.first))

    def test_a_row_adds_across_and_says_when_they_last_paid(self):
        ada = next(r for r in self.listed().rows if r.student == "Ada Obi")

        self.assertEqual(
            (ada.brought_forward_kobo, ada.billed_kobo, ada.discounts_kobo, ada.paid_kobo, ada.owed_kobo),
            (40_000 * N, 160_000 * N, 0, 60_000_50, schools.ADA_OWES),
        )
        self.assertEqual(ada.last_payment_on, date(2026, 2, 2))
        self.assertEqual((ada.guardian, ada.phone, ada.reference), ("Mrs Obi", "+2348031234567", "SM/001"))
        for row in self.listed().rows:
            with self.subTest(student=row.student):
                self.assertEqual(
                    row.brought_forward_kobo + row.billed_kobo - row.discounts_kobo - row.paid_kobo, row.owed_kobo
                )

    def test_a_payment_reversed_is_owed_again_and_is_not_the_last_payment(self):
        with connected_to(self.stmarys):
            fees.reverse_entry(self.ada_paid, reason="The cheque bounced", recorded_by=self.bursar)
        found = self.listed()
        ada = next(r for r in found.rows if r.student == "Ada Obi")

        self.assertEqual(ada.owed_kobo, schools.ADA_OWES + 60_000_50)
        self.assertEqual((ada.paid_kobo, ada.last_payment_on), (0, date(2025, 10, 1)))
        self.assertEqual(found.totals["owed_kobo"], schools.OWED + 60_000_50)
        self.assertEqual(found.working.owed_kobo - found.working.credit_kobo, self.ledger())

    def test_a_family_in_credit_is_not_listed_and_not_set_against_the_rest(self):
        found = self.listed()

        self.assertNotIn("Chidi Okafor", [r.student for r in found.rows])
        self.assertEqual((found.working.owed_kobo, found.working.credit_kobo), (schools.OWED, schools.CHIDI_CREDIT))
        with connected_to(self.stmarys):
            self.assertEqual(debtors.total_owed(self.second, periods.in_order()), schools.OWED)

    # -- nobody is dropped -----------------------------------------------------

    def test_a_student_who_left_and_owes_is_in_their_own_section(self):
        left = next(s for s in self.listed().sections if s.key == debtors.LEFT)

        self.assertEqual([(r.student, r.owed_kobo, r.class_name) for r in left.rows],
                         [("Bisi Ade", schools.BISI_OWES, "JSS 1A")])

    def test_a_student_in_no_class_is_in_theirs(self):
        found = self.listed()
        self.assertEqual([s.key for s in found.sections], [str(self.group.pk), debtors.LEFT, debtors.UNPLACED])
        self.assertEqual([r.student for r in found.sections[-1].rows], ["Tunde Bello"])

    def test_an_entry_no_membership_answers_to_is_still_listed_by_the_ledgers_name(self):
        with connected_to(self.stmarys):
            FeeLedgerEntry(
                term=self.second, student_membership_id=10**9, student_name="Old Record", kind="charge",
                amount_kobo=700, narration="Tuition", effective_on=schools.TODAY,
            ).save()
        self.assertFalse(Membership.objects.filter(pk=10**9).exists())
        left = next(s for s in self.listed().sections if s.key == debtors.LEFT)
        self.assertIn(("Old Record", 700), [(r.student, r.owed_kobo) for r in left.rows])

    # -- the filters -----------------------------------------------------------

    def test_the_filters(self):
        def names(**filters):
            return [r.student for r in self.listed(**filters).rows]

        self.assertEqual(names(section=str(self.group.pk)), ["Ada Obi"])
        self.assertEqual(names(section="left"), ["Bisi Ade"])
        self.assertEqual(names(least_kobo=schools.BISI_OWES), ["Ada Obi", "Bisi Ade"])
        self.assertEqual(names(least_kobo=schools.BISI_OWES + 1), ["Ada Obi"])
        self.assertEqual(names(earlier_only=True), ["Ada Obi", "Bisi Ade"])
        self.assertIsNone(self.listed(earlier_only=True).working)

    def test_highest_first_inside_a_class(self):
        with connected_to(self.stmarys):
            fees.charge(self.chidi, self.second, 500_000 * N, narration="Boarding")
        self.assertEqual([r.student for r in self.listed().sections[0].rows], ["Chidi Okafor", "Ada Obi"])

    # -- the other school ------------------------------------------------------

    def test_the_other_school_is_nowhere_in_it(self):
        with connected_to(self.grace):
            terms = periods.in_order()
            theirs = debtors.build(self.grace, terms[0])
            self.assertEqual(
                theirs.totals["owed_kobo"], FeeLedgerEntry.objects.aggregate(t=Sum("amount_kobo"))["t"]
            )
        self.assertEqual([r.student for r in theirs.rows], ["Zainab Musa"])
        self.assertNotIn("Zainab Musa", [r.student for r in self.listed().rows])

    # -- on the wire and on paper ----------------------------------------------

    def test_the_route_says_the_same_and_refuses_a_bad_amount(self):
        body = self.ask(self.principal, "debtors/").json()
        self.assertEqual(body["totals"]["owed_kobo"], schools.OWED)
        self.assertEqual(body["working"][-1], {"label": "Total owed", "kobo": schools.OWED})

        refused = self.ask(self.principal, "debtors/?least=12.345")
        self.assertEqual(refused.status_code, 422)
        self.assertEqual(self.ask(self.principal, "debtors/?section=999999").status_code, 404)

    def test_the_overview_names_classes_and_no_child(self):
        answer = self.ask(self.admin, "overview/")
        body = answer.json()

        self.assertEqual((body["owed_kobo"], body["owing"]), (schools.OWED, 3))
        self.assertEqual(body["classes"], [
            {"key": str(self.group.pk), "name": "JSS 1A", "students": 1, "owed_kobo": schools.ADA_OWES}
        ])
        self.assertEqual((body["left_kobo"], body["unplaced_kobo"]), (schools.BISI_OWES, schools.TUNDE_OWES))
        for name in ("Ada", "Bisi", "Tunde", "Chidi", "Zainab"):
            self.assertNotIn(name, answer.content.decode())

    def test_the_paper_has_one_class_a_page_and_the_working_on_the_last(self):
        import pikepdf

        with connected_to(self.stmarys):
            found = debtors.build(self.stmarys, self.second)
            about = {"school": self.stmarys, "today": schools.TODAY}
            html = printing.html_for(found, **about)
            pdf = printing.render(found, **about)
        with pikepdf.open(io.BytesIO(pdf)) as document:
            self.assertEqual(len(document.pages), 4)
        pages = html.split('<section class="sheet">')[1:]
        for text, name in zip(pages, ("JSS 1A", "Left the school", "Not in a class this term", "The whole school")):
            with self.subTest(page=name):
                self.assertIn("St Mary&#x27;s", text)
                self.assertIn(f"<h2>{name}</h2>", text)
        self.assertIn("₦139,999.50", pages[0])
        self.assertNotIn("Bisi", pages[0])
        self.assertIn("₦309,999.50", pages[3])
