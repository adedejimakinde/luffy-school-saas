"""The school dashboard: who sees what, and that no school sees another's.

Two schools in every test, for the reason every fixture here gives: a figure
that forgot its schema would pass any single-school test, and a dashboard is a
page of totals, cached, where that mistake would hide twice over.

What is asserted is what reaches the page: which tiles (`data-tile`), which
attention items (`data-item`) and which activity lines (`data-event`) a login
is handed, and the figures in them. The sums underneath are the fee book's and
the register's, and have their own tests.

## Controls

Each claim below was broken on purpose, seen red, and restored (rule 5 of
`docs/operating-rules.md`). The table is in the pull request that added this
file and in `docs/design.md`'s dashboard section.
"""

import re
from datetime import date, datetime, time, timedelta
from unittest import mock

from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from academics.models import ClassGroup, Term
from gradebook.models import Subject
from accounts.models import Role, User
from academics import services as academics
from results import unmarked
from accounts.services import enroll_student, grant_membership
from attendance import services as registers
from attendance.tests.fixtures import A_SCHOOL_DAY
from fees import services as fees
from gradebook import services as gradebook
from home import charts, facts
from results import services as chain
from results.tests.fixtures import HOST, PASSWORD, PORTAL, THEIR_HOST, ChainSetUp
from schools import invitations
from schools.models import Domain
from schools.tests.tenants import connected_to, make_school
from typography import NBSP, keep_together

URL = "/home/"

_TILE = re.compile(r'data-tile="([\w-]+)"')
_ITEM = re.compile(r'data-item="([\w-]+)"')
_EVENT = re.compile(r'data-event="([\w-]+)"')


def on(day):
    """The dashboard's "today", pinned: the fixture's term is in 2025."""
    return mock.patch.object(facts, "lagos_today", return_value=day)


def lagos(day, hour=9):
    return timezone.make_aware(datetime.combine(day, time(hour)))


class DashboardSetUp(ChainSetUp):
    day = A_SCHOOL_DAY

    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        self.admin = grant_membership(
            User.objects.create_user("ade", PASSWORD, full_name="Ade Admin"), self.stmarys, Role.ADMIN
        )

    def page(self, member, host=HOST):
        self.client.force_login(member.user)
        with on(self.day), mock.patch("django.utils.timezone.now", return_value=lagos(self.day, 10)):
            response = self.client.get(URL, HTTP_HOST=host)
        connection.set_schema_to_public()
        return response

    def shown(self, member, host=HOST):
        html = self.page(member, host).content.decode()
        return set(_TILE.findall(html)), set(_ITEM.findall(html)), set(_EVENT.findall(html)), html

    def this_term(self):
        return Term.objects.get(pk=self.term_id)

    def a_busy_week_at_st_marys(self):
        """Something for every role to see: money, a register, a sheet waiting
        on the principal, a paper half marked, and an invitation out."""
        ada, emeka = self.children["ada"], self.children["emeka"]
        with connected_to(self.stmarys), mock.patch(
            "django.utils.timezone.now", return_value=lagos(self.day, 8)
        ):
            term = self.this_term()
            fees.charge(ada, term, 5_000_000, narration="Tuition")
            fees.charge(emeka, term, 5_000_000, narration="Tuition")
            fees.record_payment(ada, term, 3_500_000, method="cash")
            registers.take_register(
                ClassGroup.objects.get(pk=self.jss1a_id), term, on=self.day,
                absent_ids=[emeka.pk], by=self.teacher.user,
            )
            gradebook.set_score(self.first_ca, ada, 14, by=self.teacher.user)
            sheet = chain.open_sheet(ClassGroup.objects.get(pk=self.jss1a_id), term, self.teacher.user)
            seen = unmarked.count(sheet.class_group, term)
            chain.submit(sheet, self.teacher.user, unmarked=seen)
            chain.check(sheet, self.vp.user, unmarked=seen)
        invitations.invite_staff(
            self.admin.user, self.stmarys, Role.TEACHER, email="new.teacher@example.com",
            full_name="New Teacher", accept_url_for=lambda token: f"https://portal/i/{token}/",
        )


