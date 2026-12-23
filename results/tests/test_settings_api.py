"""`/api/results/settings/`: who may change the grade bands and the tie rule, what is shown
before it is saved, what is refused and in what words, and what is recorded.

Two schools in every test: Grace Academy starts with the same settings as St Mary's and
must end with them.
"""

import json

from accounts.models import Role
from audit.models import Change
from results import grades, rules, services, unmarked
from results.models import ReportCardSettings, ResultSheet
from schools.tests.tenants import connected_to

from .test_card_api import HOST, THEIR_HOST, ReportCardApiSetUp

URL = "/api/results/settings/"
PREVIEW = URL + "preview/"
NEW_BANDS = [
    {"minimum": "0", "letter": "C", "remark": "Try again"},
    {"minimum": "60", "letter": "B", "remark": "Good"},
    {"minimum": "79.5", "letter": "A", "remark": "Top"},
]


class SettingsSetUp(ReportCardApiSetUp):
    def setUp(self):
        super().setUp()
        self.theirs = self.settings_at(self.grace)

    def settings_at(self, school):
        with connected_to(school):
            now = rules.live()
            return grades.as_kept(now.bands), now.tie_rule, Change.objects.count()

    def assertGraceUntouched(self):
        self.assertEqual(self.settings_at(self.grace), self.theirs)

    def call(self, method, url, body=None, *, who=None, host=HOST):
        self.client.force_login(who or self.principal)
        extra = {} if body is None else {"data": json.dumps(body), "content_type": "application/json"}
        return getattr(self.client, method)(url, HTTP_HOST=host, **extra)

    def offer(self, **changes):
        """The settings as they are, with `changes`, as the page would send them."""
        now = self.call("get", URL).json()
        return {"bands": now["bands"], "tie_rule": now["tie_rule"], "version": now["version"]} | changes


class WhoMayTests(SettingsSetUp):
    def test_the_principal_and_an_administrator_may_read_preview_and_save(self):
        for who, rule in ((self.principal, "skipped"), (self.staff[Role.ADMIN], "follows_on")):
            with self.subTest(who=who.username):
                self.assertEqual(self.call("get", URL, who=who).status_code, 200)
                body = self.offer(tie_rule=rule)
                self.assertEqual(self.call("post", PREVIEW, body, who=who).status_code, 200)
                saved = self.call("put", URL, body, who=who)
                self.assertEqual((saved.status_code, saved.json()["tie_rule"]), (200, rule))
        self.assertGraceUntouched()

    def test_nobody_else_may_do_any_of_the_three(self):
        body = self.offer(tie_rule="skipped")
        before = self.settings_at(self.stmarys)
        for who in (self.teacher, self.vp, self.bursar, self.mama, self.ada.user, self.their_principal):
            for method, url, sent in (("get", URL, None), ("post", PREVIEW, body), ("put", URL, body)):
                with self.subTest(who=who.username, method=method):
                    answer = self.call(method, url, sent, who=who)
                    self.assertEqual(answer.status_code, 403, answer.content)
                    self.assertNotContains(answer, "Excellent", status_code=403)
        self.client.logout()
        self.assertEqual(self.client.get(URL, HTTP_HOST=HOST).status_code, 401)
        self.assertEqual(self.settings_at(self.stmarys), before)
        self.assertGraceUntouched()

    def test_the_service_refuses_the_same_people(self):
        with connected_to(self.stmarys):
            for who in (self.teacher, self.vp, self.their_principal):
                with self.subTest(who=who.username), self.assertRaises(grades.NotAllowedToConfigureGrades):
                    grades.set_tie_rule_as(who, "skipped")
            self.assertEqual(rules.tie_rule(), "follows_on")
        self.assertGraceUntouched()


class ReadingTests(SettingsSetUp):
    def test_a_school_that_never_chose_follows_on(self):
        for host, who in ((HOST, self.principal), (THEIR_HOST, self.their_principal)):
            body = self.call("get", URL, host=host, who=who).json()
            self.assertEqual(body["tie_rule"], "follows_on")
            self.assertEqual(
                [(c["value"], c["label"], [p["position"] for p in c["example"]]) for c in body["tie_choices"]],
                [
                    ("follows_on", "Next position follows on (1st, 2nd, 2nd, 3rd)", ["1st", "2nd", "2nd", "3rd"]),
                    ("skipped", "Next position is skipped (1st, 2nd, 2nd, 4th)", ["1st", "2nd", "2nd", "4th"]),
                ],
            )
            self.assertEqual((body["bands"][0]["letter"], body["bands"][0]["covers"]), ("A1", "75 to 100"))
            self.assertEqual(body["changes"], [])


