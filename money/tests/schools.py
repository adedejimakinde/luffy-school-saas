"""Two schools with money in them, for every test here. Imported as a module, never the class.

St Mary's, in naira, by hand:

    First term 2025/2026 (15 Sep 2025 to 11 Jan 2026, holiday included)
      Ada     billed 150,000, discount 10,000, paid 100,000, and 5,000 paid and reversed
              => 40,000 brought forward
      Bisi    billed 150,000, paid 30,000, then left                  => 120,000 owed
    Second term 2025/2026 (from 12 Jan 2026, current)
      Ada     billed 160,000 and 3,000 more, the 3,000 reversed; paid 60,000.50
              (not 5,000: two reversals that cancel out hide a total that forgets them)
              => 40,000 + 160,000 - 60,000.50 = 139,999.50 owed
      Chidi   billed 160,000, discount 20,000, paid 150,000, refunded 2,000
              => 8,000 in credit
      Tunde   billed 50,000, in no class                               => 50,000 owed

    Total owed: 139,999.50 + 120,000 + 50,000 = 309,999.50

Grace Academy has a debtor, a payment and an expense of its own, none of which may show.
"""

import json
import uuid
from datetime import date
from unittest import mock

from django.db import connection

from academics import services as academics
from academics.models import ClassGroup, Term, TermName
from accounts.models import Guardianship, Role, User
from accounts.services import grant_membership
from fees import services as fees
from fees.models import FeeLedgerEntry
from fees.tests import test_fees_api as fee_books
from money import expenses
from money.models import Expense, ExpenseCategory
from schools.models import Domain
from schools.tests.tenants import connected_to

HOST = fee_books.HOST
THEIR_HOST = "grace.testserver"
N = 100

#: The second term's first day, and a day inside it that stands for today.
SECOND = date(2026, 1, 12)
TODAY = date(2026, 2, 20)

ADA_OWES = 13_999_950
BISI_OWES = 120_000 * N
TUNDE_OWES = 50_000 * N
OWED = ADA_OWES + BISI_OWES + TUNDE_OWES
CHIDI_CREDIT = 8_000 * N


