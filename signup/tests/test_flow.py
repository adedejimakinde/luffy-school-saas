"""The way in after the code: quick, refresh-proof, repeat-proof, and signed in by a one-time link.

Two schools in each test that makes one, so a link, a session or a screen
that reached the other school's would show.
"""

import time
from datetime import timedelta
from unittest import mock
from urllib.parse import urlsplit

from django.core import mail
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from accounts.models import Membership, User
from schools.models import School
from signup import pool, service, tasks
from signup.models import SignUp

from .helpers import PORTAL, SignupCase

CODE = "123456"


def fixed_code():
    return mock.patch("signup.codes.new_code", return_value=CODE)


class FlowCase(SignupCase):
    def sign_up(self, client, **overrides):
        with fixed_code(), self.committing():
            return client.post("/signup/", self.form(**overrides), HTTP_HOST=PORTAL)

    def confirm(self, client, code=CODE):
        with self.committing():
            return client.post("/signup/code/", {"code": code}, HTTP_HOST=PORTAL)

    def two_signed_up(self):
        first, second = self.client, self.client_class()
        self.sign_up(first)
        self.sign_up(second, email="bisi@example.com", school_name="Harbour College", full_name="Bisi Ojo")
        return first, second

    def handoff_link(self, client):
        to = client.get("/signup/preparing/", HTTP_HOST=PORTAL)
        self.assertEqual(to.status_code, 302)
        link = urlsplit(to["Location"])
        return link.hostname, link.path


class ConfirmingIsQuick(FlowCase):
    def test_confirm_answers_at_once_and_leaves_the_slow_work_to_the_worker(self):
        pool.fill()
        first, second = self.two_signed_up()
        builds = []
        with mock.patch("signup.pool.build_schema", side_effect=builds.append):
            for client in (first, second):
                self.jobs.clear()
                with CaptureQueriesContext(connection) as queries:
                    started = time.monotonic()
                    response = self.confirm(client)
                    took = time.monotonic() - started
                self.assertLess(took, 2.0)
                self.assertRedirects(response, "/signup/preparing/", fetch_redirect_response=False)
                # No schema built, renamed or migrated inside the request.
                ddl = [q["sql"] for q in queries if q["sql"].lstrip().upper().startswith(("CREATE", "ALTER", "DROP"))]
                self.assertEqual(ddl, [])
                # The refill and the note to hello@ are queued for the worker; no email is sent here.
                self.assertEqual(sorted(name for name, _ in self.jobs), ["refill_pool", "tell_classnode"])
                self.assertEqual(mail.outbox, [])
        self.assertEqual(builds, [])
        self.assertEqual(
            sorted(SignUp.objects.values_list("school__slug", flat=True)), ["harbourcollege", "sunrisecollege"]
        )

    def test_with_the_pool_empty_the_school_is_made_by_the_worker_not_the_request(self):
        first, second = self.two_signed_up()
        builds = []
        with mock.patch("signup.pool.build_schema", side_effect=builds.append):
            for client in (first, second):
                started = time.monotonic()
                response = self.confirm(client)
                self.assertLess(time.monotonic() - started, 2.0)
                self.assertRedirects(response, "/signup/preparing/", fetch_redirect_response=False)
        self.assertEqual(builds, [])
        self.assertEqual(len(self.job_args("prepare_school")), 2)
        self.assertFalse(SignUp.objects.filter(school__isnull=False).exists())

    def test_a_school_still_being_built_is_never_claimed(self):
        """The row of a pooled school is saved before its schema is built. A
        claim made during the build finds nothing to take."""
        from .helpers import cloned

        seen = []

        def build_and_claim(school):
            cloned(school)
            seen.append(pool.claim(name="Sunrise College", label="sunrise"))

        with mock.patch("signup.pool.build_schema", side_effect=build_and_claim):
            self.assertEqual(pool.fill(1), 1)
        # Claimed during its own build: nothing to take.
        self.assertEqual(seen, [None])
        # Once built, it is in the pool and the next claim takes it.
        self.assertEqual(pool.claim(name="Sunrise College", label="sunrise").slug, "sunrise")


