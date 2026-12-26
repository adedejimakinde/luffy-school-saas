"""The sidebar and the tab bar: a link only where its page will answer.

`menu.py` builds both from the roles of whoever is signed in. What is held
here is the one sentence that matters to the person using it: **no link in the
menu leads to "This page is not yours", and no page this login may open is
missing from it.** Both halves are asked of the real routes each page fetches
first, as the login in question, so the menu cannot pass while disagreeing
with a gate.

Two schools, and one person who is a teacher at the first and the principal at
the second: a menu keyed on the login rather than on the login *at this
school* would show her the principal's links on the teacher's school, and only
a fixture with both schools can see that.
"""

import re

from django.test import SimpleTestCase

import menu
from accounts.models import Role, User
from accounts.services import grant_membership
from results.tests.fixtures import HOST, PASSWORD, PORTAL, THEIR_HOST, ChainSetUp

#: The first thing each page asks the API, which is where its refusal comes
#: from. A page is "open to you" exactly when this answers 200.
FIRST_FETCH = {
    # Drawn on the server: the page is its own first fetch.
    "home": "/home/",
    "register": "/api/attendance/where/",
    "marking": "/api/gradebook/where/",
    "comments": "/api/results/comments/classes/",
    "timetable": "/api/timetable/",
    "my-timetable": "/api/timetable/mine/",
    "results": "/api/results/chain/",
    "broadsheet": "/api/results/broadsheets/",
    "absences": "/api/attendance/absences/",
    "fees": "/api/fees/classes/",
    "bank": "/api/fees/bank/",
    "money": "/api/money/overview/",
    "transport": "/api/transport/",
    # A bus's attendant, by naming alone; the office reaches the same page from Transport.
    "transport-bus": "/api/transport/bus/",
    # Whose it is besides the administrator's is each school's setting (`payroll.tests.test_access`).
    "payroll": "/api/payroll/overview/",
    "setup": "/api/academics/setup/",
    "promotion": "/api/academics/promotion/",
    "roll": "/api/enrolment/roll/",
    "staff": "/api/schools/{slug}/invitations/",
    "notices-settings": "/api/notices/settings/",
    "teaching": "/api/teaching/",
    "subject-teachers": "/api/subject-teachers/",
    "exam-slips": "/api/cbt/slips/",
    "id-cards": "/api/id-cards/",
    "applicants": "/api/applicants/",
    "assignments": "/api/assignments/",
    "shared": "/api/shared/",
    "tests": "/api/cbt/tests/",
    "website": "/api/website/",
    "national-ca": "/api/results/national-ca/",
    "results-settings": "/api/results/settings/",
    # The tests this login is named invigilator of (`cbt.live_api.my_invigilations`).
    "invigilate": "/api/cbt/live/",
}

TEACHER = {
    "home", "register", "marking", "comments", "timetable", "my-timetable", "tests", "results", "broadsheet",
    "shared", "assignments",
}
PRINCIPAL = {
    "home", "register", "marking", "comments", "timetable", "tests",
    "results", "broadsheet", "absences", "fees", "bank", "money", "setup", "teaching", "subject-teachers", "exam-slips",
    "id-cards", "applicants", "promotion", "roll", "notices-settings", "website", "national-ca",
    "results-settings", "shared", "assignments",
}

_SIDEBAR = re.compile(r'<nav id="sidebar".*?</nav>', re.S)
_TABBAR = re.compile(r'<nav class="tabbar".*?</nav>', re.S)
_HREF = re.compile(r'<a href="([^"]+)"')
_KEY_OF = {link.href: link.key for link in menu.LINKS}


