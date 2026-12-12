"""Sign-up: the guards, the code, the pool, the school it makes, and the cleanup.

Two schools signed up in every test that makes one, so a school handed the
other's schema, administrator or address would show.
"""

from datetime import timedelta
from unittest import mock

from django.conf import settings

from django.core import mail
from django.test import override_settings
from django.utils import timezone

from academics.models import ClassGroup
from accounts.models import Membership, MembershipStatus, Role, SignInAttempts, User
from schools.models import Domain, School
from schools.tests.tenants import connected_to
from signup import pool, service, tasks
from signup.models import SignUp

from .helpers import PASSWORD, PORTAL, SignupCase, agreed

CODE = "123456"


def fixed_code():
    return mock.patch("signup.codes.new_code", return_value=CODE)


class SignUpPage(SignupCase):
    def post(self, **overrides):
        with fixed_code(), self.committing():
            return self.client.post("/signup/", self.form(**overrides), HTTP_HOST=PORTAL, REMOTE_ADDR="203.0.113.5")

    def test_the_page_draws_on_the_portal(self):
        page = self.client.get("/signup/", HTTP_HOST=PORTAL)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Sign up your school")
        self.assertContains(page, "First term free. No card needed.")
        self.assertContains(page, 'name="website"')
        self.assertNotContains(page, "challenges.cloudflare.com")

    def test_a_sign_up_makes_one_row_and_no_user_or_school(self):
        schools_before = School.objects.count()
        response = self.post()
        self.assertRedirects(response, "/signup/code/", fetch_redirect_response=False)
        signup = SignUp.objects.get()
        self.assertEqual(signup.email, "adaeze@example.com")
        self.assertTrue(signup.password.startswith("pbkdf2_") or "$" in signup.password)
        self.assertNotEqual(signup.password, PASSWORD)
        self.assertFalse(User.objects.filter(email="adaeze@example.com").exists())
        self.assertEqual(School.objects.count(), schools_before)
        self.assertEqual(len(self.job_args("send_code")), 1)

    def test_the_code_page_offers_gmail_only_to_a_gmail_address_and_counts_down_the_resend(self):
        self.post(email="ada@gmail.com")
        page = self.client.get("/signup/code/", HTTP_HOST=PORTAL)
        self.assertContains(page, "Open Gmail")
        self.assertContains(page, "ada@gmail.com")
        self.assertContains(page, "data-otp")
        self.assertTrue(0 < page.context["resend_in"] <= settings.SIGNUP_RESEND_AFTER)
        self.assertContains(page, f'data-resend="{page.context["resend_in"]}"')

    def test_the_code_page_has_no_gmail_button_for_another_provider(self):
        self.post()
        page = self.client.get("/signup/code/", HTTP_HOST=PORTAL)
        self.assertNotContains(page, "Open Gmail")

    def test_the_honeypot_shows_the_same_page_and_keeps_nothing(self):
        response = self.post(website="http://spam.example")
        self.assertRedirects(response, "/signup/code/", fetch_redirect_response=False)
        self.assertFalse(SignUp.objects.exists())
        self.assertEqual(self.jobs, [])
        page = self.client.get("/signup/code/", HTTP_HOST=PORTAL)
        self.assertContains(page, "adaeze@example.com")
        wrong = self.client.post("/signup/code/", {"code": CODE}, HTTP_HOST=PORTAL)
        self.assertContains(wrong, "not right", status_code=400)

    def test_one_pending_sign_up_per_email(self):
        self.post()
        self.post(school_name="Harbour College", email="ADAEZE@example.com")
        signup = SignUp.objects.get()
        self.assertEqual(signup.school_name, "Harbour College")

    def test_an_email_with_an_account_gets_the_sign_in_email_and_no_code(self):
        User.objects.create_user("adaeze", PASSWORD, email="adaeze@example.com")
        response = self.post()
        self.assertRedirects(response, "/signup/code/", fetch_redirect_response=False)
        signup = SignUp.objects.get()
        self.assertTrue(signup.existing_account)
        self.assertEqual(signup.code_hash, "")
        self.assertEqual(self.job_args("send_code"), [])
        self.assertEqual(self.job_args("send_existing"), [[signup.pk]])

    def test_bad_fields_are_said_beside_the_field(self):
        response = self.post(password="short")
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, 'id="password-error"', status_code=400)
        response = self.post(email="not-an-email")
        self.assertContains(response, 'id="email-error"', status_code=400)
        self.assertFalse(SignUp.objects.exists())

    @override_settings(SIGNUP_MAX_PER_ADDRESS=2)
    def test_sign_ups_from_one_address_are_limited(self):
        self.post(email="one@example.com")
        self.post(email="two@example.com")
        response = self.post(email="three@example.com")
        self.assertContains(response, "Too many sign-ups from here", status_code=400)
        self.assertEqual(SignUp.objects.count(), 2)
        # Another address is not held up.
        with fixed_code(), self.committing():
            other = self.client.post(
                "/signup/", self.form(email="four@example.com"), HTTP_HOST=PORTAL, REMOTE_ADDR="198.51.100.9"
            )
        self.assertEqual(other.status_code, 302)

    @override_settings(SIGNUP_MAX_PER_EMAIL=2, SIGNUP_RESEND_AFTER=0)
    def test_sign_ups_for_one_email_are_limited(self):
        for address in ("203.0.113.1", "203.0.113.2"):
            with fixed_code(), self.committing():
                self.client.post("/signup/", self.form(), HTTP_HOST=PORTAL, REMOTE_ADDR=address)
        with fixed_code(), self.committing():
            response = self.client.post("/signup/", self.form(), HTTP_HOST=PORTAL, REMOTE_ADDR="203.0.113.3")
        self.assertContains(response, "Too many sign-ups from here", status_code=400)
        self.assertTrue(SignInAttempts.objects.filter(scope="signup_email").exists())

    @override_settings(TURNSTILE_SITE_KEY="site", TURNSTILE_SECRET_KEY="secret")
    def test_turnstile_is_drawn_and_checked_when_its_keys_are_set(self):
        page = self.client.get("/signup/", HTTP_HOST=PORTAL)
        self.assertContains(page, "challenges.cloudflare.com/turnstile")
        with mock.patch("signup.turnstile.passes", return_value=False):
            response = self.post()
        self.assertContains(response, "could not check that you are a person", status_code=400)
        self.assertFalse(SignUp.objects.exists())
        with mock.patch("signup.turnstile.passes", return_value=True):
            response = self.post()
        self.assertEqual(response.status_code, 302)

    @override_settings(SIGNUP_OPEN=False)
    def test_a_closed_sign_up_takes_nothing(self):
        response = self.post()
        self.assertContains(response, "Sign-up is closed for now")
        self.assertFalse(SignUp.objects.exists())


