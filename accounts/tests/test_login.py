"""Signing in: where it is served, what it refuses, and what it will not say.

Three things are being pinned here, and they are worth separating because they
fail differently.

**Where.** Sign-in is on the portal host only. That is the decision that makes
one login reach every school a person belongs to, and it is testable directly:
the same request is a 200 on the portal and a 404 on a school's host.

**What it will not say.** A sign-in route is the easiest place in a platform to
build an account-existence oracle, because every reason to refuse is a fact
somebody would like to know. The tests below compare whole responses rather than
status codes — no account, wrong password and deactivated account must be
indistinguishable, and so must a throttled attempt against a real identifier and
one against an invented one.

**The throttle.** Counted, not locked. The tests hold both halves of that: the
window closes, and it opens again on its own without anybody being unlocked.

`SESSION_COOKIE_DOMAIN` is the one part of this that a test client cannot
honestly exercise — Django's client sends every cookie it holds to every host it
is pointed at, so a session arriving at a school host proves the *session* is
good there, not that a browser would have sent it. What the cookie is stamped
with is asserted directly instead, and the deployment rule that it must be
stamped at all is `accounts.checks.session_cookie_spans_every_host()`.
"""

from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from api import CSRF_FAILED

from accounts import throttling
from accounts.models import (
    Membership,
    MembershipStatus,
    Role,
    SignInAttempts,
    SignInScope,
    User,
)
from accounts.services import enroll_student, grant_membership, link_guardian
from accounts.session import NOT_AUTHENTICATED
from accounts.signin import BAD_CREDENTIALS, TOO_MANY_ATTEMPTS
from schools.models import Domain, School
from schools.tests.test_invitations import make_school
from tests.guardians import give_verified_channel

PASSWORD = "correct-horse-battery"
PORTAL = "testserver"
SCHOOL_HOST = "st-marys.testserver"


class SignInSetUp(TestCase):
    def setUp(self):
        portal = School(name="Portal", slug="portal", schema_name="public")
        portal.auto_create_schema = False
        portal.save()
        Domain.objects.create(tenant=portal, domain=PORTAL, is_primary=True)

        self.stmarys = make_school("St Mary's", "st-marys", "st_marys")
        Domain.objects.create(tenant=self.stmarys, domain=SCHOOL_HOST, is_primary=True)

        self.teacher = User.objects.create_user(
            "tayo",
            PASSWORD,
            email="tayo@st-marys.school",
            phone="08031234567",
            full_name="Tayo Teacher",
        )
        grant_membership(self.teacher, self.stmarys, Role.TEACHER)

    def tearDown(self):
        """Back to `public`, for the reason `gradebook/tests/test_api.py` gives.

        `TenantMainMiddleware` leaves the connection on whichever schema the
        host resolved to, and a test process hands that connection to the next
        test — which then cannot create a tenant. Some of the requests below go
        to a school's host, so this suite springs the same trap.
        """
        connection.set_schema_to_public()
        super().tearDown()

    def sign_in(self, identifier="tayo", password=PASSWORD, host=PORTAL, **extra):
        return self.client.post(
            "/api/login/",
            data={"identifier": identifier, "password": password},
            content_type="application/json",
            HTTP_HOST=host,
            **extra,
        )

    def signed_in(self) -> bool:
        return "_auth_user_id" in self.client.session


class WhereSignInLivesTests(SignInSetUp):
    """The portal, for everybody, and each school's own host, for its members."""

    def test_the_portal_serves_it(self):
        self.assertEqual(self.sign_in().status_code, 200)

    def test_a_schools_own_host_signs_in_its_own_member_there_alone(self):
        """The school's own door: that school alone in the answer, and a session
        in the school's own cookie rather than the portal's. The narrower
        meaning is the point now (`accounts/tests/test_school_door.py` has the
        two-school half); the parent with children at two schools still has the
        portal's door, above."""
        response = self.sign_in(host=SCHOOL_HOST)

        self.assertEqual(response.status_code, 200)
        self.assertEqual([s["slug"] for s in response.json()["schools"]], ["st-marys"])
        self.assertIn(settings.SCHOOL_SESSION_COOKIE_NAME, response.cookies)
        self.assertFalse(self.signed_in(), "no portal session is made at a school's door")


