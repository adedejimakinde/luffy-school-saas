"""Who may open a report, and what its file holds and records."""

import csv
import io
import uuid
from datetime import date

from django.db import connection, transaction

from money import exports
from money.models import MoneyExport
from money.tests import schools
from schools.tests.tenants import connected_to

N = schools.N

READS = ("overview/", "debtors/", "income/", "expenses/")
FILES = ("debtors/csv/", "debtors/pdf/", "files/payments/", "files/expenses/", "files/income/")


class WhoMayOpenThemTests(schools.MoneySetUp):
    def setUp(self):
        super().setUp()
        self.expense = self.spend(self.bursar, 1_000)

    def every_answer(self, user, host=schools.HOST):
        for path in READS:
            yield path, self.ask(user, path, host)
        for path in FILES:
            yield path, self.send(user, path, {}, host)

    def test_the_bursar_the_principal_and_the_administrator_open_every_one(self):
        for user in (self.bursar, self.principal, self.admin):
            for path, answer in self.every_answer(user):
                with self.subTest(user=user.username, path=path):
                    self.assertEqual(answer.status_code, 200)

    def test_nobody_else_opens_any(self):
        """A teacher, a parent, a student and the vice principal: one flat 404 everywhere."""
        missing = self.ask(self.bursar, "no-such-page/").status_code
        self.assertEqual(missing, 404)
        for user in (self.teacher, self.parent, self.student_user, self.vp):
            for path, answer in self.every_answer(user):
                with self.subTest(user=user.username, path=path):
                    self.assertEqual(answer.status_code, 404)
            for path, body in (
                (f"expenses/{self.expense.pk}/reverse/", {"reason": "x"}), (f"expenses/{self.expense.pk}/approve/", {}),
                ("categories/", {"name": "x"}), ("settings/", {"expenses_need_approval": True}),
            ):
                with self.subTest(user=user.username, path=path):
                    self.assertEqual(self.send(user, path, body).status_code, 404)
            self.assertEqual(self.send_expense(user).status_code, 404)
        with connected_to(self.stmarys):
            self.assertEqual(MoneyExport.objects.count(), 0)

    def test_nor_does_another_schools_administrator_nor_a_suspended_one_nor_the_portal(self):
        """The site turns away a login with no part in the school before any route is asked
        (403), so these say 403 or 404, and never a figure."""
        for path, answer in self.every_answer(self.their_admin):
            with self.subTest(path=path):
                self.assertIn(answer.status_code, (403, 404))
        for path, answer in self.every_answer(self.admin, "testserver"):
            with self.subTest(portal=path):
                self.assertEqual(answer.status_code, 404)
        self.bursar.memberships.update(status="suspended")
        for path, answer in self.every_answer(self.bursar):
            with self.subTest(suspended=path):
                self.assertIn(answer.status_code, (403, 404))

    def test_each_school_reads_its_own_money(self):
        for path, answer in self.every_answer(self.admin):
            text = answer.content.decode("utf-8", "replace")
            for theirs in ("Zainab", "Grace diesel", "77777", "7777700", "11111"):
                with self.subTest(path=path, theirs=theirs):
                    self.assertNotIn(theirs, text)
        body = self.ask(self.their_admin, "expenses/", schools.THEIR_HOST).json()
        self.assertEqual([r["description"] for r in body["rows"]], ["Grace diesel"])


