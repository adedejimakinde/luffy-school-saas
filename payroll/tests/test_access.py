"""Who sees pay, what is masked and encrypted, and that every look and file is recorded."""

import csv
import io

from django.core import mail
from django.db import connection
from django.test import override_settings

from accounts.models import Role
from accounts.services import grant_membership
from files.models import StoredFile
from payroll import alerts, records, runs, sealed
from payroll.models import PayChange, PayrollLine, StaffRecord
from schools.tests.tenants import connected_to

from . import schools as x

PRIVATE = (x.ACCOUNT, x.TAX_ID, x.RSA_PIN, x.NHF)


class WhoSeesPayTests(x.PayrollSetUp):
    def setUp(self):
        super().setUp()
        self.run_ = self.approved()
        with connected_to(self.stmarys):
            self.line = PayrollLine.objects.get(staff=self.musa)
        self.reads = ("overview/", "staff/", f"staff/{self.musa.pk}/", f"runs/{self.run_.pk}/", f"payslips/{self.line.pk}/")

    def codes(self, user, host=x.HOST):
        return {self.ask(user, path, host).status_code for path in self.reads}

    def test_only_the_administrator_until_the_school_says_otherwise(self):
        self.assertEqual(self.codes(self.admin), {200})
        for user in (self.bursar, self.principal, self.vp, self.other_teacher, self.musa_user, self.parent):
            with self.subTest(user=user.username):
                self.assertEqual(self.codes(user), {404})

    def test_the_bursars_setting_opens_it_to_the_bursar_and_lets_them_prepare_only(self):
        self.allow(payroll_bursar_prepares=True)
        self.assertEqual(self.codes(self.bursar), {200})
        for user in (self.principal, self.vp, self.other_teacher, self.parent):
            self.assertEqual(self.codes(user), {404}, user.username)
        run = f"runs/{self.run_.pk}"
        for path, body in (
            ("staff/", x.form(staff_number="SM/09")),
            (f"staff/{self.musa.pk}/", x.form(account_number="0999888777")),
            (f"{run}/approve/", {"mark": ""}),
            ("switch/", {"name": "payroll_bursar_prepares", "on": True}),
            ("settings/", {"nhf_applies": True}),
        ):
            with self.subTest(path=path):
                self.assertEqual(self.send(self.bursar, path, body).status_code, 403)
        with connected_to(self.stmarys):
            self.assertEqual(StaffRecord.objects.get(pk=self.musa.pk).account_number, x.ACCOUNT)
        self.assertEqual(self.send(self.bursar, f"{run}/files/bank/").status_code, 200)

    def test_the_principals_setting_opens_it_to_read_and_nothing_else(self):
        self.allow(payroll_principal_views=True)
        self.assertEqual(self.codes(self.principal), {200})
        self.assertEqual(self.codes(self.bursar), {404})
        for path, body in (
            ("runs/", {"month": "2026-04"}), ("adjustments/", {"staff_id": self.musa.pk}), ("staff/", x.form()),
            (f"runs/{self.run_.pk}/files/bank/", {}), (f"payslips/{self.line.pk}/pdf/", {}),
            (f"runs/{self.run_.pk}/approve/", {"mark": ""}),
        ):
            with self.subTest(path=path):
                self.assertEqual(self.send(self.principal, path, body).status_code, 403)
        self.assertEqual(self.ask(self.principal, f"runs/{self.run_.pk}/").json()["files"], [])

    def test_switched_off_there_is_nothing_for_anybody_but_the_switch(self):
        self.allow(payroll_on=False, payroll_bursar_prepares=True, payroll_principal_views=True)
        for user in (self.bursar, self.principal):
            self.assertEqual(self.codes(user), {404})
        self.assertEqual(self.ask(self.admin, "overview/").json()["on"], False)
        for path in (*self.reads[1:], "mine/"):
            self.assertEqual(self.ask(self.admin, path).status_code, 404, path)
        self.assertEqual(self.send(self.admin, "switch/", {"name": "payroll_on", "on": True}).status_code, 200)
        self.assertEqual(self.codes(self.admin), {200})

    def test_the_menu_shows_payroll_exactly_when_it_opens(self):
        everybody = (self.admin, self.bursar, self.principal, self.vp, self.other_teacher)
        for switches, readers in (
            ({}, {"ade"}),
            ({"payroll_bursar_prepares": True}, {"ade", "bola"}),
            ({"payroll_principal_views": True}, {"ade", "bola", "pat"}),
            ({"payroll_on": False}, {"ade"}),
        ):
            self.allow(**switches)
            for user in everybody:
                with self.subTest(switches=switches, user=user.username):
                    self.client.force_login(user)
                    page = self.client.get("/help/", HTTP_HOST=x.HOST).content.decode()
                    self.assertEqual('href="/payroll/"' in page, user.username in readers)
                    self.assertEqual(self.ask(user, "overview/").status_code == 200, user.username in readers)

    def test_payroll_is_off_for_a_school_until_it_is_switched_on(self):
        from schools.models import School

        self.assertFalse(School._meta.get_field("payroll_on").get_default())

    def test_another_schools_payroll_is_never_visible(self):
        self.assertEqual(self.codes(self.their_admin), {403})
        theirs = self.approved(school=self.grace, admin=self.their_admin)
        shown = self.ask(self.admin, "staff/").content.decode() + self.ask(self.admin, f"runs/{theirs.pk}/").content.decode()
        self.assertNotIn("Zed", shown)
        shown = self.ask(self.their_admin, "staff/", x.THEIR_HOST).content.decode()
        self.assertIn("Zed", shown)
        self.assertNotIn("Musa", shown)

    def test_an_administrator_elsewhere_who_only_teaches_here_sees_nothing_here(self):
        """Signed in at both schools: the role that counts is the one held at this one."""
        grant_membership(self.their_admin, self.stmarys, Role.TEACHER)
        self.assertEqual(self.codes(self.their_admin), {404})
        self.assertEqual(self.ask(self.their_admin, "staff/", x.THEIR_HOST).status_code, 200)


