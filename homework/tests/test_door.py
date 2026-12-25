"""A pupil's sign-in at home: what opens it, what ends it, and what a guesser is told."""

from datetime import timedelta

from django.test import override_settings
from django.utils import timezone

from academics.models import Term, TermName
from accounts import throttling
from accounts.models import Membership, MembershipStatus
from cbt import pins, sitting
from homework import door
from homework.home_api import COOKIE, PATH
from homework.models import HomeSignIn, PupilSession
from schools.tests.tenants import connected_to

from . import base

WRONG = "00000000"


class SigningInTests(base.HomeworkSetUp):
    def here(self, *, school=None):
        return self.home_ask("get", "", school=school).status_code

    def test_the_number_and_pin_open_that_pupil_at_that_school_and_nothing_else(self):
        adas = self.slip(self.ada, self.jss2a)
        theirs = self.slip(self.ngozi, self.their_class, school=self.grace)
        for number, pin, school in (
            (self.ada.reference, WRONG, None), (self.bola.reference, adas, None), ("nobody-1", adas, None),
            ("", adas, None), (self.ada.reference, "", None), (self.ada.reference, theirs, None),
            (self.ada.reference, adas, self.grace), (self.ngozi.reference, theirs, None),
        ):
            with self.subTest(number=number, school=school):
                answer = self.knock(number, pin, school=school)
                self.assertEqual((answer.status_code, answer.json()), (401, {"detail": door.NOT_OPENED}))
                self.assertNotIn(COOKIE, answer.cookies)
        self.assertEqual(self.here(), 401)

        answer = self.knock(self.ada.reference.upper(), f"{adas[:4]} {adas[4:]}")
        self.assertEqual(self.ok(answer)["children"], [{"id": self.ada.pk, "name": "Ada Obi", "class_name": "JSS 2A"}])
        cookie = answer.cookies[COOKIE]
        self.assertEqual((cookie["path"], cookie["httponly"], cookie["samesite"], cookie["max-age"]),
                         (PATH, True, "Strict", 30 * 24 * 3600))
        kept, = self.rows(PupilSession)
        self.assertNotIn(cookie.value, (kept.token_digest,), "only a digest of it is kept")
        self.assertEqual(self.here(), 200)
        # The same cookie at Grace names nobody.
        self.assertEqual(self.here(school=self.grace), 401)

    def test_thirty_days_and_what_ends_it_sooner(self):
        self.signed_in(self.ada, self.jss2a)
        self.ok(self.home_ask("get", ""))
        with self.at(timezone.now() + timedelta(days=29)):
            self.assertEqual(self.here(), 200)
        with self.at(timezone.now() + timedelta(days=30, minutes=1)):
            self.assertEqual(self.here(), 401)

        # A new slip, for this pupil alone.
        self.slip(self.bola, self.jss2a)
        self.assertEqual(self.here(), 200)
        self.slip(self.ada, self.jss2a)
        self.assertEqual(self.here(), 401)

        # Signing out, on this phone.
        self.signed_in(self.ada, self.jss2a)
        token = self.client.cookies[COOKIE].value
        self.ok(self.home_ask("post", "sign-out/", None, {}), 204)
        self.client.cookies[COOKIE] = token
        self.assertEqual(self.here(), 401, "the cookie put back by hand opens nothing")

        # Leaving the school.
        self.signed_in(self.ada, self.jss2a)
        Membership.objects.filter(pk=self.ada.pk).update(status=MembershipStatus.ENDED)
        self.assertEqual(self.here(), 401)
        Membership.objects.filter(pk=self.ada.pk).update(status=MembershipStatus.ACTIVE)
        self.assertEqual(self.here(), 200)

        # A new term. Grace's pupil is untouched by any of it.
        self.signed_in(self.ngozi, self.their_class, school=self.grace)
        with connected_to(self.stmarys):
            old = Term.objects.get(is_current=True)
            Term.objects.filter(pk=old.pk).update(is_current=False)
            Term.objects.create(session=old.session, name=TermName.SECOND.value, is_current=True,
                                starts_on=old.ends_on + timedelta(days=1), ends_on=old.ends_on + timedelta(days=90))
        self.assertEqual(self.here(school=self.grace), 200)
        with connected_to(self.stmarys):
            self.assertIsNone(door.pupil_of(self.stmarys, token))

    def test_another_website_cannot_send_work_in_with_the_pupils_cookie(self):
        """The cookie is the credential, so a write is refused without this page's own token."""
        for school, child, group, parent in (
            (None, self.ada, self.jss2a, self.ada_mother), (self.grace, self.ngozi, self.their_class, self.their_parent),
        ):
            with self.subTest(school=school):
                post_id = self.posted(school=school)
                self.signed_in(child, group, school=school)
                cookie = self.client.cookies[COOKIE].value
                self.client = self.client_class(enforce_csrf_checks=True)
                self.client.cookies[COOKIE] = cookie
                self.assertEqual(self.here(school=school), 200, "it is the pupil's own phone")
                self.assertEqual(self.send_in(None, child, post_id, school=school).status_code, 403)
                self.assertEqual(self.photo(school=school).status_code, 403)
                self.assertEqual(self.knock(child.reference, WRONG, school=school).status_code, 403)
                self.assertEqual(self.versions(post_id, child, school), [])
                self.client = self.client_class()

    def test_a_parent_signed_in_is_a_parent_whatever_cookie_the_phone_holds(self):
        self.signed_in(self.bola, self.jss2a)
        self.client.force_login(self.ada_mother)
        home = self.ok(self.home_ask("get", ""))
        self.assertEqual((home["kind"], {c["name"] for c in home["children"]}), ("parent", {"Ada Obi", "Emeka Obi"}))
        self.assertEqual(self.home_ask("get", f"children/{self.bola.pk}/").status_code, 404)