# -- who sees what -------------------------------------------------------------------


class EachRoleSeesItsOwnTests(DashboardSetUp):
    """Every role, against one busy week: the tiles, attention items and
    activity each is handed are exactly the ones it may open or act on."""

    def setUp(self):
        super().setUp()
        self.a_busy_week_at_st_marys()

    def test_the_principal(self):
        tiles, items, events, _ = self.shown(self.head)

        self.assertEqual(tiles, {"students", "fees", "attendance", "results"})
        # JSS 1A's sheet is checked: approving is the principal's. JSS 1B has
        # no sheet yet, so its remarks are still the principal's to write.
        self.assertEqual(items, {"results-checked", "scores", "remarks", "contact"})
        self.assertEqual(events, {"results", "payment", "registers"})

    def test_the_vice_principal(self):
        tiles, items, events, _ = self.shown(self.vp)

        self.assertEqual(tiles, {"fees", "attendance", "results"})
        # Checked already: nothing on the chain waits on the vice principal,
        # and the rest is other people's to act on.
        self.assertEqual(items, set())
        self.assertEqual(events, {"results", "payment", "registers"})

    def test_the_administrator(self):
        tiles, items, events, _ = self.shown(self.admin)

        self.assertEqual(tiles, {"students", "fees", "attendance", "results"})
        # The contact email is no longer a setup step (a school that signs
        # itself up has the email it signed up with), so a school without one
        # is reminded here like any other.
        self.assertEqual(items, {"fees", "scores", "invites", "contact"})
        self.assertEqual(events, {"results", "payment", "registers"})

    def test_the_bursar(self):
        tiles, items, events, _ = self.shown(self.bursar)

        self.assertEqual(tiles, {"fees"})
        self.assertEqual(items, {"fees"})
        self.assertEqual(events, {"payment"})

    def test_the_teacher(self):
        tiles, items, events, _ = self.shown(self.teacher)

        self.assertEqual(tiles, {"attendance", "scores"})
        self.assertEqual(items, {"scores"})
        self.assertEqual(events, {"results", "register"})

    def test_the_results_tile_is_one_short_word_and_says_whose_step_it_is(self):
        for member, label, third in (
            (self.head, "To approve", "class waiting"),
            (self.vp, "To check", None),
            (self.admin, "To approve", "Results checked, with the principal"),
        ):
            with self.subTest(role=member.role):
                html = self.shown(member)[3]
                self.assertRegex(html, rf'data-tile="results">\s*<span class="kpi-top">\s*<span class="eyebrow">{label}</span>')
                if third:
                    self.assertIn(third, html)

    def test_a_parent_is_refused_in_one_sentence(self):
        parent = grant_membership(
            User.objects.create_user("pat", PASSWORD, full_name="Pat Parent"), self.stmarys, Role.PARENT
        )

        response = self.page(parent)

        self.assertEqual(response.status_code, 403)
        self.assertIn('data-state="not-yours"', response.content.decode())
        self.assertNotRegex(response.content.decode(), r"data-(tile|item|event)=")


class ATeacherSeesNoMoneyTests(DashboardSetUp):
    def test_no_fee_figure_payment_or_payer_reaches_a_teacher(self):
        self.a_busy_week_at_st_marys()

        tiles, items, events, html = self.shown(self.teacher)

        self.assertNotIn("fees", tiles)
        self.assertNotIn("fees", items)
        self.assertNotIn("payment", events)
        self.assertNotIn("₦", html)
        self.assertNotIn("Fees collected", html)
        self.assertNotIn(self.children["ada"].user.full_name, html)

    def test_the_control_the_same_page_shows_the_bursar_the_money(self):
        """The assertions above would pass on a page that drew no money for
        anybody."""
        self.a_busy_week_at_st_marys()

        html = self.shown(self.bursar)[3]

        self.assertIn("₦35,000", html)
        self.assertIn("Fees collected", html)


