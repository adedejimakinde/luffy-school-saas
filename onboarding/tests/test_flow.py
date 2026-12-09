"""The three setup steps, the join link and the ready page, at two schools.

Every test that writes to one school checks the other is untouched: a step
that read or wrote the wrong schema would pass at one school alone.
"""

from datetime import date
from unittest import mock

from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone

from academics.models import ClassGroup, Term
from accounts.models import Membership, MembershipStatus, Role, User
from accounts.services import grant_membership
from gradebook.models import Assessment, Subject
from onboarding import build, progress
from results.models import CardTemplate, ReportCardSettings
from schools.models import Domain, School
from schools.tests.tenants import connected_to, make_school
from signup import join
from signup.models import JoinDecision, JoinLink, JoinRequest

PASSWORD = "a-long-password-1"
PORTAL = "testserver"
HOST_A = "sunrise.testserver"
HOST_B = "harbour.testserver"
TODAY = date(2026, 12, 9)

ROLL_CSV = (
    "Full name,Class group,Reference,Guardian name,Guardian contact\n"
    "Ada Obi,JSS 1A,S001,Mrs Obi,08031234567\n"
    "Bayo Ade,JSS 1B,S002,,\n"
    "Chika Eze,SS 1,S003,Mr Eze,08039876543\n"
)


@override_settings(PLATFORM_DOMAIN="testserver")
class TwoNewSchools(TestCase):
    @classmethod
    def setUpTestData(cls):
        portal = School(name="Portal", slug="portal", schema_name="public")
        portal.auto_create_schema = False
        portal.save()
        Domain.objects.create(tenant=portal, domain=PORTAL, is_primary=True)
        cls.a = make_school("Sunrise College", "sunrise", "sunrise")
        cls.b = make_school("Harbour College", "harbour", "harbour")
        Domain.objects.create(tenant=cls.a, domain=HOST_A, is_primary=True)
        Domain.objects.create(tenant=cls.b, domain=HOST_B, is_primary=True)

        def member(username, school, role):
            user = User.objects.create_user(username, PASSWORD, full_name=username.title(), email=f"{username}@example.com")
            return grant_membership(user, school, role)

        cls.admin_a = member("folake", cls.a, Role.ADMIN)
        cls.admin_b = member("bisi", cls.b, Role.ADMIN)
        cls.principal_a = member("kunle", cls.a, Role.PRINCIPAL)
        cls.teacher_a = member("chidi", cls.a, Role.TEACHER)
        cls.bursar_a = member("aisha", cls.a, Role.BURSAR)

    def setUp(self):
        cache.clear()
        self.jobs = []
        patcher = mock.patch("signup.tasks.publish", side_effect=lambda task, args: self.jobs.append((task.name, args)))
        patcher.start()
        self.addCleanup(patcher.stop)
        today = mock.patch("django.utils.timezone.localdate", return_value=TODAY)
        today.start()
        self.addCleanup(today.stop)

    def tearDown(self):
        connection.set_schema_to_public()

    def as_(self, member):
        self.client.force_login(member.user)

    def get(self, member, path, host=HOST_A):
        self.as_(member)
        response = self.client.get(path, HTTP_HOST=host)
        connection.set_schema_to_public()
        return response

    def post(self, member, path, data=None, host=HOST_A, **extra):
        self.as_(member)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(path, data or {}, HTTP_HOST=host, **extra)
        connection.set_schema_to_public()
        return response

    def step_one(self, member=None, host=HOST_A, **answers):
        data = {"state": "Lagos", "address": "sunrise", "jss_on": "1", "arms_jss": "3", "ss_on": "1", "arms_ss": "2",
                "session": "2026/2027", "term": "first", "continue": "1"}
        data.update(answers)
        return self.post(member or self.admin_a, "/start/school/", data, host=host)

    def refreshed(self, school):
        return School.objects.get(pk=school.pk)