@override_settings(SIT_MAX_FAILURES_PER_ADMISSION_NUMBER=1000, SIT_MAX_FAILURES_PER_ADDRESS=1000)
class GuessingAtOnePupilTests(base.HomeworkSetUp):
    """The limit that counts for the pupil, with the phone's and the network's out of the way."""

    def guess(self, times, at, *, child=None, school=None):
        """Wrong tries, each from a phone and a network of its own."""
        child = child or self.ada
        for n in range(times):
            self.client.cookies.clear()
            with self.at(at):
                answer = self.knock(child.reference, WRONG, school=school, address=f"10.1.{n // 250}.{n % 250}")
            self.assertEqual((answer.status_code, answer.json()), (401, {"detail": door.NOT_OPENED}))

    def opens(self, child, pin, at, *, school=None) -> bool:
        self.client.cookies.clear()
        with self.at(at):
            answer = self.knock(child.reference, pin, school=school, address="10.9.9.9")
        if answer.status_code != 200:
            self.assertEqual((answer.status_code, answer.json()), (401, {"detail": door.NOT_OPENED}))
        return answer.status_code == 200

    def test_five_wrong_pause_that_pupil_for_fifteen_minutes(self):
        now = timezone.now()
        adas, bolas = self.slip(self.ada, self.jss2a), self.slip(self.bola, self.jss2a)
        theirs = self.slip(self.ngozi, self.their_class, school=self.grace)
        self.guess(4, now)
        self.assertTrue(self.opens(self.ada, adas, now), "four is not five")
        self.guess(5, now)
        self.assertFalse(self.opens(self.ada, adas, now + timedelta(minutes=14)))
        self.assertTrue(self.opens(self.bola, bolas, now), "another pupil's is their own")
        self.assertTrue(self.opens(self.ngozi, theirs, now, school=self.grace))
        self.assertTrue(self.opens(self.ada, adas, now + timedelta(minutes=16)))

    def test_twenty_in_a_day_lock_it_until_the_school_prints_a_new_pin(self):
        now = timezone.now()
        adas = self.slip(self.ada, self.jss2a)
        theirs = self.slip(self.ngozi, self.their_class, school=self.grace)
        self.client.logout()
        for round_ in range(4):
            self.guess(5, now + timedelta(minutes=20 * round_))
        later = now + timedelta(days=9)
        self.assertFalse(self.opens(self.ada, adas, later), "no wait ends it")
        self.assertTrue(self.opens(self.ngozi, theirs, later, school=self.grace))
        new = self.slip(self.ada, self.jss2a)
        self.assertTrue(self.opens(self.ada, new, later))
        self.assertFalse(self.opens(self.ada, adas, later))

    def test_twenty_over_more_than_a_day_only_pause_it(self):
        now = timezone.now()
        adas = self.slip(self.ada, self.jss2a)
        self.slip(self.ngozi, self.their_class, school=self.grace)
        for round_ in range(5):
            self.guess(5, now + timedelta(hours=9 * round_))
        self.assertIsNone(self.rows(HomeSignIn)[0].locked_at)
        self.assertTrue(self.opens(self.ada, adas, now + timedelta(hours=37)))

    def test_a_phone_already_signed_in_stays_signed_in(self):
        self.signed_in(self.ada, self.jss2a)
        self.slip(self.ngozi, self.their_class, school=self.grace)
        token = self.client.cookies[COOKIE].value
        for round_ in range(4):
            self.guess(5, timezone.now() + timedelta(minutes=20 * round_))
        self.client.cookies.clear()
        self.client.cookies[COOKIE] = token
        self.assertEqual(self.home_ask("get", "").status_code, 200)

    def test_an_exam_at_school_is_not_affected_by_a_lock_at_home(self):
        """The PIN still proves the pupil for `/sit/`, whose limits have counted nothing."""
        adas = self.slip(self.ada, self.jss2a)
        self.slip(self.ngozi, self.their_class, school=self.grace)
        for round_ in range(4):
            self.guess(5, timezone.now() + timedelta(minutes=20 * round_))
        self.assertIsNotNone(self.rows(HomeSignIn)[0].locked_at)
        with connected_to(self.stmarys):
            term = Term.objects.get(is_current=True)
            self.assertEqual(pins.check(self.stmarys, term, self.ada.reference, adas).pk, self.ada.pk)


