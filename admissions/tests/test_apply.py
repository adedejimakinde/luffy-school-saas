"""The public form: when it is open, what stops abuse, and what it keeps. `docs/admissions.md`."""

from datetime import timedelta
from unittest import mock

from django.core import signing
from django.test import override_settings

from admissions import notice, services, uploads
from admissions.models import Application, ApplicationEvent, PrivacyNotice
from files import service
from schools.tests.tenants import connected_to

from . import base


class WhenItIsOpenTests(base.AdmissionsSetUp):
    def assertClosed(self, at, token):
        page = self.page(at)
        self.assertContains(page, "Applications are closed")
        self.assertNotContains(page, "<form")
        before = len(self.applications(at))
        # A page left open since before it closed is refused as well.
        self.assertEqual(self.send(at, token=token).status_code, 409)
        self.assertEqual(len(self.applications(at)), before)

    def test_it_is_closed_when_switched_off_and_the_other_school_stays_open(self):
        for at, other in (self.both, self.both[::-1]):
            with self.subTest(school=at.school.name):
                token = self.token(at)
                self.change_settings(at, is_on=False)
                self.assertClosed(at, token)
                self.assertContains(self.page(other), "<form")
                self.change_settings(at, is_on=True)

    def test_the_closing_date_is_the_last_day_it_is_open(self):
        for at in self.both:
            with self.subTest(school=at.school.name):
                self.change_settings(at, closes_on=self.today)
                token = self.token(at)
                self.an_application(at)
                self.change_settings(at, closes_on=self.today - timedelta(days=1))
                self.assertClosed(at, token)

    def test_a_class_that_is_not_open_is_not_offered_and_is_refused(self):
        for at in self.both:
            with self.subTest(school=at.school.name):
                page = self.page(at)
                self.assertContains(page, "<option>JSS 1</option>", html=True)
                self.assertNotContains(page, "JSS 2")
                for name in ("JSS 2", "JSS 1A", "SS 3", ""):
                    refused = self.send(at, class_applied_for=name)
                    self.assertEqual(refused.status_code, 400)
                    self.assertContains(refused, 'id="class_applied_for-error"', status_code=400)
                self.assertEqual(self.applications(at), [])

    def test_the_service_refuses_a_closed_class_whatever_the_page_said(self):
        for at in self.both:
            with connected_to(at.school):
                fields = {"class_applied_for": "JSS 2", "guardian_phone": "+2348031112222"}
                with self.assertRaises(services.Closed):
                    services.submit(at.school, fields, nonce="n", privacy_notice=notice.current())

    def test_nothing_opens_without_a_saved_privacy_notice(self):
        at = self.here
        with connected_to(at.school), mock.patch.object(notice, "current", return_value=None):
            self.assertEqual(services.open_classes(), [])
            with self.assertRaisesMessage(services.AdmissionsError, "privacy notice first"):
                services.save_settings_as(
                    at.admin, at.school, is_on=True, open_classes=["JSS 1"], closes_on=None,
                    reference_letters="", form_fee="", offer_text="",
                )