class TheStepsAreJudgedFromTheData(TwoNewSchools):
    def test_a_new_school_starts_at_step_one_of_three(self):
        p = progress.progress_for(self.refreshed(self.b))
        self.assertEqual([s.step.key for s in p.steps], ["school", "students", "teachers"])
        self.assertEqual(p.next.step.key, "school")
        self.assertEqual(p.total, 3)
        self.assertFalse(p.complete)

    def test_judging_alone(self):
        facts = {"term": True, "classes": 3, "subjects": 5, "students": 0, "teachers": 0, "registers": False}
        self.assertEqual(progress.judge(facts).next.step.key, "students")
        self.assertEqual(progress.judge({**facts, "students_later": True}).next.step.key, "teachers")
        self.assertTrue(progress.judge({**facts, "students": 4, "teachers": 1}).complete)
        self.assertTrue(progress.judge({**facts, "finished": True}).complete)
        self.assertEqual(progress.judge({**facts, "classes": 0}).next.step.key, "school")

    def test_resume_goes_to_the_first_step_not_done(self):
        self.assertRedirects(self.get(self.admin_a, "/start/"), "/start/school/", fetch_redirect_response=False)
        self.step_one()
        self.assertRedirects(self.get(self.admin_a, "/start/"), "/start/students/", fetch_redirect_response=False)
        self.post(self.admin_a, "/start/students/", {"action": "later"})
        # Sunrise already has a teacher (the fixture's), so every step holds.
        self.assertRedirects(self.get(self.admin_a, "/start/"), "/start/ready/", fetch_redirect_response=False)
        # Harbour has done nothing.
        self.assertRedirects(self.get(self.admin_b, "/start/", host=HOST_B), "/start/school/", fetch_redirect_response=False)


