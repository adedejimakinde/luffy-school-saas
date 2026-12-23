"""An expense is never edited or deleted, only reversed; and with approval on, it waits."""

import io
import uuid
from datetime import date, timedelta

from django.db import connection, transaction
from django.db.models import QuerySet
from django.core.files.uploadedfile import SimpleUploadedFile

from audit.models import Change
from money import expenses, income, periods
from money.models import Expense, ExpenseApproval, ExpenseCategory, MoneyRecordIsKept
from money.tests import schools
from schools.tests.tenants import connected_to, make_school_by_migrating

N = schools.N
TODAY = schools.TODAY


def a_photo(size=(900, 1200)):
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", size, (240, 240, 240)).save(out, "JPEG")
    return SimpleUploadedFile("receipt.jpg", out.getvalue(), "image/jpeg")


def a_pdf():
    from weasyprint import HTML

    return SimpleUploadedFile("receipt.pdf", HTML(string="<p>Paid</p>").write_pdf(), "application/pdf")


class NeverEditedTests(schools.MoneySetUp):
    def setUp(self):
        super().setUp()
        self.expense = self.spend(self.bursar, 15_000)

    def test_the_app_refuses_every_way_of_changing_one(self):
        before = self.every_expense()
        with connected_to(self.stmarys):
            row = Expense.objects.get()
            row.amount_kobo = 1
            for name, change in {
                "save": row.save,
                "delete": row.delete,
                "bulk update": lambda: Expense.objects.update(amount_kobo=1),
                "bulk delete": Expense.objects.all().delete,
                "bulk_update": lambda: Expense.objects.bulk_update([row], ["amount_kobo"]),
            }.items():
                with self.subTest(way=name), self.assertRaises(MoneyRecordIsKept):
                    change()
        self.assertEqual(self.every_expense(), before)

    def test_postgres_refuses_what_goes_around_the_app(self):
        """The trigger, by raw SQL and by a plain QuerySet that skips the model's refusals."""
        before = self.every_expense()
        with connected_to(self.stmarys):
            for sql in (
                "UPDATE money_expense SET amount_kobo = 1",
                "UPDATE money_expense SET description = 'Something else'",
                "DELETE FROM money_expense",
            ):
                with self.subTest(sql=sql), self.assertRefusedBy("money_expense is append-only"):
                    with transaction.atomic(), connection.cursor() as cursor:
                        cursor.execute(sql)
            with self.assertRefusedBy("money_expense is append-only"), transaction.atomic():
                QuerySet(Expense).filter(pk=self.expense.pk).update(amount_kobo=1)
        self.assertEqual(self.every_expense(), before)

    def test_control_without_the_trigger_the_same_update_goes_through(self):
        """What the test above would look like with no guard: the row really changes."""
        with connected_to(self.stmarys), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("DROP TRIGGER money_expense_append_only ON money_expense")
                cursor.execute("UPDATE money_expense SET amount_kobo = 1")
            self.assertEqual(Expense.objects.get().amount_kobo, 1)
            transaction.set_rollback(True)
        self.assertEqual(self.every_expense()[0]["amount_kobo"], 15_000 * N)

    def test_no_route_edits_or_deletes_one(self):
        self.client.force_login(self.admin)
        for method in ("put", "patch", "delete"):
            for path in (f"/api/money/expenses/{self.expense.pk}/", "/api/money/expenses/"):
                with self.subTest(method=method, path=path):
                    answer = getattr(self.client, method)(path, HTTP_HOST=schools.HOST)
                    self.assertIn(answer.status_code, (404, 405))

    def test_a_school_made_the_real_way_has_the_guards_and_the_categories(self):
        connection.set_schema_to_public()
        third = make_school_by_migrating("Third School", "third", "third")
        with connected_to(third):
            self.assertEqual(ExpenseCategory.objects.count(), 10)
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT t.tgname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'third' AND c.relname LIKE 'money_%%' AND NOT t.tgisinternal"
                )
                names = {row[0] for row in cursor.fetchall()}
        self.assertEqual(names, {
            "money_expense_append_only", "money_expenseapproval_append_only", "money_moneyexport_append_only",
            "money_reversal_is_exact", "money_approval_is_a_second_person",
        })


