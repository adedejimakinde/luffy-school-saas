"""The sign-up's other questions: phone, role, how they heard, a referral code, and where they came from.

Two schools signed up where one is made, so a detail that went to the other
school's email, handover card or login would show.
"""

from unittest import mock

from django.core import mail
from django.test import override_settings

from accounts.models import User
from schools.models import School
from signup import funnel, pool, service, tasks
from signup.models import SignUp

from .helpers import PASSWORD, PORTAL, SignupCase

CODE = "123456"


def fixed_code():
    return mock.patch("signup.codes.new_code", return_value=CODE)


class DetailsCase(SignupCase):
    def post(self, client=None, **overrides):
        with fixed_code(), self.committing():
            return (client or self.client).post("/signup/", self.form(**overrides), HTTP_HOST=PORTAL)

    def confirm(self, client=None):
        with self.committing():
            return (client or self.client).post("/signup/code/", {"code": CODE}, HTTP_HOST=PORTAL)


class Phone(DetailsCase):
    def test_a_missing_phone_is_refused_on_the_server(self):
        response = self.post(phone="  ")
        self.assertContains(response, 'id="phone-error"', status_code=400)
        self.assertContains(response, "Enter your phone number.", status_code=400)
        self.assertFalse(SignUp.objects.exists())

    def test_a_number_that_is_not_a_phone_is_refused_in_plain_words(self):
        for typed in ("12345", "0803 412", "not a number", "0803 412 7781 99"):
            response = self.post(phone=typed)
            self.assertContains(response, "Enter a phone number like 0803 412 7781.", status_code=400)
            self.assertContains(response, 'id="phone-error"', status_code=400)
            # What was typed stays in the field, as the other fields do.
            self.assertContains(response, f'value="{typed}"', status_code=400)
        self.assertFalse(SignUp.objects.exists())

    def test_a_local_number_is_kept_as_plus_234(self):
        self.post(phone="0803 412 7781")
        self.post(phone="+234 803 412 7781", email="bisi@example.com", school_name="Harbour College")
        self.assertEqual(
            sorted(SignUp.objects.values_list("phone", flat=True)), ["+2348034127781", "+2348034127781"]
        )

    def test_the_phone_is_kept_when_the_form_is_opened_again(self):
        self.post(phone="0905 111 2233")
        page = self.client.get("/signup/?again=1", HTTP_HOST=PORTAL)
        self.assertContains(page, 'value="+2349051112233"')
        self.assertContains(page, '<option value="proprietor" selected>')

    def test_the_first_administrator_gets_the_phone_unless_another_login_has_it(self):
        pool.fill()
        other = self.client_class()
        self.post(phone="0803 412 7781")
        self.post(other, phone="0803 412 7781", email="bisi@example.com", school_name="Harbour College")
        self.confirm()
        self.confirm(other)
        self.assertEqual(User.objects.get(email="adaeze@example.com").phone, "+2348034127781")
        # The same number on a second login would be refused: that login has none, and its school exists.
        self.assertIsNone(User.objects.get(email="bisi@example.com").phone)
        self.assertTrue(School.objects.filter(slug="harbourcollege").exists())

    def test_an_emptied_sign_up_keeps_no_phone(self):
        from datetime import timedelta

        from django.utils import timezone

        self.post()
        SignUp.objects.update(created_at=timezone.now() - timedelta(days=8))
        service.remove_unconfirmed()
        self.assertEqual(SignUp.objects.get().phone, "")


class RoleAndOptionalAnswers(DetailsCase):
    def test_the_role_is_required_on_the_server(self):
        for role in ("", "king"):
            response = self.post(role=role)
            self.assertContains(response, 'id="role-error"', status_code=400)
            self.assertContains(response, "Choose your role.", status_code=400)
        self.assertFalse(SignUp.objects.exists())

    def test_the_optional_answers_can_be_left_empty(self):
        response = self.post(heard_from="", referral_code="")
        self.assertRedirects(response, "/signup/code/", fetch_redirect_response=False)
        signup = SignUp.objects.get()
        self.assertEqual((signup.role, signup.heard_from, signup.referral_code), ("proprietor", "", ""))

    def test_the_answers_are_kept(self):
        self.post(role="principal", heard_from="whatsapp", referral_code="  ade-23 ")
        signup = SignUp.objects.get()
        self.assertEqual((signup.role, signup.heard_from, signup.referral_code), ("principal", "whatsapp", "ADE-23"))

    def test_an_answer_not_on_the_list_is_dropped_not_refused(self):
        self.post(heard_from="tv")
        self.assertEqual(SignUp.objects.get().heard_from, "")

    def test_the_form_draws_the_questions_in_order(self):
        page = self.client.get("/signup/", HTTP_HOST=PORTAL).content.decode()
        order = [page.index(f'id="{name}"') for name in ("full_name", "role", "school_name", "email", "phone", "heard_from", "referral_code", "password")]
        self.assertEqual(order, sorted(order))
        self.assertIn("Phone number (WhatsApp if possible)", page)
        self.assertIn("Have a referral code?", page)
        self.assertIn("A Classnode representative", page)