class ATeacherSeesTheirOwnClassTests(DashboardSetUp):
    def test_attendance_counts_the_class_they_teach_and_not_the_school(self):
        newcomer = enroll_student(
            User.objects.create_user("bola", PASSWORD, full_name="Bola Ige"), self.stmarys
        )
        with connected_to(self.stmarys):
            registers.take_register(
                ClassGroup.objects.get(pk=self.jss1a_id), self.this_term(), on=self.day,
                absent_ids=[self.children["emeka"].pk], by=self.teacher.user,
            )
            # Another class, its one child absent: the school's figure, not hers.
            jss1b = ClassGroup.objects.get(pk=self.jss1b_id)
            academics.place_student(jss1b, self.this_term(), newcomer)
            registers.take_register(jss1b, self.this_term(), on=self.day, absent_ids=[newcomer.pk], by=self.head.user)

        teacher = self.shown(self.teacher)[3]
        principal = self.shown(self.head)[3]

        self.assertIn("3 of 4 present in JSS 1A", teacher.replace(NBSP, " "))
        self.assertIn("75%", teacher)
        # The school: JSS 1A's three, and one of JSS 1B's two.
        self.assertIn("4 of 6 present", principal)
        self.assertIn("66.7%", principal)

    def test_a_teacher_with_no_class_has_no_attendance_or_scores_tile(self):
        loner = grant_membership(
            User.objects.create_user("lone", PASSWORD, full_name="Lone Teacher"), self.stmarys, Role.TEACHER
        )

        tiles, items, events, html = self.shown(loner)

        self.assertEqual(tiles, set())
        self.assertIn("Nothing needs you right now", html)


class AttendanceTellsOneStoryTests(DashboardSetUp):
    """The tile, the week's chart and the activity line agree about which
    day they describe, on a weekend as on a school day."""

    FRIDAY = A_SCHOOL_DAY + timedelta(days=2)
    SUNDAY = A_SCHOOL_DAY + timedelta(days=4)

    def register(self, on, absent=()):
        with connected_to(self.stmarys), mock.patch(
            "django.utils.timezone.now", return_value=lagos(on, 8)
        ):
            registers.take_register(
                ClassGroup.objects.get(pk=self.jss1a_id), self.this_term(), on=on,
                absent_ids=[self.children[h].pk for h in absent], by=self.teacher.user,
            )

    def week(self, html):
        return re.search(r'<section class="panel" aria-labelledby="week-title">.*?</section>', html, re.S).group(0)

    def tile(self, html):
        return re.search(r'data-tile="attendance">.*?</a>', html, re.S).group(0)

    def test_a_sunday_with_a_register_is_today_on_the_tile_the_chart_and_the_feed(self):
        self.register(self.FRIDAY)
        self.register(self.SUNDAY, absent=["emeka"])
        self.day = self.SUNDAY

        tiles, items, events, html = self.shown(self.head)

        self.assertIn("Present today", self.tile(html))
        self.assertIn('title="3 of 4 present"', self.tile(html))
        self.assertIn("<b class=\"fig\">75%</b>Sun", self.week(html))
        self.assertNotIn("No registers on a weekend", html)
        self.assertIn("Registers taken for 1 of", html)
        self.assertIn("today", html.split('data-event="registers"')[1].split("</li>")[0])

    def test_a_sunday_without_one_shows_the_last_school_day_and_never_today(self):
        self.register(self.FRIDAY, absent=["emeka"])
        self.day = self.SUNDAY

        html = self.shown(self.head)[3]

        self.assertNotIn("Present today", html)
        self.assertIn('Last register: <span class="kpi-date">Fri 19 Sep</span>', self.tile(html))
        self.assertIn(">75%<", self.tile(html))
        self.assertNotIn("Sun</span>", self.week(html))
        self.assertIn("No registers on a weekend", self.week(html))
        self.assertNotIn('data-event="registers"', html)

    def test_a_school_day_before_its_register_shows_yesterday_labelled(self):
        self.register(A_SCHOOL_DAY - timedelta(days=1))

        html = self.shown(self.head)[3]

        self.assertIn('Last register: <span class="kpi-date">Tue 16 Sep</span>', self.tile(html))
        self.assertNotIn("Present today", html)
        self.assertIn("Not yet</b>Wed", self.week(html))

    def test_a_teacher_gets_the_same_rule_for_their_own_class(self):
        self.register(self.FRIDAY)
        self.day = self.SUNDAY

        html = self.shown(self.teacher)[3]

        self.assertIn('Last register: <span class="kpi-date">Fri 19 Sep</span>', self.tile(html))
        self.assertNotIn("Present today", html)


