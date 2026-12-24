"""What the sign-up's tests share: a portal, a pool built by cloning, the jobs queued."""

from contextlib import contextmanager
from unittest import mock

from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings

from schools.models import Domain, School
from schools.tests.tenants import clone_template

PORTAL = "testserver"
PASSWORD = "a-long-password-1"


def agreed():
    """What a sign-up made directly in a test needs to be confirmed: an agreement."""
    from django.utils import timezone

    return {"agreed_at": timezone.now(), "terms_version": "terms-test", "privacy_version": "privacy-test"}


def cloned(school):
    """`signup.pool.build_schema` for the tests: the template copied, not migrated."""
    school.auto_create_schema = False
    school.save()
    clone_template(school.schema_name)


@override_settings(PLATFORM_DOMAIN="testserver", SIGNUP_POOL_SIZE=2, TURNSTILE_SITE_KEY="", TURNSTILE_SECRET_KEY="")
class SignupCase(TestCase):
    """A portal on `testserver`, schools on `<label>.testserver`, and every queued
    job recorded in `self.jobs` as `(task name, args)` instead of sent."""

    @classmethod
    def setUpTestData(cls):
        portal = School(name="Portal", slug="portal", schema_name="public")
        portal.auto_create_schema = False
        portal.save()
        Domain.objects.create(tenant=portal, domain=PORTAL, is_primary=True)

    def setUp(self):
        cache.clear()
        self.jobs = []
        patcher = mock.patch("signup.tasks.publish", side_effect=lambda task, args: self.jobs.append((task.name.rsplit(".", 1)[-1], list(args))))
        patcher.start()
        self.addCleanup(patcher.stop)
        build = mock.patch("signup.pool.build_schema", side_effect=cloned)
        build.start()
        self.addCleanup(build.stop)

    def tearDown(self):
        connection.set_schema_to_public()

    def job_args(self, name):
        return [args for task, args in self.jobs if task == name]

    @contextmanager
    def committing(self):
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            yield callbacks

    def go_in(self, client):
        """Open "Preparing your school" with a ready school and follow its handoff.

        Returns the school's host and the handoff's answer there."""
        from urllib.parse import urlsplit

        to = client.get("/signup/preparing/", HTTP_HOST=PORTAL)
        self.assertEqual(to.status_code, 302, to)
        link = urlsplit(to["Location"])
        self.assertTrue(link.path.startswith("/welcome/"), to["Location"])
        return link.hostname, client.get(link.path, HTTP_HOST=link.hostname)

    def signed_in_at(self, client, host):
        """Is `client` signed in on `host` as one who runs its setup? `/start/` then
        sends them to a step; signed out, it draws "Please sign in" in place."""
        return client.get("/start/", HTTP_HOST=host).status_code == 302

    def form(self, **overrides):
        data = {
            "full_name": "Adaeze Okafor",
            "role": "proprietor",
            "school_name": "Sunrise College, Abeokuta",
            "phone": "0803 412 7781",
            "email": "adaeze@example.com",
            "password": PASSWORD,
            "website": "",
            "agree": "1",
            "sections": ["junior", "senior"],
        }
        data.update(overrides)
        return data