class Refreshing(FlowCase):
    def test_refresh_while_preparing_stays_on_preparing_then_moves_on(self):
        first, second = self.two_signed_up()
        for client in (first, second):
            self.confirm(client)
        for client in (first, second):
            # A refresh of the code page, of preparing, or the sign-up form opened again.
            for path in ("/signup/code/", "/signup/"):
                self.assertRedirects(
                    client.get(path, HTTP_HOST=PORTAL), "/signup/preparing/", fetch_redirect_response=False
                )
            page = client.get("/signup/preparing/", HTTP_HOST=PORTAL)
            self.assertContains(page, "Preparing your school")
            self.assertContains(page, 'data-status="/signup/preparing/status/"')
            self.assertEqual(client.get("/signup/preparing/status/", HTTP_HOST=PORTAL).json(), {"ready": False})

        # The worker makes the first school only.
        (first_id,), _ = self.job_args("prepare_school")
        with self.committing():
            tasks.prepare_school(first_id)
        self.assertEqual(first.get("/signup/preparing/status/", HTTP_HOST=PORTAL).json(), {"ready": True})
        self.assertEqual(second.get("/signup/preparing/status/", HTTP_HOST=PORTAL).json(), {"ready": False})
        self.assertContains(second.get("/signup/preparing/", HTTP_HOST=PORTAL), "Preparing your school")

        host, path = self.handoff_link(first)
        self.assertEqual(host, "sunrisecollege.testserver")
        self.assertRedirects(first.get(path, HTTP_HOST=host), "/start/", fetch_redirect_response=False)
        self.assertTrue(self.signed_in_at(first, host))

    def test_refresh_while_the_code_is_being_checked_comes_back_to_the_code(self):
        first, second = self.two_signed_up()
        for client, email in ((first, "adaeze@example.com"), (second, "bisi@example.com")):
            page = client.get("/signup/code/", HTTP_HOST=PORTAL)
            self.assertContains(page, email)
            self.assertContains(page, 'data-busy="Checking your code..."')
            self.assertContains(page, "data-once")

    def test_a_lost_handoff_comes_back_to_a_working_one(self):
        """The school's address did not open (the case that sent a proprietor back
        to an empty form): the refresh lands on the code page, which goes on again."""
        pool.fill()
        first, second = self.two_signed_up()
        for client in (first, second):
            self.confirm(client)
            _, lost = self.handoff_link(client)
            again = client.get("/signup/code/", HTTP_HOST=PORTAL)
            self.assertRedirects(again, "/signup/preparing/", fetch_redirect_response=False)
            host, path = self.handoff_link(client)
            self.assertNotEqual(path, lost)
            self.assertRedirects(client.get(path, HTTP_HOST=host), "/start/", fetch_redirect_response=False)


class TwiceIsHarmless(FlowCase):
    def test_the_code_sent_twice_makes_one_login_and_takes_one_school(self):
        pool.fill()
        first, second = self.two_signed_up()
        for client in (first, second):
            a = self.confirm(client)
            b = self.confirm(client)
            self.assertRedirects(a, "/signup/preparing/", fetch_redirect_response=False)
            self.assertRedirects(b, "/signup/preparing/", fetch_redirect_response=False)
        # The service asked again directly, as a second request racing the first would.
        for signup in SignUp.objects.all():
            self.assertEqual(service.confirm(signup.pk, CODE).school_id, signup.school_id)
        self.assertEqual(User.objects.filter(email__in=["adaeze@example.com", "bisi@example.com"]).count(), 2)
        self.assertEqual(SignUp.objects.filter(school__isnull=False).count(), 2)
        self.assertEqual(Membership.objects.filter(school__in=SignUp.objects.values("school")).count(), 2)
        self.assertEqual(pool.size(), 0)
        self.assertEqual(len(self.job_args("refill_pool")), 2)
        self.assertEqual(len(self.job_args("tell_classnode")), 2)

    def test_the_code_typed_after_the_school_is_ready_goes_in(self):
        pool.fill()
        first, second = self.two_signed_up()
        for client in (first, second):
            self.confirm(client)
            self.assertRedirects(self.confirm(client, "000000"), "/signup/preparing/", fetch_redirect_response=False)
        self.assertEqual(SignUp.objects.filter(wrong_codes__gt=0).count(), 0)