class MyPayslipsTests(x.PayrollSetUp):
    def test_staff_see_only_their_own_and_only_once_approved(self):
        with connected_to(self.stmarys):
            run = runs.prepare_as(self.admin, self.stmarys, x.MARCH)
        self.assertEqual(self.ask(self.musa_user, "mine/").json()["rows"], [], "a draft shows nothing")
        with connected_to(self.stmarys):
            runs.approve_as(self.admin, self.stmarys, run.pk, runs.build(run).mark)
            lines = {line.full_name: line.pk for line in PayrollLine.objects.all()}
        rows = self.ask(self.musa_user, "mine/").json()["rows"]
        self.assertEqual([r["line_id"] for r in rows], [lines["Musa Bello"]])
        slip = self.ask(self.musa_user, f"mine/{lines['Musa Bello']}/")
        self.assertEqual(slip.json()["net_kobo"], x.MUSA_NET)
        self.assertEqual(self.ask(self.musa_user, f"mine/{lines['Ruth Ojo']}/").status_code, 404)
        self.assertEqual(self.send(self.musa_user, f"mine/{lines['Ruth Ojo']}/pdf/").status_code, 404)
        for user in (self.other_teacher, self.bursar):
            self.assertEqual(self.ask(user, "mine/").json()["rows"], [])
            self.assertEqual(self.ask(user, f"mine/{lines['Musa Bello']}/").status_code, 404)
        self.assertEqual(self.ask(self.parent, "mine/").status_code, 404)
        self.assertEqual(self.ask(self.their_teacher, f"mine/{lines['Musa Bello']}/", x.THEIR_HOST).status_code, 404)

    def test_the_privacy_notice_comes_with_the_first_payslip_until_it_is_read(self):
        self.assertFalse(self.ask(self.musa_user, "mine/").json()["show_notice"])
        self.send(self.admin, "settings/", {"privacy_notice": "Ask Ade about your pay record."})
        self.approved()
        mine = self.ask(self.musa_user, "mine/").json()
        self.assertEqual((mine["show_notice"], mine["notice"]), (True, "Ask Ade about your pay record."))
        self.send(self.musa_user, "mine/notice-read/")
        self.assertFalse(self.ask(self.musa_user, "mine/").json()["show_notice"])

    def test_home_names_the_newest_payslip_to_its_owner_alone(self):
        self.approved()

        def home(user):
            self.client.force_login(user)
            return self.client.get("/home/", HTTP_HOST=x.HOST).content.decode()

        self.assertIn('href="/payslips/"', home(self.musa_user))
        self.assertNotIn('href="/payslips/"', home(self.other_teacher))
        self.allow(payroll_on=False)
        self.assertNotIn('href="/payslips/"', home(self.musa_user))