class SigningInTests(SignInSetUp):
    def test_any_of_the_three_identifiers_works(self):
        for identifier in ("tayo", "tayo@st-marys.school", "08031234567"):
            with self.subTest(identifier=identifier):
                self.client.logout()
                self.assertEqual(self.sign_in(identifier=identifier).status_code, 200)
                self.assertTrue(self.signed_in())

    def test_an_identifier_is_matched_however_it_is_spelled(self):
        """The stored phone is E.164; a parent types what is on the form."""
        self.assertEqual(self.sign_in(identifier="+234 803 123 4567").status_code, 200)

    def test_the_response_says_where_the_work_is(self):
        """Name and slug are not enough — the client has to send them to a host."""
        body = self.sign_in().json()

        self.assertEqual(body["full_name"], "Tayo Teacher")
        self.assertEqual(
            body["schools"],
            [
                {
                    "slug": "st-marys",
                    "name": "St Mary's",
                    "host": SCHOOL_HOST,
                    # Outside the development single-host demo, by host.
                    "path_only": False,
                    # A teacher marks, reads no absence list and not the
                    # books, reads the timetable, and has no child here.
                    "may_take_a_register": True,
                    "may_see_absences": False,
                    "may_see_fees": False,
                    "may_see_timetable": True,
                    "has_children_here": False,
                    # Not the administrator, so never sent to Start here.
                    "start_here": False,
                }
            ],
        )
        self.assertTrue(body["csrf_token"])

    def test_a_school_with_no_primary_domain_is_still_listed(self):
        """Reported by omission. A setup fault must not cost somebody their login."""
        grace = make_school("Grace Academy", "grace", "grace")
        grant_membership(self.teacher, grace, Role.PARENT)

        hosts = {s["slug"]: s["host"] for s in self.sign_in().json()["schools"]}

        self.assertEqual(hosts, {"st-marys": SCHOOL_HOST, "grace": None})

    def test_signing_in_replaces_the_session_key(self):
        """Django's `login()` cycles the key, so a key fixed beforehand is not kept."""
        self.client.get("/api/invitations/nothing/", HTTP_HOST=PORTAL)
        before = self.client.session.session_key

        self.sign_in()

        self.assertNotEqual(self.client.session.session_key, before)

    @override_settings(SESSION_COOKIE_DOMAIN=".testserver")
    def test_the_session_cookie_is_stamped_for_every_host(self):
        """The mechanism that makes one login reach every school.

        A cookie set with no Domain goes back only to the host that set it, so
        without this the teacher signs in on the portal and arrives at their own
        school as a stranger. Asserted on the cookie itself because a test
        client sends what it holds regardless of domain and so could never
        notice the difference.
        """
        response = self.sign_in()

        self.assertEqual(response.cookies["sessionid"]["domain"], ".testserver")

    def test_the_session_is_good_on_the_schools_host(self):
        """Signed in on the portal, authenticated at the school.

        403 rather than 201 because a teacher may not issue invitations — which
        is the point: authorisation is being applied, so authentication already
        happened. A session that did not travel would be a 401 here.
        """
        self.sign_in()

        response = self.client.post(
            "/api/schools/st-marys/invitations/",
            data={"role": Role.TEACHER.value, "email": "new@st-marys.school"},
            content_type="application/json",
            HTTP_HOST=SCHOOL_HOST,
        )

        self.assertEqual(response.status_code, 403)


class LoginIsCsrfCheckedTests(SignInSetUp):
    """Login CSRF, which runs the opposite way round to the usual attack.

    The attacker does not steal a session — they give the victim one of theirs.
    A teacher whose browser is quietly signed in as somebody else then marks a
    class of thirty into an account the attacker reads at leisure. `SameSite`
    does not help: the forged request needs no cookie of ours to succeed, it
    *sets* one.

    ninja exempts its own views from Django's CSRF middleware and does the check
    inside cookie auth instead — which the one route you use *before* you have a
    cookie does not have. So `/api/login/` checks by hand, and `/api/csrf/`
    exists to make that possible for a client with no template to get a token
    from.

    `enforce_csrf_checks=True` because the default test client sets
    `_dont_enforce_csrf_checks`, under which none of this would be exercised —
    which is exactly why the gap survived being written in the first place.
    """

    def setUp(self):
        super().setUp()
        self.client = Client(enforce_csrf_checks=True)

    def test_a_sign_in_with_no_token_is_refused(self):
        response = self.sign_in()

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], CSRF_FAILED)
        self.assertFalse(self.signed_in())

    def test_a_token_from_the_csrf_route_lets_it_through(self):
        token = self.client.get("/api/csrf/", HTTP_HOST=PORTAL).json()["csrf_token"]

        response = self.sign_in(HTTP_X_CSRFTOKEN=token)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(self.signed_in())

    def test_the_csrf_route_sets_the_cookie_it_hands_out(self):
        """A token with no cookie to compare it against is not a check."""
        response = self.client.get("/api/csrf/", HTTP_HOST=PORTAL)

        self.assertIn("csrftoken", response.cookies)

    def test_a_refused_sign_in_is_not_counted_as_a_guess(self):
        """It never reached the password. Counting it would let anybody spend
        somebody else's window without knowing a single credential."""
        self.sign_in()

        self.assertEqual(SignInAttempts.objects.count(), 0)