class NumbersAndNamesTests(DashboardSetUp):
    def test_at_most_one_decimal_and_never_a_trailing_zero(self):
        from home.dashboard import figure, short_naira, signed

        self.assertEqual([figure(100.0), figure(94.24), figure(94.25001), figure(1234)], ["100", "94.2", "94.3", "1,234"])
        self.assertEqual([signed(14.0), signed(1.26), signed(-2), signed(0.04)], ["+14", "+1.3", "\u22122", "0"])
        self.assertEqual(
            [short_naira(4_860_000_000), short_naira(150_000_000), short_naira(100_000_000_000), short_naira(50_000)],
            ["\u20a648.6m", "\u20a61.5m", "\u20a61bn", "\u20a6500"],
        )

    def test_no_figure_on_the_page_ends_in_point_zero(self):
        with connected_to(self.stmarys):
            registers.take_register(
                ClassGroup.objects.get(pk=self.jss1a_id), self.this_term(), on=self.day, by=self.teacher.user,
            )

        html = self.shown(self.head)[3]

        self.assertIn(">100%<", html)
        self.assertNotRegex(html, r"\d\.0(%| pts|m\b|k\b)")

    def greeting_for(self, full_name, short_name=""):
        user = User.objects.create_user(
            f"u{abs(hash(full_name)) % 10**8}", PASSWORD, full_name=full_name, short_name=short_name
        )
        member = grant_membership(user, self.stmarys, Role.TEACHER)
        return re.search(r"<h1>(.*?)</h1>", self.shown(member)[3]).group(1)

    def test_a_role_word_is_never_greeted_as_a_name(self):
        self.assertEqual(self.greeting_for("Administrator Sunrise"), "Good morning")
        self.assertEqual(self.greeting_for("Principal Sunrise"), "Good morning")

    def test_a_first_name_a_title_and_no_name_at_all(self):
        self.assertEqual(self.greeting_for("Ngozi Eze"), "Good morning, Ngozi")
        self.assertEqual(self.greeting_for("Mrs Folake Adeyemi"), "Good morning, Mrs Adeyemi")
        self.assertEqual(self.greeting_for("Tunde Bakare", short_name="Uncle T"), "Good morning, Uncle")
        self.assertEqual(self.greeting_for(""), "Good morning")


# -- one school's numbers, never another's ------------------------------------------


