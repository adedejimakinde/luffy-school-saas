"""Where the pages are reached from, and what the principal is told on Home."""

from django.test import override_settings

from files import service
from files.kinds import SUBMISSIONS_POOL
from home import facts
from schools.tests.tenants import connected_to

from . import base

DOOR = '<a href="/assignments/mine/">'


class LinksTests(base.HomeworkSetUp):
    def door(self, path, host):
        self.client.logout()
        return self.client.get(path, HTTP_HOST=host).content.decode()

    def test_the_doors_have_the_link_once_a_teacher_has_posted_and_only_at_that_school(self):
        for path in ("/sign-in/", "/staff-sign-in/"):
            self.assertNotIn(DOOR, self.door(path, base.shares.HOST))
        post_id = self.posted()
        for path in ("/sign-in/", "/staff-sign-in/"):
            self.assertIn(DOOR, self.door(path, base.shares.HOST))
            self.assertNotIn(DOOR, self.door(path, base.shares.THEIR_HOST))
            self.assertNotIn(DOOR, self.door(path, base.shares.PORTAL))
        self.ok(self.staff_ask("post", f"posts/{post_id}/take-down/", self.teacher))
        self.assertNotIn(DOOR, self.door("/sign-in/", base.shares.HOST))

    def test_a_parents_report_cards_page_has_it_when_their_own_childs_arm_does(self):
        def told(parent, school=None):
            self.as_(parent)
            return self.client.get("/api/results/cards/", HTTP_HOST=self.host(school or self.stmarys)).json()["has_assignments"]

        self.posted()
        self.assertTrue(told(self.ada_mother))
        self.assertFalse(told(self.chidi_mother), "another arm's")
        self.assertFalse(told(self.their_parent, self.grace))

    def test_the_frames_name_nobody_and_the_portal_has_neither_page(self):
        self.posted(title="Secret title")
        for path in ("/assignments/", "/assignments/mine/"):
            html = self.door(path, base.shares.HOST)
            self.assertNotIn("Secret title", html)
            self.assertNotIn("Ada", html)
        self.assertEqual(self.client.get("/assignments/mine/", HTTP_HOST=base.shares.PORTAL).status_code, 404)
        self.assertEqual(self.client.get("/api/assignments/home/", HTTP_HOST=base.shares.PORTAL).status_code, 401)

    def test_home_tells_the_principal_alone_from_eighty_percent(self):
        self.photos(self.ada_mother)
        with connected_to(self.stmarys):
            used = service.usage(SUBMISSIONS_POOL)["bytes"]

        def told(user, school=None):
            school = school or self.stmarys
            facts.forget(school)
            self.as_(user)
            with connected_to(school):
                facts.forget(school)
            return "space for pupils" in self.client.get("/home/", HTTP_HOST=self.host(school)).content.decode()

        with override_settings(FILES_SUBMISSIONS_QUOTA_BYTES=int(used / 0.79)):
            self.assertFalse(told(self.principal))
        with override_settings(FILES_SUBMISSIONS_QUOTA_BYTES=int(used / 0.81)):
            self.assertTrue(told(self.principal))
            for user in (self.admin, self.vice, self.teacher):
                self.assertFalse(told(user))
            self.assertFalse(told(self.their_principal, self.grace), "Grace keeps nothing yet")
        with override_settings(FILES_SUBMISSIONS_QUOTA_BYTES=used):
            self.assertTrue(told(self.principal))
