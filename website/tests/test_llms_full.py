"""`/llms-full.txt` and `website.plaintext`: the public pages as plain text, drawn by the pages themselves."""

import re

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from blog.tests.fixtures import BlogSetUp
from website.tests.sitemaps import sitemap_xml
from website import price
from website.plaintext import to_text
from website.tests.test_homepage import BANNED, PORTAL, SITE
from website.tests.test_indexing import PUBLIC_NAMES
from website.tests.test_seo import DASHES


class TheFullFileTests(BlogSetUp):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def full(self, host=SITE):
        self.client.logout()
        return self.client.get("/llms-full.txt", HTTP_HOST=host)

    def text(self):
        response = self.full()
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_it_is_markdown_cached_public_and_open_to_indexing(self):
        response = self.full()
        self.assertEqual(response["Content-Type"], "text/markdown; charset=utf-8")
        self.assertRegex(response["Cache-Control"], r"public.*max-age=\d+|max-age=\d+.*public")
        self.assertFalse(response.has_header("X-Robots-Tag"))
        self.assertEqual(self.client.head("/llms-full.txt", HTTP_HOST=SITE).status_code, 200)
        self.assertEqual(self.client.post("/llms-full.txt", HTTP_HOST=SITE).status_code, 405)

    def test_it_carries_every_public_page_in_order_each_under_its_address(self):
        from django.urls import reverse

        text = self.text()
        sources = re.findall(r"^Source: (\S+)$", text, flags=re.M)
        for name in PUBLIC_NAMES:
            with self.subTest(name=name):
                self.assertIn(f"https://{SITE}{reverse(name, urlconf='urls_site')}", sources)
        self.assertEqual(len(sources), len(PUBLIC_NAMES))
        # In the sitemap's order: the pages as `pages()` lists them.
        self.assertEqual(sources[0], f"https://{SITE}/")

    def test_every_page_has_its_updated_date_and_its_title_as_a_heading(self):
        text = self.text()
        self.assertEqual(len(re.findall(r"^Updated: \d{4}-\d{2}-\d{2}$", text, flags=re.M)), len(PUBLIC_NAMES))
        self.assertIn("# School Management Software in Nigeria | Classnode", text)
        self.assertIn("# Classnode at a glance: facts for Nigerian schools", text)

    def test_it_says_what_the_pages_say(self):
        text = self.text()
        for needed in (
            price.sentence(),
            price.sentences(),
            "Classnode Edtech Limited (RC 9926572)",
            "Not available yet",
            "Custom domains",
            "Teachers enter CA and exam scores once",
            "Questions and answers",
            "Do our teachers need laptops?",
            "Nightly off-site backups",
        ):
            with self.subTest(needed=needed):
                self.assertIn(needed, text)

    def test_headings_and_lists_and_links_keep_their_shape(self):
        text = self.text()
        self.assertRegex(text, r"(?m)^### What Classnode is$")
        self.assertEqual(len(re.findall(r"(?m)^# ", text)), len(PUBLIC_NAMES) + 1, "the file's title and each page's")
        self.assertRegex(text, r"(?m)^- Classnode is school management software for secondary schools in Nigeria\.$")
        self.assertNotRegex(text, r"<[a-z/]")
        self.assertIn(f"(https://{SITE}/pricing/)", text)

    def test_nothing_that_is_not_reading_is_in_it(self):
        text = self.text()
        for noise in ("Skip to content", "Book a demo\nBook a demo", "Request a call", "\nYour name\n", "{{", "{%"):
            self.assertNotIn(noise, text)
        self.assertNotIn("function(", text)

    def test_a_published_post_is_in_it_and_a_draft_or_unpublished_one_is_not(self):
        live = self.published(slug="a-live-post")
        self.draft(slug="a-draft-post")
        text = self.text()
        self.assertIn(f"Source: https://{SITE}/blog/a-live-post/", text)
        self.assertIn(live.title, text)
        self.assertNotIn("a-draft-post", text)

    def test_the_legal_pages_are_in_it_without_the_lawyers_notes(self):
        text = self.text()
        sources = re.findall(r"^Source: (\S+)$", text, flags=re.M)
        for path in ("/privacy/", "/terms/"):
            self.assertEqual(sources.count(f"https://{SITE}{path}"), 1)
        self.assertNotIn("TODO", text)
        self.assertNotIn("lawyer", text.lower())

    def test_it_follows_the_price_setting(self):
        with override_settings(PRICE_PER_STUDENT_NAIRA=1800):
            self.assertIn("₦1,800", self.text())
        # The file is kept for a few minutes, under both prices: a change of either draws it again.
        with override_settings(PRICE_PER_PUPIL_NAIRA=450):
            self.assertIn("₦450 per pupil", self.text())

    def test_it_is_the_public_sites_alone(self):
        for host in (PORTAL, "sunrise.classnode.testserver"):
            response = self.full(host)
            self.assertNotEqual(response.status_code, 200)
            self.assertNotIn("Classnode Edtech", response.content.decode())

    def test_it_is_not_in_the_sitemap_and_is_linked_from_llms_txt(self):
        self.assertNotIn("llms-full", sitemap_xml(self.site))
        self.assertIn(f"(https://{SITE}/llms-full.txt)", self.site("/llms.txt").content.decode())

    def test_the_writing_rules_hold(self):
        text = self.text()
        self.assertNotRegex(text, DASHES)
        for word in BANNED:
            self.assertNotRegex(text.lower(), rf"(?<![a-z]){re.escape(word)}(?![a-z])", word)

    def test_it_is_cached_for_minutes_and_follows_a_new_post(self):
        first = self.text()
        self.published(slug="appears-at-once")
        second = self.text()
        self.assertNotIn("appears-at-once", first)
        self.assertIn("appears-at-once", second)


class ThePlainTextTests(SimpleTestCase):
    def test_headings_lists_and_paragraphs(self):
        text = to_text("<h1>Title</h1><p>One <b>two</b>.</p><ul><li>a</li><li>b</li></ul><h2>Next</h2><p>Three.</p>")
        self.assertEqual(text, "# Title\n\nOne two.\n\n- a\n- b\n\n## Next\n\nThree.")

    def test_a_link_keeps_its_words_and_its_full_address(self):
        text = to_text('<p>See <a href="/faq/">the FAQ</a> or <a href="mailto:a@b.c">email</a>.</p>', base="https://www.classnode.co")
        self.assertEqual(text, "See the FAQ (https://www.classnode.co/faq/) or email.")

    def test_scripts_styles_pictures_forms_and_icons_are_left_out(self):
        html = ('<p>Keep</p><script>var x = 1;</script><style>p{}</style><svg><title>icon</title></svg>'
                '<figure><img alt="a picture"><figcaption>cap</figcaption></figure>'
                '<form><label>Your name</label><input></form><button>Go</button><p>Also keep</p>')
        self.assertEqual(to_text(html), "Keep\n\nAlso keep")

    def test_a_table_row_is_one_line(self):
        text = to_text("<table><tr><th>Term</th><td>Fee</td></tr><tr><th>First</th><td>Free</td></tr></table>")
        self.assertEqual(text, "Term | Fee\nFirst | Free")

    def test_headings_can_be_moved_down_a_level_but_never_past_six(self):
        self.assertEqual(to_text("<h1>A</h1><h2>B</h2><h6>C</h6>", shift=1), "## A\n\n### B\n\n###### C")

    def test_whitespace_is_collapsed_and_entities_are_text(self):
        self.assertEqual(to_text("<p>  a \n  b &amp; c &#x27;d&#x27;  </p>"), "a b & c 'd'")