class EachSchoolsNumbersAreItsOwnTests(DashboardSetUp):
    def money_at_grace(self, kobo):
        child = self.grace_child
        with connected_to(self.grace):
            term = Term.objects.get(pk=self.grace_term_id)
            fees.charge(child, term, kobo, narration="Tuition")
            fees.record_payment(child, term, kobo, method="cash")

    def test_one_schools_figures_never_reach_the_other(self):
        self.money_at_grace(9_000_000)

        st_marys = self.shown(self.head)[3]
        grace = self.shown(self.their_head, host=THEIR_HOST)[3]

        self.assertIn("₦90,000", grace)
        self.assertNotIn("₦90,000", st_marys)
        self.assertIn("Nothing billed this term yet", st_marys)

    def test_a_cached_school_is_never_served_to_the_next_school_that_asks(self):
        """St Mary's is read and cached first; Grace, asking on the same day,
        must get Grace's numbers and not St Mary's cached copy."""
        self.money_at_grace(9_000_000)

        st_marys_first = self.shown(self.head)[3]
        grace_second = self.shown(self.their_head, host=THEIR_HOST)[3]
        st_marys_again = self.shown(self.head)[3]

        self.assertNotIn("₦90,000", st_marys_first)
        self.assertIn("₦90,000", grace_second)
        self.assertNotIn("₦90,000", st_marys_again)
        self.assertEqual(
            sorted(k for k in cache._cache if "home:facts" in k),
            sorted(
                cache.make_key(facts.cache_key(school.schema_name, school.pk, self.day))
                for school in (self.stmarys, self.grace)
            ),
        )

    def test_the_cache_key_names_the_schema_and_the_day(self):
        key = facts.cache_key("st_marys", 7, self.day)

        self.assertIn("st_marys", key)
        self.assertNotEqual(key, facts.cache_key("grace", 7, self.day))
        self.assertNotEqual(key, facts.cache_key("st_marys", 7, self.day + timedelta(days=1)))


# -- what it costs -------------------------------------------------------------------


class ThreeStatementsAndThenNoneTests(DashboardSetUp):
    def aggregates(self, member, host=HOST):
        self.client.force_login(member.user)
        with on(self.day), CaptureQueriesContext(connection) as queries:
            self.client.get(URL, HTTP_HOST=host)
        connection.set_schema_to_public()
        return [q["sql"] for q in queries.captured_queries if "json_build_object" in q["sql"]]

    def test_three_aggregate_statements_on_a_cold_cache_and_none_on_a_warm_one(self):
        self.assertEqual(len(self.aggregates(self.head)), 3)
        self.assertEqual(self.aggregates(self.head), [])
        # Another role at the same school is served from the same copy. The
        # teacher is past their first fourteen days, so the first-days card
        # (`onboarding.first`, a statement about this person and not about the
        # school) is not asked for either.
        User.objects.filter(pk=self.teacher.user.pk).update(
            first_signed_in_at=timezone.now() - timedelta(days=30)
        )
        self.assertEqual(self.aggregates(self.teacher), [])

    def test_the_count_does_not_grow_with_the_school(self):
        small = len(self.aggregates(self.head))
        cache.clear()
        with connected_to(self.stmarys):
            for n in range(5):
                ClassGroup.objects.create(name=f"SS {n + 1}A", level=10 + n)

        self.assertEqual(len(self.aggregates(self.head)), small)


# -- a school being set up -------------------------------------------------------------


