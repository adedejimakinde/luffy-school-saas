"""Loading the Oyo State calendar from the setup page (`academics.calendar_preset`).

Two schools in every test: St Mary's on the Oyo State template, and Grace on the
Standard card, which is offered nothing. The setup is the enrolment tests' (an
administrator and a principal at each), imported by module.
"""

from datetime import date

from academics import calendar_preset, oyo_calendar
from academics.models import Term, TermName
from accounts.tests import test_enrolment_api as enrolment
from gradebook.models import Assessment
from results.models import CardTemplate
from results.tests.fixtures import HOST, THEIR_HOST
from schools.tests.tenants import connected_to

PRESET = "/api/academics/calendar-preset/"
SETUP = "/api/academics/setup/"
SESSION = "2026/2027"


class PresetSetUp(enrolment.EnrolmentSetUp):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin.user)
        response = self.client.put(
            "/api/academics/card/template/",
            data={"template": CardTemplate.OYO},
            content_type="application/json",
            HTTP_HOST=HOST,
        )
        assert response.status_code == 200, response.content

    def preview(self, who=None, host=HOST):
        self.client.force_login((who or self.admin).user)
        return self.client.get(PRESET, HTTP_HOST=host)

    def confirm(self, days=None, who=None, host=HOST):
        self.client.force_login((who or self.admin).user)
        return self.client.post(
            PRESET, data={"days": days or {}}, content_type="application/json", HTTP_HOST=host
        )

    def plans(self, **kwargs):
        response = self.preview(**kwargs)
        assert response.status_code == 200, response.content
        return {p["name"]: p for p in response.json()["terms"]}

    def terms(self, school=None):
        with connected_to(school or self.stmarys):
            return {t.name: t for t in Term.objects.filter(session=SESSION)}

    def all_terms(self, school):
        with connected_to(school):
            return list(Term.objects.order_by("session", "name").values())

    def open_term(self, name, starts_on, ends_on, **fields):
        with connected_to(self.stmarys):
            return Term.objects.create(session=SESSION, name=name, starts_on=starts_on, ends_on=ends_on, **fields)


class TheDataFileTests(PresetSetUp):
    def test_the_dates_are_the_ones_given_and_fall_on_their_days(self):
        self.assertEqual(oyo_calendar.SESSION, SESSION)
        self.assertTrue(oyo_calendar.SOURCES)
        second, third = oyo_calendar.TERMS
        self.assertEqual(
            (second["starts_on"], second["ends_on"], second["open_day"], second["mid_term_break"]),
            (date(2027, 1, 4), date(2027, 4, 2), date(2027, 2, 17), (date(2027, 2, 18), date(2027, 2, 19))),
        )
        self.assertEqual(
            (third["starts_on"], third["ends_on"], third["open_day"], third["mid_term_break"]),
            (date(2027, 4, 26), date(2027, 7, 30), date(2027, 6, 9), ()),
        )
        monday, wednesday, thursday, friday = 0, 2, 3, 4
        self.assertEqual(
            [second["starts_on"].weekday(), second["ends_on"].weekday(), second["open_day"].weekday()],
            [monday, friday, wednesday],
        )
        self.assertEqual([d.weekday() for d in second["mid_term_break"]], [thursday, friday])
        self.assertEqual(
            [third["starts_on"].weekday(), third["ends_on"].weekday(), third["open_day"].weekday()],
            [monday, friday, wednesday],
        )


class ThePreviewTests(PresetSetUp):
    def test_it_says_what_it_would_fill_and_saves_nothing(self):
        before = self.all_terms(self.stmarys), self.all_terms(self.grace)

        plans = self.plans()

        self.assertEqual(sorted(plans), ["second", "third"])
        self.assertIn("4 January 2027 to 2 April 2027", plans["second"]["fills"][0])
        self.assertIn("17 February 2027", plans["second"]["fills"][1])
        self.assertEqual((self.all_terms(self.stmarys), self.all_terms(self.grace)), before)
        self.assertEqual(self.terms(), {})

    def test_days_opened_excludes_weekends_and_the_mid_term_break(self):
        plans = self.plans()

        # 13 weeks of five days, less the Thursday and Friday of the break.
        self.assertEqual(plans["second"]["days"], 63)
        # 14 weeks, no break.
        self.assertEqual(plans["third"]["days"], 70)
        self.assertEqual(self.terms(), {})
        self.assertEqual(self.terms(self.grace), {})

    def test_days_opened_is_counted_on_the_schools_own_dates(self):
        # Monday 11 January to Friday 26 February: seven weeks, the break inside.
        self.open_term(TermName.SECOND, date(2027, 1, 11), date(2027, 2, 26))

        self.assertEqual(self.plans()["second"]["days"], 35 - 2)
        self.assertEqual(self.terms(self.grace), {})