class StepOneMakesTheSchool(TwoNewSchools):
    def test_continue_makes_classes_term_subjects_and_the_standard_papers(self):
        response = self.step_one()
        self.assertRedirects(response, "/start/students/", fetch_redirect_response=False)
        with connected_to(self.a):
            names = list(ClassGroup.objects.order_by("level", "name").values_list("name", flat=True))
            self.assertEqual(len(names), 15)
            self.assertEqual(names[0], "JSS 1A")
            self.assertEqual(names[-1], "SS 3B")
            term = Term.objects.get(is_current=True)
            self.assertEqual((term.session, term.name), ("2026/2027", "first"))
            self.assertEqual((term.starts_on, term.ends_on), (date(2026, 9, 14), date(2026, 12, 18)))
            self.assertTrue(Subject.objects.filter(name="Yoruba").exists())
            self.assertTrue(Subject.objects.filter(name="Mathematics").exists())
            self.assertEqual(
                set(Assessment.objects.filter(term=term).values_list("name", "max_score")),
                {("1st Test", 20), ("2nd Test", 20), ("Exam", 60)},
            )
            self.assertEqual(ReportCardSettings.objects.get(pk=1).template, CardTemplate.STANDARD)
        school = self.refreshed(self.a)
        self.assertEqual(school.state, "Lagos")
        self.assertIsNotNone(school.school_step_done_at)
        with connected_to(self.b):
            self.assertFalse(ClassGroup.objects.exists())
            self.assertFalse(Term.objects.exists())
            self.assertFalse(Subject.objects.exists())

    def test_an_ogun_school_gets_the_ogun_card(self):
        self.step_one(state="Ogun")
        with connected_to(self.a):
            self.assertEqual(ReportCardSettings.objects.get(pk=1).template, CardTemplate.OGUN)
            names = set(Assessment.objects.values_list("name", flat=True))
            # The Ogun sheet's four papers, not the standard three.
            self.assertEqual(names, {"1st Test", "2nd Test", "Assignment", "Exam"})
        with connected_to(self.b):
            self.assertEqual(ReportCardSettings.objects.get(pk=1).template, CardTemplate.STANDARD)

    def test_continue_twice_makes_nothing_twice(self):
        self.step_one()
        self.step_one(arms_jss="4")
        with connected_to(self.a):
            self.assertEqual(ClassGroup.objects.count(), 18)  # JSS 1D, 2D, 3D added
            self.assertEqual(Term.objects.count(), 1)
            subjects = Subject.objects.count()
            papers = Assessment.objects.count()
        self.step_one(arms_jss="4")
        with connected_to(self.a):
            self.assertEqual(Subject.objects.count(), subjects)
            self.assertEqual(Assessment.objects.count(), papers)

    def test_only_one_section_makes_only_its_classes(self):
        self.step_one(ss_on="", arms_jss="1")
        with connected_to(self.a):
            self.assertEqual(list(ClassGroup.objects.order_by("level").values_list("name", flat=True)), ["JSS 1", "JSS 2", "JSS 3"])

    def test_problems_are_said_and_nothing_is_made(self):
        response = self.step_one(state="", jss_on="", ss_on="")
        self.assertEqual(response.status_code, 400)
        html = response.content.decode()
        self.assertIn("Choose your school&#x27;s state.", html)
        self.assertIn("Tick Junior secondary, Senior secondary or both.", html)
        with connected_to(self.a):
            self.assertFalse(ClassGroup.objects.exists())

    def test_another_schools_address_is_refused(self):
        response = self.step_one(address="harbour")
        self.assertContains(response, "Another school already has that address", status_code=400)

    def test_a_new_address_moves_the_school_and_its_host(self):
        response = self.step_one(address="sunrisecollege")
        self.assertRedirects(response, "http://sunrisecollege.testserver/start/students/", fetch_redirect_response=False)
        school = self.refreshed(self.a)
        self.assertEqual(school.slug, "sunrisecollege")
        self.assertEqual(Domain.objects.get(tenant=school, is_primary=True).domain, "sunrisecollege.testserver")
        self.assertEqual(Domain.objects.get(tenant=self.b, is_primary=True).domain, HOST_B)

    def test_autosave_keeps_the_answers_and_changes_no_table(self):
        self.as_(self.admin_a)
        response = self.client.post(
            "/start/school/",
            {"autosave": "1", "state": "Ogun", "address": "sunrise", "jss_on": "1", "arms_jss": "3", "session": "2026/2027", "term": "second"},
            HTTP_HOST=HOST_A,
        )
        connection.set_schema_to_public()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["classes"], 9)
        self.assertEqual(response.json()["report_card"], "Ogun State")
        self.assertEqual(self.refreshed(self.a).setup_answers["state"], "Ogun")
        self.assertEqual(self.refreshed(self.b).setup_answers, {})
        with connected_to(self.a):
            self.assertFalse(ClassGroup.objects.exists())
        # Coming back shows what was saved.
        html = self.get(self.admin_a, "/start/school/").content.decode()
        self.assertIn("<option selected>Ogun</option>", html)
        self.assertIn('<option value="second" selected>Second term</option>', html)
        self.assertIn('name="arms_jss" value="3"', html)

    def test_the_arms_buttons_work_without_a_script(self):
        self.post(self.admin_a, "/start/school/", {"state": "Lagos", "address": "sunrise", "jss_on": "1", "arms_jss": "2", "adjust": "jss-up"})
        self.assertEqual(self.refreshed(self.a).setup_answers["jss"], 3)

    def test_the_principal_may_do_step_one_and_a_teacher_may_not(self):
        self.assertRedirects(self.step_one(member=self.principal_a), "/start/students/", fetch_redirect_response=False)
        for member in (self.teacher_a, self.bursar_a):
            with self.subTest(role=member.role):
                response = self.step_one(member=member)
                self.assertEqual(response.status_code, 403)

    def test_another_schools_administrator_may_not(self):
        response = self.step_one(member=self.admin_b, host=HOST_A)
        self.assertEqual(response.status_code, 403)
        with connected_to(self.a):
            self.assertFalse(ClassGroup.objects.exists())