class ANewSchoolTests(DashboardSetUp):
    def setUp(self):
        super().setUp()
        self.fresh = make_school("Fresh Start College", "fresh", "fresh")
        Domain.objects.create(tenant=self.fresh, domain="fresh.testserver", is_primary=True)
        self.fresh_admin = grant_membership(
            User.objects.create_user("fola", PASSWORD, full_name="Fola Admin"), self.fresh, Role.ADMIN
        )

    def test_no_students_is_the_next_step_card_and_no_figures(self):
        with connected_to(self.fresh):
            ClassGroup.objects.create(name="JSS 1A", level=1)

        tiles, items, events, html = self.shown(self.fresh_admin, host="fresh.testserver")

        # The administrator's steps are `onboarding.progress`'s: the next one
        # is the card on top, and its button opens that step.
        self.assertIn('data-next="school"', html)
        self.assertIn('href="/start/school/"', html)
        self.assertEqual((tiles, items, events), (set(), set(), set()))

    def test_the_steps_are_not_cached_so_a_step_ticks_at_once(self):
        self.assertIn("Setup 0 of 3", self.shown(self.fresh_admin, host="fresh.testserver")[3])
        with connected_to(self.fresh):
            ClassGroup.objects.create(name="JSS 1A", level=1)
            Subject.objects.create(name="Mathematics", code="MTH")
            Term.objects.create(
                session="2026/2027", name="first", starts_on=date(2026, 9, 14), ends_on=date(2026, 12, 18), is_current=True
            )

        self.assertIn("Setup 1 of 3", self.shown(self.fresh_admin, host="fresh.testserver")[3])

    def test_a_teacher_at_a_new_school_is_told_and_offered_nothing_to_open(self):
        teacher = grant_membership(
            User.objects.create_user("tobi", PASSWORD, full_name="Tobi Teacher"), self.fresh, Role.TEACHER
        )

        html = self.shown(teacher, host="fresh.testserver")[3]

        self.assertIn("Your school is being set up", html)
        self.assertNotIn("data-next=", html)
        self.assertNotIn('href="/start/', html)

    def test_the_principal_is_told_how_far_the_administrator_has_got(self):
        principal = grant_membership(
            User.objects.create_user("pat", PASSWORD, full_name="Pat Principal"), self.fresh, Role.PRINCIPAL
        )

        html = self.shown(principal, host="fresh.testserver")[3]

        self.assertIn("Your school is being set up", html)
        self.assertIn("0 of 3 setup steps", html)
        self.assertNotIn("data-next=", html)

    def test_the_control_a_school_with_students_gets_no_dashboard_set_up_panel(self):
        self.assertNotIn("data-setup=", self.shown(self.admin)[3])


# -- the doors -----------------------------------------------------------------------


class TheDoorsTests(DashboardSetUp):
    def test_signed_out_is_told_where_to_sign_in_and_shown_nothing(self):
        self.client.logout()
        response = self.client.get(URL, HTTP_HOST=HOST)

        self.assertEqual(response.status_code, 200)
        page = response.content.decode()
        self.assertIn('data-state="signed-out"', page)
        # Nothing of the school's data, but its crest and name in the header (it is its own
        # public host), and the way in is this host's own door.
        self.assertIn("St Mary", page)
        self.assertIn(f'href="//{HOST}/staff-sign-in/"', page)

    def test_the_portal_points_to_the_schools_own_address(self):
        self.client.force_login(self.head.user)
        response = self.client.get(URL, HTTP_HOST=PORTAL)

        self.assertEqual(response.status_code, 404)
        self.assertIn('data-state="elsewhere"', response.content.decode())


# -- the three stat tiles ------------------------------------------------------------


class TheThirdLineCopyTests(DashboardSetUp):
    """The pure parts: no database, no page."""

    def test_present_against_the_terms_earlier_school_days(self):
        from home.dashboard import attendance_change, present_line

        earlier = [90.0, 94.0, 92.0]  # averages 92
        self.assertEqual(attendance_change(89.1, earlier)[0], "down")
        self.assertAlmostEqual(attendance_change(89.1, earlier)[1], -2.9)
        self.assertEqual(attendance_change(93.4, earlier)[0], "up")
        self.assertEqual(attendance_change(92.4, earlier)[0], "same")
        self.assertEqual(attendance_change(91.6, earlier)[0], "same")
        self.assertEqual(attendance_change(92.5, earlier)[0], "up", "half a point is a change")
        self.assertEqual(attendance_change(91.5, earlier)[0], "down")
        self.assertIsNone(attendance_change(92, []))

        self.assertEqual(present_line(89.1, earlier), {"text": "2.9 pts down", "tone": "warn", "icon": "i-down", "date": ""})
        self.assertEqual(present_line(93.4, earlier), {"text": "1.4 pts up", "tone": "ok", "icon": "i-up", "date": ""})
        self.assertEqual(present_line(92.2, earlier), {"text": "Same as usual", "tone": "muted", "icon": None, "date": ""})
        self.assertEqual(present_line(92, [])["text"], "First register this term")

    def test_every_school_day_counts_once_whatever_its_size(self):
        from home.dashboard import attendance_change

        # Two days, 100% and 80%: the usual is 90, not the pooled figure.
        self.assertEqual(attendance_change(90, [100.0, 80.0])[0], "same")

    def test_singular_and_plural(self):
        from home.dashboard import results_line, students_line

        self.assertEqual([students_line(n) for n in (0, 1, 2, 12)], ["0 classes", "1 class", "2 classes", "12 classes"])
        self.assertEqual([results_line(n) for n in (1, 2, 5)], ["class waiting", "classes waiting", "classes waiting"])