class ReversalTests(schools.MoneySetUp):
    def setUp(self):
        super().setUp()
        self.expense = self.spend(self.bursar, 15_000, day=TODAY - timedelta(days=3))

    def reverse(self, user=None, reason="Wrong amount", expense=None):
        return self.send(user or self.bursar, f"expenses/{(expense or self.expense).pk}/reverse/", {"reason": reason})

    def test_it_is_the_exact_opposite_with_why_and_who_and_both_lines_stay(self):
        answer = self.reverse(self.admin)
        self.assertEqual(answer.status_code, 201)
        with connected_to(self.stmarys):
            undone = Expense.objects.get(reverses__isnull=False)
            self.assertEqual(Expense.objects.count(), 2)
        self.assertEqual(
            (undone.amount_kobo, undone.reverses_id, undone.reason, undone.recorded_by_id, undone.recorded_by_name,
             undone.spent_on),
            (-15_000 * N, self.expense.pk, "Wrong amount", self.admin.pk, "Ade Admin", TODAY),
        )

    def test_it_needs_a_reason_at_the_route_and_at_the_database(self):
        for reason in ("", "   "):
            with self.subTest(reason=reason):
                self.assertEqual(self.reverse(reason=reason).status_code, 422)
                with self.assertRefusedBy("an_expense_reversal_says_why"):
                    self.raw_reversal(reason=reason)
        self.assertEqual(len(self.every_expense()), 1)

    def raw_reversal(self, **overrides):
        """A reversal row past the service, as an import or `psql` would write one."""
        row = {
            "spent_on": TODAY, "category_id": self.expense.category_id, "category_name": "Diesel and power",
            "description": "Diesel", "paid_to": "Total", "method": "cash", "amount_kobo": -self.expense.amount_kobo,
            "receipt_key": "", "needs_approval": False, "reverses_id": self.expense.pk, "reason": "Wrong amount",
            "recorded_by_id": self.bursar.pk, "recorded_by_name": "Bola Bursar", **overrides,
        }
        with connected_to(self.stmarys), transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO money_expense ({', '.join(row)}, recorded_at) VALUES ({', '.join(['%s'] * len(row))}, now())",
                list(row.values()),
            )

    def test_the_database_refuses_one_with_nobody_named_or_not_exact(self):
        other = self.category("Food")
        for name, overrides in {
            "an_expense_says_who_recorded_it": {"recorded_by_name": " "},
            "recorded_by_id": {"recorded_by_id": None},
            "must undo its expense exactly": {"amount_kobo": -1},
            "the same category": {"category_id": other.pk},
        }.items():
            with self.subTest(refused_by=name), self.assertRefusedBy(name):
                self.raw_reversal(**overrides)

    def test_once_and_final(self):
        self.assertEqual(self.reverse().status_code, 201)
        self.assertEqual(self.reverse().status_code, 422)
        with self.assertRefusedBy("an_expense_is_reversed_at_most_once"):
            self.raw_reversal()
        with connected_to(self.stmarys):
            undone = Expense.objects.get(reverses__isnull=False)
        self.assertEqual(self.reverse(expense=undone).status_code, 422)
        with self.assertRefusedBy("cannot itself be reversed"):
            self.raw_reversal(reverses_id=undone.pk, amount_kobo=-1)

    def test_the_principal_reads_and_may_not_reverse(self):
        self.assertEqual(self.reverse(self.principal).status_code, 403)
        self.assertEqual(len(self.every_expense()), 1)

    def test_another_schools_expense_is_not_there_to_reverse(self):
        """Their row by number, on our host: ours or nobody's, never theirs."""
        with connected_to(self.grace):
            before = list(Expense.objects.values())
        self.send(self.bursar, f"expenses/{self.theirs.pk + 5000}/reverse/", {"reason": "x"})
        on_their_host = self.send(self.bursar, f"expenses/{self.theirs.pk}/reverse/", {"reason": "x"}, schools.THEIR_HOST)
        self.assertIn(on_their_host.status_code, (403, 404))
        with connected_to(self.grace):
            self.assertEqual(list(Expense.objects.values()), before)


