"""The platform's sign-up funnel (`signup.funnel`), across two signed-up schools."""

from datetime import timedelta

from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone

from academics.models import ClassGroup, Term
from accounts.models import Role, User
from accounts.services import grant_membership
from attendance.models import Register
from onboarding import build
from schools.models import Domain, School
from schools.tests.tenants import connected_to, make_school
from signup import funnel
from signup.models import JoinLink, JoinRequest, SignUp
from signup.tests.helpers import agreed

PASSWORD = "a-long-password-1"
PORTAL = "testserver"


@override_settings(PLATFORM_DOMAIN="testserver")
class TheFunnel(TestCase):
    @classmethod
    def setUpTestData(cls):
        portal = School(name="Portal", slug="portal", schema_name="public")
        portal.auto_create_schema = False
        portal.save()
        Domain.objects.create(tenant=portal, domain=PORTAL, is_primary=True)
        cls.a = make_school("Sunrise College", "sunrise", "sunrise")
        cls.b = make_school("Harbour College", "harbour", "harbour")
        Domain.objects.create(tenant=cls.a, domain="sunrise.testserver", is_primary=True)
        Domain.objects.create(tenant=cls.b, domain="harbour.testserver", is_primary=True)
        now = timezone.now()

        def admin(username, school):
            user = User.objects.create_user(username, PASSWORD, full_name=username.title(), email=f"{username}@example.com")
            grant_membership(user, school, Role.ADMIN)
            return user

        cls.admin_a = admin("folake", cls.a)
        cls.admin_b = admin("bisi", cls.b)
        for school, user in ((cls.a, cls.admin_a), (cls.b, cls.admin_b)):
            SignUp.objects.create(email=user.email, full_name=user.full_name, school_name=school.name,
                                  verified_at=now, school=school, user=user, **agreed())
        # Never verified; then one removed after 7 days; then someone who already had an account.
        SignUp.objects.create(email="slow@example.com", full_name="Slow", school_name="Slow College")
        SignUp.objects.create(removed_at=now)
        SignUp.objects.create(email=cls.admin_a.email, full_name="Folake", school_name="Again", existing_account=True,
                              verified_at=now, **agreed())
        # Outside the last 30 days.
        old = SignUp.objects.create(email="old@example.com", full_name="Old", school_name="Old College")
        SignUp.objects.filter(pk=old.pk).update(created_at=now - timedelta(days=40))

        # Sunrise goes all the way; Harbour does step 1 and gets a join request.
        for school, user in ((cls.a, cls.admin_a), (cls.b, cls.admin_b)):
            with connected_to(school):
                build.build_as(user, school, build.Answers(state="Lagos", address=school.slug, jss=1, ss=0,
                                                           session="2026/2027", term="first"))
            connection.set_schema_to_public()
        pupil = User.objects.create_user("pupil", PASSWORD, full_name="A Pupil")
        grant_membership(pupil, cls.a, Role.STUDENT)
        teacher = User.objects.create_user("chidi", PASSWORD, full_name="Chidi", email="chidi@example.com")
        grant_membership(teacher, cls.a, Role.TEACHER)
        link = JoinLink.objects.create(school=cls.b, code="ABC234", created_by=cls.admin_b)
        JoinRequest.objects.create(school=cls.b, link=link, full_name="Ibrahim Musa", email="ibrahim@example.com")
        with connected_to(cls.a):
            Register.objects.create(class_group=ClassGroup.objects.first(), term=Term.objects.first(), taken_on=now.date())
        connection.set_schema_to_public()

    def tearDown(self):
        connection.set_schema_to_public()

    def test_each_stage_is_counted_from_the_tables(self):
        result = funnel.funnel(30)
        counts = {stage.key: stage.n for stage in result.stages}
        self.assertEqual(counts, {"signed_up": 4, "verified": 2, "step_one": 2, "students": 1, "teachers": 2, "register": 1})
        first = result.stages[0]
        self.assertEqual((first.of_all, first.of_last), (100, None))
        verified = result.stages[1]
        self.assertEqual((verified.of_all, verified.of_last), (50, 50))
        reached = {row.school.slug: row.furthest for row in result.rows if row.school}
        self.assertEqual(reached, {"sunrise": "First register", "harbour": "Teachers invited"})

    def test_the_window_counts_only_its_own_days(self):
        self.assertEqual(funnel.funnel(365).stages[0].n, 5)
        self.assertEqual(funnel.funnel(7).stages[0].n, 4)

    def test_only_platform_staff_on_the_portal(self):
        ops = User.objects.create_superuser("ops", PASSWORD, email="ops@classnode.example", full_name="Ops")
        self.client.force_login(ops)
        response = self.client.get("/platform/signups/", HTTP_HOST=PORTAL)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn("Sign-ups", html)
        self.assertIn("Sunrise College", html)
        self.assertIn("Removed, never verified", html)
        self.assertIn('href="/platform/signups/"', html)
        self.assertEqual(self.client.get("/platform/signups/?days=oops", HTTP_HOST=PORTAL).status_code, 200)
        # A school's administrator is refused, and a school's host has no such page.
        self.client.force_login(self.admin_a)
        response = self.client.get("/platform/signups/", HTTP_HOST=PORTAL)
        self.assertContains(response, "This page is not yours", status_code=403)
        self.assertNotIn("Harbour", response.content.decode())
        self.assertEqual(self.client.get("/platform/signups/", HTTP_HOST="sunrise.testserver").status_code, 404)
        self.client.logout()
        self.assertContains(self.client.get("/platform/signups/", HTTP_HOST=PORTAL), "Please sign in", status_code=403)