class TheStatTilesTests(DashboardSetUp):
    """Students, Present and To approve, on the page."""

    FRIDAY = A_SCHOOL_DAY + timedelta(days=2)

    def register(self, on, absent=()):
        with connected_to(self.stmarys), mock.patch("django.utils.timezone.now", return_value=lagos(on, 8)):
            registers.take_register(
                ClassGroup.objects.get(pk=self.jss1a_id), self.this_term(), on=on,
                absent_ids=[self.children[h].pk for h in absent], by=self.teacher.user,
            )

    def tile(self, html, key):
        return re.search(rf'<a class="kpi[^>]*data-tile="{key}">.*?</a>', html, re.S).group(0)

    def third(self, html, key):
        found = re.search(r'<span class="kpi-third[^"]*">(.*?)</span>\s*(?:</span>)?\s*</a>', self.tile(html, key), re.S)
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", found.group(1))).strip()

    def test_students_says_how_many_classes_and_opens_the_roll(self):
        html = self.shown(self.head)[3]
        tile = self.tile(html, "students")

        self.assertIn('href="/roll/"', tile)
        self.assertRegex(self.third(html, "students"), r"^\d+ classes?$")
        self.assertIn("kpi-third-muted", tile)

    def test_no_register_this_term_is_not_taken_and_never_a_dash_or_zero(self):
        html = self.shown(self.head)[3]
        tile = self.tile(html, "attendance")

        self.assertIn("Not taken", tile)
        self.assertEqual(self.third(html, "attendance"), "No registers yet")
        self.assertNotIn("0%", tile)
        self.assertNotRegex(tile, r">\s*[-\u2013\u2014]\s*<")
        self.assertIn('href="/absences/"', tile)

    def test_no_register_today_shows_the_last_school_day_with_no_change(self):
        self.register(A_SCHOOL_DAY - timedelta(days=1), absent=["emeka"])

        html = self.shown(self.head)[3]

        self.assertIn(">75%<", self.tile(html, "attendance"))
        self.assertEqual(self.third(html, "attendance"), "Last register: Tue 16 Sep")
        self.assertNotIn("kpi-third-warn", self.tile(html, "attendance"))

    def test_today_against_the_terms_earlier_days_goes_down_with_an_arrow_and_words(self):
        self.register(A_SCHOOL_DAY - timedelta(days=2))
        self.register(A_SCHOOL_DAY - timedelta(days=1))
        self.register(self.day, absent=["emeka"])

        html = self.shown(self.head)[3]
        tile = self.tile(html, "attendance")

        self.assertEqual(self.third(html, "attendance"), "25 pts down")
        self.assertIn("kpi-third-warn", tile)
        self.assertRegex(tile, r'<svg class="icon" aria-hidden="true"[^>]*><use href="#i-down"/>')

    def test_today_the_same_as_usual(self):
        self.register(A_SCHOOL_DAY - timedelta(days=1))
        self.register(self.day)

        html = self.shown(self.head)[3]

        self.assertEqual(self.third(html, "attendance"), "Same as usual")
        self.assertNotIn("<svg", self.tile(html, "attendance").split("kpi-third")[1])

    def test_the_first_register_of_the_term_has_nothing_to_be_compared_with(self):
        self.register(self.day)

        self.assertEqual(self.third(self.shown(self.head)[3], "attendance"), "First register this term")

    def test_to_approve_waiting_is_tinted_and_opens_the_queue_the_attention_row_opens(self):
        self.a_busy_week_at_st_marys()

        html = self.shown(self.head)[3]
        tile = self.tile(html, "results")

        self.assertIn("kpi-action", tile)
        self.assertEqual(self.third(html, "results"), "class waiting")
        self.assertRegex(tile, r'class="kpi-value fig"[^>]*>1<')
        row = re.search(r'data-item="results-checked">\s*<a class="list-row" href="([^"]+)"', html)
        self.assertIsNotNone(row)
        self.assertIn(f'href="{row.group(1)}"', tile)

    def test_to_approve_with_nothing_waiting_is_plain_and_all_caught_up(self):
        html = self.shown(self.head)[3]
        tile = self.tile(html, "results")

        self.assertNotIn("kpi-action", tile)
        self.assertEqual(self.third(html, "results"), "All caught up")
        self.assertIn("kpi-third-ok", tile)
        self.assertRegex(tile, r'class="kpi-value fig"[^>]*>0<')
        self.assertIn('href="/results/"', tile)