class NumbersArePrivateTests(x.PayrollSetUp):
    def setUp(self):
        super().setUp()
        self.saved(self.musa, nhf_number=x.NHF, nhf_opted_in=True)
        self.send(self.admin, "settings/", {"nhf_applies": True})
        self.run_ = self.approved()

    def test_they_are_encrypted_in_every_column_that_holds_one(self):
        with connected_to(self.stmarys):
            for table in ("payroll_staffrecord", "payroll_payrollline"):
                with connection.cursor() as cursor:
                    cursor.execute(f"SELECT account_number, tax_id, rsa_pin, nhf_number, t::text FROM {table} t WHERE full_name = 'Musa Bello'")
                    *stored, whole = cursor.fetchone()
                for number, token in zip(PRIVATE, stored):
                    with self.subTest(table=table, number=number):
                        self.assertNotIn(number, whole)
                        self.assertEqual(sealed.unseal(token), number)
            self.assertEqual(StaffRecord.objects.get(pk=self.musa.pk).account_number, x.ACCOUNT)

    def test_no_screen_payslip_or_audit_row_holds_one_whole(self):
        from payroll import printing

        with connected_to(self.stmarys):
            line = PayrollLine.objects.select_related("run").get(staff=self.musa)
            shown = [printing.html_for(line, self.stmarys), str(list(PayChange.objects.values()))]
        for user, path in (
            (self.admin, "overview/"), (self.admin, "staff/"), (self.admin, f"staff/{self.musa.pk}/"),
            (self.admin, f"runs/{self.run_.pk}/"), (self.admin, f"payslips/{line.pk}/"),
            (self.musa_user, "mine/"), (self.musa_user, f"mine/{line.pk}/"),
        ):
            shown.append(self.ask(user, path).content.decode())
        shown += [str(vars(row)) for row in self.trail()]
        for text in shown:
            for number in PRIVATE:
                self.assertNotIn(number, text)
        self.assertIn("6789", shown[0], "the last four are there")
        summary = self.send(self.admin, f"runs/{self.run_.pk}/files/summary/").content.decode()
        self.assertFalse([n for n in PRIVATE if n in summary])

    def test_a_blank_box_leaves_a_number_as_it_is_and_clearing_it_is_asked_for(self):
        self.saved(self.musa, account_number="", tax_id="", rsa_pin="", nhf_number="", clear=["tax_id"])
        with connected_to(self.stmarys):
            now = StaffRecord.objects.get(pk=self.musa.pk)
        self.assertEqual((now.account_number, now.tax_id, now.rsa_pin), (x.ACCOUNT, "", x.RSA_PIN))

    def test_a_number_written_before_the_server_had_its_own_key_still_opens(self):
        with override_settings(PAYROLL_KEY=""):
            token = sealed.seal(x.ACCOUNT)
        with override_settings(PAYROLL_KEY="a-key-of-its-own"):
            self.assertEqual(sealed.unseal(token), x.ACCOUNT)
            newer = sealed.seal(x.ACCOUNT)
        with override_settings(PAYROLL_KEY="another-servers", SECRET_KEY="another-servers-too"):
            with self.assertRaises(sealed.CannotBeOpened):
                sealed.unseal(newer)

    def test_a_refusal_does_not_repeat_the_number(self):
        with self.assertRaises(records.RecordRefused) as refused:
            self.saved(self.musa, account_number="01234567891")
        self.assertNotIn("01234567891", str(refused.exception))