class TheRulesTests(SimpleTestCase):
    def keys(self, roles, current="home"):
        return {link.key for link in menu.menu_for(roles, current).links}

    def test_every_page_has_a_first_fetch_to_be_checked_against(self):
        self.assertEqual(set(FIRST_FETCH), set(menu.BY_KEY))

    def test_a_teacher_sees_teacher_pages_and_nothing_else(self):
        self.assertEqual(self.keys({Role.TEACHER.value}), TEACHER)

    def test_two_roles_see_both_sets(self):
        both = self.keys({Role.TEACHER.value, Role.BURSAR.value})

        # The roles alone; `menu._menu()` hides Transport while the school has it off.
        self.assertEqual(both, TEACHER | {"fees", "bank", "money", "transport"})

    def test_signed_out_or_on_the_portal_is_no_menu_at_all(self):
        empty = menu.menu_for(frozenset(), "home")

        self.assertEqual((empty.links, empty.tabs, empty.home), ((), (), None))

    def test_a_parent_or_a_student_has_no_staff_menu(self):
        for role in (Role.PARENT, Role.STUDENT):
            with self.subTest(role=role):
                self.assertEqual(self.keys({role.value}), set())

    def test_each_roles_tabs_are_among_its_own_links(self):
        for role, tabs in menu.TABS.items():
            with self.subTest(role=role):
                self.assertIn(len(tabs), (3, 4))
                self.assertLessEqual(set(tabs), self.keys({role}))

    def test_the_page_you_are_on_is_always_a_tab(self):
        """A principal on the register (hers too) keeps it on the tab bar."""
        tabs = [link.key for link in menu.menu_for({Role.PRINCIPAL.value}, "register").tabs]

        self.assertEqual(tabs, ["home", "results", "fees", "register"])

    def test_a_page_you_cannot_open_is_never_swapped_in(self):
        tabs = [link.key for link in menu.menu_for({Role.TEACHER.value}, "fees").tabs]

        self.assertNotIn("fees", tabs)

    def test_a_bursar_has_four_tabs_and_the_timetable_and_shared_files_in_the_sidebar_besides(self):
        bursar = menu.menu_for({Role.BURSAR.value}, "fees")

        self.assertEqual([link.key for link in bursar.tabs], ["home", "fees", "money", "bank"])
        self.assertEqual([link.key for link in bursar.links], ["home", "timetable", "shared", "fees", "bank", "money", "transport"])
        self.assertEqual(bursar.home, "/home/")

    def test_the_principal_and_the_bursar_have_fees_on_the_tab_bar(self):
        for role in (Role.PRINCIPAL, Role.BURSAR):
            with self.subTest(role=role):
                tabs = [link.key for link in menu.menu_for({role.value}, "home").tabs]
                self.assertIn("fees", tabs)
                self.assertNotIn("broadsheet", tabs)

    def test_every_staff_role_lands_on_home(self):
        for role in (Role.ADMIN, Role.PRINCIPAL, Role.VICE_PRINCIPAL_ACADEMIC, Role.TEACHER, Role.BURSAR):
            with self.subTest(role=role):
                self.assertEqual(menu.menu_for({role.value}, "home").home, "/home/")

    def test_a_link_held_by_permission_is_shown_only_to_who_holds_it(self):
        """An exam officer's exam slips page: `also`, from `cbt.access.menu_keys()`."""
        self.assertNotIn("exam-slips", self.keys({Role.TEACHER.value}))
        named = {link.key for link in menu.menu_for({Role.TEACHER.value}, "home", frozenset({"exam-slips"})).links}
        self.assertEqual(named, TEACHER | {"exam-slips"})

    def test_the_principal_leads_when_one_person_holds_both(self):
        tabs = [link.key for link in menu.menu_for({Role.TEACHER.value, Role.PRINCIPAL.value}, "home").tabs]

        self.assertEqual(tabs, list(menu.TABS[Role.PRINCIPAL.value]))


