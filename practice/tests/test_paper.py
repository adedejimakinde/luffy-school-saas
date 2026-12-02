"""The paper: only live questions, drawn at random, options shuffled, at UTME pace."""

from practice.models import PracticeQuestion
from practice.subjects import BY_SLUG, MOCK_SECONDS
from practice.tests.fixtures import PORTAL, SCHOOL, SITE, SchoolSetUp, bank

PAPER = "/tools/cbt-practice/paper/"
MOCK = "use-of-english,physics,chemistry,biology"


class PaperSetUp(SchoolSetUp):
    def paper(self, query="mode=subject&subjects=biology", host=SITE):
        return self.client.get(f"{PAPER}?{query}", HTTP_HOST=host)

    def ids(self, body):
        return {item["id"] for section in body["sections"] for item in section["items"]}


class OnlyLiveQuestionsAreServedTests(PaperSetUp):
    def test_a_draft_or_a_retired_question_is_never_sent_however_often_a_paper_is_drawn(self):
        made = bank("biology", live=45, draft=15, retired=15)
        live = {q.id for q in made["live"]}
        hidden = {q.id for q in made["draft"] + made["retired"]}
        hidden_stems = {q.stem for q in made["draft"] + made["retired"]}
        for _ in range(15):
            response = self.paper()
            self.assertEqual(response.status_code, 200)
            body = response.json()
            self.assertLessEqual(self.ids(body), live)
            self.assertFalse(self.ids(body) & hidden)
            text = response.content.decode()
            for stem in hidden_stems:
                self.assertNotIn(f'"{stem}"', text)

    def test_a_question_retired_after_it_was_live_is_no_longer_served(self):
        made = bank("biology", live=3)
        made["live"][0].status = PracticeQuestion.Status.RETIRED
        made["live"][0].save()
        self.assertEqual(self.ids(self.paper().json()), {q.id for q in made["live"][1:]})

    def test_a_subject_with_only_drafts_has_no_paper(self):
        bank("physics", live=0, draft=5)
        response = self.paper("mode=subject&subjects=physics")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {"detail": "There are no Physics questions yet. Try another subject."})


class TheSelectionTests(PaperSetUp):
    def test_one_subject_is_40_questions_at_40_seconds_each(self):
        bank("biology", live=55)
        body = self.paper().json()
        self.assertEqual(body["mode"], "subject")
        (section,) = body["sections"]
        self.assertEqual((section["subject"], section["name"]), ("biology", "Biology"))
        self.assertEqual(len(section["items"]), 40)
        self.assertEqual(len({i["id"] for i in section["items"]}), 40, "no question twice")
        self.assertEqual(body["seconds"], 1600)

    def test_use_of_english_is_60_questions_in_40_minutes(self):
        bank("use-of-english", live=70)
        body = self.paper("mode=subject&subjects=use-of-english").json()
        self.assertEqual(len(body["sections"][0]["items"]), 60)
        self.assertEqual(body["seconds"], 2400)

    def test_a_short_bank_gives_what_it_has_at_the_same_pace(self):
        bank("biology", live=7)
        body = self.paper().json()
        self.assertEqual(len(body["sections"][0]["items"]), 7)
        self.assertEqual(body["seconds"], 7 * 40)

    def test_the_selection_is_random(self):
        bank("biology", live=80)
        draws = {frozenset(self.ids(self.paper().json())) for _ in range(5)}
        self.assertGreater(len(draws), 1)

    def test_the_full_mock_is_english_then_three_180_questions_in_2_hours(self):
        bank("use-of-english", live=60, start=1)
        for i, subject in enumerate(("physics", "chemistry", "biology")):
            bank(subject, live=40, start=1000 * (i + 1))
        body = self.paper(f"mode=mock&subjects={MOCK}").json()
        self.assertEqual([s["subject"] for s in body["sections"]], MOCK.split(","))
        self.assertEqual([len(s["items"]) for s in body["sections"]], [60, 40, 40, 40])
        self.assertEqual(body["seconds"], MOCK_SECONDS)
        self.assertEqual(MOCK_SECONDS, 7200)
        for section in body["sections"]:
            subject = BY_SLUG[section["subject"]].slug
            self.assertEqual(
                set(PracticeQuestion.objects.filter(pk__in=[i["id"] for i in section["items"]]).values_list("subject", flat=True)),
                {subject},
            )

    def test_the_mock_may_name_english_anywhere_or_not_at_all(self):
        for subject in ("use-of-english", "physics", "chemistry", "economics"):
            bank(subject, live=2, start=hash(subject) % 10000)
        for query in ("physics,chemistry,economics", "physics,use-of-english,chemistry,economics"):
            body = self.paper(f"mode=mock&subjects={query}").json()
            self.assertEqual([s["subject"] for s in body["sections"]], ["use-of-english", "physics", "chemistry", "economics"])

    def test_options_are_shuffled_and_the_answer_follows_its_option(self):
        q = bank("biology", live=1)["live"][0]
        orders = set()
        for _ in range(30):
            (item,) = self.paper().json()["sections"][0]["items"]
            self.assertEqual(sorted(o["index"] for o in item["options"]), [0, 1, 2, 3])
            orders.add(tuple(o["index"] for o in item["options"]))
            right = next(o for o in item["options"] if o["index"] == item["answer"])
            self.assertEqual(right["text"], q.option_c)
            self.assertEqual(item["explanation"], q.explanation)
            self.assertEqual(item["topic"], q.topic)
        self.assertGreater(len(orders), 3)


class TheRouteTests(PaperSetUp):
    def test_a_paper_is_never_cached_or_indexed(self):
        bank("biology", live=2)
        response = self.paper()
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertIn("noindex", response["X-Robots-Tag"])
        self.assertEqual(response["Content-Type"], "application/json")

    def test_a_paper_in_a_shape_the_practice_has_not_is_refused(self):
        bank("biology", live=2)
        for query in (
            "", "mode=subject", "mode=subject&subjects=biology,physics", "mode=subject&subjects=knitting",
            "mode=mock&subjects=physics,chemistry", "mode=mock&subjects=physics,physics,chemistry",
            "mode=mock&subjects=physics,chemistry,biology,economics", "mode=quiz&subjects=biology",
        ):
            with self.subTest(query=query):
                response = self.paper(query)
                self.assertEqual(response.status_code, 400)
                self.assertTrue(response.json()["detail"])

    def test_only_get_and_only_on_the_site(self):
        bank("biology", live=2)
        self.assertEqual(self.client.post(f"{PAPER}?mode=subject&subjects=biology", HTTP_HOST=SITE).status_code, 405)
        for host in (PORTAL, SCHOOL):
            with self.subTest(host=host):
                self.assertEqual(self.paper(host=host).status_code, 404)
