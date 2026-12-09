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

    def form(self, **overrides):
        data = {
            "full_name": "Adaeze Okafor",
            "school_name": "Sunrise College, Abeokuta",
            "email": "adaeze@example.com",
            "password": PASSWORD,
            "website": "",
            "agree": "1",
        }
        data.update(overrides)
        return data