class EveryLinkOpensTests(ChainSetUp):
    """The menu against the real gates, as each login, at each school."""

    def setUp(self):
        super().setUp()
        self.admin = grant_membership(
            User.objects.create_user("ade", PASSWORD, full_name="Ade Admin"), self.stmarys, Role.ADMIN
        )
        # A teacher at St Mary's who is the principal at Grace.
        tunde = User.objects.create_user("tunde-staff", PASSWORD, full_name="Tunde Oke")
        self.two_schools_teacher = grant_membership(tunde, self.stmarys, Role.TEACHER)
        self.two_schools_principal = grant_membership(tunde, self.grace, Role.PRINCIPAL)
        # A vice principal at St Mary's who also teaches there.
        self.both_here = grant_membership(self.vp.user, self.stmarys, Role.TEACHER)

    def shown(self, member, host=HOST):
        """The keys the sidebar and the tab bar link to, from a real page."""
        self.client.force_login(member.user)
        page = self.client.get("/results/", HTTP_HOST=host).content.decode()
        # Help and next steps is every member of staff's, beside the role's
        # links rather than one of them (`onboarding.tests` holds it opening).
        sidebar = {_KEY_OF[h] for h in _HREF.findall(_SIDEBAR.search(page).group(0)) if h != "/help/"}
        tabbar = _TABBAR.search(page)
        tabs = {_KEY_OF[h] for h in _HREF.findall(tabbar.group(0))} if tabbar else set()
        return sidebar, tabs

    def opens(self, member, key, host, slug):
        self.client.force_login(member.user)
        return self.client.get(FIRST_FETCH[key].format(slug=slug), HTTP_HOST=host).status_code == 200

    def assert_menu_is_exactly_what_opens(self, member, host=HOST, slug="st-marys"):
        sidebar, tabs = self.shown(member, host)
        self.assertLessEqual(tabs, sidebar, "a tab that is not in the sidebar")
        for key in menu.BY_KEY:
            with self.subTest(member=member.user.username, host=host, page=key):
                opens = self.opens(member, key, host, slug)
                if key == "transport-bus" and "transport" in sidebar:
                    continue  # One item either way: the office opens a bus from Transport.
                if key in sidebar:
                    self.assertTrue(opens, f"the menu links {key}, and it refuses this login")
                else:
                    self.assertFalse(opens, f"{key} opens for this login and the menu hides it")
        return sidebar

    def test_the_control_a_principal_really_has_a_full_menu(self):
        """Every exclusion below would pass against a menu that showed
        nothing to anybody."""
        self.assertEqual(self.assert_menu_is_exactly_what_opens(self.head), PRINCIPAL)

    def test_a_teacher_at_one_school_and_principal_at_another(self):
        here = self.assert_menu_is_exactly_what_opens(self.two_schools_teacher)
        there = self.assert_menu_is_exactly_what_opens(
            self.two_schools_principal, host=THEIR_HOST, slug="grace"
        )

        self.assertEqual(here, TEACHER, "St Mary's showed her more than a teacher's pages")
        self.assertEqual(there, PRINCIPAL, "Grace showed her less than a principal's pages")

    def test_two_roles_at_one_school_see_both_sets(self):
        both = self.assert_menu_is_exactly_what_opens(self.both_here)

        self.assertLessEqual(TEACHER, both)
        self.assertIn("home", both, "the vice principal's own home is missing")

    def test_every_other_role_too(self):
        for member in (self.teacher, self.vp, self.bursar, self.admin):
            self.assert_menu_is_exactly_what_opens(member)

    def test_transport_is_one_item_for_the_office_and_for_a_bus_attendant_while_it_is_on(self):
        """On at one school and off at the other, and one person at both."""
        from schools.models import School
        from schools.tests.tenants import connected_to
        from transport.models import Bus

        School.objects.filter(pk=self.stmarys.pk).update(transport_on=True)
        for school, member in ((self.stmarys, self.two_schools_teacher), (self.grace, self.two_schools_principal)):
            with connected_to(school):
                Bus.objects.create(name="Bus 1", plate_number="ABC 123 XY", seats=18, attendant_membership_id=member.pk)
        self.assertEqual(self.assert_menu_is_exactly_what_opens(self.two_schools_teacher), TEACHER | {"transport-bus"})
        self.assertEqual(self.assert_menu_is_exactly_what_opens(self.teacher), TEACHER)
        self.assertEqual(self.assert_menu_is_exactly_what_opens(self.head), PRINCIPAL | {"transport"})
        for member in (self.bursar, self.admin):
            shown = self.assert_menu_is_exactly_what_opens(member)
            self.assertIn("transport", shown)
            self.assertNotIn("transport-bus", shown)
        self.assertNotIn("transport", self.assert_menu_is_exactly_what_opens(self.vp))
        there = self.assert_menu_is_exactly_what_opens(self.two_schools_principal, host=THEIR_HOST, slug="grace")
        self.assertEqual(there, PRINCIPAL, "off at Grace")

    def test_an_exam_officer_gets_exam_slips_and_loses_it_when_it_ends(self):
        """A permission, not a role: the principal's naming is what the menu reads, here
        and not at the other school."""
        from cbt import officers
        from schools.tests.tenants import connected_to

        with connected_to(self.stmarys):
            officers.name_as(self.head.user, self.stmarys, self.two_schools_teacher.pk)
            officers.name_as(self.head.user, self.stmarys, self.vp.pk)
        here = self.assert_menu_is_exactly_what_opens(self.two_schools_teacher)
        self.assertEqual(here, TEACHER | {"exam-slips"})
        self.assertIn("exam-slips", self.assert_menu_is_exactly_what_opens(self.vp))
        there = self.assert_menu_is_exactly_what_opens(self.two_schools_principal, host=THEIR_HOST, slug="grace")
        self.assertEqual(there, PRINCIPAL)

        with connected_to(self.stmarys):
            officers.end_as(self.head.user, self.stmarys, self.two_schools_teacher.pk)
        self.assertEqual(self.assert_menu_is_exactly_what_opens(self.two_schools_teacher), TEACHER)

    def test_a_bursar_gets_four_tabs(self):
        sidebar, tabs = self.shown(self.bursar)

        self.assertEqual(
            (sidebar, tabs), ({"home", "timetable", "shared", "fees", "bank", "money"}, {"home", "fees", "money", "bank"})
        )

    def test_signed_out_there_is_no_menu(self):
        self.client.logout()
        page = self.client.get("/results/", HTTP_HOST=HOST).content.decode()

        self.assertEqual(_HREF.findall(_SIDEBAR.search(page).group(0)), [])
        self.assertIsNone(_TABBAR.search(page))
        self.assertNotIn("has-tabbar", page)

    def test_on_the_portal_there_is_no_menu(self):
        self.client.force_login(self.head.user)
        page = self.client.get("/results/", HTTP_HOST=PORTAL).content.decode()

        self.assertEqual(_HREF.findall(_SIDEBAR.search(page).group(0)), [])