class ApprovalTests(schools.MoneySetUp):
    def spent(self):
        with connected_to(self.stmarys):
            terms = periods.in_order()
            return income.money(periods.of_term(terms, self.second))

    def approve(self, user, expense):
        return self.send(user, f"expenses/{expense.pk}/approve/")

    def test_a_waiting_expense_does_not_count_and_an_approved_one_does(self):
        self.spend(self.bursar, 1_000)
        self.approval_on()
        waiting = self.spend(self.bursar, 15_000)

        column = self.spent()
        self.assertEqual((column.spent_kobo, column.waiting, column.waiting_kobo), (1_000 * N, 1, 15_000 * N))
        self.assertEqual(self.approve(self.admin, waiting).status_code, 201)
        column = self.spent()
        self.assertEqual((column.spent_kobo, column.waiting), (16_000 * N, 0))
        with connected_to(self.stmarys):
            approval = ExpenseApproval.objects.get()
        self.assertEqual((approval.approved_by_id, approval.approved_by_name), (self.admin.pk, "Ade Admin"))

    def test_nobody_approves_their_own(self):
        self.approval_on()
        own = self.spend(self.admin, 15_000)

        self.assertEqual(self.approve(self.admin, own).status_code, 403)
        with connected_to(self.stmarys), self.assertRefusedBy("approved by a second person"), transaction.atomic():
            ExpenseApproval.objects.create(expense=own, approved_by_id=self.admin.pk, approved_by_name="Ade Admin")
        self.assertEqual(self.spent().spent_kobo, 0)
        self.assertEqual(self.approve(self.second_admin, own).status_code, 201)
        self.assertEqual(self.spent().spent_kobo, 15_000 * N)

    def test_only_an_administrator_approves_or_changes_the_setting(self):
        self.approval_on()
        waiting = self.spend(self.admin, 15_000)
        for user in (self.bursar, self.principal):
            with self.subTest(user=user.username):
                self.assertEqual(self.approve(user, waiting).status_code, 403)
                self.assertEqual(self.send(user, "settings/", {"expenses_need_approval": False}).status_code, 403)
        self.assertEqual(self.send(self.admin, "settings/", {"expenses_need_approval": False}).status_code, 200)
        with connected_to(self.stmarys):
            self.assertEqual(Change.objects.filter(kind="expense-approval").count(), 2)

    def test_turning_it_off_does_not_let_a_waiting_expense_through(self):
        self.approval_on()
        self.spend(self.bursar, 15_000)
        with connected_to(self.stmarys):
            expenses.set_approval(self.admin, self.stmarys, False)
        self.assertEqual(self.spent().spent_kobo, 0)

    def test_a_waiting_expense_reversed_never_counts_and_cannot_be_approved(self):
        self.approval_on()
        waiting = self.spend(self.bursar, 15_000)
        self.send(self.bursar, f"expenses/{waiting.pk}/reverse/", {"reason": "Not bought"})

        column = self.spent()
        self.assertEqual((column.spent_kobo, column.waiting), (0, 0))
        self.assertEqual(self.approve(self.admin, waiting).status_code, 422)
        with connected_to(self.stmarys), self.assertRefusedBy("waiting for approval"), transaction.atomic():
            ExpenseApproval.objects.create(expense=waiting, approved_by_id=self.admin.pk, approved_by_name="Ade")

    def test_an_approval_is_kept_too(self):
        self.approval_on()
        self.approve(self.admin, self.spend(self.bursar, 15_000))
        with connected_to(self.stmarys), self.assertRefusedBy("money_expenseapproval is append-only"):
            with transaction.atomic(), connection.cursor() as cursor:
                cursor.execute("DELETE FROM money_expenseapproval")