class Confirming(SignupCase):
    def sign_up(self, client, **overrides):
        with fixed_code(), self.committing():
            client.post("/signup/", self.form(**overrides), HTTP_HOST=PORTAL)
        return SignUp.objects.get(email=overrides.get("email", "adaeze@example.com"))

    def confirm(self, client, code=CODE):
        with self.committing():
            return client.post("/signup/code/", {"code": code}, HTTP_HOST=PORTAL)

    def test_two_schools_each_get_their_own_ready_school(self):
        pool.fill()
        self.assertEqual(pool.size(), 2)
        first, second = self.client, self.client_class()
        self.sign_up(first)
        self.sign_up(second, email="bisi@example.com", school_name="Harbour College", full_name="Bisi Ojo")

        a = self.confirm(first)
        b = self.confirm(second)
        # The code's answer stays on the portal; the handoff takes each in.
        self.assertRedirects(a, "/signup/preparing/", fetch_redirect_response=False)
        self.assertRedirects(b, "/signup/preparing/", fetch_redirect_response=False)
        host_a, in_a = self.go_in(first)
        host_b, in_b = self.go_in(second)
        self.assertEqual((host_a, host_b), ("sunrisecollege.testserver", "harbourcollege.testserver"))
        self.assertRedirects(in_a, "/start/", fetch_redirect_response=False)
        self.assertRedirects(in_b, "/start/", fetch_redirect_response=False)

        sunrise = School.objects.get(slug="sunrisecollege")
        harbour = School.objects.get(slug="harbourcollege")
        self.assertNotEqual(sunrise.schema_name, harbour.schema_name)
        for school, email in ((sunrise, "adaeze@example.com"), (harbour, "bisi@example.com")):
            self.assertTrue(school.is_active)
            self.assertFalse(school.in_pool)
            self.assertEqual(school.contact_email, email)
            members = Membership.objects.filter(school=school)
            self.assertEqual(
                list(members.values_list("user__email", "role", "status")),
                [(email, Role.ADMIN, MembershipStatus.ACTIVE)],
            )
        # Both came out of the pool, and each asked for a refill.
        self.assertEqual(pool.size(), 0)
        self.assertEqual(len(self.job_args("refill_pool")), 2)
        self.assertEqual(len(self.job_args("tell_classnode")), 2)
        # The person is signed in on their school's address, with the password they chose.
        user = User.objects.get(email="adaeze@example.com")
        self.assertTrue(user.check_password(PASSWORD))
        self.assertTrue(self.signed_in_at(first, host_a))
        self.assertTrue(self.signed_in_at(second, host_b))
        # Each only at their own school.
        self.assertFalse(self.signed_in_at(first, host_b))

    def test_the_schools_are_kept_apart(self):
        pool.fill()
        self.sign_up(self.client)
        self.confirm(self.client)
        other = self.client_class()
        self.sign_up(other, email="bisi@example.com", school_name="Harbour College")
        self.confirm(other)
        sunrise = School.objects.get(slug="sunrisecollege")
        harbour = School.objects.get(slug="harbourcollege")
        with connected_to(sunrise):
            ClassGroup.objects.create(name="JSS 1A", level=1)
        with connected_to(harbour):
            self.assertFalse(ClassGroup.objects.exists())
        with connected_to(sunrise):
            self.assertEqual(ClassGroup.objects.count(), 1)

    def test_a_wrong_code_is_counted_and_five_stop_it(self):
        self.sign_up(self.client)
        for _ in range(5):
            response = self.confirm(self.client, "000000")
            self.assertContains(response, "not right", status_code=400)
        response = self.confirm(self.client)
        self.assertContains(response, "Too many wrong codes", status_code=400)
        self.assertIsNone(SignUp.objects.get().verified_at)
        self.assertFalse(User.objects.filter(email="adaeze@example.com").exists())

    def test_a_code_that_ran_out_is_refused(self):
        signup = self.sign_up(self.client)
        SignUp.objects.filter(pk=signup.pk).update(code_expires_at=timezone.now() - timedelta(seconds=1))
        response = self.confirm(self.client)
        self.assertContains(response, "run out", status_code=400)

    def test_resend_waits_and_then_sends(self):
        self.sign_up(self.client)
        with fixed_code(), self.committing():
            self.client.post("/signup/code/resend/", HTTP_HOST=PORTAL)
        page = self.client.get("/signup/code/", HTTP_HOST=PORTAL)
        self.assertContains(page, "then ask for a new code")
        SignUp.objects.update(code_sent_at=timezone.now() - timedelta(minutes=2))
        with fixed_code(), self.committing():
            self.client.post("/signup/code/resend/", HTTP_HOST=PORTAL)
        self.assertEqual(SignUp.objects.get().codes_sent, 2)
        self.assertEqual(len(self.job_args("send_code")), 2)

    def test_an_empty_pool_waits_on_preparing_then_goes_in(self):
        self.assertEqual(pool.size(), 0)
        self.sign_up(self.client)
        response = self.confirm(self.client)
        self.assertRedirects(response, "/signup/preparing/", fetch_redirect_response=False)
        signup = SignUp.objects.get()
        self.assertIsNotNone(signup.verified_at)
        self.assertIsNone(signup.school)
        page = self.client.get("/signup/preparing/", HTTP_HOST=PORTAL)
        self.assertContains(page, "Preparing your school")
        self.assertContains(page, 'http-equiv="refresh"')
        self.assertEqual(self.job_args("prepare_school"), [[signup.pk]])

        with self.committing():
            tasks.prepare_school(signup.pk)
        school = SignUp.objects.get().school
        self.assertEqual(school.slug, "sunrisecollege")
        self.assertTrue(school.is_active)
        self.assertTrue(Membership.objects.filter(school=school, role=Role.ADMIN).exists())
        host, response = self.go_in(self.client)
        self.assertEqual(host, "sunrisecollege.testserver")
        self.assertRedirects(response, "/start/", fetch_redirect_response=False)

    def test_a_name_already_taken_gets_another_address(self):
        pool.fill()
        self.sign_up(self.client)
        self.confirm(self.client)
        other = self.client_class()
        self.sign_up(other, email="bisi@example.com")
        self.confirm(other)
        host, _ = self.go_in(other)
        self.assertEqual(host, "sunrisecollege2.testserver")


