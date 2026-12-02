"""A subject page is public only with enough live questions (`practice.availability`).

At the documented numbers (80, and 120 for Use of English) each side is checked in every place
the threshold reaches: the page's noindex, the sitemap, `/llms.txt`, `/llms-full.txt`, the
`/tools/cbt-practice/` list, the other subjects' links, the mock's options and the mock's paper.
"""

import html
import importlib
import json
import os
import re
from datetime import date

from django.test import override_settings

from practice import availability
from practice.models import PracticeQuestion
from practice.subjects import BY_SLUG, ENGLISH, MOCK_OPTIONS
from practice.tests.fixtures import SITE, SchoolSetUp
from website.crawlers import NOINDEX
from website.tests.test_seo import ROBOTS_META

HOME = "/tools/cbt-practice/"
MOCK = "/tools/cbt-practice/mock/"
PAPER = "/tools/cbt-practice/paper/"
REAL = {"PRACTICE_MIN_LIVE_QUESTIONS": 80, "PRACTICE_MIN_LIVE_QUESTIONS_ENGLISH": 120}


def path(slug):
    return BY_SLUG[slug].path


def fill(subject, live=0, draft=0, retired=0):
    """`live` live questions in `subject`, and as many drafts and retired ones, in one insert."""
    rows = []
    for status, how_many in (("live", live), ("draft", draft), ("retired", retired)):
        for n in range(how_many):
            more = {"reviewer": "Mrs Adeyemi", "reviewed_on": date(2026, 11, 30)} if status == "live" else {}
            rows.append(
                PracticeQuestion(
                    subject=subject, topic="Cells", stem=f"{subject} {status} {n}", answer="A",
                    option_a="a", option_b="b", option_c="c", option_d="d", explanation="Because.",
                    status=status, **more,
                )
            )
    PracticeQuestion.objects.bulk_create(rows)


@override_settings(**REAL)
class ThresholdSetUp(SchoolSetUp):
    def page(self, address):
        response = self.get(address)
        self.assertEqual(response.status_code, 200, address)
        return response

    def indexable(self, address):
        """True when the page asks to be indexed: no noindex in its head and none in its headers."""
        response = self.page(address)
        head = ROBOTS_META.findall(response.content.decode())
        self.assertEqual(head, [] if "X-Robots-Tag" not in response else [NOINDEX], address)
        if "X-Robots-Tag" in response:
            self.assertEqual(response["X-Robots-Tag"], NOINDEX)
        return not head

    def listed(self, address):
        """Where a page's address appears: the sitemap, llms.txt, llms-full.txt and the practice list."""
        full = f"https://{SITE}{address}"
        return {
            "sitemap": f"<loc>{full}</loc>" in self.get("/sitemap.xml").content.decode(),
            "llms.txt": f"({full})" in self.get("/llms.txt").content.decode(),
            "llms-full.txt": full in self.get("/llms-full.txt").content.decode(),
            "list": f'href="{address}"' in self.page(HOME).content.decode().split('<main id="main">', 1)[1],
        }

    def assert_public(self, slug):
        self.assertTrue(self.indexable(path(slug)), slug)
        self.assertEqual(self.listed(path(slug)), {"sitemap": True, "llms.txt": True, "llms-full.txt": True, "list": True}, slug)

    def assert_not_public(self, slug):
        self.assertFalse(self.indexable(path(slug)), slug)
        self.assertEqual(
            self.listed(path(slug)), {"sitemap": False, "llms.txt": False, "llms-full.txt": False, "list": False}, slug
        )

    def mock_options(self):
        root = re.search(r'<div id="practice"[^>]*>', self.page(MOCK).content.decode()).group(0)
        return [o["slug"] for o in json.loads(html.unescape(re.search(r'data-options="([^"]*)"', root).group(1)))]


class TheSettingTests(SchoolSetUp):
    def test_the_numbers_are_80_and_120_unless_the_environment_says_otherwise(self):
        if any(os.environ.get(k) for k in REAL):
            self.skipTest("the environment sets the threshold")
        project = importlib.import_module(os.environ["DJANGO_SETTINGS_MODULE"])
        self.assertEqual(project.PRACTICE_MIN_LIVE_QUESTIONS, 80)
        self.assertEqual(project.PRACTICE_MIN_LIVE_QUESTIONS_ENGLISH, 120)

    def test_the_threshold_is_the_setting_and_nothing_else(self):
        fill("physics", live=5)
        with override_settings(PRACTICE_MIN_LIVE_QUESTIONS=6):
            self.assertNotIn("physics", availability.public_slugs())
            self.assertEqual(ROBOTS_META.findall(self.get(path("physics")).content.decode()), [NOINDEX])
        with override_settings(PRACTICE_MIN_LIVE_QUESTIONS=5):
            self.assertIn("physics", availability.public_slugs())
            self.assertEqual(ROBOTS_META.findall(self.get(path("physics")).content.decode()), [])

    def test_use_of_english_has_its_own_setting(self):
        fill(ENGLISH, live=10)
        fill("physics", live=10)
        with override_settings(PRACTICE_MIN_LIVE_QUESTIONS=10, PRACTICE_MIN_LIVE_QUESTIONS_ENGLISH=11):
            self.assertEqual(availability.public_slugs(), {"physics"})
        with override_settings(PRACTICE_MIN_LIVE_QUESTIONS=11, PRACTICE_MIN_LIVE_QUESTIONS_ENGLISH=10):
            self.assertEqual(availability.public_slugs(), {ENGLISH})