class SendingTests(base.AdmissionsSetUp):
    def test_an_application_is_kept_at_its_own_school_with_its_reference_and_consent(self):
        for at, other in (self.both, self.both[::-1]):
            with self.subTest(school=at.school.name):
                theirs = len(self.applications(other))
                response = self.send(at)
                self.assertEqual(response.status_code, 302)
                a, = self.applications(at)
                self.assertEqual(len(self.applications(other)), theirs)
                self.assertEqual(a.reference, f"{at.letters}-APP-{self.today.year}-0001")
                self.assertEqual((a.child_name, a.date_of_birth), ("Amina Grace Bello", base.BORN))
                self.assertEqual(a.guardian_phone, "+2348031112222")
                with connected_to(at.school):
                    self.assertEqual(a.privacy_notice.text, base.NOTICE)
                    event, = ApplicationEvent.objects.all()
                self.assertIsNotNone(a.consented_at)
                self.assertEqual((event.by_name, event.from_status, event.to_status), ("Online form", "", "new"))
                # The reference is on a page of its own, which a refresh does not send again.
                received = self.client.get(response["Location"], HTTP_HOST=at.host)
                self.assertContains(received, a.reference)
                self.assertEqual(self.client.get(response["Location"], HTTP_HOST=other.host).status_code, 404)

    def test_the_consent_names_the_words_that_were_on_the_page(self):
        """A notice saved again while a parent is typing does not change what they agreed to."""
        at = self.here
        token = self.token(at)
        with connected_to(at.school):
            notice.save_as(at.admin, at.school, "Quite different words.")
        a = self.an_application(at, token=token)
        with connected_to(at.school):
            self.assertEqual(PrivacyNotice.objects.get(pk=a.privacy_notice_id).text, base.NOTICE)

    def test_the_pages_set_no_cookie_and_stay_out_of_search(self):
        for at in self.both:
            for path in ("/apply/", "/apply/privacy/"):
                page = self.client.get(path, HTTP_HOST=at.host)
                self.assertEqual(page.status_code, 200)
                self.assertFalse(page.cookies, path)
                self.assertIn("noindex", page["X-Robots-Tag"])
            self.assertFalse(self.send(at).cookies)

    def test_what_is_missing_is_said_beside_its_box_and_nothing_is_lost(self):
        response = self.send(self.here, surname=" ", guardian_phone="12", state_of_origin="", lga_of_origin="", consent=None)
        self.assertEqual(response.status_code, 400)
        for box in ("surname", "guardian_phone", "state_of_origin", "lga_of_origin", "consent"):
            self.assertContains(response, f'id="{box}-error"', status_code=400)
        self.assertContains(response, 'value="4 Ring Road, Ibadan"', status_code=400)
        self.assertEqual(self.applications(self.here), [])

    def test_a_form_sent_twice_is_one_application(self):
        token = self.token(self.here)
        first, second = self.send(self.here, token=token), self.send(self.here, token=token)
        self.assertEqual((first.status_code, second.status_code), (302, 302))
        a, = self.applications(self.here)
        self.assertContains(self.client.get(second["Location"], HTTP_HOST=self.here.host), a.reference)

    def test_a_form_from_another_host_or_an_old_one_is_refused(self):
        here, there = self.both
        theirs = self.token(there)
        self.assertEqual(self.send(here, token=theirs).status_code, 400)
        self.assertEqual(self.send(here, token="nonsense").status_code, 400)
        elsewhere = self.send(here, headers={"HTTP_ORIGIN": "http://evil.example"})
        self.assertEqual(elsewhere.status_code, 403)
        token = self.token(here)
        with mock.patch.object(signing.time, "time", return_value=signing.time.time() + 13 * 3600):
            self.assertEqual(self.send(here, token=token).status_code, 400)
        self.assertEqual(self.applications(here), [])

    def test_a_script_that_fills_the_hidden_box_is_told_it_worked(self):
        response = self.send(self.here, website="http://spam.example")
        self.assertContains(response, "Application received")
        self.assertNotContains(response, "Your reference")
        self.assertEqual(self.applications(self.here), [])


class LimitTests(base.AdmissionsSetUp):
    @override_settings(ADMISSIONS_MAX_PER_PHONE=2, ADMISSIONS_MAX_PER_ADDRESS=100)
    def test_one_phone_number_however_it_is_typed_has_a_daily_limit_at_each_school(self):
        here, there = self.both
        for typed in ("0803 111 2222", "+234 803 111 2222"):
            self.an_application(here, guardian_phone=typed)
        refused = self.send(here, guardian_phone="08031112222")
        self.assertEqual(refused.status_code, 429)
        self.assertContains(refused, "0803 123 4567", status_code=429)
        self.assertEqual(len(self.applications(here)), 2)
        # Another number here, and this number at the other school, are not affected.
        self.an_application(here, guardian_phone="0803 111 3333")
        self.an_application(there)
        # And tomorrow it may send again.
        with connected_to(here.school):
            for a in Application.objects.all():
                Application.objects.filter(pk=a.pk).update(submitted_at=a.submitted_at - timedelta(hours=25))
        self.an_application(here)

    @override_settings(ADMISSIONS_MAX_PER_PHONE=100, ADMISSIONS_MAX_PER_ADDRESS=2)
    def test_one_network_address_has_a_daily_limit_at_each_school(self):
        here, there = self.both
        for n in range(2):
            self.an_application(here, guardian_phone=f"0803 111 000{n}")
        self.assertEqual(self.send(here, guardian_phone="0803 111 0009").status_code, 429)
        self.assertEqual(len(self.applications(here)), 2)
        self.an_application(there)
        self.send(here, guardian_phone="0803 111 0008", headers={"REMOTE_ADDR": "10.9.8.7"})
        kept = self.applications(here)
        self.assertEqual(len(kept), 3)
        # The address itself is nowhere in the row.
        self.assertNotIn("10.9.8.7", repr([vars(a) for a in kept]))