class Pool(SignupCase):
    def test_fill_makes_up_to_the_target_and_no_more(self):
        self.assertEqual(pool.fill(), 2)
        self.assertEqual(pool.fill(), 0)
        ready = School.objects.filter(in_pool=True)
        self.assertEqual(ready.count(), 2)
        for school in ready:
            self.assertFalse(school.is_active)
            self.assertFalse(Domain.objects.filter(tenant=school).exists())

    def test_a_claim_refills_to_the_target(self):
        pool.fill()
        pool.claim(name="Sunrise College", label="sunrise")
        self.assertEqual(pool.size(), 1)
        self.assertEqual(tasks.refill_pool(), 1)
        self.assertEqual(pool.size(), 2)

    def test_a_claim_on_an_empty_pool_is_none(self):
        self.assertIsNone(pool.claim(name="Sunrise College", label="sunrise"))

    def test_a_second_filler_returns_at_once(self):
        """When another filler holds the lock, `pg_try_advisory_lock` answers false
        and this one makes nothing. One session cannot refuse itself the lock (it
        is re-entrant there), so the answer is given here."""
        with mock.patch("signup.pool.connection") as fake:
            fake.cursor.return_value.__enter__.return_value.fetchone.return_value = (False,)
            self.assertEqual(pool.fill(), 0)
        self.assertEqual(pool.size(), 0)

    def test_a_pooled_school_cannot_be_active(self):
        from django.db import IntegrityError, transaction

        pool.fill(1)
        school = School.objects.get(in_pool=True)
        with self.assertRaises(IntegrityError), transaction.atomic():
            School.objects.filter(pk=school.pk).update(is_active=True)

    def test_housekeeping_prepares_waiting_and_fills(self):
        from io import StringIO

        from django.core.management import call_command

        user = User.objects.create_user("adaeze@example.com", PASSWORD, email="adaeze@example.com")
        SignUp.objects.create(
            email="adaeze@example.com", full_name="Adaeze Okafor", school_name="Sunrise College",
            verified_at=timezone.now(), preparing_since=timezone.now(), user=user, **agreed(),
        )
        call_command("signup_housekeeping", stdout=StringIO())
        school = SignUp.objects.get().school
        self.assertEqual(school.slug, "sunrisecollege")
        self.assertTrue(Membership.objects.filter(school=school, user=user, role=Role.ADMIN).exists())
        self.assertEqual(pool.size(), 2)


