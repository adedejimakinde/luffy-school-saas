"""The one thing the practice keeps from a visit: how many tests were started and
finished, by subject, mode and day, and nothing about who."""

import json

from django.apps import apps
from django.conf import settings
from django.utils import timezone

from practice.models import PracticeCount
from practice.tests.fixtures import PORTAL, SCHOOL, SITE, SchoolSetUp

COUNT = "/tools/cbt-practice/count/"
#: What a request carries about the person sending it, none of which may be kept.
PERSON = {
    "REMOTE_ADDR": "203.0.113.77",
    "HTTP_X_FORWARDED_FOR": "198.51.100.23",
    "HTTP_USER_AGENT": "Mozilla/5.0 (Linux; Android 13; Tecno Spark 10) Chrome/120",
    "HTTP_REFERER": "https://www.classnode.co/tools/cbt-practice/biology/?name=Ada",
    "HTTP_ACCEPT_LANGUAGE": "en-NG",
}


class CountSetUp(SchoolSetUp):
    def count(self, body, host=SITE, **extra):
        return self.client.post(COUNT, json.dumps(body), content_type="application/json", HTTP_HOST=host, **{**PERSON, **extra})


class CountingTests(CountSetUp):
    def test_started_and_finished_add_one_to_todays_row_for_the_subject(self):
        for event in ("started", "started", "finished"):
            self.assertEqual(self.count({"event": event, "mode": "subject", "subjects": ["biology"]}).status_code, 204)
        row = PracticeCount.objects.get()
        self.assertEqual(
            (row.day, row.subject, row.mode, row.started, row.finished),
            (timezone.localdate(), "biology", "subject", 2, 1),
        )

    def test_a_mock_counts_once_under_each_of_its_four_subjects(self):
        body = {"event": "started", "mode": "mock", "subjects": ["physics", "chemistry", "biology"]}
        self.assertEqual(self.count(body).status_code, 204)
        self.assertEqual(
            set(PracticeCount.objects.values_list("subject", "mode", "started", "finished")),
            {(s, "mock", 1, 0) for s in ("use-of-english", "physics", "chemistry", "biology")},
        )

    def test_a_count_in_another_shape_is_refused_and_writes_nothing(self):
        for body in (
            {"event": "cheated", "mode": "subject", "subjects": ["biology"]},
            {"event": "started", "mode": "subject", "subjects": ["knitting"]},
            {"event": "started", "mode": "subject", "subjects": "biology"},
            {"event": "started", "mode": "mock", "subjects": ["physics"]},
            {"event": "started"},
            ["started"],
        ):
            with self.subTest(body=body):
                self.assertEqual(self.count(body).status_code, 400)
        self.assertFalse(PracticeCount.objects.exists())

    def test_it_must_be_json_and_it_must_be_a_post_on_the_site(self):
        form = self.client.post(COUNT, {"event": "started", "mode": "subject", "subjects": "biology"}, HTTP_HOST=SITE)
        self.assertEqual(form.status_code, 415)
        self.assertEqual(self.client.get(COUNT, HTTP_HOST=SITE).status_code, 405)
        for host in (PORTAL, SCHOOL):
            with self.subTest(host=host):
                self.assertEqual(self.count({"event": "started", "mode": "subject", "subjects": ["biology"]}, host=host).status_code, 404)
        self.assertFalse(PracticeCount.objects.exists())


class NothingAboutAPersonIsKeptTests(CountSetUp):
    def test_the_counts_table_has_no_column_that_could_hold_a_person(self):
        self.assertEqual(
            [f.name for f in PracticeCount._meta.get_fields()],
            ["id", "day", "subject", "mode", "started", "finished"],
        )
        day = PracticeCount._meta.get_field("day")
        self.assertEqual(day.get_internal_type(), "DateField", "the day, never the time")

    def test_nothing_the_request_said_about_its_sender_is_written_anywhere(self):
        before = {model: model.objects.count() for model in self.public_models()}
        self.client.cookies["visitor"] = "abc123"
        self.count({"event": "started", "mode": "subject", "subjects": ["biology"], "name": "Ada Obi", "score": 71})
        self.count({"event": "finished", "mode": "subject", "subjects": ["biology"], "email": "ada@example.com"})
        after = {model: model.objects.count() for model in self.public_models()}
        changed = {model._meta.label for model in before if before[model] != after[model]}
        self.assertEqual(changed, {"practice.PracticeCount"})
        kept = json.dumps(list(PracticeCount.objects.values()), default=str)
        for value in (*PERSON.values(), "203.0.113", "Ada", "ada@example.com", "abc123", "71", "Tecno"):
            self.assertNotIn(value, kept)

    def test_the_answer_sets_no_cookie_and_is_not_cached(self):
        response = self.count({"event": "started", "mode": "subject", "subjects": ["biology"]})
        self.assertEqual(list(response.cookies), [])
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(response.content, b"")

    def public_models(self):
        shared = {name.split(".")[-1] for name in settings.SHARED_APPS}
        return [m for m in apps.get_models() if m._meta.app_config.name.split(".")[-1] in shared and m._meta.managed]