class SignOutTests(ChainSetUp):
    """Sign out, in the menu, for every signed-in login: a staff-room computer
    is shared, and nobody could sign out once the page bodies lost the button."""

    def setUp(self):
        super().setUp()
        self.admin = grant_membership(
            User.objects.create_user("ade", PASSWORD, full_name="Ade Admin"), self.stmarys, Role.ADMIN
        )

    def page(self, client, path="/results/", host=HOST):
        return client.get(path, HTTP_HOST=host).content.decode()

    def test_every_role_is_offered_it_in_the_menu(self):
        for member in (self.head, self.vp, self.teacher, self.bursar, self.admin, self.children["ada"]):
            with self.subTest(role=member.role):
                self.client.force_login(member.user)
                page = self.page(self.client)
                sidebar = _SIDEBAR.search(page).group(0)
                self.assertIn('<form id="sign-out" class="nav nav-end" method="post" action="/sign-out/">', sidebar)
                # The account menu's Sign out submits that same form.
                self.assertIn('<button type="submit" form="sign-out" class="signout">', page)
                self.assertIn('name="csrfmiddlewaretoken"', sidebar)
                self.assertIn(">Sign out</button>", sidebar)

    def test_nobody_signed_in_is_offered_it(self):
        self.client.logout()

        self.assertNotIn("/sign-out/", self.page(self.client))

    def csrf_client(self, member):
        from django.test import Client

        client = Client(enforce_csrf_checks=True)
        client.force_login(member.user)
        token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', self.page(client)).group(1)
        return client, token

    def signed_in(self, client):
        return client.get("/api/home/", HTTP_HOST=HOST).status_code != 401

    def test_it_signs_out_and_lands_on_the_staff_door(self):
        client, token = self.csrf_client(self.head)
        self.assertTrue(self.signed_in(client), "the control: signed in before")

        response = client.post(
            "/sign-out/", {"csrfmiddlewaretoken": token, "next": "/results/"}, HTTP_HOST=HOST
        )

        self.assertEqual(response.status_code, 302)
        # This school's own door, on this host: not `app.<domain>`.
        self.assertEqual(response["Location"], "/staff-sign-in/")
        self.assertFalse(self.signed_in(client))

    def test_without_the_token_nobody_is_signed_out(self):
        """Another origin must not be able to end a teacher's session."""
        client, _ = self.csrf_client(self.head)

        response = client.post("/sign-out/", {}, HTTP_HOST=HOST)

        self.assertEqual(response.status_code, 403)
        self.assertTrue(self.signed_in(client))

    def test_a_link_or_a_prefetch_cannot_sign_anybody_out(self):
        client, _ = self.csrf_client(self.head)

        self.assertEqual(client.get("/sign-out/", HTTP_HOST=HOST).status_code, 405)
        self.assertTrue(self.signed_in(client))

    def test_on_a_schools_host_it_lands_on_that_door_whatever_next_says(self):
        """With or without a portal row, and whatever `next` asks: the school's own door,
        so the form cannot be used to send anybody anywhere else."""
        from schools.models import Domain

        Domain.objects.filter(tenant__schema_name="public").delete()
        for asked, landed in (
            ("/results/", "/staff-sign-in/"),
            ("//evil.example/steal/", "/staff-sign-in/"),
            ("https://evil.example/", "/staff-sign-in/"),
        ):
            with self.subTest(next=asked):
                client, token = self.csrf_client(self.head)
                response = client.post(
                    "/sign-out/", {"csrfmiddlewaretoken": token, "next": asked}, HTTP_HOST=HOST
                )
                self.assertEqual(response["Location"], landed)