class ASubjectNeedsEightyLiveQuestionsTests(ThresholdSetUp):
    def test_79_live_questions_is_not_public_anywhere(self):
        fill("biology", live=79)
        self.assert_not_public("biology")

    def test_80_live_questions_is_public_everywhere(self):
        fill("biology", live=80)
        self.assert_public("biology")

    def test_drafts_and_retired_questions_do_not_count(self):
        fill("biology", live=50, draft=40, retired=40)
        self.assert_not_public("biology")

    def test_a_subject_with_no_questions_is_not_public(self):
        self.assert_not_public("physics")

    def test_each_subject_is_judged_on_its_own_questions(self):
        fill("biology", live=80)
        fill("physics", live=79)
        self.assert_public("biology")
        self.assert_not_public("physics")

    def test_retiring_a_question_takes_the_subject_out_at_once(self):
        fill("biology", live=80)
        self.assert_public("biology")
        first = PracticeQuestion.objects.filter(subject="biology").order_by("id").first()
        PracticeQuestion.objects.filter(pk=first.pk).update(status="retired")
        self.assert_not_public("biology")

    def test_a_page_below_the_number_still_works_for_whoever_has_the_link(self):
        fill("physics", live=10)
        response = self.page(path("physics"))
        self.assertIn('id="practice"', response.content.decode())
        self.assertEqual(self.get(f"{PAPER}?mode=subject&subjects=physics").status_code, 200)

    def test_a_subject_below_the_number_is_not_linked_from_the_other_pages(self):
        fill("biology", live=80)
        fill("physics", live=10)
        self.assertNotIn(f'href="{path("physics")}"', self.page(path("biology")).content.decode())
        self.assertIn(f'href="{path("biology")}"', self.page(path("physics")).content.decode())

    def test_the_choice_page_itself_stays_public(self):
        self.assertTrue(self.indexable(HOME))
        self.assertIn(f"<loc>https://{SITE}{HOME}</loc>", self.get("/sitemap.xml").content.decode())


class UseOfEnglishNeedsOneHundredAndTwentyTests(ThresholdSetUp):
    def test_119_is_not_public(self):
        fill(ENGLISH, live=119)
        self.assert_not_public(ENGLISH)

    def test_120_is_public(self):
        fill(ENGLISH, live=120)
        self.assert_public(ENGLISH)

    def test_eighty_is_enough_for_every_other_subject_and_not_for_english(self):
        fill(ENGLISH, live=80)
        fill("biology", live=80)
        self.assert_not_public(ENGLISH)
        self.assert_public("biology")


class TheMockOffersOnlyPublicSubjectsTests(ThresholdSetUp):
    def make_public(self, *slugs):
        for slug in slugs:
            fill(slug, live=120 if slug == ENGLISH else 80)

    def test_the_options_are_the_subjects_that_meet_the_number(self):
        self.make_public(ENGLISH, "biology", "physics", "chemistry", "economics")
        fill("government", live=79)
        self.assertEqual(
            self.mock_options(), [s.slug for s in MOCK_OPTIONS if s.slug in {"biology", "physics", "chemistry", "economics"}]
        )
        self.assertNotIn("government", self.mock_options())
        self.assertNotIn(ENGLISH, self.mock_options())

    def test_the_mock_is_public_with_english_and_three_other_subjects(self):
        self.make_public(ENGLISH, "biology", "physics", "chemistry")
        self.assertTrue(self.indexable(MOCK))
        self.assertEqual(self.listed(MOCK)["sitemap"], True)
        self.assertEqual(self.listed(MOCK)["llms.txt"], True)
        self.assertIn(f'href="{MOCK}"', self.page(HOME).content.decode())

    def test_the_mock_is_not_public_with_only_two_other_subjects(self):
        self.make_public(ENGLISH, "biology", "physics")
        self.assertFalse(self.indexable(MOCK))
        self.assertEqual(
            {k: v for k, v in self.listed(MOCK).items() if k != "list"},
            {"sitemap": False, "llms.txt": False, "llms-full.txt": False},
        )
        self.assertNotIn(f'href="{MOCK}"', self.page(HOME).content.decode())
        self.assertNotIn(f'href="{MOCK}"', self.page(path("biology")).content.decode())

    def test_the_mock_is_not_public_without_english_at_120(self):
        fill(ENGLISH, live=119)
        self.make_public("biology", "physics", "chemistry")
        self.assertFalse(self.indexable(MOCK))
        self.assertNotIn(f"<loc>https://{SITE}{MOCK}</loc>", self.get("/sitemap.xml").content.decode())

    def test_the_papers_route_will_not_draw_a_mock_with_a_subject_below_the_number(self):
        self.make_public(ENGLISH, "biology", "physics")
        fill("chemistry", live=79)
        refused = self.get(f"{PAPER}?mode=mock&subjects={ENGLISH},biology,physics,chemistry")
        self.assertEqual(refused.status_code, 400)
        self.assertIn("Chemistry", refused.json()["detail"])
        fill("chemistry", live=1)  # 80 live: now it meets the number
        allowed = self.get(f"{PAPER}?mode=mock&subjects={ENGLISH},biology,physics,chemistry")
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual([s["subject"] for s in allowed.json()["sections"]], [ENGLISH, "biology", "physics", "chemistry"])
