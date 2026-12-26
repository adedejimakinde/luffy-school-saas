"""Two schools with staff on the payroll, for every test here. Imported as a module, never the class.

St Mary's, a month, in naira, by hand (pension on, NHF off, March 2026):

    Musa Bello, teacher: basic 100,000, housing 60,000, transport 40,000, hazard 20,000,
      cooperative 5,000 until stopped
        gross                         220,000
        pension base                  200,000 (hazard is not in it)
        staff pension 8%               16,000    school 10%   20,000
        taxable a year   (220,000 - 16,000) x 12 = 2,448,000
        tax a year       (2,448,000 - 800,000) x 15% = 247,200, a month 20,600
        net              220,000 - 16,000 - 20,600 - 5,000 = 178,400
    Ruth Ojo, guard, no login: basic 40,000, housing 20,000, transport 15,000
        gross                          75,000
        staff pension 6,000, school 7,500
        taxable a year   69,000 x 12 = 828,000, tax 28,000 x 15% = 4,200, a month 350
        net              75,000 - 6,000 - 350 = 68,650

Grace Academy has a member of staff of its own, none of whose pay may show.
"""

import json
from datetime import date
from unittest import mock

from django.db import connection
from django.test import TestCase

from accounts.models import Role, User
from accounts.services import grant_membership
from audit.models import Change
from payroll import records, runs
from payroll.models import PayrollRun, StaffRecord
from schools.models import Domain, School
from schools.tests.tenants import connected_to, make_school

HOST, THEIR_HOST = "st-marys.testserver", "grace.testserver"
PASSWORD = "a-long-password-1"
TODAY = date(2026, 3, 28)
MARCH, APRIL = date(2026, 3, 1), date(2026, 4, 1)
N = 100

MUSA_NET, RUTH_NET = 178_400 * N, 68_650 * N

#: Made up, and written here once: what must never leave in full.
ACCOUNT, TAX_ID, RSA_PIN, NHF = "0123456789", "12345678901", "PEN100200300400", "NHF7654321"
THEIR_ACCOUNT = "9876543210"


def form(**overrides):
    """A staff record as the page sends it."""
    return {
        "full_name": "Musa Bello", "staff_number": "SM/01", "job": "Teacher", "employment": "full_time",
        "starts_on": "2024-09-01", "bank_name": "Wema Bank", "account_name": "Musa Bello",
        "account_number": ACCOUNT, "tax_id": TAX_ID, "pfa": "Stanbic IBTC Pension", "rsa_pin": RSA_PIN,
        "basic": "100,000", "housing": "60,000", "transport": "40,000",
        "items": [
            {"kind": "allowance", "name": "Hazard", "amount": "20,000"},
            {"kind": "deduction", "name": "Cooperative", "amount": "5,000"},
        ],
        **overrides,
    }


class PayrollSetUp(TestCase):
    def setUp(self):
        clock = mock.patch("django.utils.timezone.localdate", return_value=TODAY)
        clock.start()
        self.addCleanup(clock.stop)
        self.stmarys = self.school("St Mary's", "st-marys", "st_marys", HOST)
        self.grace = self.school("Grace Academy", "grace", "grace", THEIR_HOST)
        self.admin = self.person("ade", "Ade Admin", Role.ADMIN)
        self.bursar = self.person("bola", "Bola Bursar", Role.BURSAR)
        self.principal = self.person("pat", "Pat Principal", Role.PRINCIPAL)
        self.vp = self.person("vic", "Vic Vice", Role.VICE_PRINCIPAL_ACADEMIC)
        self.musa_user = self.person("musa", "Musa Bello", Role.TEACHER)
        self.other_teacher = self.person("tola", "Tola Teacher", Role.TEACHER)
        self.parent = self.person("mama", "Mama Obi", Role.PARENT)
        self.their_admin = self.person("gbenga", "Gbenga Grace", Role.ADMIN, self.grace)
        self.their_teacher = self.person("zed", "Zed Grace", Role.TEACHER, self.grace)
        with connected_to(self.stmarys):
            self.musa = records.save_as(self.admin, self.stmarys, form(user_id=str(self.musa_user.pk)))
            self.ruth = records.save_as(self.admin, self.stmarys, form(
                full_name="Ruth Ojo", staff_number="SM/02", job="Guard", basic="40,000", housing="20,000",
                transport="15,000", items=[], account_number="0222333444", tax_id="", rsa_pin="", pfa="",
            ))
        with connected_to(self.grace):
            self.zed = records.save_as(self.their_admin, self.grace, form(
                full_name="Zed Grace", staff_number="GA/01", account_number=THEIR_ACCOUNT, items=[],
                user_id=str(self.their_teacher.pk),
            ))

    def school(self, name, slug, schema, host):
        school = make_school(name, slug, schema)
        Domain.objects.create(tenant=school, domain=host, is_primary=True)
        School.objects.filter(pk=school.pk).update(payroll_on=True)
        school.payroll_on = True
        return school

    def person(self, username, name, role, school=None):
        user = User.objects.create_user(username, PASSWORD, full_name=name, email=f"{username}@school.test")
        grant_membership(user, school or self.stmarys, role)
        return user

    def allow(self, school=None, **switches):
        School.objects.filter(pk=(school or self.stmarys).pk).update(**switches)

    # -- through the services ----------------------------------------------------

    def approved(self, month=MARCH, school=None, admin=None) -> PayrollRun:
        school, admin = school or self.stmarys, admin or self.admin
        with connected_to(school):
            run = runs.prepare_as(admin, school, month)
            return runs.approve_as(admin, school, run.pk, runs.build(run).mark)

    def saved(self, record, **overrides) -> StaffRecord:
        """Musa's form again with something changed, through the service."""
        with connected_to(self.stmarys):
            items = [
                {"id": i.pk, "kind": i.kind, "name": i.name, "amount": str(i.amount_kobo // N),
                 "months": str(i.months or ""), "last_month": f"{i.last_month:%Y-%m}" if i.last_month else ""}
                for i in record.items.all()
            ]
            return records.save_as(
                self.admin, self.stmarys,
                form(**{"user_id": str(record.user_id or ""), "items": items, **overrides}), record.pk,
            )

    def trail(self, school=None, **filters):
        with connected_to(school or self.stmarys):
            return list(Change.objects.filter(**filters))

    # -- requests ------------------------------------------------------------------

    def ask(self, user, path, host=HOST):
        self.client.force_login(user)
        return self.client.get(f"/api/payroll/{path}", HTTP_HOST=host)

    def send(self, user, path, body=None, host=HOST):
        self.client.force_login(user)
        return self.client.post(
            f"/api/payroll/{path}", data=json.dumps(body or {}), content_type="application/json", HTTP_HOST=host
        )

    def tearDown(self):
        connection.set_schema_to_public()


__all__ = ["PayrollSetUp"]