class FilesTests(schools.MoneySetUp):
    def table(self, path, body=None):
        answer = self.send(self.bursar, path, body)
        self.assertEqual(answer.status_code, 200, answer.content)
        self.assertEqual(answer["Cache-Control"], "private, no-store")
        self.assertTrue(answer.content.startswith(b"\xef\xbb\xbf"))
        return list(csv.reader(io.StringIO(answer.content.decode("utf-8-sig"))))

    def column(self, rows, name):
        at = rows[0].index(name)
        return [r[at] if len(r) > at else "" for r in rows[1:]]

    def test_payments_with_their_reversals_add_up_to_the_report(self):
        rows = self.table("files/payments/", {"term_id": self.first.pk})
        self.assertEqual(self.column(rows, "Type"), ["Payment", "Payment", "Payment reversed", "Payment", ""])
        self.assertEqual(
            self.column(rows, "Amount received (naira)"), ["100000.00", "5000.00", "-5000.00", "30000.00", "130000.00"]
        )
        reversed_row = rows[3]
        self.assertEqual(reversed_row[rows[0].index("Details")], "Keyed twice")
        self.assertEqual(reversed_row[rows[0].index("Recorded by")], "Bola Bursar")
        now = self.ask(self.bursar, f"income/?term_id={self.first.pk}").json()["now"]
        self.assertEqual(now["received_kobo"], 130_000 * N)

    def test_the_debtor_list_ends_with_its_total_and_how_it_is_made(self):
        rows = self.table("debtors/csv/")
        owed = dict(zip(self.column(rows, "Student"), self.column(rows, "Total owed (naira)")))
        self.assertEqual((owed["Ada Obi"], owed["Bisi Ade"], owed["Tunde Bello"]), ("139999.50", "120000.00", "50000.00"))
        totals = {r[0]: r for r in rows if r}
        self.assertEqual(totals["Total for the school"][10], "309999.50")
        self.assertEqual(totals["Total owed"], ["Total owed", "309999.50"])
        self.assertIn("'+2348031234567", rows[1])

    def test_expenses_with_their_reversals_add_up_to_money_out(self):
        self.spend(self.bursar, 80_000.25, day=date(2026, 2, 1))
        wrong = self.spend(self.bursar, 7_000, day=date(2026, 2, 2), description="=HYPERLINK(1)")
        self.send(self.bursar, f"expenses/{wrong.pk}/reverse/", {"reason": "Not ours"})
        self.approval_on()
        self.spend(self.bursar, 500, form_key=uuid.uuid4())
        rows = self.table("files/expenses/")

        self.assertEqual(self.column(rows, "Type"), ["Expense", "Expense", "Reversal", "Expense", ""])
        self.assertEqual(self.column(rows, "Reason")[2], "Not ours")
        self.assertEqual(self.column(rows, "Status")[3], "Waiting for approval")
        self.assertEqual(self.column(rows, "Counted in reports (naira)"),
                         ["80000.25", "7000.00", "-7000.00", "0.00", "80000.25"])
        self.assertEqual(self.column(rows, "Description")[1], "'=HYPERLINK(1)")
        self.assertEqual(self.ask(self.bursar, "income/").json()["now"]["spent_kobo"], 80_000_25)

    def test_income_and_expenses_says_what_the_screen_says(self):
        self.spend(self.bursar, 80_000.25)
        rows = {r[0]: r[1:] for r in self.table("files/income/") if r}
        self.assertEqual(rows["School fees received"], ["208000.50", "130000.00"])
        self.assertEqual(rows["Money out: Diesel and power"], ["80000.25", "0.00"])
        self.assertEqual(rows["Money in minus money out"], ["128000.25", "130000.00"])
        self.assertEqual(rows["Total still owed"], ["309999.50", "160000.00"])
        self.assertIn("This report counts money actually received and spent, not fees still owed.", rows)

    def test_every_file_is_recorded_with_who_and_when_and_never_changed(self):
        self.send(self.principal, "debtors/pdf/", {"section": "left"})
        self.table("files/payments/")
        with connected_to(self.stmarys):
            taken = list(MoneyExport.objects.order_by("pk"))
            self.assertEqual(
                [(t.kind, t.format, t.exported_by_id, t.exported_by_name, t.rows) for t in taken],
                [("debtors", "pdf", self.principal.pk, "Ngozi Head", 1), ("payments", "csv", self.bursar.pk, "Bola Bursar", 3)],
            )
            self.assertIn("Left the school", taken[0].covering)
            self.assertIsNotNone(taken[0].exported_at)
            for sql in ("UPDATE money_moneyexport SET rows = 0", "DELETE FROM money_moneyexport"):
                with self.assertRefusedBy("money_moneyexport is append-only"):
                    with transaction.atomic(), connection.cursor() as cursor:
                        cursor.execute(sql)
        with connected_to(self.grace):
            self.assertEqual(MoneyExport.objects.count(), 0)

    def test_amounts_are_never_floats(self):
        self.assertEqual(exports.plain(-5), "-0.05")
        self.assertEqual(exports.plain(10**17 + 1), "1000000000000000.01")