class MoneySetUp(fee_books.FeesApiSetUp):
    def setUp(self):
        super().setUp()
        clock = mock.patch("django.utils.timezone.localdate", return_value=TODAY)
        clock.start()
        self.addCleanup(clock.stop)
        Domain.objects.create(tenant=self.grace, domain=THEIR_HOST, is_primary=True)
        self.second_admin = self.staff_at("ifeoma", "Ifeoma Admin", Role.ADMIN, self.stmarys)
        self.their_admin = self.staff_at("gbenga", "Gbenga Grace", Role.ADMIN, self.grace)
        self.bisi = self.child("bisi", "Bisi Ade", self.stmarys, reference="SM/003")
        self.tunde = self.child("tunde", "Tunde Bello", self.stmarys)
        mother = User.objects.create_user("mama", full_name="Mama Obi")
        Guardianship.objects.create(
            guardian=mother, student=self.ada, relationship="mother", is_primary_contact=True,
            entered_name="Mrs Obi", entered_contact="+2348031234567",
        )
        with connected_to(self.stmarys):
            self.first = Term.objects.get()
            self.group = ClassGroup.objects.get()
            self.other_group = ClassGroup.objects.create(name="JSS 2B", level=2)
            academics.place_student(self.group, self.first, self.bisi)
            self.second = Term.objects.create(
                session="2025/2026", name=TermName.SECOND, starts_on=SECOND, ends_on=date(2026, 4, 2)
            )
            academics.set_current_term(self.second)
            for child in (self.ada, self.chidi):
                academics.place_student(self.group, self.second, child)

            def paid(child, term, naira, day, **more):
                return fees.record_payment(
                    child, term, int(naira * N), method="cash", effective_on=day, recorded_by=self.bursar, **more
                )

            one, two = date(2025, 10, 1), date(2026, 2, 2)
            fees.discount(self.ada, self.first, 10_000 * N, narration="Staff child", effective_on=one)
            paid(self.ada, self.first, 100_000, one)
            twice = paid(self.ada, self.first, 5_000, one)
            fees.reverse_entry(twice, reason="Keyed twice", recorded_by=self.bursar, effective_on=one)
            fees.charge(self.bisi, self.first, 150_000 * N, narration="Tuition", effective_on=one)
            paid(self.bisi, self.first, 30_000, one)
            fees.charge(self.ada, self.second, 160_000 * N, narration="Tuition", effective_on=two)
            bus = fees.charge(self.ada, self.second, 3_000 * N, narration="Bus", effective_on=two)
            fees.reverse_entry(bus, reason="Does not take the bus", recorded_by=self.bursar, effective_on=two)
            self.ada_paid = paid(self.ada, self.second, 60_000.5, two)
            fees.charge(self.chidi, self.second, 160_000 * N, narration="Tuition", effective_on=two)
            fees.discount(self.chidi, self.second, 20_000 * N, narration="Scholarship", effective_on=two)
            paid(self.chidi, self.second, 150_000, two)
            fees.refund(self.chidi, self.second, 2_000 * N, method="cash", effective_on=two, recorded_by=self.bursar)
            fees.charge(self.tunde, self.second, 50_000 * N, narration="Tuition", effective_on=two)
        self.bisi.end(on=date(2025, 12, 1))
        with connected_to(self.grace):
            their_term = Term.objects.get()
            fees.record_payment(
                self.zainab, their_term, 11_111 * N, method="cash", effective_on=date(2025, 10, 1)
            )
            self.theirs = self.spend(self.their_admin, 77_777, school=self.grace, description="Grace diesel")

    def staff_at(self, username, name, role, school):
        user = User.objects.create_user(username, fee_books.PASSWORD, full_name=name)
        grant_membership(user, school, role)
        return user

    # -- expenses --------------------------------------------------------------

    def spend(self, user, naira, *, day=TODAY, category="Diesel and power", school=None, **more):
        """An expense through the service, on `school`'s schema."""
        with connected_to(school or self.stmarys):
            expense, _ = expenses.record(
                user, spent_on=day, category=ExpenseCategory.objects.get(name=category), amount_kobo=int(naira * N),
                **{"description": "Diesel for the generator", "paid_to": "Total, Bodija", "method": "cash",
                   "form_key": uuid.uuid4(), **more},
            )
        return expense

    def category(self, name="Diesel and power"):
        with connected_to(self.stmarys):
            return ExpenseCategory.objects.get(name=name)

    def approval_on(self):
        with connected_to(self.stmarys):
            expenses.set_approval(self.admin, self.stmarys, True)

    def every_expense(self):
        """Every column of every row, to compare before and after a refused write."""
        with connected_to(self.stmarys):
            return list(Expense.objects.order_by("pk").values())

    # -- requests --------------------------------------------------------------

    def ask(self, user, path, host=HOST):
        self.client.force_login(user)
        return self.client.get(f"/api/money/{path}", HTTP_HOST=host)

    def send(self, user, path, body=None, host=HOST):
        self.client.force_login(user)
        return self.client.post(
            f"/api/money/{path}", data=json.dumps(body or {}), content_type="application/json", HTTP_HOST=host
        )

    def expense_form(self, **overrides):
        return {
            "form_key": str(uuid.uuid4()), "amount": "15,000.50", "category_id": str(self.category().pk),
            "description": "Diesel for the generator", "paid_to": "Total, Bodija", "method": "cash",
            "spent_on": TODAY.isoformat(), **overrides,
        }

    def send_expense(self, user=None, host=HOST, **overrides):
        self.client.force_login(user or self.bursar)
        return self.client.post("/api/money/expenses/", data=self.expense_form(**overrides), HTTP_HOST=host)

    def ledger(self, **filters):
        """The plain sum of the fee ledger's own rows."""
        with connected_to(self.stmarys):
            return FeeLedgerEntry.objects.filter(**filters).balance()

    def tearDown(self):
        connection.set_schema_to_public()


__all__ = ["MoneySetUp"]