class RefusalSaysNothingTests(SignInSetUp):
    """Every way of failing looks the same from outside.

    Compared as whole responses, not as status codes. A body that differed by a
    word would be as good an oracle as a body that differed by a status.
    """

    def _refusal(self, **kwargs):
        response = self.sign_in(**kwargs)
        return response.status_code, response.json()

    def test_wrong_password(self):
        status, body = self._refusal(password="not-the-password")

        self.assertEqual(status, 401)
        self.assertEqual(body["code"], BAD_CREDENTIALS)
        self.assertFalse(body["retryable"])
        self.assertFalse(self.signed_in())

    def test_an_account_that_does_not_exist_is_told_the_same_thing(self):
        self.assertEqual(
            self._refusal(identifier="nobody@nowhere.test"),
            self._refusal(password="not-the-password"),
        )

    def test_a_deactivated_account_is_told_the_same_thing(self):
        """Right password, disabled account — and it must not read as different.

        `IdentifierBackend` already refuses an inactive user; what is pinned
        here is that the refusal is not distinguishable from any other, because
        "this account exists but is disabled" is a fact about somebody else.
        """
        self.teacher.is_active = False
        self.teacher.save(update_fields=["is_active"])

        self.assertEqual(
            self._refusal(),
            self._refusal(identifier="nobody@nowhere.test"),
        )

    def test_nothing_echoes_the_password(self):
        response = self.sign_in(password="not-the-password")

        self.assertNotIn("not-the-password", response.content.decode())


