"""The emails: who gets one, what it says, and that Remind goes to the right people once a day."""

from datetime import timedelta

from django.core.management import call_command

from accounts.models import Membership, MembershipStatus, Role
from fileshare import emails
from fileshare.models import EmailState, ShareEmail, ShareReminder
from messaging.models import FakeMessage
from schools.models import School
from schools.tests.tenants import connected_to

from . import base


class EmailTests(base.FileShareSetUp):
    """Every test starts at noon in Lagos, whatever time it is run at."""

    def setUp(self):
        super().setUp()
        self.at(base.NOON)

    def at(self, moment):
        if hasattr(self, "_clock"):
            self._clock.stop()
        self._clock = base.mock.patch("django.utils.timezone.now", return_value=moment)
        self._clock.start()
        self.addCleanup(base.mock.patch.stopall)

    def remind(self, share, user=None, school=None):
        with self.captureOnCommitCallbacks(execute=True):
            return self.ask("post", f"sent/{share}/remind/", user or self.teacher, {}, school=school)

    # -- the first email ---------------------------------------------------------------------

    def test_those_with_an_email_get_a_link_and_never_the_file_or_the_title(self):
        answer = self.send(self.teacher, title="Secret circular", message="Private words", classes=[self.jss2a], by_email=True)
        self.assertIn("1 email will go out. 1 person has no email", answer.json()["detail"])
        self.assertEqual(self.deliver(), ["obi@example.com"])

        message = FakeMessage.objects.get()
        self.assertEqual(message.subject, "Your school has shared a file with you")
        self.assertIn("St Mary's has shared a file with you", message.text)
        self.assertIn("://st-marys.testserver/shared/family/", message.text)
        for private in ("Secret", "Private", "/api/shared/files", "Ada"):
            self.assertNotIn(private, message.text)

        self.send(self.their_teacher, school=self.grace, classes=[self.their_class], by_email=True)
        self.assertEqual(self.deliver(), ["ade@example.com"])
        self.assertIn("://grace.testserver/shared/family/", FakeMessage.objects.latest("id").text)

    def test_nobody_is_emailed_unless_it_was_asked_for(self):
        self.shared(self.teacher, classes=[self.jss2a])
        self.shared(self.their_teacher, school=self.grace, classes=[self.their_class])
        self.assertEqual((self.deliver(), self.email_rows()), ([], []))

    def test_staff_are_emailed_on_their_account_and_sent_to_the_staff_page(self):
        self.shared(self.principal, staff=[self.teacher.pk], by_email=True)
        self.shared(self.their_principal, school=self.grace, staff=[self.their_teacher.pk], by_email=True)
        self.assertEqual(self.deliver(), ["tunde@grace.example.com", "tunde@st-marys.example.com"])
        self.assertTrue(all(m.text.endswith("/shared/") for m in FakeMessage.objects.all()))

    def test_a_job_delivered_twice_sends_once(self):
        self.shared(self.teacher, classes=[self.jss2a], by_email=True)
        self.shared(self.their_teacher, school=self.grace, classes=[self.their_class], by_email=True)
        self.queued *= 2
        self.assertEqual(self.deliver(), ["ade@example.com", "obi@example.com"])

    def test_what_changed_while_it_waited_is_asked_again(self):
        """Withdrawn, opened, or no longer a parent here: the email is not sent."""
        for change in ("withdrawn", "opened", "suspended"):
            with self.subTest(change=change):
                share, (url,) = self.shared(self.teacher, classes=[self.jss2a], by_email=True)
                if change == "withdrawn":
                    self.ask("post", f"sent/{share}/withdraw/", self.teacher, {})
                elif change == "opened":
                    self.open(self.ada_mother, url)
                else:
                    Membership.objects.filter(user=self.ada_mother).update(status=MembershipStatus.SUSPENDED)
                self.assertEqual(self.deliver(), [])
                self.assertEqual(self.email_rows()[-1], EmailState.SKIPPED)
        self.shared(self.their_teacher, school=self.grace, classes=[self.their_class], by_email=True)
        self.assertEqual(self.deliver(), ["ade@example.com"])

    def test_at_night_it_waits_for_seven_and_the_cron_sends_it(self):
        self.at(base.NOON + timedelta(hours=10))  # 22:00 in Lagos
        self.shared(self.teacher, classes=[self.jss2a], by_email=True)
        self.shared(self.their_teacher, school=self.grace, classes=[self.their_class], by_email=True)
        self.assertEqual(self.queued, [])
        call_command("release_held_notices", stdout=base.io.StringIO())
        self.assertEqual(self.queued, [])

        self.at(base.NOON + timedelta(hours=19, minutes=1))  # 07:01 the next day
        out = base.io.StringIO()
        call_command("release_held_notices", stdout=out)
        self.assertIn("Queued 2 held share emails.", out.getvalue())
        self.assertEqual(self.deliver(), ["ade@example.com", "obi@example.com"])

    def test_the_demo_school_sends_nothing(self):
        School.objects.filter(pk=self.stmarys.pk).update(slug="crestfield", sales_demo=True)
        answer = self.send(self.teacher, classes=[self.jss2a], by_email=True)
        self.assertEqual(answer.status_code, 201, answer.content)
        self.assertNotIn("will go out", answer.json()["detail"])
        self.assertEqual(self.remind(answer.json()["id"]).status_code, 409)
        self.assertEqual(self.email_rows(), [])
        self.shared(self.their_teacher, school=self.grace, classes=[self.their_class], by_email=True)
        self.assertEqual(self.deliver(), ["ade@example.com"])

    # -- Remind ---------------------------------------------------------------------------------

    def two_parents_with_email(self):
        base.give_verified_channel(self.bola_father, "eze@example.com", channel_type="email")

    def test_remind_emails_only_those_who_have_not_opened_it(self):
        self.two_parents_with_email()
        share, (url,) = self.shared(self.teacher, classes=[self.jss2a])
        theirs, _ = self.shared(self.their_teacher, school=self.grace, classes=[self.their_class])
        self.open(self.ada_mother, url)

        answer = self.remind(share)

        self.assertEqual((answer.status_code, answer.json()["detail"]), (200, "1 reminder will go out by email."))
        self.assertEqual(self.deliver(), ["eze@example.com"])
        self.assertIn("you have not opened it yet", FakeMessage.objects.get().text)
        self.assertEqual(theirs, share, "the same number at the other school, and nobody there was emailed")

    def test_somebody_who_opens_it_after_the_press_is_not_emailed(self):
        self.two_parents_with_email()
        share, (url,) = self.shared(self.teacher, classes=[self.jss2a])
        self.remind(share)
        self.open(self.bola_father, url)
        self.assertEqual(self.deliver(), ["obi@example.com"])
        self.assertEqual(self.received(self.their_parent, self.grace), [])

    def test_remind_goes_once_a_day_whoever_presses_it(self):
        share, _ = self.shared(self.teacher, classes=[self.jss2a])
        theirs, _ = self.shared(self.their_teacher, school=self.grace, classes=[self.their_class])
        self.assertEqual(self.remind(share).status_code, 200)
        for user in (self.teacher, self.principal):
            again = self.remind(share, user)
            self.assertEqual(again.status_code, 409)
            self.assertIn("once a day", again.json()["detail"])
        self.assertEqual(self.deliver(), ["obi@example.com"])
        # The other school's share with the same number is its own.
        self.assertEqual(self.remind(theirs, self.their_teacher, self.grace).status_code, 200)
        self.assertEqual(self.deliver(), ["ade@example.com"])

        self.at(base.NOON + timedelta(days=1))
        self.assertEqual(self.remind(share).status_code, 200)
        self.assertEqual(self.deliver(), ["obi@example.com"])

    def test_two_presses_at_the_same_moment_are_one_reminder(self):
        """Past the check together, the constraint lets one through."""
        share, _ = self.shared(self.teacher, classes=[self.jss2a])
        self.shared(self.their_teacher, school=self.grace, classes=[self.their_class])
        self.remind(share)
        with base.mock.patch("fileshare.shares.why_not_remind", return_value=""):
            self.assertEqual(self.remind(share, self.principal).status_code, 409)
        with connected_to(self.stmarys):
            self.assertEqual((ShareReminder.objects.count(), ShareEmail.objects.count()), (1, 1))
        with connected_to(self.grace):
            self.assertEqual(ShareReminder.objects.count(), 0)

    def test_one_pressed_at_night_is_the_next_days(self):
        """22:00 and then 08:00 would otherwise both reach people the same morning."""
        share, _ = self.shared(self.teacher, classes=[self.jss2a])
        self.shared(self.their_teacher, school=self.grace, classes=[self.their_class])
        self.at(base.NOON + timedelta(hours=10))
        self.assertEqual(self.remind(share).status_code, 200)
        self.at(base.NOON + timedelta(hours=20))
        self.assertEqual(self.remind(share).status_code, 409)
        self.at(base.NOON + timedelta(days=2))
        self.assertEqual(self.remind(share).status_code, 200)

    def test_when_there_is_nobody_to_remind_it_says_so(self):
        share, (url,) = self.shared(self.principal, classes=[self.jss2b])
        self.shared(self.their_teacher, school=self.grace, classes=[self.their_class])
        self.open(self.chidi_mother, url)
        self.assertEqual(self.remind(share, self.principal).json()["detail"], "Everybody has opened this.")

        no_email, _ = self.shared(self.teacher, classes=[self.jss2a])
        Membership.objects.filter(user=self.ada_mother, role=Role.PARENT).update(status=MembershipStatus.SUSPENDED)
        self.assertIn("nobody to email", self.remind(no_email).json()["detail"])
        with connected_to(self.stmarys):
            self.assertEqual(ShareReminder.objects.count(), 0, "a refusal does not use up the day")

    def test_the_link_is_https_where_it_is_not_development(self):
        for school, page in ((self.stmarys, base.HOST), (self.grace, base.THEIR_HOST)):
            with connected_to(school), self.settings(DEBUG=False):
                self.assertEqual(emails.link_for("parents"), f"https://{page}/shared/family/")
                self.assertEqual(emails.link_for("all_staff"), f"https://{page}/shared/")