class TheStatTilesNeverLeakTests(DashboardSetUp):
    """Two schools: each tile counts its own school's students, classes,
    registers and sheets, and neither's reach the other, cold or cached."""

    def test_counts_never_cross_between_two_schools(self):
        self.a_busy_week_at_st_marys()
        with connected_to(self.grace):
            ClassGroup.objects.create(name="Grace Only", level=9)

        def read(member, host):
            html = self.shown(member, host=host)[3]
            tiles = {
                key: re.search(rf'<a class="kpi[^>]*data-tile="{key}">.*?</a>', html, re.S).group(0)
                for key in ("students", "attendance", "results")
            }
            third = lambda t: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", t.split('class="kpi-third')[1].split("</span>\n")[0].split(">", 1)[1])).strip()
            value = lambda t: re.search(r'class="kpi-value[^"]*"[^>]*>([^<]*)<', t).group(1).strip()
            return {k: (value(t), third(t)) for k, t in tiles.items()}

        st_marys_first = read(self.head, HOST)
        grace = read(self.their_head, THEIR_HOST)
        st_marys_again = read(self.head, HOST)

        self.assertEqual(st_marys_first, st_marys_again)
        self.assertEqual(st_marys_first["attendance"], ("75%", "First register this term"))
        self.assertEqual(st_marys_first["results"], ("1", "class waiting"))
        self.assertEqual(grace["attendance"], ("Not taken", "No registers yet"), "St Mary's register is not Grace's")
        self.assertEqual(grace["results"], ("0", "All caught up"), "St Mary's waiting sheet is not Grace's")
        self.assertNotEqual(grace["students"], st_marys_first["students"])


# -- the parts -----------------------------------------------------------------------


class ThePartsTests(DashboardSetUp):
    def test_class_and_level_names_never_break(self):
        self.assertEqual(keep_together("JSS 3A, SS 1C and SS 2B"), f"JSS{NBSP}3A, SS{NBSP}1C and SS{NBSP}2B")
        self.assertEqual(keep_together("JSS 1 to SS 3"), f"JSS{NBSP}1 to SS{NBSP}3")
        self.assertEqual(keep_together("SS 2 Science"), f"SS{NBSP}2 Science")

    def test_a_day_with_no_register_is_an_empty_slot_not_a_low_bar(self):
        mon, tue = charts.bars([("Mon", 90, False, False, "90%"), ("Tue", None, True, True, "Not yet")])

        self.assertEqual((mon.percent, tue.percent, tue.pending), (90, None, True))
        self.assertGreater(tue.h, mon.h, "the slot is the chart's full height")

    def test_no_sparkline_without_a_point(self):
        self.assertIsNone(charts.sparkline([], 13))
        self.assertIsNotNone(charts.sparkline([0], 13))