@override_settings(
    SIGN_IN_MAX_FAILURES_PER_IDENTIFIER=3, SIGN_IN_MAX_FAILURES_PER_ADDRESS=100
)
class ThrottleTests(SignInSetUp):
    def fail_times(self, count, **kwargs):
        for _ in range(count):
            self.sign_in(password="not-the-password", **kwargs)

    def test_the_window_closes_after_the_limit(self):
        self.fail_times(3)

        response = self.sign_in(password="not-the-password")

        self.assertEqual(response.status_code, 429)
        body = response.json()
        self.assertEqual(body["code"], TOO_MANY_ATTEMPTS)
        self.assertTrue(body["retryable"])
        self.assertGreater(body["retry_after"], 0)
        self.assertEqual(response["Retry-After"], str(body["retry_after"]))

    def test_the_right_password_is_refused_while_the_window_is_closed(self):
        """The throttle is asked before the credentials, not after.

        Checking afterwards would leave the endpoint fully guessable by anyone
        willing to read past the 429 — and would make the 429 itself report
        whether the guess had been right.
        """
        self.fail_times(3)

        self.assertEqual(self.sign_in().status_code, 429)
        self.assertFalse(self.signed_in())

    def test_being_throttled_says_nothing_about_who_exists(self):
        """A real identifier and an invented one are throttled identically.

        This is the half of the no-oracle rule that a throttle is most likely to
        break: counting only against accounts that turned out to exist would make
        the 429 mean "this one is real".
        """
        self.fail_times(3)
        real = self.sign_in(password="not-the-password")

        self.fail_times(3, identifier="nobody@nowhere.test")
        invented = self.sign_in(
            identifier="nobody@nowhere.test", password="not-the-password"
        )

        self.assertEqual(real.status_code, 429)
        self.assertEqual(invented.status_code, 429)
        self.assertEqual(real.json()["code"], invented.json()["code"])
        self.assertEqual(real.json()["detail"], invented.json()["detail"])

    def test_the_window_reopens_on_its_own(self):
        """Counted, not locked: waiting is the whole of the remedy.

        Nobody is unlocked and no administrator is involved, which is the
        property that makes a semi-public identifier safe to publish.
        """
        self.fail_times(3)
        self.assertEqual(self.sign_in().status_code, 429)

        SignInAttempts.objects.filter(scope=SignInScope.IDENTIFIER).update(
            window_started_at=timezone.now() - timedelta(seconds=901)
        )

        self.assertEqual(self.sign_in().status_code, 200)

    def test_signing_in_forgives_the_earlier_mistakes(self):
        """Two mistypes in the morning must not cost a wait in the afternoon."""
        self.fail_times(2)
        self.assertEqual(self.sign_in().status_code, 200)

        self.client.logout()
        self.fail_times(2)

        self.assertEqual(self.sign_in().status_code, 200)

    def test_signing_in_does_not_forgive_the_address(self):
        """Otherwise an attacker resets the address count with their own account.

        The identifier counter is cleared by a success and the address counter
        is not, and the difference is exactly this: one is the account being
        guessed at, the other is the machine doing the guessing.
        """
        self.fail_times(2, identifier="nobody@nowhere.test")
        before = SignInAttempts.objects.get(scope=SignInScope.ADDRESS).failures

        self.sign_in()

        self.assertEqual(
            SignInAttempts.objects.get(scope=SignInScope.ADDRESS).failures, before
        )

    @override_settings(SIGN_IN_MAX_FAILURES_PER_ADDRESS=4)
    def test_one_machine_is_bounded_across_every_account(self):
        """The credential-stuffing shape the per-identifier limit cannot see.

        Four different identifiers, one failure each: no identifier is near its
        own limit and the address is at the end of its own.
        """
        for n in range(4):
            self.sign_in(password="wrong", identifier=f"person{n}@nowhere.test")

        self.assertEqual(self.sign_in().status_code, 429)

    @override_settings(SIGN_IN_MAX_FAILURES_PER_ADDRESS=2)
    def test_another_machine_is_unaffected(self):
        """A school behind one NAT address must not lock out the school next door."""
        self.fail_times(2, identifier="nobody@nowhere.test", REMOTE_ADDR="10.0.0.9")

        self.assertEqual(self.sign_in(REMOTE_ADDR="10.0.0.10").status_code, 200)

    def test_the_identifier_is_not_stored_in_the_clear(self):
        """Whatever was typed may not be an identifier at all.

        People put their password in the identifier box. A throttle table that
        kept those verbatim would be a credential store that nobody decided to
        build.
        """
        self.fail_times(1, identifier="hunter2-is-my-password")

        keys = SignInAttempts.objects.filter(
            scope=SignInScope.IDENTIFIER
        ).values_list("key", flat=True)

        self.assertNotIn("hunter2-is-my-password", keys)
        self.assertEqual({len(key) for key in keys}, {64})


class CountersCollideOnlyOnTheirOwnConstraintTests(TestCase):
    """`_locked_counter()` retries a collision and re-raises everything else.

    The retry is reached only when two requests create one key's row at the same
    instant, which a threaded test can arrange but not guarantee. What the
    recognition rests on — the name of the constraint Postgres refused the row
    with — is deterministic, so it is asked directly. Same reasoning as
    `gradebook.services._is_the_first_mark_colliding()`: an `IntegrityError`
    says a rule fired, not which, and treating them alike sends a caller round a
    retry loop that cannot terminate.
    """

    def _integrity_error_from(self, build):
        try:
            with transaction.atomic():
                build()
        except IntegrityError as exc:
            return exc
        self.fail("the constraint did not fire")

    def test_two_rows_for_one_key_is_the_collision(self):
        SignInAttempts.objects.create(scope=SignInScope.IDENTIFIER, key="k")

        exc = self._integrity_error_from(
            lambda: SignInAttempts.objects.create(scope=SignInScope.IDENTIFIER, key="k")
        )

        self.assertTrue(throttling._is_the_counter_colliding(exc))

    def test_any_other_refusal_is_not(self):
        """A negative count is a different rule, and must be raised, not retried."""
        exc = self._integrity_error_from(
            lambda: SignInAttempts.objects.create(
                scope=SignInScope.IDENTIFIER, key="other", failures=-1
            )
        )

        self.assertFalse(throttling._is_the_counter_colliding(exc))