class PreviewTests(SettingsSetUp):
    def test_it_shows_the_change_and_saves_nothing(self):
        before = self.settings_at(self.stmarys)
        shown = self.call("post", PREVIEW, self.offer(bands=NEW_BANDS, tie_rule="skipped")).json()

        self.assertEqual([(b["letter"], b["covers"]) for b in shown["bands"]],
                         [("A", "79.5 to 100"), ("B", "60 to 79.49"), ("C", "0 to 59.99")])
        self.assertEqual((shown["bands_changed"], shown["tie_changed"]), (True, True))
        self.assertEqual(shown["example"][-1], {"score": 50, "position": "4th"})
        self.assertEqual(self.settings_at(self.stmarys), before)
        self.assertGraceUntouched()

    def test_it_says_plainly_which_results_the_change_reaches(self):
        """Draft, submitted and checked are named with the class; approved is not among them."""
        with connected_to(self.stmarys):
            group, term = self.group_of(self.stmarys), self.term_of(self.stmarys, "first")
            count = unmarked.count(group, term)
            sheet = services.open_sheet(group, term, self.principal)
        steps = (
            ("draft", None),
            ("submitted", lambda s: services.submit(s, self.teacher, unmarked=count)),
            ("checked", lambda s: services.check(s, self.vp, unmarked=count)),
            ("approved", lambda s: services.approve(s, self.principal, unmarked=count)),
            ("released", lambda s: services.release(s, self.principal)),
        )
        for state, step in steps:
            if step is not None:
                with connected_to(self.stmarys):
                    step(ResultSheet.objects.get(pk=sheet.pk))
            shown = self.call("post", PREVIEW, self.offer(bands=NEW_BANDS)).json()
            with self.subTest(state=state):
                named = [c for c in shown["classes"] if "First" in c or "first" in c]
                if state in ("draft", "submitted", "checked"):
                    self.assertEqual(
                        shown["reaches"],
                        "The new grade bands will apply to these results, because they are not approved yet "
                        "(draft, submitted or checked).",
                    )
                    self.assertEqual(len(named), 1, shown["classes"])
                    self.assertIn("JSS 1A", named[0])
                    self.assertTrue(named[0].endswith(f"({state})"), named)
                else:
                    self.assertEqual(named, [])
                self.assertIn("Approved and released results do not change.", shown["keeps"])
        self.assertGraceUntouched()


class SavingTests(SettingsSetUp):
    def test_who_changed_what_and_when_is_recorded_and_shown(self):
        answer = self.call("put", URL, self.offer(bands=NEW_BANDS, tie_rule="skipped"), who=self.staff[Role.ADMIN])

        self.assertEqual(answer.status_code, 200, answer.content)
        with connected_to(self.stmarys):
            logged = {c.kind: c for c in Change.objects.all()}
        self.assertEqual(set(logged), {"grade-bands", "tie-rule"})
        for change in logged.values():
            self.assertEqual(change.by_id, self.staff[Role.ADMIN].pk)
            self.assertIsNotNone(change.at)
        shown = answer.json()["changes"]
        self.assertEqual({c["by"] for c in shown}, {self.staff[Role.ADMIN].full_name})
        self.assertTrue(any("A" in c["summary"] for c in shown))
        self.assertGraceUntouched()

    def test_saving_what_is_already_so_records_nothing(self):
        self.assertEqual(self.call("put", URL, self.offer()).status_code, 200)
        self.assertEqual(self.settings_at(self.stmarys)[2], 0)
        self.assertGraceUntouched()

    def test_a_page_opened_before_somebody_elses_change_cannot_save_over_it(self):
        old = self.offer(bands=NEW_BANDS)
        self.assertEqual(self.call("put", URL, self.offer(tie_rule="skipped"), who=self.staff[Role.ADMIN]).status_code, 200)
        for method, url in (("post", PREVIEW), ("put", URL)):
            answer = self.call(method, url, old)
            self.assertEqual(answer.status_code, 409)
            self.assertIn("Somebody else changed these settings", answer.json()["detail"])
        bands, rule, _ = self.settings_at(self.stmarys)
        self.assertEqual((bands[0]["letter"], rule), ("A1", "skipped"))
        self.assertGraceUntouched()

    def test_a_mistake_is_refused_in_plain_words_and_saves_neither_half(self):
        def bands(*rows):
            return [{"minimum": m, "letter": letter, "remark": r} for m, letter, r in rows]

        before = self.settings_at(self.stmarys)
        for offered, words in (
            (bands(("40", "P", "Pass")), "start at 0"),
            (bands(), "at least one"),
            (bands(("0", "F", ""), ("50", "P", ""), ("50.00", "C", "")), "50"),
            (bands(("0", "F", ""), ("50", "F", "")), "F"),
            (bands(("0", "F", ""), ("fifty", "P", "")), "fifty"),
            (bands(("0", "F", ""), ("120", "P", "")), "100"),
            (bands(("0", "F", ""), ("NaN", "P", "")), "NaN"),
            (bands(("0", "F", ""), ("50", "", "")), "letter"),
            (bands(("0", "F", ""), ("50", "PASSED", "")), "fits 4 characters"),
            (bands(("0", "F", ""), ("50", "P", "x" * 33)), "fits 32 characters"),
        ):
            for method, url in (("post", PREVIEW), ("put", URL)):
                with self.subTest(words=words, method=method):
                    answer = self.call(method, url, self.offer(bands=offered, tie_rule="skipped"))
                    self.assertEqual(answer.status_code, 422, answer.content)
                    detail = answer.json()["detail"]
                    self.assertIsInstance(detail, str)
                    self.assertIn(words, detail)
                    for machine in ("Decimal", "Traceback", "constraint", "minimum="):
                        self.assertNotIn(machine, detail)
        wrong = self.call("put", URL, self.offer(bands=NEW_BANDS, tie_rule="whatever"))
        self.assertEqual((wrong.status_code, wrong.json()["detail"]), (422, "Choose what position follows a tie: it follows on, or it is skipped."))
        self.assertEqual(self.settings_at(self.stmarys), before)
        self.assertGraceUntouched()

    def test_the_database_refuses_a_rule_it_does_not_know(self):
        from django.db import IntegrityError, transaction

        with connected_to(self.stmarys):
            grades.set_tie_rule_as(self.principal, "skipped")
            with self.assertRaisesMessage(IntegrityError, "a_tie_rule_is_one_this_reckons"), transaction.atomic():
                ReportCardSettings.objects.update(tie_rule="")
        self.assertGraceUntouched()