class StepTwoAddsStudents(TwoNewSchools):
    def upload(self, member, text=ROLL_CSV, host=HOST_A):
        from django.core.files.uploadedfile import SimpleUploadedFile

        return self.post(member, "/start/students/", {"action": "check", "roll": SimpleUploadedFile("roll.csv", text.encode())}, host=host)

    def test_check_then_add(self):
        self.step_one(arms_ss="1")
        self.assertRedirects(self.upload(self.admin_a), "/start/students/", fetch_redirect_response=False)
        html = self.get(self.admin_a, "/start/students/").content.decode()
        self.assertIn("roll.csv", html)
        self.assertIn("3 students in 3 classes", html)
        self.assertIn("Add 3 students", html)
        response = self.post(self.admin_a, "/start/students/", {"action": "add"})
        self.assertRedirects(response, "/start/teachers/", fetch_redirect_response=False)
        self.assertEqual(Membership.objects.filter(school=self.a, role=Role.STUDENT).count(), 3)
        self.assertEqual(Membership.objects.filter(school=self.b, role=Role.STUDENT).count(), 0)
        self.assertEqual(progress.progress_for(self.refreshed(self.a)).by_key["students"].state, "done")

    def test_rows_that_need_a_look_add_nobody(self):
        self.step_one(arms_ss="1")
        self.upload(self.admin_a, ROLL_CSV + "Dayo Musa,JSS 9Z,S004,,\n")
        html = self.get(self.admin_a, "/start/students/").content.decode()
        self.assertIn("Row 5", html)
        self.assertNotIn('value="add"', html)
        self.post(self.admin_a, "/start/students/", {"action": "add"})
        self.assertEqual(Membership.objects.filter(school=self.a, role=Role.STUDENT).count(), 0)

    def test_later_moves_on_and_marks_the_step(self):
        response = self.post(self.admin_a, "/start/students/", {"action": "later"})
        self.assertRedirects(response, "/start/teachers/", fetch_redirect_response=False)
        self.assertIsNotNone(self.refreshed(self.a).students_later_at)
        self.assertIsNone(self.refreshed(self.b).students_later_at)

    def test_only_the_administrator_adds_students(self):
        for member in (self.principal_a, self.teacher_a):
            with self.subTest(role=member.role):
                self.assertEqual(self.post(member, "/start/students/", {"action": "later"}).status_code, 403)
        self.assertIsNone(self.refreshed(self.a).students_later_at)


