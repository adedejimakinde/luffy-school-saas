"""A month's run: what it adds up to, locking it, and putting a mistake right in the next one."""

from datetime import date

from django.db import connection, transaction
from django.db.utils import IntegrityError, InternalError

from payroll import runs
from payroll.models import (
    Adjustment, PayChange, PayrollIsKept, PayrollLine, PayrollRun, StaffRecord,
)
from schools.tests.tenants import connected_to

from . import schools as x

N = x.N
REFUSED = (InternalError, IntegrityError)


class WorkingOutTests(x.PayrollSetUp):
    def test_the_draft_and_the_locked_lines_match_the_figures_by_hand(self):
        with connected_to(self.stmarys):
            run = runs.prepare_as(self.admin, self.stmarys, x.MARCH)
            draft = {p.staff.full_name: p.figures["net_kobo"] for p in runs.build(run).people}
            self.assertEqual(draft, {"Musa Bello": x.MUSA_NET, "Ruth Ojo": x.RUTH_NET})
            self.assertFalse(PayrollLine.objects.exists(), "a draft stores no figures")
        self.send(self.admin, f"runs/{run.pk}/approve/", {"mark": self.ask(self.admin, f"runs/{run.pk}/").json()["mark"]})
        with connected_to(self.stmarys):
            locked = dict(PayrollLine.objects.filter(run=run).values_list("full_name", "net_kobo"))
            self.assertEqual(locked, draft)
            totals = PayrollRun.objects.get(pk=run.pk).totals
        # 295,000 gross; pension 22,000 and 27,500; NSITF 1% = 2,950; two staff, so no ITF.
        self.assertEqual(
            (totals["gross_kobo"], totals["paye_kobo"], totals["pension_employer_kobo"], totals["nsitf_kobo"], totals["itf_kobo"]),
            (295_000 * N, 20_950 * N, 27_500 * N, 2_950 * N, 0),
        )
        self.assertEqual(totals["net_kobo"], x.MUSA_NET + x.RUTH_NET)
        with connected_to(self.grace):
            self.assertFalse(PayrollRun.objects.exists())

    def test_a_deduction_ends_after_its_months_or_its_last_month(self):
        self.saved(self.musa, items=[
            {"kind": "deduction", "name": "Loan", "amount": "10,000", "months": "1"},
            {"kind": "deduction", "name": "Levy", "amount": "2,000", "last_month": "2026-02"},
            {"kind": "deduction", "name": "Union dues", "amount": "500"},
        ])

        def taken(run):
            with connected_to(self.stmarys):
                figures = PayrollLine.objects.get(run=run, staff=self.musa).figures
            return [d["name"] for d in figures["deductions"]]

        february = date(2026, 2, 1)
        self.assertEqual(taken(self.approved(february)), ["Loan", "Levy", "Union dues"])
        self.assertEqual(taken(self.approved(x.MARCH)), ["Union dues"])

    def test_nobody_is_run_before_they_start_or_after_they_leave(self):
        self.saved(self.musa, ends_on="2026-02-28")
        with connected_to(self.stmarys):
            run = runs.prepare_as(self.admin, self.stmarys, x.MARCH)
            self.assertEqual([p.staff.full_name for p in runs.build(run).people], ["Ruth Ojo"])

    def test_one_draft_at_a_time_and_never_a_month_already_approved(self):
        self.approved()
        with connected_to(self.stmarys):
            with self.assertRaisesMessage(runs.RunRefused, "approved up to March 2026"):
                runs.prepare_as(self.admin, self.stmarys, x.MARCH)
            with self.assertRaisesMessage(runs.RunRefused, "not started yet"):
                runs.prepare_as(self.admin, self.stmarys, x.APRIL)
        with connected_to(self.grace):
            runs.prepare_as(self.their_admin, self.grace, x.MARCH)
            with self.assertRaisesMessage(runs.RunRefused, "still a draft"):
                runs.prepare_as(self.their_admin, self.grace, x.MARCH)