class RecordingTests(schools.MoneySetUp):
    def test_the_form_records_one_expense_however_often_it_is_sent(self):
        key = str(uuid.uuid4())
        first, again = self.send_expense(form_key=key), self.send_expense(form_key=key)

        self.assertEqual((first.status_code, again.status_code), (201, 200))
        self.assertEqual(first.json()["expense_id"], again.json()["expense_id"])
        self.assertEqual(first.json()["amount_kobo"], 1_500_050)
        self.assertEqual(self.send_expense(form_key=key, amount="16,000").status_code, 409)
        self.assertEqual(len(self.every_expense()), 1)

    def test_what_is_missing_or_wrong_is_a_sentence_and_records_nothing(self):
        for name, wrong in {
            "amount": {"amount": "12.345"}, "nothing": {"amount": "0"}, "category": {"category_id": ""},
            "what": {"description": " "}, "who": {"paid_to": ""}, "how": {"method": "cheque"},
            "date": {"spent_on": "yesterday"}, "future": {"spent_on": (TODAY + timedelta(days=1)).isoformat()},
            "key": {"form_key": "x"},
        }.items():
            with self.subTest(name):
                answer = self.send_expense(**wrong)
                self.assertEqual(answer.status_code, 422, answer.content)
                self.assertTrue(answer.json()["detail"])
        self.assertEqual(self.every_expense(), [])

    def test_a_receipt_photo_and_a_pdf_are_kept_and_sent_only_to_readers(self):
        for upload, variant_type in ((a_photo(), "image/webp"), (a_pdf(), "application/pdf")):
            with self.subTest(variant_type):
                answer = self.send_expense(receipt=upload)
                self.assertEqual(answer.status_code, 201, answer.content)
                self.assertEqual(answer.json()["receipt"]["state"], "ready")
                path = f"expenses/{answer.json()['expense_id']}/receipt/"
                sent = self.ask(self.principal, path)
                self.assertEqual((sent.status_code, sent["Content-Type"]), (200, variant_type))
                self.assertEqual(sent["Cache-Control"], "private, no-store")
                for user in (self.vp, self.teacher, self.parent):
                    self.assertEqual(self.ask(user, path).status_code, 404)

    def test_a_file_that_is_neither_is_refused_and_records_nothing(self):
        answer = self.send_expense(receipt=SimpleUploadedFile("receipt.docx", b"PK\x03\x04 not a picture"))
        self.assertEqual(answer.status_code, 422)
        self.assertEqual(self.every_expense(), [])

    def test_a_receipt_is_not_on_the_generic_files_route_even_for_the_office(self):
        self.send_expense(receipt=a_photo())
        key = self.every_expense()[0]["receipt_key"]
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(f"/files/{key}/full.webp", HTTP_HOST=schools.HOST).status_code, 404)

    def test_salaries_are_one_total_a_month(self):
        salaries = str(self.category("Salaries").pk)
        body = {"category_id": salaries, "salary_month": "2026-01", "amount": "2,400,000"}

        self.assertEqual(self.send_expense(category_id=salaries).status_code, 422)
        first = self.send_expense(**body)
        self.assertEqual((first.status_code, first.json()["salary_month"]), (201, "2026-01-01"))
        self.assertEqual(self.send_expense(**body).status_code, 422)
        self.assertEqual(self.send_expense(**{**body, "salary_month": "2026-02"}).status_code, 201)
        self.send(self.bursar, f"expenses/{first.json()['expense_id']}/reverse/", {"reason": "Wrong total"})
        self.assertEqual(self.send_expense(**body).status_code, 201)

    def test_categories_are_renamed_and_added_and_the_expense_keeps_its_own_name(self):
        self.spend(self.bursar, 1_000)
        diesel = self.category()
        renamed = self.send(self.bursar, f"categories/{diesel.pk}/", {"name": "Generator"})
        self.assertEqual((renamed.status_code, renamed.json()["name"]), (200, "Generator"))
        self.assertEqual(self.send(self.bursar, "categories/", {"name": "generator"}).status_code, 422)
        self.assertEqual(self.send(self.admin, "categories/", {"name": "Sports"}).status_code, 201)
        self.assertEqual(self.send(self.principal, "categories/", {"name": "Prizes"}).status_code, 403)
        self.assertEqual(self.every_expense()[0]["category_name"], "Diesel and power")
        with connected_to(self.grace):
            self.assertFalse(ExpenseCategory.objects.filter(name__in=("Generator", "Sports")).exists())

    def test_the_principal_may_not_record(self):
        self.assertEqual(self.send_expense(self.principal).status_code, 403)
        self.assertEqual(self.every_expense(), [])

    def test_the_list_holds_this_schools_term_and_says_what_each_reader_may_do(self):
        self.spend(self.bursar, 1_000)
        self.spend(self.bursar, 9_000, day=date(2025, 12, 20))
        body = self.ask(self.principal, "expenses/").json()

        self.assertEqual([r["amount_kobo"] for r in body["rows"]], [1_000 * N])
        self.assertEqual((body["spent_kobo"], body["may_record"], body["rows"][0]["may_reverse"]), (1_000 * N, False, False))
        self.assertNotIn("Grace", str(body))