class StepThreeAndTheJoinLink(TwoNewSchools):
    def make_link(self, member=None, host=HOST_A):
        self.post(member or self.admin_a, "/start/teachers/", {"action": "make-link"}, host=host)
        school = self.a if host == HOST_A else self.b
        return JoinLink.objects.get(school=school, turned_off_at__isnull=True)

    def ask(self, code, host=HOST_A, **data):
        form = {"full_name": "Ibrahim Musa", "email": "ibrahim@example.com", "phone": "0816 220 4519",
                "subjects": "Basic Science", "password": "musa-teacher-26", "website": ""}
        form.update(data)
        self.client.logout()
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(f"/join/{code}/", form, HTTP_HOST=host)
        connection.set_schema_to_public()
        return response

    def test_one_link_per_school_and_it_shows(self):
        link = self.make_link()
        again = self.make_link()
        self.assertEqual(link.pk, again.pk)
        html = self.get(self.admin_a, "/start/teachers/").content.decode()
        self.assertIn(f"sunrise.testserver/join/{link.code}", html)
        self.assertFalse(JoinLink.objects.filter(school=self.b).exists())

    def test_asking_waits_for_approval_and_makes_no_account(self):
        link = self.make_link()
        response = self.ask(link.code)
        self.assertContains(response, "Thank you")
        request = JoinRequest.objects.get()
        self.assertEqual(request.school, self.a)
        self.assertNotEqual(request.password, "musa-teacher-26")
        self.assertFalse(User.objects.filter(email="ibrahim@example.com").exists())
        html = self.get(self.admin_a, "/start/teachers/").content.decode()
        self.assertIn("Waiting for you (1)", html)
        self.assertIn("Ibrahim Musa", html)
        self.assertIn('<span class="initials" aria-hidden="true">IM</span>', html)
        # Harbour's administrator sees nobody waiting.
        self.assertNotIn("Ibrahim Musa", self.get(self.admin_b, "/start/teachers/", host=HOST_B).content.decode())

    def test_approving_makes_an_active_teacher_who_can_sign_in(self):
        link = self.make_link()
        self.ask(link.code)
        request = JoinRequest.objects.get()
        self.post(self.admin_a, "/start/teachers/", {"action": "approve", "request": request.pk})
        request.refresh_from_db()
        self.assertEqual(request.decision, JoinDecision.APPROVED)
        self.assertEqual(request.password, "")
        user = User.objects.get(email="ibrahim@example.com")
        self.assertTrue(user.check_password("musa-teacher-26"))
        self.assertEqual(
            list(Membership.objects.filter(user=user).values_list("school_id", "role", "status")),
            [(self.a.pk, Role.TEACHER, MembershipStatus.ACTIVE)],
        )
        self.assertEqual([name for name, _ in self.jobs if name.endswith("send_join_approved")], ["signup.tasks.send_join_approved"])

    def test_declining_keeps_no_password_and_makes_no_account(self):
        link = self.make_link()
        self.ask(link.code)
        request = JoinRequest.objects.get()
        self.post(self.admin_a, "/start/teachers/", {"action": "decline", "request": request.pk})
        request.refresh_from_db()
        self.assertEqual(request.decision, JoinDecision.DECLINED)
        self.assertEqual(request.password, "")
        self.assertFalse(User.objects.filter(email="ibrahim@example.com").exists())

    def test_only_this_schools_administrator_decides(self):
        link = self.make_link()
        self.ask(link.code)
        request = JoinRequest.objects.get()
        for member, host in ((self.principal_a, HOST_A), (self.teacher_a, HOST_A), (self.admin_b, HOST_A)):
            with self.subTest(role=member.role, school=member.school.slug):
                response = self.post(member, "/start/teachers/", {"action": "approve", "request": request.pk}, host=host)
                self.assertEqual(response.status_code, 403)
        # From Harbour's own host, its administrator cannot reach Sunrise's request.
        response = self.post(self.admin_b, "/start/teachers/", {"action": "approve", "request": request.pk}, host=HOST_B)
        self.assertContains(response, "not waiting any more", status_code=400)
        with self.assertRaises(join.NotAllowed):
            join.approve_as(self.admin_b.user, self.a, request.pk)
        request.refresh_from_db()
        self.assertIsNone(request.decided_at)

    def test_a_turned_off_link_stops_at_once_and_a_new_one_differs(self):
        link = self.make_link()
        self.post(self.admin_a, "/start/teachers/", {"action": "turn-off"})
        response = self.ask(link.code)
        self.assertContains(response, "This link does not work", status_code=404)
        self.assertFalse(JoinRequest.objects.exists())
        new = self.make_link()
        self.assertNotEqual(new.code, link.code)

    def test_a_link_works_only_on_its_own_schools_host(self):
        link = self.make_link()
        response = self.ask(link.code, host=HOST_B)
        self.assertContains(response, "This link does not work", status_code=404)
        self.assertNotContains(response, "Sunrise", status_code=404)
        self.assertFalse(JoinRequest.objects.exists())

    def test_a_teacher_signed_in_at_another_school_may_ask(self):
        link = self.make_link()
        teacher_b = User.objects.create_user("emeka", PASSWORD, full_name="Emeka Obi", email="emeka@example.com")
        grant_membership(teacher_b, self.b, Role.TEACHER)
        self.client.force_login(teacher_b)
        form = {"full_name": "Emeka Obi", "email": "emeka@example.com", "password": "emeka-teacher-26", "website": ""}
        self.assertContains(self.client.get(f"/join/{link.code}/", HTTP_HOST=HOST_A), "Join as a teacher")
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(f"/join/{link.code}/", form, HTTP_HOST=HOST_A)
        connection.set_schema_to_public()
        self.assertContains(response, "Thank you")
        request = JoinRequest.objects.get()
        self.assertEqual(request.school, self.a)
        # Asking grants nothing at Sunrise until it is approved.
        self.assertFalse(Membership.objects.filter(user=teacher_b, school=self.a).exists())
        self.post(self.admin_a, "/start/teachers/", {"action": "approve", "request": request.pk})
        self.assertEqual(
            set(Membership.objects.filter(user=teacher_b).values_list("school_id", "role")),
            {(self.a.pk, Role.TEACHER), (self.b.pk, Role.TEACHER)},
        )

    def test_the_honeypot_thanks_and_keeps_nothing(self):
        link = self.make_link()
        response = self.ask(link.code, website="http://spam.example")
        self.assertContains(response, "Thank you")
        self.assertFalse(JoinRequest.objects.exists())

    @override_settings(JOIN_MAX_PER_ADDRESS=2)
    def test_asks_from_one_address_are_limited(self):
        link = self.make_link()
        self.ask(link.code, email="one@example.com")
        self.ask(link.code, email="two@example.com")
        response = self.ask(link.code, email="three@example.com")
        self.assertContains(response, "Too many requests from here", status_code=400)
        self.assertEqual(JoinRequest.objects.count(), 2)

    def test_the_dashboard_tells_the_administrator_at_once(self):
        # During setup Step 3 shows who is waiting; once a school has students
        # the dashboard does.
        for school in (self.a, self.b):
            pupil = User.objects.create_user(f"pupil-{school.slug}", PASSWORD, full_name="A Pupil")
            grant_membership(pupil, school, Role.STUDENT)
        link = self.make_link()
        # A dashboard loaded first caches the facts; asking must not wait 5 minutes.
        self.assertNotIn("waiting for you to approve", self.get(self.admin_a, "/home/").content.decode())
        self.ask(link.code)
        html = self.get(self.admin_a, "/home/").content.decode()
        self.assertIn("1 teacher waiting for you to approve", html)
        self.assertIn('href="/staff/join/"', html)
        # Only those who may let staff in, and only in this school.
        self.assertNotIn("waiting for you to approve", self.get(self.teacher_a, "/home/").content.decode())
        self.assertNotIn("waiting for you to approve", self.get(self.admin_b, "/home/", host=HOST_B).content.decode())
        request = JoinRequest.objects.get()
        self.post(self.admin_a, "/staff/join/", {"action": "approve", "request": request.pk})
        self.assertNotIn("waiting for you to approve", self.get(self.admin_a, "/home/").content.decode())

    def test_the_staff_join_page_works_after_setup(self):
        link = self.make_link()
        self.ask(link.code)
        html = self.get(self.admin_a, "/staff/join/").content.decode()
        self.assertIn("Teachers joining", html)
        self.assertIn("Ibrahim Musa", html)
        self.assertNotIn("Step 3 of 3", html)
        request = JoinRequest.objects.get()
        response = self.post(self.admin_a, "/staff/join/", {"action": "decline", "request": request.pk})
        self.assertRedirects(response, "/staff/join/", fetch_redirect_response=False)
        # Finishing setup belongs to Step 3, not to this page.
        self.post(self.admin_a, "/staff/join/", {"action": "finish"})
        self.assertIsNone(self.refreshed(self.a).setup_completed_at)
        for member, host in ((self.teacher_a, HOST_A), (self.bursar_a, HOST_A)):
            with self.subTest(role=member.role):
                self.assertEqual(self.get(member, "/staff/join/", host=host).status_code, 403)
        self.assertNotIn("Ibrahim Musa", self.get(self.admin_b, "/staff/join/", host=HOST_B).content.decode())

    def test_finish_ends_setup_and_shows_the_ready_page(self):
        self.step_one()
        response = self.post(self.admin_a, "/start/teachers/", {"action": "finish"})
        self.assertRedirects(response, "/start/ready/", fetch_redirect_response=False)
        self.assertIsNotNone(self.refreshed(self.a).setup_completed_at)
        self.assertIsNone(self.refreshed(self.b).setup_completed_at)
        html = self.get(self.admin_a, "/start/ready/").content.decode()
        self.assertIn("Sunrise College is ready", html)
        self.assertIn("15 classes and", html)
        page = html[html.index("<main"):html.index("</main>")]
        self.assertNotIn("Paystack", page)
        self.assertNotIn("fee", page.lower())
        # No chip once finished.
        self.assertNotIn("setup-chip", self.get(self.admin_a, "/setup/").content.decode())