class FilesTests(x.PayrollSetUp):
    def setUp(self):
        super().setUp()
        self.saved(self.musa, nhf_number=x.NHF, nhf_opted_in=True)
        self.send(self.admin, "settings/", {"nhf_applies": True})
        self.run_ = self.approved()

    def file(self, kind, **body):
        response = self.send(self.admin, f"runs/{self.run_.pk}/files/{kind}/", body)
        self.assertEqual(response.status_code, 200, response.content)
        return list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))

    def test_the_bank_file_pays_each_person_their_net_and_has_no_total(self):
        head, musa, ruth = self.file("bank")
        self.assertEqual(head, ["Name", "Bank", "Account number", "Account name", "Amount", "Narration"])
        # NHF is 2,500 more off and 375 less tax: 178,400 - 2,500 + 375.
        self.assertEqual(musa, ["Musa Bello", "Wema Bank", x.ACCOUNT, "Musa Bello", "176275.00", "Salary March 2026"])
        self.assertEqual(ruth[2:5], ["0222333444", "Musa Bello", "68650.00"])

    def test_the_schedules_hold_what_each_office_needs(self):
        self.assertEqual(self.file("paye")[1][2:7], [x.TAX_ID, "220000.00", "2418000.00", "0.00", "20225.00"])
        self.assertEqual(self.file("pension", pfa="Stanbic IBTC Pension")[1:], [
            ["SM/01", "Musa Bello", x.RSA_PIN, "16000.00", "20000.00", "36000.00"],
            ["Total", "", "", "16000.00", "20000.00", "36000.00"],
        ])
        self.assertEqual(self.file("nhf")[1], ["SM/01", "Musa Bello", x.NHF, "2500.00"])
        self.assertIn(["NSITF", "", "", "2950.00"], self.file("summary"))

    def test_every_file_and_every_look_is_in_the_audit_trail_with_who_and_when(self):
        offered = self.ask(self.admin, f"runs/{self.run_.pk}/").json()["files"]
        self.assertEqual(len(offered), 6, "bank, PAYE, two pension funds, NHF and the summary")
        for one in offered:
            before = len(self.trail(kind="payroll-file"))
            self.file(one["kind"], pfa=one["pfa"])
            newest = self.trail(kind="payroll-file")
            with self.subTest(file=one["label"]):
                self.assertEqual(len(newest), before + 1)
                self.assertEqual((newest[0].by_name, newest[0].action), ("Ade Admin", "exported"))
                self.assertIsNotNone(newest[0].at)
        with connected_to(self.stmarys):
            line = PayrollLine.objects.get(staff=self.musa)
        self.assertTrue(self.send(self.musa_user, f"mine/{line.pk}/pdf/").content.startswith(b"%PDF-"))
        self.assertEqual(self.trail(kind="payroll-file")[0].by_name, "Musa Bello")
        self.allow(payroll_principal_views=True)
        for path in ("overview/", "staff/", f"staff/{self.musa.pk}/", f"runs/{self.run_.pk}/", f"payslips/{line.pk}/"):
            before = len(self.trail(kind="payroll-view"))
            self.ask(self.principal, path)
            rows = self.trail(kind="payroll-view")
            with self.subTest(view=path):
                self.assertEqual((len(rows), rows[0].by_name), (before + 1, "Pat Principal"))
        self.assertFalse(self.trail(self.grace, kind__in=["payroll-file", "payroll-view"]))

    def test_every_change_is_in_the_audit_trail_and_names_no_figure(self):
        self.saved(self.musa, basic="150,000", tax_id="99988877766")
        row = self.trail(kind="payroll-staff")[0]
        self.assertEqual(row.by_name, "Ade Admin")
        self.assertIn("Tax ID or NIN, Basic", row.summary)
        self.assertNotIn("150", str(vars(row)["summary"]) + str(row.after))
        self.send(self.admin, "switch/", {"name": "payroll_principal_views", "on": True})
        self.assertEqual(self.trail(kind="payroll-setting")[0].summary, "The principal can now view payroll.")

    def test_a_pension_share_below_the_law_is_refused(self):
        for field, share in (("pension_employer_rate", "9.99"), ("pension_employee_rate", "7")):
            self.assertEqual(self.send(self.admin, "settings/", {field: share}).status_code, 422, field)
        self.assertEqual(self.send(self.admin, "settings/", {"pension_employer_rate": "12.5"}).json()["pension_employer_rate"], 1250)