class SigningOutTests(SignInSetUp):
    def test_signing_out_ends_the_session(self):
        self.sign_in()

        response = self.client.post("/api/logout/", HTTP_HOST=PORTAL)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.signed_in())

    def test_a_session_that_already_went_gets_the_ordinary_answer(self):
        """"Sign me out" when there is nothing to end is not a special case."""
        response = self.client.post("/api/logout/", HTTP_HOST=PORTAL)

        self.assertEqual(response.status_code, 401)

    def test_signing_out_on_a_schools_host_works_too(self):
        """Sign-in is portal-only; sign-out is wherever the person happens to be."""
        self.sign_in()

        response = self.client.post("/api/logout/", HTTP_HOST=SCHOOL_HOST)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.signed_in())

    def test_the_next_request_is_told_it_is_not_signed_in(self):
        """`not_authenticated`, and deliberately not `session_expired`.

        The two 401s are told apart by whether a session cookie was presented,
        and `logout()` deletes the cookie as well as the session — so after a
        sign-out there is nothing to present, which is the honest answer. A
        *lapse* leaves the cookie in the browser, and that is the case
        `session_expired` exists for: work in the form that is still good.
        Telling somebody who chose to sign out that their session "has ended
        and can be resent" would invite a client to replay what they had just
        deliberately abandoned.
        """
        self.sign_in()
        self.client.post("/api/logout/", HTTP_HOST=PORTAL)

        response = self.client.post(
            "/api/schools/st-marys/invitations/",
            data={"role": Role.TEACHER.value, "email": "new@st-marys.school"},
            content_type="application/json",
            HTTP_HOST=SCHOOL_HOST,
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], NOT_AUTHENTICATED)
        self.assertFalse(response.json()["retryable"])