class TheStepsAreLight(TwoNewSchools):
    """The brief's budget is 150 KB a page on slow 4G: the page, its stylesheets,
    its one script and the font it preloads. Measured as the administrator sees
    each step, with a checked roll and people waiting, the heaviest states."""

    def weight(self, html):
        import re
        from pathlib import Path

        from django.conf import settings

        static = Path(settings.BASE_DIR) / "static"
        total = len(html.encode())
        for url in re.findall(r'(?:href|src)="/static/([^"]+)"', html):
            path = static / url
            if path.exists():
                total += path.stat().st_size
        return total

    def test_every_step_and_door_is_under_150_kb(self):
        self.step_one()
        link = JoinLink.objects.create(school=self.a, code="ABC234", created_by=self.admin_a.user)
        for path in ("/start/school/", "/start/students/", "/start/teachers/"):
            with self.subTest(path=path):
                html = self.get(self.admin_a, path).content.decode()
                self.assertLess(self.weight(html), 150 * 1024)
        self.client.logout()
        for host, path in ((HOST_A, f"/join/{link.code}/"), (PORTAL, "/signup/")):
            with self.subTest(path=path):
                html = self.client.get(path, HTTP_HOST=host).content.decode()
                connection.set_schema_to_public()
                self.assertLess(self.weight(html), 150 * 1024)


