"""Two schools taking applications, every role at both, and a parent's form to send.

St Mary's and Grace throughout: "another school's applicant is refused" is a claim about
the host, the schema and the lookup together, and only a second school that is built and
used can test it. Both are set up the same way, so a test that passes at one and not the
other has found something. Dates are made from today.

Import this module and name its class through it (`from . import base`), never the class
itself, so that no test module collects it a second time.
"""

import io
import re
import tempfile
from datetime import date, timedelta

from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone

from academics.models import ClassGroup, StudentDetails, Term, TermName
from academics.services import place_student
from accounts.models import Role, User
from accounts.services import enroll_student, grant_membership
from admissions import notice, services
from admissions.models import Application
from schools.models import Domain, School
from schools.tests.tenants import connected_to, make_school

PASSWORD = "correct-horse-battery"
HOST = "st-marys.testserver"
THEIR_HOST = "grace.testserver"

STAFF_ROLES = (Role.PRINCIPAL, Role.VICE_PRINCIPAL_ACADEMIC, Role.ADMIN, Role.TEACHER, Role.BURSAR)
#: Who may see an applicant, by the owner's rule. Written out, not imported from
#: `admissions.access`, so that changing the rule has to change a test too.
MAY_SEE = {Role.PRINCIPAL, Role.VICE_PRINCIPAL_ACADEMIC, Role.ADMIN}

NOTICE = "We keep your details to consider your child for a place. Call the office to see them."
TOKEN = re.compile(r'name="form" value="([^"]+)"')

BORN = date(2015, 3, 14)

ANSWERS = {
    "first_name": "Amina",
    "other_names": "Grace",
    "surname": "Bello",
    "date_of_birth": BORN.isoformat(),
    "sex": "female",
    # JSS 1, by its number (`schools.sections`).
    "class_applied_for": "1",
    "previous_school": "Sunshine Primary",
    "state_of_origin": "Oyo",
    "lga_of_origin": "Ibadan North",
    "guardian_name": "Hauwa Bello",
    "relationship": "mother",
    "guardian_phone": "0803 111 2222",
    "guardian_email": "hauwa@example.com",
    "guardian_address": "4 Ring Road, Ibadan",
    "consent": "yes",
}


def a_picture(size=(900, 1200), fmt="JPEG", name="paper.jpg"):
    from django.core.files.uploadedfile import SimpleUploadedFile
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", size, (120, 140, 160)).save(out, fmt)
    return SimpleUploadedFile(name, out.getvalue(), content_type="image/jpeg")


def body(response) -> bytes:
    return b"".join(response.streaming_content) if getattr(response, "streaming", False) else response.content


class At:
    """One school of the pair, and what the tests need of it."""