class SigningUpAgain(FlowCase):
    def made(self):
        pool.fill()
        first, second = self.two_signed_up()
        for client in (first, second):
            self.confirm(client)
            self.go_in(client)
        return first, second

    def test_the_same_browser_is_shown_its_school_with_a_way_in(self):
        first, second = self.made()
        for client, name, host in (
            (first, "Sunrise College, Abeokuta", "sunrisecollege.testserver"),
            (second, "Harbour College", "harbourcollege.testserver"),
        ):
            to = client.get("/signup/", HTTP_HOST=PORTAL)
            self.assertRedirects(to, "/signup/created/", fetch_redirect_response=False)
            page = client.get("/signup/created/", HTTP_HOST=PORTAL)
            self.assertContains(page, f"You have already created {name}", html=False)
            self.assertContains(page, "Continue to your school")
            self.assertContains(page, host)
            link_host, path = self.handoff_link(client)
            self.assertEqual(link_host, host)

    def test_the_same_email_and_password_from_another_browser_is_shown_its_school(self):
        self.made()
        for email, name, host in (
            ("adaeze@example.com", "Sunrise College, Abeokuta", "sunrisecollege.testserver"),
            ("bisi@example.com", "Harbour College", "harbourcollege.testserver"),
        ):
            elsewhere = self.client_class()
            self.jobs.clear()
            response = self.sign_up(elsewhere, email=email.upper(), school_name="Anything")
            self.assertRedirects(response, "/signup/created/", fetch_redirect_response=False)
            self.assertContains(elsewhere.get("/signup/created/", HTTP_HOST=PORTAL), f"You have already created {name}")
            # Nothing new is made or sent.
            self.assertEqual(self.jobs, [])
            self.assertEqual(SignUp.objects.filter(email__iexact=email).count(), 1)
            # Continue goes to that school's address and the next setup step.
            link_host, path = self.handoff_link(elsewhere)
            self.assertEqual(link_host, host)
            self.assertRedirects(elsewhere.get(path, HTTP_HOST=host), "/start/", fetch_redirect_response=False)
            self.assertRedirects(
                elsewhere.get("/start/", HTTP_HOST=host), "/start/school/", fetch_redirect_response=False
            )

    def test_another_password_learns_nothing_about_the_school(self):
        self.made()
        stranger = self.client_class()
        response = self.sign_up(stranger, password="somebody-elses-1", school_name="Anything")
        self.assertRedirects(response, "/signup/code/", fetch_redirect_response=False)
        page = stranger.get("/signup/code/", HTTP_HOST=PORTAL)
        self.assertNotContains(page, "Sunrise")
        # The owner is emailed to sign in at their own school's address.
        (signup_id,), = self.job_args("send_existing")
        sent = []
        with mock.patch("signup.tasks._send", side_effect=lambda outbound: sent.append(outbound) or "accepted"):
            tasks.send_existing(signup_id)
        self.assertIn("sunrisecollege.testserver", sent[0].text)

    def test_another_school_can_still_be_signed_up_from_the_same_browser(self):
        first, _ = self.made()
        self.assertRedirects(
            first.get("/signup/?new=1", HTTP_HOST=PORTAL), "/signup/", fetch_redirect_response=False
        )
        self.assertContains(first.get("/signup/", HTTP_HOST=PORTAL), "Sign up your school")


class Handoff(FlowCase):
    def ready(self):
        pool.fill()
        first, second = self.two_signed_up()
        for client in (first, second):
            self.confirm(client)
        return first, second

    def test_the_link_works_once(self):
        first, second = self.ready()
        for client in (first, second):
            host, path = self.handoff_link(client)
            self.assertRedirects(client.get(path, HTTP_HOST=host), "/start/", fetch_redirect_response=False)
            self.assertTrue(self.signed_in_at(client, host))
            # The same link again, in another browser: nobody is signed in by it.
            other = self.client_class()
            spent = other.get(path, HTTP_HOST=host)
            self.assertContains(spent, "This link has been used", status_code=410)
            self.assertContains(spent, 'href="/staff-sign-in/"', status_code=410)
            self.assertFalse(self.signed_in_at(other, host))
            # Again in the browser it signed in: harmless, on to the steps.
            self.assertRedirects(client.get(path, HTTP_HOST=host), "/start/", fetch_redirect_response=False)

    def test_the_link_runs_out(self):
        first, second = self.ready()
        for client in (first, second):
            host, path = self.handoff_link(client)
            SignUp.objects.filter(handoff_hash__gt="").update(handoff_expires_at=timezone.now() - timedelta(seconds=1))
            stale = self.client_class().get(path, HTTP_HOST=host)
            self.assertContains(stale, "This link has been used", status_code=410)

    def test_a_new_link_ends_the_last_one(self):
        first, _ = self.ready()
        host, old = self.handoff_link(first)
        _, new = self.handoff_link(first)
        self.assertEqual(self.client_class().get(old, HTTP_HOST=host).status_code, 410)
        self.assertRedirects(self.client_class().get(new, HTTP_HOST=host), "/start/", fetch_redirect_response=False)

    def test_one_schools_link_opens_nothing_at_another(self):
        first, second = self.ready()
        host_a, path_a = self.handoff_link(first)
        host_b, _ = self.handoff_link(second)
        other = self.client_class()
        self.assertEqual(other.get(path_a, HTTP_HOST=host_b).status_code, 410)
        # Not spent by the wrong school: it still works where it belongs.
        self.assertRedirects(other.get(path_a, HTTP_HOST=host_a), "/start/", fetch_redirect_response=False)

    def test_the_session_is_the_schools_own(self):
        from django.conf import settings

        first, _ = self.ready()
        host, path = self.handoff_link(first)
        response = first.get(path, HTTP_HOST=host)
        self.assertIn(settings.SCHOOL_SESSION_COOKIE_NAME, response.cookies)
        school = School.objects.get(slug="sunrisecollege")
        self.assertEqual(first.cookies[settings.SCHOOL_SESSION_COOKIE_NAME]["domain"], "")
        self.assertTrue(Membership.objects.filter(school=school, user__email="adaeze@example.com").exists())

    def test_the_portal_has_no_handoff(self):
        self.assertEqual(self.client.get("/welcome/anything/", HTTP_HOST=PORTAL).status_code, 404)