class TheCrestIsAskedForBeforeTheFirstPrint(TwoNewSchools):
    def asks(self, member, host=HOST_A):
        return 'id="crest-ask"' in self.get(member, "/results/", host=host).content.decode()

    def test_the_office_is_asked_and_nobody_else(self):
        html = self.get(self.admin_a, "/results/").content.decode()
        self.assertIn('id="crest-ask"', html)
        self.assertIn("/static/results/crest-app.", html)
        self.assertIn('href="/setup/#report-card"', html)
        self.assertIn(">SC<", html)
        dialog = html[html.index("<dialog"):html.index("</dialog>")]
        self.assertNotIn("fee", dialog.lower())
        self.assertTrue(self.asks(self.principal_a))
        for member in (self.teacher_a, self.bursar_a):
            with self.subTest(role=member.role):
                self.assertFalse(self.asks(member))
                self.assertNotIn("/static/results/crest-app.", self.get(member, "/results/").content.decode())
        self.client.logout()
        self.assertNotIn("crest-ask", self.client.get("/results/", HTTP_HOST=HOST_A).content.decode())

    def test_print_without_a_crest_is_remembered_for_this_school_only(self):
        response = self.post(self.admin_a, "/results/crest-later/", HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(response.status_code, 204)
        self.assertIsNotNone(self.refreshed(self.a).crest_later_at)
        self.assertIsNone(self.refreshed(self.b).crest_later_at)
        self.assertFalse(self.asks(self.admin_a))
        self.assertTrue(self.asks(self.admin_b, host=HOST_B))

    def test_without_script_the_form_comes_back_to_results(self):
        response = self.post(self.admin_a, "/results/crest-later/")
        self.assertRedirects(response, "/results/", fetch_redirect_response=False)
        self.assertIsNotNone(self.refreshed(self.a).crest_later_at)

    def test_only_the_office_may_put_it_off(self):
        for member in (self.teacher_a, self.bursar_a):
            with self.subTest(role=member.role):
                self.assertEqual(self.post(member, "/results/crest-later/").status_code, 403)
        # Harbour's administrator, at Sunrise's address.
        self.assertEqual(self.post(self.admin_b, "/results/crest-later/").status_code, 403)
        self.assertIsNone(self.refreshed(self.a).crest_later_at)
        self.assertEqual(self.get(self.admin_a, "/results/crest-later/").status_code, 405)

    def test_a_school_that_has_released_cards_is_not_asked(self):
        from results.models import ResultSheet, SheetState

        self.step_one()
        with connected_to(self.a):
            ResultSheet.objects.create(
                class_group=ClassGroup.objects.first(), term=Term.objects.first(), state=SheetState.RELEASED,
            )
        self.assertFalse(self.asks(self.admin_a))
        self.assertTrue(self.asks(self.admin_b, host=HOST_B))