class WhereTheyCameFrom(DetailsCase):
    def test_the_first_visit_is_kept_through_the_code(self):
        pool.fill()
        first, second = self.client, self.client_class()
        first.get(
            "/signup/?utm_source=facebook&utm_medium=cpc&utm_campaign=launch",
            HTTP_HOST=PORTAL,
            HTTP_REFERER="https://l.facebook.com/l.php?u=private-stuff",
        )
        # A later visit with other values does not replace the first's.
        first.get("/signup/?utm_source=google", HTTP_HOST=PORTAL, HTTP_REFERER="https://www.google.com/")
        second.get("/signup/", HTTP_HOST=PORTAL)
        self.post(first)
        self.post(second, email="bisi@example.com", school_name="Harbour College", phone="0905 111 2233")
        # Through the code step: a new code, a wrong code, the right one.
        SignUp.objects.update(code_sent_at=None)
        with fixed_code(), self.committing():
            first.post("/signup/code/resend/", HTTP_HOST=PORTAL)
        first.post("/signup/code/", {"code": "000000"}, HTTP_HOST=PORTAL)
        self.confirm(first)
        self.confirm(second)

        a = SignUp.objects.get(email="adaeze@example.com")
        self.assertIsNotNone(a.verified_at)
        self.assertEqual(
            (a.utm_source, a.utm_medium, a.utm_campaign, a.referrer),
            ("facebook", "cpc", "launch", "https://l.facebook.com/l.php"),
        )
        b = SignUp.objects.get(email="bisi@example.com")
        self.assertEqual((b.utm_source, b.utm_medium, b.utm_campaign, b.referrer), ("", "", "", ""))

    def test_the_form_sent_again_keeps_the_first_values(self):
        self.client.get("/signup/?utm_source=whatsapp", HTTP_HOST=PORTAL)
        self.post()
        session = self.client.session
        session["signup.source"] = {"utm_source": "other"}
        session.save()
        with override_settings(SIGNUP_RESEND_AFTER=0):
            self.post(school_name="Sunrise Model College")
        signup = SignUp.objects.get()
        self.assertEqual((signup.school_name, signup.utm_source), ("Sunrise Model College", "whatsapp"))


@override_settings(SIGNUP_INBOX="hello@classnode.co", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class ShownToClassnode(DetailsCase):
    def two_schools(self):
        pool.fill()
        first, second = self.client, self.client_class()
        first.get("/signup/?utm_source=facebook&utm_medium=cpc&utm_campaign=launch", HTTP_HOST=PORTAL)
        self.post(first, heard_from="friend", referral_code="ade23")
        self.post(second, email="bisi@example.com", school_name="Harbour College", full_name="Bisi Ojo",
                  phone="0905 111 2233", role="principal")
        self.confirm(first)
        self.confirm(second)

    def test_the_new_school_email_carries_the_phone_and_where_they_came_from(self):
        self.two_schools()
        for (signup_id,) in self.job_args("tell_classnode"):
            tasks.tell_classnode(signup_id)
        by_subject = {message.subject: message.body for message in mail.outbox}
        sunrise = by_subject["New school signed up: Sunrise College, Abeokuta"]
        for line in ("Phone: +2348034127781", "Role: Proprietor", "How they heard: A friend or another school",
                     "Referral code: ADE23", "utm_source: facebook", "utm_medium: cpc", "utm_campaign: launch"):
            self.assertIn(line, sunrise)
        harbour = by_subject["New school signed up: Harbour College"]
        for line in ("Phone: +2349051112233", "Role: Principal", "How they heard: Not said", "Referral code: None",
                     "utm_source: None"):
            self.assertIn(line, harbour)
        self.assertNotIn("+2348034127781", harbour)

    def test_the_handover_checklist_shows_them(self):
        self.two_schools()
        ops = User.objects.create_superuser("ops", PASSWORD, email="ops@classnode.example", full_name="Ops")
        self.client.force_login(ops)
        page = self.client.get("/platform/handover/?school=sunrisecollege", HTTP_HOST=PORTAL)
        self.assertContains(page, "Signed up by")
        for text in ("+2348034127781", "Proprietor", "A friend or another school", "ADE23", "facebook", "launch"):
            self.assertContains(page, text)
        self.assertNotContains(page, "+2349051112233")
        other = self.client.get("/platform/handover/?school=harbourcollege", HTTP_HOST=PORTAL)
        self.assertContains(other, "+2349051112233")
        self.assertContains(other, "Principal")

    def test_the_funnel_counts_by_how_they_heard_and_utm_source(self):
        self.two_schools()
        third = self.client_class()
        third.get("/signup/?utm_source=facebook", HTTP_HOST=PORTAL)
        self.post(third, email="chidi@example.com", school_name="Bright Stars", heard_from="friend")
        counted = funnel.funnel(30)
        self.assertEqual(counted.by_heard, [("A friend or another school", 2), ("Not said", 1)])
        self.assertEqual(counted.by_source, [("facebook", 2), ("No utm_source", 1)])
        ops = User.objects.create_superuser("ops", PASSWORD, email="ops@classnode.example", full_name="Ops")
        self.client.force_login(ops)
        page = self.client.get("/platform/signups/", HTTP_HOST=PORTAL)
        self.assertContains(page, "How they heard")
        self.assertContains(page, "By utm_source")
        self.assertContains(page, "<dt>facebook</dt><dd>2</dd>", html=False)