class WhatEachSchoolOffersThisLoginTests(SignInSetUp):
    """The two booleans the staff landing draws its links from.

    **Two schools in every test here, and that is the point rather than
    thoroughness.** The thing most likely to be got wrong about a per-school
    answer is that it is not per-school — a boolean computed once for the login
    and repeated on every row would pass every single-tenant test written for
    it. So the shape throughout is one person, two schools, two different
    answers.

    Each boolean is the **same question the surface behind the link asks**:
    `may_take_a_register` is `attendance.services.can_mark_attendance()`, and
    `has_children_here` is `card_api._children_of()`'s predicate. Neither is a
    role, because in both cases the role is the near-enough thing —
    `api._schools_of()` sets out which way each one is wrong.
    """

    def setUp(self):
        super().setUp()
        self.grace = make_school("Grace Academy", "grace", "grace")
        Domain.objects.create(
            tenant=self.grace, domain="grace.testserver", is_primary=True
        )

    def rows(self, identifier="tayo"):
        return {s["slug"]: s for s in self.sign_in(identifier=identifier).json()["schools"]}

    # -- may_take_a_register -------------------------------------------------

    def test_one_login_gets_a_different_answer_at_each_school(self):
        """A teacher at St Mary's and a bursar at Grace. **The test a
        single-tenant fixture cannot fail**: a boolean computed for the person
        rather than for the school passes everything else in this class."""
        grant_membership(self.teacher, self.grace, Role.BURSAR)

        rows = self.rows()

        self.assertTrue(rows["st-marys"]["may_take_a_register"])
        self.assertFalse(
            rows["grace"]["may_take_a_register"],
            "a bursar was offered a register — the answer is not per-school",
        )

    def test_a_bursar_who_also_teaches_is_one_row_and_may_mark(self):
        """Multiple `Membership` rows per (user, school) are expected and
        correct, and the landing answers 'where can I go', not 'what am I
        called'. So the capability is the union and the school appears once."""
        grant_membership(self.teacher, self.stmarys, Role.BURSAR)

        listed = self.sign_in().json()["schools"]

        self.assertEqual(
            [s["slug"] for s in listed],
            ["st-marys"],
            "two memberships at one school became two rows on the landing",
        )
        self.assertTrue(listed[0]["may_take_a_register"])

    def test_a_vice_principal_academic_does_not_mark(self):
        """Staff, and not a marker. `MARKING_ROLES` is teacher, principal and
        admin — a vp_academic checks results and a bursar keeps the books."""
        vp = User.objects.create_user("vera", PASSWORD, full_name="Vera VP")
        grant_membership(vp, self.grace, Role.VICE_PRINCIPAL_ACADEMIC)

        rows = self.rows(identifier="vera")

        self.assertFalse(rows["grace"]["may_take_a_register"])

    def test_a_suspended_teacher_has_no_school_to_be_asked_about(self):
        """`user.schools()` is ACCESS_STATUSES, so the row is absent rather
        than present-and-false. The booleans are scoped the same way, which is
        what keeps the two from disagreeing."""
        membership = grant_membership(self.teacher, self.grace, Role.TEACHER)
        Membership.objects.filter(pk=membership.pk).update(
            status=MembershipStatus.SUSPENDED
        )

        rows = self.rows()

        self.assertNotIn("grace", rows)
        self.assertIn("st-marys", rows)

    # -- may_see_absences ----------------------------------------------------

    def test_the_absence_list_is_offered_per_school_and_to_its_readers_only(self):
        """A vice principal (academic) at Grace and a teacher at St Mary's:
        one login, two answers. The teacher's half is the one that matters — a
        link there would open onto the list's flat 404."""
        grant_membership(self.teacher, self.grace, Role.VICE_PRINCIPAL_ACADEMIC)

        rows = self.rows()

        self.assertTrue(rows["grace"]["may_see_absences"])
        self.assertFalse(
            rows["st-marys"]["may_see_absences"],
            "a teacher was offered the absence list — the answer is not per-school",
        )

    # -- may_see_fees --------------------------------------------------------

    def test_the_books_are_offered_per_school_and_to_their_readers_only(self):
        """A bursar at Grace and a teacher at St Mary's: one login, two
        answers. The teacher's half is the one that matters — a link there
        would open onto the books' flat 404."""
        grant_membership(self.teacher, self.grace, Role.BURSAR)

        rows = self.rows()

        self.assertTrue(rows["grace"]["may_see_fees"])
        self.assertFalse(
            rows["st-marys"]["may_see_fees"],
            "a teacher was offered the books — the answer is not per-school",
        )

    # -- may_see_timetable ---------------------------------------------------

    def test_the_timetable_is_offered_per_school_and_to_its_readers_only(self):
        """A teacher at St Mary's and a student's login at Grace: one login, two
        answers. The student's half is the one that matters: a link there
        would open onto the timetable's flat 404."""
        enroll_student(self.teacher, self.grace)

        rows = self.rows()

        self.assertTrue(rows["st-marys"]["may_see_timetable"])
        self.assertFalse(
            rows["grace"]["may_see_timetable"],
            "a student's login was offered the timetable: the answer is not per-school",
        )

    def test_a_bursar_is_offered_the_timetable_like_the_rest_of_the_staff(self):
        grant_membership(self.teacher, self.grace, Role.BURSAR)

        self.assertTrue(self.rows()["grace"]["may_see_timetable"])

    # -- has_children_here ---------------------------------------------------

    def test_a_staff_parent_is_told_which_school_her_child_is_at(self):
        """The case the whole field exists for, and it is two schools again:
        she teaches at both and guards a child at one."""
        grant_membership(self.teacher, self.grace, Role.TEACHER)
        child = enroll_student(
            User.objects.create_user("bola", PASSWORD, full_name="Bola Eze"),
            self.grace,
        )
        link_guardian(self.teacher, child)
        give_verified_channel(self.teacher, "08030000009")

        rows = self.rows()

        self.assertTrue(rows["grace"]["has_children_here"])
        self.assertFalse(
            rows["st-marys"]["has_children_here"],
            "a guardianship at one school answered for the other",
        )

    def test_a_parent_role_with_no_guardianship_stands_for_nobody(self):
        """**The near-enough control.** A PARENT membership is not the
        question. `_children_of()` is `role=STUDENT` and (`user=actor` or
        `guardianships__guardian=actor`), so this login would land on "No
        children on this account" — and a link keyed on the role would have
        sent her there."""
        grant_membership(self.teacher, self.grace, Role.PARENT)

        rows = self.rows()

        self.assertFalse(
            rows["grace"]["has_children_here"],
            "a PARENT membership with no Guardianship behind it was read as a child",
        )

    def test_a_student_reaches_their_own_card(self):
        """The other half of `_children_of()`: `user=actor`. A student signing
        in at the password door is served their own card, so the boolean has to
        answer for them too."""
        child_user = User.objects.create_user("ada", PASSWORD, full_name="Ada Obi")
        enroll_student(child_user, self.grace)

        rows = self.rows(identifier="ada")

        self.assertTrue(rows["grace"]["has_children_here"])
        self.assertFalse(rows["grace"]["may_take_a_register"])