class ConfirmingTests(PresetSetUp):
    def test_it_opens_the_two_terms_and_keeps_no_days_it_was_not_told(self):
        theirs = self.all_terms(self.grace)

        response = self.confirm()

        self.assertEqual(response.status_code, 200, response.content)
        terms = self.terms()
        self.assertEqual(
            [(t.starts_on, t.ends_on, t.open_day, t.school_days, t.is_current) for t in (terms["second"], terms["third"])],
            [
                (date(2027, 1, 4), date(2027, 4, 2), date(2027, 2, 17), None, False),
                (date(2027, 4, 26), date(2027, 7, 30), date(2027, 6, 9), None, False),
            ],
        )
        self.assertEqual(self.all_terms(self.grace), theirs)

    def test_a_new_term_gets_the_templates_papers(self):
        self.confirm()

        with connected_to(self.stmarys):
            second = Term.objects.get(session=SESSION, name="second")
            names = set(Assessment.objects.filter(term=second).values_list("name", flat=True))
        self.assertIn("Open Day", names)
        with connected_to(self.grace):
            self.assertFalse(Assessment.objects.filter(name="Open Day").exists())

    def test_only_the_days_the_school_confirms_are_saved(self):
        response = self.confirm({"third": 68})

        self.assertEqual(response.status_code, 200, response.content)
        terms = self.terms()
        self.assertIsNone(terms["second"].school_days)
        self.assertEqual(terms["third"].school_days, 68)
        self.assertEqual(self.terms(self.grace), {})

    def test_it_never_overwrites_what_the_school_has_set(self):
        self.open_term(
            TermName.SECOND, date(2027, 1, 5), date(2027, 4, 1), open_day=date(2027, 2, 10), school_days=50
        )

        plans = self.plans()
        response = self.confirm({"second": 63})

        self.assertEqual(response.status_code, 200, response.content)
        second = self.terms()["second"]
        self.assertEqual(
            (second.starts_on, second.ends_on, second.open_day, second.school_days),
            (date(2027, 1, 5), date(2027, 4, 1), date(2027, 2, 10), 50),
        )
        self.assertEqual(plans["second"]["fills"], [])
        self.assertIsNone(plans["second"]["days"])
        self.assertIn("Your Open Day is kept: 10 February 2027", " ".join(plans["second"]["kept"]))
        self.assertIn("third", self.terms())
        self.assertEqual(self.terms(self.grace), {})

    def test_on_a_term_the_school_opened_it_fills_only_the_blank_open_day(self):
        self.open_term(TermName.THIRD, date(2027, 4, 26), date(2027, 7, 30))

        self.confirm()

        third = self.terms()["third"]
        self.assertEqual((third.open_day, third.school_days), (date(2027, 6, 9), None))
        self.assertEqual(self.terms(self.grace), {})

    def test_an_open_day_outside_the_schools_term_is_left_blank_and_said_so(self):
        self.open_term(TermName.SECOND, date(2027, 3, 1), date(2027, 4, 2))

        plan = self.plans()["second"]
        self.confirm()

        self.assertIn("Open Day not filled", " ".join(plan["kept"]))
        self.assertIsNone(self.terms()["second"].open_day)
        self.assertEqual(self.terms(self.grace), {})

    def test_a_number_of_days_that_cannot_be_is_refused_and_nothing_is_written(self):
        for days in (0, 200):
            with self.subTest(days=days):
                response = self.confirm({"third": days})

                self.assertEqual(response.status_code, 422, response.content)
                self.assertEqual(self.terms(), {})
                self.assertEqual(self.terms(self.grace), {})

    def test_a_second_time_changes_nothing(self):
        self.confirm({"second": 60})
        first = self.all_terms(self.stmarys)

        again = self.confirm({"second": 55})

        self.assertEqual((again.status_code, again.json()["done"]), (200, []))
        self.assertEqual(self.all_terms(self.stmarys), first)
        self.assertEqual(self.terms(self.grace), {})


class WhoMayTests(PresetSetUp):
    def test_the_principal_may_and_a_teacher_or_bursar_may_not(self):
        self.assertEqual(self.preview(who=self.head).status_code, 200)
        for who in (self.teacher, self.bursar):
            with self.subTest(who=who):
                self.assertEqual(self.preview(who=who).status_code, 403)
                self.assertEqual(self.confirm(who=who).status_code, 403)
        self.assertEqual((self.terms(), self.terms(self.grace)), ({}, {}))

    def test_a_school_not_on_the_oyo_template_is_offered_nothing(self):
        theirs = self.preview(who=self.their_admin, host=THEIR_HOST)
        applied = self.confirm(who=self.their_admin, host=THEIR_HOST)

        self.assertEqual((theirs.status_code, applied.status_code), (409, 409))
        self.assertEqual(self.terms(self.grace), {})
        with connected_to(self.grace):
            self.assertFalse(calendar_preset.is_offered())

    def test_the_setup_page_names_the_session_to_an_oyo_school_alone(self):
        self.client.force_login(self.admin.user)
        ours = self.client.get(SETUP, HTTP_HOST=HOST).json()
        self.client.force_login(self.their_admin.user)
        theirs = self.client.get(SETUP, HTTP_HOST=THEIR_HOST).json()

        self.assertEqual((ours["calendar"], theirs["calendar"]), (SESSION, None))

    def test_the_other_schools_office_cannot_load_it_here(self):
        response = self.confirm(who=self.their_admin, host=HOST)

        self.assertIn(response.status_code, (403, 404))
        self.assertEqual(self.terms(), {})
