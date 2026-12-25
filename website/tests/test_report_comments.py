"""Report sheet comments (`website.tool_comments`): each fits the line, is said to any child, and is there with no script."""

import html
import re

from django.test import SimpleTestCase

from website import tool_comments
from website.tests.sitemaps import sitemap_xml
from website.tests.test_homepage import BANNED, SITE, visible_text, words
from website.tests.test_seo import DASHES, SchoolSetUp, meta, structured

PATH = tool_comments.PATH


class TheCommentsTests(SimpleTestCase):
    def test_there_are_the_hundred_the_title_promises_and_no_two_are_the_same(self):
        self.assertGreaterEqual(len(tool_comments.COMMENTS), 100)
        said = [re.sub(r"[^a-z ]", "", line.lower()) for line in tool_comments.COMMENTS]
        self.assertEqual(sorted(line for line in set(said) if said.count(line) > 1), [])

    def test_each_fits_the_line_on_a_report_card(self):
        for line in tool_comments.COMMENTS:
            with self.subTest(comment=line):
                self.assertLess(len(line), tool_comments.LONGEST)
                self.assertTrue(line.endswith("."), "a whole sentence")
                self.assertNotRegex(line, DASHES)
                self.assertNotRegex(line, "[!?]")

    def test_each_is_for_any_child_and_can_be_read_aloud_at_home(self):
        """No boy or girl, and none of the hard words the page itself asks a teacher to leave out."""
        for line in (*tool_comments.COMMENTS, *(kind for _, kind in tool_comments.INSTEAD)):
            with self.subTest(comment=line):
                self.assertNotRegex(line.lower(), r"\b(he|she|his|her|hers|him|boy|girl|son|daughter)\b")
                self.assertNotRegex(line.lower(), r"\b(lazy|dull|stupid|useless|unserious|stubborn|failure|bad|poor|noise)\b")


class ThePageTests(SchoolSetUp):
    def setUp(self):
        super().setUp()
        self.page = self.get(PATH).content.decode()
        self.main = self.page.split('<main id="main">', 1)[1].split("</main>", 1)[0]

    def test_its_head_is_complete_and_holds_what_is_searched_for(self):
        (title,) = [html.unescape(t) for t in re.findall(r"<title>([^<]*)</title>", self.page)]
        (description,) = meta(self.page, "name", "description")
        self.assertIn("Report Sheet Comments for Teachers", title)
        self.assertLessEqual(len(title), 60)
        self.assertLess(len(description), 155)
        self.assertEqual(re.findall(r'<link rel="canonical" href="([^"]*)">', self.page), [f"https://{SITE}{PATH}"])
        self.assertEqual(sitemap_xml(self.get).count(f"<loc>https://{SITE}{PATH}</loc>"), 1)
        (h1,) = re.findall(r"<h1\b[^>]*>(.*?)</h1>", self.page, flags=re.S)
        self.assertIn("report sheet comments", words(h1).lower())

    def test_every_comment_is_in_the_page_as_words_with_a_button_that_waits_for_the_script(self):
        shown = re.findall(r'<li><span>([^<]*)</span><button type="button" class="remarks-copy" hidden>Copy</button></li>', self.main)
        self.assertEqual([html.unescape(line) for line in shown], tool_comments.COMMENTS)
        self.assertIn(f"{len(tool_comments.COMMENTS)} short comments", visible_text("<body>" + self.main))

    def test_the_buttons_at_the_top_go_to_parts_that_are_there(self):
        for part in re.findall(r'<a class="btn [^"]*" href="#([a-z-]+)">', self.main):
            with self.subTest(part=part):
                self.assertIn(f'<section class="ms remarks-part" id="{part}"', self.main)

    def test_the_questions_are_the_structured_data_word_for_word(self):
        shown = [(html.unescape(q), html.unescape(a)) for q, a in re.findall(
            r"<details>\s*<summary>(.*?)</summary>\s*<p>(.*?)</p>\s*</details>", self.main, flags=re.S)]
        (faq,) = [node for node in structured(self.page)["@graph"] if node["@type"] == "FAQPage"]
        self.assertEqual([(q["name"], q["acceptedAnswer"]["text"]) for q in faq["mainEntity"]], shown)
        self.assertEqual(len(shown), 5)

    def test_the_writing_rules_hold(self):
        text = visible_text("<body>" + self.main)
        self.assertNotRegex(self.main, DASHES)
        self.assertNotIn("!", text)
        self.assertNotIn("?", visible_text("<body>" + self.main, questions=False))
        for word in BANNED:
            self.assertNotRegex(text.lower(), rf"(?<![a-z]){re.escape(word)}(?![a-z])", word)