class Cleanup(SignupCase):
    def make(self, email, days_old):
        signup = SignUp.objects.create(email=email, full_name="A", school_name="S", password="x", code_hash="y")
        SignUp.objects.filter(pk=signup.pk).update(created_at=timezone.now() - timedelta(days=days_old))
        return signup

    def test_unconfirmed_sign_ups_are_emptied_after_seven_days(self):
        old = self.make("old@example.com", 8)
        young = self.make("young@example.com", 6)
        self.assertEqual(service.remove_unconfirmed(), 1)
        old.refresh_from_db()
        young.refresh_from_db()
        self.assertIsNotNone(old.removed_at)
        self.assertEqual((old.email, old.full_name, old.school_name, old.password), ("", "", "", ""))
        self.assertIsNone(young.removed_at)
        self.assertEqual(young.email, "young@example.com")

    def test_a_confirmed_sign_up_is_never_emptied(self):
        signup = self.make("kept@example.com", 30)
        SignUp.objects.filter(pk=signup.pk).update(verified_at=timezone.now(), code_hash="", password="", **agreed())
        self.assertEqual(service.remove_unconfirmed(), 0)

    def test_the_email_is_free_again_once_emptied(self):
        self.make("adaeze@example.com", 8)
        service.remove_unconfirmed()
        with fixed_code(), self.committing():
            response = self.client.post("/signup/", self.form(), HTTP_HOST=PORTAL)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(SignUp.objects.filter(email="adaeze@example.com").count(), 1)


class Emails(SignupCase):
    def test_the_code_email_carries_the_code(self):
        with fixed_code(), self.committing():
            self.client.post("/signup/", self.form(), HTTP_HOST=PORTAL)
        (signup_id, sealed), = self.job_args("send_code")
        sent = []
        with mock.patch("signup.tasks._send", side_effect=lambda outbound: sent.append(outbound) or "accepted"):
            tasks.send_code(signup_id, sealed)
        self.assertEqual(len(sent), 1)
        self.assertIn(CODE, sent[0].text)
        self.assertIn("Sunrise College", sent[0].text)
        self.assertEqual(sent[0].address, "adaeze@example.com")

    @override_settings(SIGNUP_INBOX="hello@classnode.co", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_classnode_is_told_of_each_new_school(self):
        pool.fill()
        with fixed_code(), self.committing():
            self.client.post("/signup/", self.form(), HTTP_HOST=PORTAL)
        with self.committing():
            self.client.post("/signup/code/", {"code": CODE}, HTTP_HOST=PORTAL)
        (signup_id,), = self.job_args("tell_classnode")
        tasks.tell_classnode(signup_id)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("hello@classnode.co", mail.outbox[0].to)
        self.assertIn("Sunrise College, Abeokuta", mail.outbox[0].subject)
        self.assertIn("sunrisecollege.testserver", mail.outbox[0].body)
