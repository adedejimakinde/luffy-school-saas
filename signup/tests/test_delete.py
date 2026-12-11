"""`manage.py delete_signup_school`: a test sign-up removed whole, and nothing else touched."""

from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection

from academics.models import ClassGroup
from accounts.models import Membership, User
from accounts.services import admit_student_as
from schools.models import Domain, School
from schools.tests.tenants import connected_to
from signup import join, pool
from signup.models import JoinLink, JoinRequest, SignUp

from .helpers import PORTAL, SignupCase

CODE = "123456"


def schema_exists(name):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_namespace WHERE nspname = %s", [name])
        return cursor.fetchone() is not None


class DeleteSignupSchool(SignupCase):
    def setUp(self):
        from unittest import mock

        super().setUp()
        pool.fill()
        for client, overrides in (
            (self.client, {}),
            (self.client_class(), {"email": "bisi@example.com", "school_name": "Harbour College", "full_name": "Bisi Ojo"}),
        ):
            with mock.patch("signup.codes.new_code", return_value=CODE), self.committing():
                client.post("/signup/", self.form(**overrides), HTTP_HOST=PORTAL)
            with self.committing():
                client.post("/signup/code/", {"code": CODE}, HTTP_HOST=PORTAL)
        self.sunrise = School.objects.get(slug="sunrisecollege")
        self.harbour = School.objects.get(slug="harbourcollege")
        admin = User.objects.get(email="adaeze@example.com")
        # What setup leaves behind: a class, a student, the join link and a teacher asking.
        with connected_to(self.sunrise):
            ClassGroup.objects.create(name="JSS 1A", level=1)
        admit_student_as(admin, self.sunrise, "Tobi Ade", "SUN/0001")
        link = join.make_link_as(admin, self.sunrise)
        join.ask(link, {"full_name": "Ibrahim Musa", "email": "ibrahim@example.com", "password": "a-long-password-2"})
        connection.set_schema_to_public()

    def run_command(self, *args):
        out = StringIO()
        call_command("delete_signup_school", *args, stdout=out)
        return out.getvalue()

    def test_a_dry_run_changes_nothing(self):
        said = self.run_command("sunrisecollege")
        self.assertIn("Dry run: nothing changed", said)
        self.assertIn("adaeze@example.com", said)
        self.assertIn("SUN/0001", said)
        self.assertTrue(School.objects.filter(slug="sunrisecollege").exists())
        self.assertTrue(schema_exists(self.sunrise.schema_name))

    def test_confirmed_it_removes_the_school_whole_and_leaves_the_other(self):
        schema = self.sunrise.schema_name
        said = self.run_command("sunrisecollege", "--confirm", "sunrisecollege")
        self.assertIn("Deleted sunrisecollege", said)
        self.assertFalse(schema_exists(schema))
        self.assertFalse(School.objects.filter(pk=self.sunrise.pk).exists())
        self.assertFalse(Domain.objects.filter(domain="sunrisecollege.testserver").exists())
        self.assertFalse(SignUp.objects.filter(email="adaeze@example.com").exists())
        self.assertFalse(User.objects.filter(username__in=["adaeze@example.com", "SUN/0001"]).exists())
        self.assertFalse(JoinLink.objects.filter(school_id=self.sunrise.pk).exists())
        self.assertFalse(JoinRequest.objects.filter(school_id=self.sunrise.pk).exists())
        # The other school is untouched.
        self.assertTrue(schema_exists(self.harbour.schema_name))
        self.assertTrue(Membership.objects.filter(school=self.harbour, user__email="bisi@example.com").exists())
        self.assertTrue(SignUp.objects.filter(school=self.harbour).exists())

    def test_the_email_can_sign_up_again_afterwards(self):
        from unittest import mock

        self.run_command("sunrisecollege", "--confirm", "sunrisecollege")
        again = self.client_class()
        with mock.patch("signup.codes.new_code", return_value=CODE), self.committing():
            response = again.post("/signup/", self.form(), HTTP_HOST=PORTAL)
        self.assertRedirects(response, "/signup/code/", fetch_redirect_response=False)
        self.assertFalse(SignUp.objects.get(email="adaeze@example.com").existing_account)

    def test_a_login_with_another_school_is_kept(self):
        from accounts.models import MembershipStatus, Role
        from accounts.services import grant_membership

        admin = User.objects.get(email="adaeze@example.com")
        grant_membership(admin, self.harbour, Role.TEACHER, status=MembershipStatus.ACTIVE)
        said = self.run_command("sunrisecollege", "--confirm", "sunrisecollege")
        self.assertIn("members elsewhere too: adaeze@example.com", said)
        self.assertTrue(User.objects.filter(pk=admin.pk).exists())
        self.assertFalse(Membership.objects.filter(school_id=self.sunrise.pk).exists())

    def test_a_school_not_made_by_sign_up_is_refused(self):
        SignUp.objects.filter(school=self.sunrise).update(school=None)
        with self.assertRaisesMessage(CommandError, "not made by self sign-up"):
            self.run_command("sunrisecollege", "--confirm", "sunrisecollege")
        self.assertTrue(schema_exists(self.sunrise.schema_name))
        with self.assertRaisesMessage(CommandError, "No school"):
            self.run_command("nowhere")
