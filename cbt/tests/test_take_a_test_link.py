"""The "Take a test" link: `/sit/`, on a school's own address, when it has used CBT this term.

Two schools on their own hosts (`cbt.tests.test_banks_and_tests`): St Mary's has an approved
test, Grace has none. The link is one plain anchor to `/sit/`, on the school's website (both
of its Sign in lists) and on its staff and parent sign-in pages, and on none of these at the
school with no test, nor on the portal's doors. `cbt.door_link` holds the rule: an approved or
closed test of the current term, or of any term while none is current.
"""

import re

from django.core.cache import caches
from django.db import connection

from academics.models import Term
from cbt import door_link
from cbt.tests import test_banks_and_tests
from results.tests.fixtures import HOST, PORTAL, THEIR_HOST
from schools.tests.tenants import connected_to
from schoolsite import services
from schoolsite.models import Page

LINK = '<a href="/sit/">Take a test</a>'
BIG_LINK = '<a class="button" href="/sit/">Take a test</a>'


class TakeATestSetUp(test_banks_and_tests.BanksSetUp):
    def setUp(self):
        super().setUp()
        caches["sites"].clear()
        self.test_id = self.published()
        for school, who in ((self.stmarys, self.head.user), (self.grace, self.their_head.user)):
            with connected_to(school):
                services.add_section_as(
                    who, school, "home", version=Page.objects.get(key="home").version, kind="hero",
                    data={"heading": f"Welcome to {school.name}", "buttons": []},
                )
                services.publish_as(who, school)

    def page(self, host, path="/"):
        response = self.client.get(path, HTTP_HOST=host)
        connection.set_schema_to_public()
        self.assertEqual(response.status_code, 200, path)
        return response.content.decode()


class TheLinkIsOnlyAtASchoolThatUsesCbtTests(TakeATestSetUp):
    def test_the_website_has_it_in_both_sign_in_lists_at_the_school_with_a_test(self):
        html = self.page(HOST)
        self.assertEqual(html.count(LINK), 1, "the bar's Sign in list")
        self.assertEqual(html.count(BIG_LINK), 1, "the phone menu's Sign in list")
        self.assertIn('href="/staff-sign-in/">Staff</a></li>\n          <li><a href="/sit/">', html)

    def test_the_website_has_none_at_the_school_without_one(self):
        self.assertNotIn("Take a test", self.page(THEIR_HOST))
        self.assertNotIn("/sit/", self.page(THEIR_HOST))

    def test_the_link_is_the_schools_own_path_never_a_portal_address(self):
        html = self.page(HOST)
        for href in re.findall(r'href="([^"]*)">Take a test', html):
            self.assertEqual(href, "/sit/")
        self.assertEqual(door_link.PATH, "/sit/")

    def test_the_sign_in_doors_have_it_at_the_school_with_a_test(self):
        for path in ("/sign-in/", "/staff-sign-in/"):
            with self.subTest(path=path):
                html = self.page(HOST, path)
                self.assertEqual(html.count(LINK), 1)

    def test_the_sign_in_doors_have_none_at_the_school_without_one(self):
        for path in ("/sign-in/", "/staff-sign-in/"):
            with self.subTest(path=path):
                self.assertNotIn("Take a test", self.page(THEIR_HOST, path))

    def test_the_portals_doors_never_have_it(self):
        for path in ("/sign-in/", "/staff-sign-in/"):
            with self.subTest(path=path):
                self.assertNotIn("Take a test", self.page(PORTAL, path))


class WhatCountsAsCbtOnTests(TakeATestSetUp):
    def on(self, school=None):
        with connected_to(school or self.stmarys):
            return door_link.cbt_is_on()

    def test_an_approved_test_of_this_term_counts_and_a_school_with_none_does_not(self):
        self.assertTrue(self.on())
        self.assertFalse(self.on(self.grace))

    def test_a_draft_or_a_test_waiting_for_approval_does_not(self):
        who, kept = self.grace_teacher, {"host": THEIR_HOST, "subject_id": self.grace_maths_id}
        self.fill(who, **kept)
        test_id = self.set_test(who, classes=[self.grace_group_id], **kept)
        self.assertFalse(self.on(self.grace), "a draft")
        self.assertEqual(self.post(who, f"tests/{test_id}/submit/", host=THEIR_HOST).status_code, 200)
        self.assertFalse(self.on(self.grace), "waiting for approval")
        self.assertNotIn("Take a test", self.page(THEIR_HOST, "/staff-sign-in/"))
        self.assertEqual(self.post(self.their_head, f"tests/{test_id}/approve/", host=THEIR_HOST).status_code, 200)
        self.assertTrue(self.on(self.grace), "approved")

    def test_a_closed_test_of_this_term_counts(self):
        self.assertEqual(self.post(self.head, f"tests/{self.test_id}/close/").status_code, 200)
        self.assertTrue(self.on())
        self.assertIn(LINK, self.page(HOST, "/staff-sign-in/"))

    def test_a_test_of_an_earlier_term_stops_counting_when_the_next_term_is_current(self):
        with connected_to(self.stmarys):
            old = Term.objects.get(is_current=True)
            Term.objects.filter(pk=old.pk).update(is_current=False)
            Term.objects.create(
                session="2099/2100", name="first", starts_on=old.ends_on.replace(year=old.ends_on.year + 70),
                ends_on=old.ends_on.replace(year=old.ends_on.year + 71), is_current=True,
            )
        self.assertFalse(self.on())
        self.assertNotIn("Take a test", self.page(HOST, "/staff-sign-in/"))

    def test_with_no_current_term_any_approved_test_counts(self):
        with connected_to(self.stmarys):
            Term.objects.update(is_current=False)
        self.assertTrue(self.on())
        with connected_to(self.grace):
            Term.objects.update(is_current=False)
        self.assertFalse(self.on(self.grace))