class Asking:
    """What a parent and the office ask of a school. Beside a `TestCase` that has made some."""

    def change_settings(self, at, **changes):
        with connected_to(at.school):
            row = services.settings()
            for name, value in changes.items():
                setattr(row, name, value)
            row.save()

    # -- the parent's side ---------------------------------------------------------

    def page(self, at, host=None):
        self.client.logout()
        return self.client.get("/apply/", HTTP_HOST=host or at.host)

    def token(self, at) -> str:
        found = TOKEN.search(self.page(at).content.decode())
        self.assertIsNotNone(found, "The form is not open.")
        return found.group(1)

    def send(self, at, *, token=None, host=None, headers=None, **answers):
        """Fill the form in and press Send, as a browser would: signed out, no cookie."""
        data = {**ANSWERS, "form": token or self.token(at), **answers}
        return self.client.post(
            "/apply/", {k: v for k, v in data.items() if v is not None}, HTTP_HOST=host or at.host, **(headers or {})
        )

    def applications(self, at) -> list:
        with connected_to(at.school):
            return list(Application.objects.order_by("id"))

    def an_application(self, at, **answers) -> Application:
        before = {a.pk for a in self.applications(at)}
        response = self.send(at, **answers)
        self.assertEqual(response.status_code, 302, response.content[:2000])
        new, = [a for a in self.applications(at) if a.pk not in before]
        return new

    # -- the office's side ------------------------------------------------------------

    def call(self, user, at, path="", payload=None, host=None):
        """GET, or POST when there is a payload, to `/api/applicants/<path>` as `user`."""
        self.client.logout()
        if user is not None:
            self.client.force_login(user)
        url, host = f"/api/applicants/{path}", host or at.host
        if payload is None:
            return self.client.get(url, HTTP_HOST=host)
        return self.client.post(url, payload, content_type="application/json", HTTP_HOST=host)

    def offered(self, at, **answers) -> Application:
        """An application taken as far as an offer by the principal."""
        application = self.an_application(at, **answers)
        response = self.call(at.principal, at, f"{application.pk}/offer/", {
            "offered_level": 1, "resumes_on": (self.today + timedelta(days=90)).isoformat(),
        })
        self.assertEqual(response.status_code, 200, response.content)
        return self.again(at, application)

    def again(self, at, application) -> Application:
        with connected_to(at.school):
            return Application.objects.get(pk=application.pk)

    def accept(self, at, application, user=None, **changes):
        payload = {"class_group_id": at.groups["JSS 1A"].pk, "term_id": at.term.pk, **changes}
        return self.call(user or at.admin, at, f"{application.pk}/accept/", payload)

    def a_student(self, at, name, *, born=None, reference="", group="JSS 1B"):
        """Somebody already on the roll, placed this term."""
        n = User.objects.count()
        membership = enroll_student(
            User.objects.create_user(f"{at.school.slug}/kid{n}", None, full_name=name), at.school, reference=reference
        )
        with connected_to(at.school):
            if group:
                place_student(at.groups[group], at.term, membership)
            if born is not None:
                StudentDetails.objects.create(student_membership_id=membership.pk, date_of_birth=born)
        return membership


class AdmissionsSetUp(Asking, TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        settings = override_settings(FILES_ROOT=root.name, FILES_X_ACCEL=False)
        settings.enable()
        self.addCleanup(settings.disable)

        self.here = self._school("St Mary's College", "st-marys", "st_marys", HOST, "0803 123 4567")
        self.there = self._school("Grace Academy", "grace", "grace", THEIR_HOST, "0809 999 0000")
        self.both = (self.here, self.there)

        portal = School(name="Portal", slug="portal", schema_name="public")
        portal.auto_create_schema = False
        portal.save()
        Domain.objects.create(tenant=portal, domain="testserver", is_primary=True)

    def tearDown(self):
        # The tenant middleware leaves the connection on the school's schema.
        connection.set_schema_to_public()
        super().tearDown()

    def _school(self, name, slug, schema, host, phone):
        at = At()
        at.school = make_school(name, slug, schema)
        at.school.phone, at.school.contact_email = phone, f"office@{slug}.example.com"
        at.school.save(update_fields=["phone", "contact_email"])
        at.host, at.letters = host, services.default_letters(at.school)
        Domain.objects.create(tenant=at.school, domain=host, is_primary=True)
        at.staff = {}
        for role in STAFF_ROLES:
            user = User.objects.create_user(f"{slug}-{role.value}", PASSWORD, full_name=f"{role.label} of {name}")
            grant_membership(user, at.school, role)
            at.staff[role] = user
        at.admin, at.principal = at.staff[Role.ADMIN], at.staff[Role.PRINCIPAL]
        with connected_to(at.school):
            at.term = Term.objects.create(
                session=f"{self.today.year}/{self.today.year + 1}", name=TermName.FIRST, is_current=True,
                starts_on=self.today - timedelta(days=30), ends_on=self.today + timedelta(days=60),
            )
            at.groups = {
                n: ClassGroup.objects.create(name=n, level=level)
                for n, level in (("JSS 1A", 1), ("JSS 1B", 1), ("JSS 2A", 2))
            }
            notice.save_as(at.principal, at.school, NOTICE)
            services.save_settings_as(
                at.admin, at.school, is_on=True, open_levels=[1], closes_on=self.today + timedelta(days=30),
                reference_letters="", form_fee="", offer_text="",
            )
        return at


__all__ = ["ANSWERS", "AdmissionsSetUp", "Asking", "At", "BORN", "HOST", "MAY_SEE", "NOTICE", "STAFF_ROLES", "THEIR_HOST",
           "a_picture", "body"]