@override_settings(MESSAGING_PROVIDERS={"email": "messaging.smtp.SmtpProvider"}, EMAIL_HOST="mail.test")
class ChangeAlertTests(x.PayrollSetUp):
    def told(self, **change):
        """The emails sent for one change to Musa's record."""
        self.saved(self.musa, **change)
        with connected_to(self.stmarys):
            row = PayChange.objects.first()
            mail.outbox.clear()
            state = alerts.send_one(self.stmarys, row.pk)
            self.assertIsNone(alerts.send_one(self.stmarys, row.pk), "sent once, however often it is asked")
        return state, list(mail.outbox)

    def test_a_new_account_is_emailed_to_its_owner_by_its_last_four(self):
        state, [email] = self.told(account_number="0999888777")
        self.assertEqual((state, email.to), ("sent", ["musa@school.test"]))
        self.assertIn("Your bank details on the payroll at St Mary's were changed", email.body)
        self.assertIn("ends in 8777", email.body)
        self.assertNotIn("0999888777", email.body)
        self.assertIn(f"{x.HOST}/payslips/", email.body)

    def test_a_change_of_pay_is_emailed_with_no_amount(self):
        _, [email] = self.told(basic="123,456")
        self.assertIn("Your pay details", email.body)
        self.assertNotIn("123", email.body)

    def test_taking_the_login_off_tells_the_login_that_was_there(self):
        """Otherwise the login is taken off first, and the account changed with nobody told."""
        _, [email] = self.told(user_id="", account_number="0999888777")
        self.assertEqual(email.to, ["musa@school.test"])

    def test_it_is_on_their_own_page_and_home_and_nobody_elses(self):
        self.saved(self.musa, account_number="0999888777")
        [change, _added] = self.ask(self.musa_user, "mine/").json()["changes"]
        self.assertEqual(change["by"], "Ade Admin")
        self.assertEqual(change["details"][0]["now"], "•••• 8777")
        self.client.force_login(self.musa_user)
        self.assertIn("Your bank details were changed", self.client.get("/home/", HTTP_HOST=x.HOST).content.decode())
        self.assertEqual(self.ask(self.other_teacher, "mine/").json()["changes"], [])

    def test_somebody_with_no_login_is_shown_as_not_told(self):
        with connected_to(self.stmarys):
            records.save_as(self.admin, self.stmarys, x.form(
                full_name="Ruth Ojo", staff_number="SM/02", job="Guard", items=[], account_number="0555666777"
            ), self.ruth.pk)
            self.assertEqual(PayChange.objects.first().email, "not_sent")
        with connected_to(self.stmarys):
            run = runs.prepare_as(self.admin, self.stmarys, x.MARCH)
        self.assertEqual(self.ask(self.admin, f"runs/{run.pk}/").json()["changes"][0]["told"], "Not emailed")


class RentDocumentTests(x.PayrollSetUp):
    def test_relief_waits_for_the_document_or_for_who_saw_it(self):
        def relief():
            with connected_to(self.stmarys):
                from payroll.models import PayrollRun

                run = PayrollRun(month=x.MARCH)
                musa = next(p for p in runs.build(run).people if p.staff.pk == self.musa.pk)
                return musa.figures["tax"]["rent_relief_kobo"]

        self.saved(self.musa, rent_year="600,000")
        self.assertEqual(relief(), 0)
        with self.assertRaises(records.RecordRefused):
            self.saved(self.musa, rent_year="600,000", rent_seen_by="Ade Admin")
        self.saved(self.musa, rent_year="600,000", rent_seen_by="Ade Admin", rent_seen_on="2026-03-02")
        self.assertEqual(relief(), 120_000 * x.N)

    def test_the_document_is_the_administrators_alone(self):
        from io import BytesIO

        from PIL import Image

        photo = BytesIO()
        Image.new("RGB", (400, 300), "white").save(photo, "JPEG")
        photo.seek(0)
        photo.name = "rent.jpg"
        self.client.force_login(self.admin)
        url = f"/api/payroll/staff/{self.musa.pk}/rent-document/"
        with override_settings(FILES_PROCESS_INLINE=True):
            self.assertEqual(self.client.post(url, {"document": photo}, HTTP_HOST=x.HOST).status_code, 200)
        self.assertEqual(self.client.get(url, HTTP_HOST=x.HOST).status_code, 200)
        self.allow(payroll_bursar_prepares=True, payroll_principal_views=True)
        with connected_to(self.stmarys):
            key = StoredFile.objects.get(kind="rent_photo").key
        for user in (self.bursar, self.principal, self.musa_user):
            self.client.force_login(user)
            self.assertIn(self.client.get(url, HTTP_HOST=x.HOST).status_code, (403, 404))
            self.assertEqual(self.client.get(f"/files/{key}/full.webp", HTTP_HOST=x.HOST).status_code, 404)