@override_settings(SIT_MAX_FAILURES_PER_ADMISSION_NUMBER=3, SIT_MAX_FAILURES_PER_ADDRESS=6)
class GuessingFromOnePlaceTests(base.HomeworkSetUp):
    def test_a_phone_and_a_network_wait_at_home_and_not_at_the_exam_door(self):
        self.slip(self.ada, self.jss2a)
        self.slip(self.ngozi, self.their_class, school=self.grace)
        for _ in range(3):
            self.assertEqual(self.knock("nobody-1", WRONG).status_code, 401)
        waiting = self.knock("nobody-1", WRONG)
        self.assertEqual((waiting.status_code, waiting.json()["detail"]), (429, door.WAIT))
        self.assertIn("Retry-After", waiting)
        for _ in range(3):
            self.client.cookies.clear()
            self.assertEqual(self.knock("nobody-1", WRONG).status_code, 401)
        self.client.cookies.clear()
        self.assertEqual(self.knock("nobody-1", WRONG).status_code, 429, "a fresh phone, the same network")
        # The same network at Grace has its own count, and `/sit/` here has counted nothing.
        self.assertEqual(self.knock("nobody-1", WRONG, school=self.grace).status_code, 401)
        sitting.guarded(self.stmarys, "a" * 32, "10.0.0.1")
        for scope, key in zip((sitting.DEVICE_SCOPE, sitting.ADDRESS_SCOPE), sitting._keys(self.stmarys, "", "10.0.0.1")):
            self.assertIsNone(throttling.blocked_for(scope, key))