class PartMonthTests(x.PayrollSetUp):
    def warning(self, run):
        people = self.ask(self.admin, f"runs/{run.pk}/").json()["people"]
        musa = next(p for p in people if p["full_name"] == "Musa Bello")
        return musa["figures"]["net_kobo"], next(w for w in musa["warnings"] if w["key"] == "part-month")

    def test_a_deduction_is_suggested_by_calendar_days_and_nothing_is_taken_until_somebody_chooses(self):
        """In from 11 March: 21 of 31 days, so 10/31 of 220,000 is 70,967.74."""
        self.saved(self.musa, starts_on="2026-03-11")
        with connected_to(self.stmarys):
            run = runs.prepare_as(self.admin, self.stmarys, x.MARCH)
        net, warning = self.warning(run)
        self.assertEqual(net, x.MUSA_NET, "the full month's pay until somebody chooses")
        self.assertEqual((warning["suggested"], warning["name"]), ("70967.74", "Part month: 21 of 31 days"))

        self.allow(payroll_bursar_prepares=True)
        body = {"staff_id": self.musa.pk, "name": warning["name"], "amount": "60,000", "takes_away": True,
                "reason": warning["reason"], "part_month": "2026-03"}
        self.assertEqual(self.send(self.bursar, "adjustments/", body).status_code, 201, "changed, and accepted")
        net, warning = self.warning(run)
        # 60,000 less pay at a 15% band gives 9,000 of PAYE back: 178,400 - 60,000 + 9,000.
        self.assertEqual((net, warning["suggested"]), (127_400 * N, ""))
        self.assertEqual(self.send(self.bursar, "adjustments/", body).status_code, 422, "not twice")


class WarningTests(x.PayrollSetUp):
    def test_full_time_pay_below_the_minimum_wage_warns_and_does_not_stop_it(self):
        self.saved(self.ruth, full_name="Ruth Ojo", staff_number="SM/02", basic="50,000", housing="", transport="", items=[])
        with connected_to(self.stmarys):
            run = runs.prepare_as(self.admin, self.stmarys, x.MARCH)
            draft = runs.build(run)
            keys = {p.staff.full_name: {w["key"] for w in p.warnings} for p in draft.people}
            self.assertIn("minimum-wage", keys["Ruth Ojo"])
            self.assertNotIn("minimum-wage", keys["Musa Bello"])
            self.assertTrue(runs.approve_as(self.admin, self.stmarys, run.pk, draft.mark).is_locked)

    def test_deductions_above_the_pay_stop_it(self):
        self.saved(self.musa, items=[{"kind": "deduction", "name": "Loan", "amount": "500,000"}])
        with connected_to(self.stmarys):
            run = runs.prepare_as(self.admin, self.stmarys, x.MARCH)
            with self.assertRaisesMessage(runs.RunRefused, "more than their pay"):
                runs.approve_as(self.admin, self.stmarys, run.pk, runs.build(run).mark)


class ApprovingTests(x.PayrollSetUp):
    def test_figures_that_moved_since_the_page_was_opened_are_not_approved(self):
        with connected_to(self.stmarys):
            run = runs.prepare_as(self.admin, self.stmarys, x.MARCH)
        mark = self.ask(self.admin, f"runs/{run.pk}/").json()["mark"]
        # A new account changes no amount, and is exactly what must be looked at again.
        self.saved(self.musa, account_number="0999888777")
        self.assertEqual(self.send(self.admin, f"runs/{run.pk}/approve/", {"mark": mark}).status_code, 409)
        with connected_to(self.stmarys):
            self.assertFalse(PayrollLine.objects.exists())
        mark = self.ask(self.admin, f"runs/{run.pk}/").json()["mark"]
        self.assertEqual(self.send(self.admin, f"runs/{run.pk}/approve/", {"mark": mark}).status_code, 200)

    def test_every_change_since_the_last_run_is_listed_with_who_and_when(self):
        self.approved(date(2026, 2, 1))
        self.saved(self.musa, account_number="0999888777", basic="120,000")
        with connected_to(self.stmarys):
            run = runs.prepare_as(self.admin, self.stmarys, x.MARCH)
        [change] = self.ask(self.admin, f"runs/{run.pk}/").json()["changes"]
        self.assertEqual((change["staff"], change["by"]), ("Musa Bello", "Ade Admin"))
        self.assertTrue(change["at"])
        self.assertEqual(change["details"], [
            {"label": "Account number", "was": "•••• 6789", "now": "•••• 8777"},
            {"label": "Basic", "was": "₦100,000.00", "now": "₦120,000.00"},
        ])

    def test_an_adjustment_appears_in_the_next_run_and_only_that_one(self):
        february = self.approved(date(2026, 2, 1))
        body = {"staff_id": self.musa.pk, "name": "Arrears", "amount": "10,000", "reason": "February was short"}
        self.assertEqual(self.send(self.admin, "adjustments/", {**body, "reason": " "}).status_code, 422)
        self.assertEqual(self.send(self.admin, "adjustments/", body).status_code, 201)
        march = self.approved()
        with connected_to(self.stmarys):
            before = PayrollLine.objects.get(run=february, staff=self.musa)
            after = PayrollLine.objects.get(run=march, staff=self.musa)
            self.assertEqual(before.figures["adjustments"], [])
            self.assertEqual([(a["name"], a["reason"]) for a in after.figures["adjustments"]], [("Arrears", "February was short")])
            # 10,000 more, less 15% of it.
            self.assertEqual(after.net_kobo - before.net_kobo, 8_500 * N)
            self.assertEqual(Adjustment.objects.get().run_id, march.pk)
            self.assertFalse(Adjustment.objects.filter(run__isnull=True).exists())