class TheTopBarTests(ChainSetUp):
    """The top bar names the school and the person signed in, to that person,
    and nobody on the pages a shared phone keeps offline."""

    def page(self, path, member=None):
        if member is None:
            self.client.logout()
        else:
            self.client.force_login(member.user)
        html = self.client.get(path, HTTP_HOST=HOST).content.decode()
        return re.search(r'<header class="topbar">.*?</header>', html, re.S).group(0)

    def test_a_member_sees_their_school_and_their_own_name(self):
        bar = self.page("/results/", self.teacher)

        self.assertIn("St Mary", bar)
        self.assertIn(self.teacher.user.full_name, bar)
        self.assertIn('<span class="avatar">', bar)

    def test_the_account_menu_names_the_role_as_people_say_it(self):
        """`Role`'s labels, not its stored values: "Vice principal (academic)"."""
        bar = self.page("/results/", self.vp)

        self.assertIn("<span>Vice principal (academic)</span>", bar)
        self.assertNotIn("vp_academic", bar)

    def test_the_pages_kept_offline_name_nobody(self):
        from sync.views import PAGES

        self.assertEqual(set(PAGES), {"/marking/", "/register/", "/transport/bus/"}, "the control: the worker keeps these")
        for path in PAGES:
            with self.subTest(path=path):
                bar = self.page(path, self.teacher)
                self.assertNotIn(self.teacher.user.full_name, bar)
                self.assertNotIn('<span class="avatar">', bar)
                self.assertNotIn("account-who", bar)
                # Sign out is still there.
                self.assertIn('form="sign-out"', bar)

    def test_signed_out_the_bar_wears_the_school_but_names_nobody(self):
        """The host is the school's own public address: its crest and name as the brand
        (the installed app opens signed out first), but no person, role or school chip."""
        bar = self.page("/results/")
        self.assertIn("logo-school", bar)
        self.assertNotIn("topbar-school", bar)
        self.assertNotIn("account-who", bar)

