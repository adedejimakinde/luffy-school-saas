"""Income and expenses counts money received and approved spending, to the kobo."""

from datetime import date, timedelta

from django.db.models import Sum

from fees import services as fees
from fees.models import FeeLedgerEntry, UnmatchedPayment
from money import income, periods
from money.models import Expense
from money.tests import schools
from schools.tests.tenants import connected_to

N = schools.N


class IncomeTests(schools.MoneySetUp):
    def report(self, term=None, start=None, end=None):
        with connected_to(self.stmarys):
            terms = periods.in_order()
            period = periods.Period(start, end) if start else periods.of_term(terms, term or self.second)
            return income.build(self.stmarys, period, terms)

    def test_only_money_received_and_approved_spending_count_and_match_the_ledger(self):
        self.spend(self.bursar, 80_000.25)
        self.spend(self.bursar, 1_000_000, category="Salaries", salary_month=date(2026, 1, 1))
        wrong = self.spend(self.bursar, 7_000, category="Food")
        self.send(self.bursar, f"expenses/{wrong.pk}/reverse/", {"reason": "Not ours"})
        self.approval_on()
        self.spend(self.bursar, 333_333)
        now = self.report().now

        # Ada 60,000.50 and Chidi 150,000, less Chidi's refund of 2,000. No bill, no discount.
        self.assertEqual((now.payments_kobo, now.payments_reversed_kobo, now.refunds_kobo), (210_000_50, 0, 2_000 * N))
        self.assertEqual(now.received_kobo, 208_000_50)
        self.assertEqual(now.spent_kobo, 1_080_000_25)
        self.assertEqual(now.left_kobo, 208_000_50 - 1_080_000_25)
        self.assertEqual((now.waiting, now.waiting_kobo), (1, 333_333 * N))
        with connected_to(self.stmarys):
            moved = FeeLedgerEntry.objects.filter(
                effective_on__gte=schools.SECOND, kind__in=("payment", "refund")
            ).aggregate(t=Sum("amount_kobo"))["t"]
            spent = Expense.objects.filter(needs_approval=False).aggregate(t=Sum("amount_kobo"))["t"]
        self.assertEqual((now.received_kobo, now.spent_kobo), (-moved, spent))

    def test_a_payment_reversed_comes_off_on_the_day_it_was_reversed(self):
        first = self.report(self.first).now
        # Paid 100,000, 5,000 and 30,000; the 5,000 reversed the same day.
        self.assertEqual(
            (first.payments_kobo, first.payments_reversed_kobo, first.received_kobo),
            (135_000 * N, 5_000 * N, 130_000 * N),
        )
        with connected_to(self.stmarys):
            paid = FeeLedgerEntry.objects.get(kind="payment", amount_kobo=-100_000 * N)
            fees.reverse_entry(paid, reason="The cheque bounced", recorded_by=self.bursar)
        self.assertEqual(self.report(self.first).now.received_kobo, 130_000 * N)
        self.assertEqual(self.report().now.received_kobo, 108_000_50)

    def test_billed_and_still_owed_are_beside_it_and_are_the_debtor_lists(self):
        now = self.report().now
        self.assertEqual(now.billed_kobo, (160_000 + 160_000 - 20_000 + 50_000) * N)
        self.assertEqual(now.owed_kobo, schools.OWED)
        self.assertEqual(income.LABEL, "This report counts money actually received and spent, not fees still owed.")
        self.assertEqual(self.ask(self.admin, "income/").json()["label"], income.LABEL)

    # -- the terms -------------------------------------------------------------

    def test_every_naira_lands_in_exactly_one_term_the_holiday_in_the_one_that_ended(self):
        with connected_to(self.stmarys):
            for day in (date(2025, 12, 13), date(2026, 1, 11), date(2026, 1, 12)):
                fees.record_payment(self.tunde, self.second, 1_000 * N, method="cash", effective_on=day)
            terms = periods.in_order()
            each = [periods.of_term(terms, t) for t in terms]
            received = [income.money(p).received_kobo for p in each]
            everything = -FeeLedgerEntry.objects.filter(kind__in=("payment", "refund")).balance() - 5_000 * N
        self.assertEqual((each[0].start, each[0].end), (date(2025, 9, 15), date(2026, 1, 11)))
        self.assertEqual((each[1].start, each[1].end), (schools.SECOND, None))
        self.assertEqual(received, [132_000 * N, 209_000_50])
        self.assertEqual(sum(received), everything)

    def test_the_previous_term_is_beside_it_only_when_it_has_money(self):
        report = self.report()
        self.assertEqual(report.previous.received_kobo, 130_000 * N)
        self.assertEqual(report.previous.owed_kobo, 160_000 * N)
        self.assertIsNone(self.report(self.first).previous)

    def test_any_two_dates(self):
        self.spend(self.bursar, 500, day=date(2025, 10, 1))
        now = self.report(start=date(2025, 10, 1), end=date(2025, 10, 1)).now
        self.assertEqual((now.received_kobo, now.spent_kobo), (130_000 * N, 500 * N))
        before = self.report(start=date(2025, 9, 1), end=date(2025, 10, 1) - timedelta(days=1)).now
        self.assertEqual((before.received_kobo, before.spent_kobo), (0, 0))
        self.assertEqual(self.ask(self.admin, "income/?start=2025-10-01").status_code, 422)
        self.assertEqual(self.ask(self.admin, "income/?start=2025-10-02&end=2025-10-01").status_code, 422)

    def test_money_not_matched_to_a_child_is_said_and_not_counted(self):
        with connected_to(self.stmarys):
            UnmatchedPayment.objects.create(reference="PSK1", amount_kobo=4_000 * N, reason="no-child")
            before = income.money(periods.Period(date(2020, 1, 1), None))
        self.assertEqual((before.unmatched, before.unmatched_kobo), (1, 4_000 * N))
        self.assertEqual(before.received_kobo, 338_000_50)

    # -- the other school ------------------------------------------------------

    def test_the_other_schools_money_is_not_in_it(self):
        """Grace received 11,111 and spent 77,777; neither is anywhere here."""
        self.assertEqual(self.report().now.spent_kobo, 0)
        with connected_to(self.grace):
            terms = periods.in_order()
            theirs = income.money(periods.of_term(terms, terms[0]))
        self.assertEqual((theirs.received_kobo, theirs.spent_kobo), (11_111 * N, 77_777 * N))