class ALockedRunIsKeptTests(x.PayrollSetUp):
    def setUp(self):
        super().setUp()
        self.send(self.admin, "adjustments/", {"staff_id": self.musa.pk, "name": "Bonus", "amount": "1,000", "reason": "Prize"})
        self.run_ = self.approved()

    def everything(self):
        with connected_to(self.stmarys):
            return [list(m.objects.order_by("pk").values()) for m in (PayrollRun, PayrollLine, Adjustment)]

    def test_the_app_refuses_every_way_of_changing_one(self):
        before = self.everything()
        with connected_to(self.stmarys):
            line = PayrollLine.objects.first()
            run = PayrollRun.objects.get()
            line.net_kobo = 1
            run.approved_by_name = "Somebody else"
            for change in (line.save, line.delete, run.save, run.delete, PayrollLine.objects.all().delete,
                           lambda: PayrollLine.objects.update(net_kobo=1), self.musa.delete):
                with self.subTest(change=change), self.assertRaises(PayrollIsKept):
                    change()
            with self.assertRaises(runs.RunRefused):
                runs.discard_as(self.admin, self.stmarys, run.pk)
            with self.assertRaises(runs.RunRefused):
                runs.approve_as(self.admin, self.stmarys, run.pk, "")
            with self.assertRaises(runs.RunRefused):
                runs.take_off_as(self.admin, self.stmarys, Adjustment.objects.get().pk)
        self.assertEqual(self.everything(), before)

    def test_postgres_refuses_what_goes_around_the_app(self):
        before = self.everything()
        with connected_to(self.stmarys):
            for sql in (
                "UPDATE payroll_payrollline SET net_kobo = 1",
                "DELETE FROM payroll_payrollline",
                "UPDATE payroll_payrollrun SET state = 'draft', approved_at = NULL",
                "UPDATE payroll_payrollrun SET totals = '{}'",
                "DELETE FROM payroll_payrollrun",
                "UPDATE payroll_adjustment SET amount_kobo = 5",
                "UPDATE payroll_adjustment SET run_id = NULL",
                "DELETE FROM payroll_adjustment",
                "DELETE FROM payroll_staffrecord",
                "DELETE FROM payroll_paychange",
                "UPDATE payroll_paychange SET by_name = 'Somebody else'",
                "INSERT INTO payroll_payrollline (run_id, staff_id, full_name, staff_number, job, bank_name, account_name, "
                "account_number, tax_id, pfa, rsa_pin, nhf_number, figures, net_kobo) SELECT run_id, staff_id, full_name, "
                "staff_number, job, bank_name, account_name, account_number, tax_id, pfa, rsa_pin, nhf_number, figures, "
                "net_kobo FROM payroll_payrollline LIMIT 1",
            ):
                with self.subTest(sql=sql[:60]), self.assertRaisesRegex(REFUSED, "kept|locked"), transaction.atomic():
                    with connection.cursor() as cursor:
                        cursor.execute(sql)
            # The control: the same connection may change what is not locked.
            with connection.cursor() as cursor:
                cursor.execute("UPDATE payroll_staffrecord SET job = 'Senior teacher' WHERE id = %s", [self.musa.pk])
                cursor.execute("UPDATE payroll_paychange SET email = 'sent'")
                self.assertEqual(cursor.rowcount, PayChange.objects.count())
            self.assertEqual(StaffRecord.objects.get(pk=self.musa.pk).job, "Senior teacher")
        self.assertEqual(self.everything(), before)

    def test_a_payslip_keeps_the_details_of_its_day(self):
        self.saved(self.musa, full_name="Musa A. Bello", account_number="0999888777")
        with connected_to(self.stmarys):
            line = PayrollLine.objects.get(staff=self.musa)
            self.assertEqual((line.full_name, line.account_number), ("Musa Bello", x.ACCOUNT))

    def test_a_draft_may_be_discarded(self):
        with connected_to(self.grace):
            run = runs.prepare_as(self.their_admin, self.grace, x.MARCH)
            runs.discard_as(self.their_admin, self.grace, run.pk)
            self.assertFalse(PayrollRun.objects.exists())
