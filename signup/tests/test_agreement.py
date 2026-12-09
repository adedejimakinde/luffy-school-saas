"""The box "I agree to the terms and the privacy policy" on the sign-up form."""

from datetime import timedelta
from unittest import mock

from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.models import Membership, Role, SignInAttempts, User
from schools.models import School
from signup import pool, service
from signup.models import SignUp
from website import legal

from .helpers import PASSWORD, PORTAL, SignupCase

CODE = "123456"


class TheAgreementBox(SignupCase):
    def post(self, client=None, **overrides):
        with mock.patch("signup.codes.new_code", return_value=CODE), self.committing():
            return (client or self.client).post(
                "/signup/", self.form(**overrides), HTTP_HOST=PORTAL, REMOTE_ADDR="203.0.113.5"
            )

    def confirm(self):
        with self.committing():
            return self.client.post("/signup/code/", {"code": CODE}, HTTP_HOST=PORTAL)

    def test_the_box_is_unticked_and_replaces_the_small_print(self):
        html = self.client.get("/signup/", HTTP_HOST=PORTAL).content.decode()
        box = html[html.index('<input id="agree"'):]
        box = box[:box.index(">") + 1]
        self.assertIn('type="checkbox"', box)
        self.assertIn("required", box)
        self.assertNotIn("checked", box)
        self.assertIn("I agree to the <a", html)
        self.assertEqual(html.count('target="_blank" rel="noopener"'), 2)
        self.assertNotIn("By signing up you agree", html)
        # Above the button.
        self.assertLess(html.index('id="agree"'), html.index("Create school account"))

    def test_without_the_tick_the_server_refuses_and_no_school_is_made(self):
        pool.fill()
        schools_before = School.objects.count()
        ready_before = pool.size()
        for value in (None, "", "0", "on"):
            with self.subTest(agree=value):
                form = self.form()
                if value is None:
                    del form["agree"]
                else:
                    form["agree"] = value
                with mock.patch("signup.codes.new_code", return_value=CODE), self.committing():
                    response = self.client.post("/signup/", form, HTTP_HOST=PORTAL, REMOTE_ADDR="203.0.113.5")
                self.assertEqual(response.status_code, 400)
                html = response.content.decode()
                self.assertIn("Tick this box to agree to the terms and privacy policy.", html)
                # Under the box, tied to it, and what was typed is kept.
                self.assertLess(html.index('id="agree"'), html.index('id="agree-error"'))
                self.assertIn('aria-describedby="agree-error"', html)
                self.assertIn('value="Sunrise College, Abeokuta"', html)
        self.assertFalse(SignUp.objects.exists())
        self.assertFalse(User.objects.filter(email="adaeze@example.com").exists())
        self.assertEqual(School.objects.count(), schools_before)
        self.assertEqual(pool.size(), ready_before)
        self.assertEqual(self.jobs, [])
        # A refused form is not counted against the limits either.
        self.assertFalse(SignInAttempts.objects.exists())
        # And there is no code to type: the next page sends the person back.
        self.assertRedirects(self.client.get("/signup/code/", HTTP_HOST=PORTAL), "/signup/", fetch_redirect_response=False)

    def test_the_service_refuses_too_whatever_the_page_did(self):
        data = self.form()
        del data["agree"]
        with self.assertRaises(service.Refused) as refused:
            service.start(data, address="203.0.113.9")
        self.assertEqual(refused.exception.field, "agree")
        self.assertFalse(SignUp.objects.exists())

    def test_the_time_and_versions_are_kept_and_go_to_the_first_administrator(self):
        pool.fill()
        before = timezone.now()
        self.post()
        signup = SignUp.objects.get()
        self.assertGreaterEqual(signup.agreed_at, before)
        self.assertEqual(signup.terms_version, legal.version("terms"))
        self.assertEqual(signup.privacy_version, legal.version("privacy"))
        self.assertEqual(len(signup.terms_version), 12)

        self.confirm()
        signup.refresh_from_db()
        user = User.objects.get(email="adaeze@example.com")
        self.assertEqual(user.agreed_terms_at, signup.agreed_at)
        self.assertEqual(user.agreed_terms_version, signup.terms_version)
        self.assertEqual(user.agreed_privacy_version, signup.privacy_version)
        self.assertEqual(
            list(Membership.objects.filter(user=user).values_list("school_id", "role")),
            [(signup.school_id, Role.ADMIN)],
        )

    def test_two_schools_each_keep_their_own_administrators_agreement(self):
        pool.fill()
        first, second = self.client, self.client_class()
        self.post(first)
        self.post(second, email="bisi@example.com", school_name="Harbour College", full_name="Bisi Ojo")
        for client in (first, second):
            with self.committing():
                client.post("/signup/code/", {"code": CODE}, HTTP_HOST=PORTAL)
        admins = User.objects.filter(email__in=["adaeze@example.com", "bisi@example.com"])
        self.assertEqual(admins.count(), 2)
        for user in admins:
            signup = SignUp.objects.get(user=user)
            self.assertEqual(user.agreed_terms_at, signup.agreed_at)
            self.assertEqual(user.agreed_terms_version, legal.version("terms"))
        # Nobody else on the platform is marked as having agreed.
        self.assertFalse(User.objects.exclude(pk__in=admins).exclude(agreed_terms_at=None).exists())

    def test_a_confirmed_sign_up_without_an_agreement_cannot_be_saved(self):
        signup = SignUp.objects.create(email="x@example.com", full_name="X", school_name="X College")
        with self.assertRaises(IntegrityError), transaction.atomic():
            SignUp.objects.filter(pk=signup.pk).update(verified_at=timezone.now())

    def test_a_new_wording_is_a_new_version(self):
        terms = (legal.TEMPLATES / legal.PAGES["terms"]).read_text()
        self.assertEqual(legal.fingerprint(terms), legal.version("terms"))
        self.assertNotEqual(legal.fingerprint(terms + " "), legal.version("terms"))
        self.assertNotEqual(legal.version("terms"), legal.version("privacy"))

    def test_emptying_an_unconfirmed_sign_up_keeps_what_was_agreed(self):
        self.post()
        signup = SignUp.objects.get()
        later = timezone.now() + timedelta(days=8)
        service.remove_unconfirmed(later)
        signup.refresh_from_db()
        self.assertEqual(signup.email, "")
        self.assertIsNotNone(signup.agreed_at)
        self.assertEqual(signup.terms_version, legal.version("terms"))


__all__ = ["PASSWORD"]