@override_settings(TURNSTILE_SITE_KEY="site-key", TURNSTILE_SECRET_KEY="secret-key")
class TurnstileTests(base.AdmissionsSetUp):
    def test_it_is_drawn_and_asked_and_a_no_keeps_nothing(self):
        for at in self.both:
            with self.subTest(school=at.school.name):
                self.assertContains(self.page(at), 'data-sitekey="site-key"')
                with mock.patch("signup.turnstile.urllib.request.urlopen") as asked:
                    asked.return_value.__enter__.return_value.read.return_value = b'{"success": false}'
                    refused = self.send(at, **{"cf-turnstile-response": "a-token"})
                    self.assertTrue(asked.called)
                    self.assertEqual(refused.status_code, 400)
                    self.assertContains(refused, "check that you are a person", status_code=400)
                    # No answer from the box at all is refused without asking Cloudflare.
                    self.assertEqual(self.send(at).status_code, 400)
                    self.assertEqual(self.applications(at), [])
                    asked.return_value.__enter__.return_value.read.return_value = b'{"success": true}'
                    self.an_application(at, **{"cf-turnstile-response": "a-token"})


class UploadTests(base.AdmissionsSetUp):
    def test_papers_are_kept_privately_under_the_schools_own_path(self):
        for at in self.both:
            with self.subTest(school=at.school.name):
                a = self.an_application(at, birth_certificate=base.a_picture(), photo=base.a_picture((700, 900)))
                with connected_to(at.school):
                    kept = {p: service.current(uploads.stored_for(a, p)) for p in uploads.BY_KEY}
                self.assertIsNone(kept["report-card"])
                for stored in (kept["birth-certificate"], kept["photo"]):
                    self.assertFalse(stored.public)
                    self.assertEqual(stored.schema_name, at.school.schema_name)
                    # Neither public route sends it, to a stranger or to the principal.
                    for user in (None, at.principal):
                        self.client.logout()
                        if user:
                            self.client.force_login(user)
                        for name in stored.variants:
                            for route in ("media", "files"):
                                got = self.client.get(f"/{route}/{stored.key}/{name}", HTTP_HOST=at.host)
                                self.assertEqual(got.status_code, 404)

    def test_a_file_of_the_wrong_kind_or_size_is_refused_before_anything_is_kept(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        wrong = SimpleUploadedFile("card.jpg", b"MZ not a picture", content_type="image/jpeg")
        response = self.send(self.here, report_card=wrong)
        self.assertContains(response, 'id="report_card-error"', status_code=400)
        self.assertContains(response, "You can send a PDF instead", status_code=400)
        with mock.patch("files.service._size_of", return_value=16 * 1024 * 1024):
            big = self.send(self.here, photo=base.a_picture())
        self.assertContains(big, "at most 15 MB", status_code=400)
        self.assertEqual(self.applications(self.here), [])

    def test_a_full_store_loses_the_file_and_not_the_application(self):
        with mock.patch("files.service._refuse_when_full", side_effect=service.UploadRefused("Full.")):
            response = self.send(self.here, photo=base.a_picture())
        a, = self.applications(self.here)
        self.assertEqual(a.papers_not_kept, ["Passport photo"])
        page = self.client.get(response["Location"], HTTP_HOST=self.here.host)
        self.assertContains(page, "Please bring it to the school")


class YearTests(base.AdmissionsSetUp):
    def test_a_year_is_the_class_without_its_arm(self):
        from admissions.years import year_of

        for given, year in (
            ("JSS 1A", "JSS 1"), ("JSS 1 B", "JSS 1"), ("SS1A", "SS1"), ("JSS 1", "JSS 1"), ("Primary 4 Gold", "Primary 4"),
            ("Year 10-C", "Year 10"), ("SS 2 Science", "SS 2"), ("Reception", "Reception"), ("Nursery  2", "Nursery 2"),
        ):
            with self.subTest(given=given):
                self.assertEqual(year_of(given), year)

    def test_the_older_address_leads_to_the_form(self):
        self.assertRedirects(
            self.client.get("/admissions/apply/", HTTP_HOST=self.here.host), "/apply/", fetch_redirect_response=False
        )


class WeightTests(base.AdmissionsSetUp):
    def test_each_of_the_parents_pages_is_within_the_page_budget(self):
        """The open form at its longest, with a mistake in it; the notice; and "received"."""
        from types import SimpleNamespace

        from tests import test_budget as budget

        page = SimpleNamespace(served=budget.served_files())
        for at in self.both:
            responses = (
                self.page(at), self.send(at, surname=""), self.client.get("/apply/privacy/", HTTP_HOST=at.host),
                self.client.get(self.send(at)["Location"], HTTP_HOST=at.host),
            )
            for response in responses:
                assets = budget.SpeedBudgetSetUp.assets_of(page, response.content.decode())
                self.assertIn("web/design.css", assets)
                self.assertIn("apply/apply.css", assets)
                weight = len(response.content) + sum((budget.STATIC / a).stat().st_size for a in assets)
                self.assertLess(weight, budget.BUDGET, f"{weight}: {assets}")
