"""What every public page says about itself in its head and its headings.

Unique title (under 60 characters) and description (under 155), one `<h1>` and
headings that never skip a level, one canonical address, Open Graph and Twitter
tags with a 1200 x 630 picture, and `lang="en-NG"`. The blog's posts are held to
the same, and so is the new facts page.
"""

import html
import io
import re

from PIL import Image

from blog.tests.fixtures import BlogSetUp
from tests.test_budget import STATIC, served_files
from website.tests.test_homepage import SITE
from website.tests.test_indexing import PUBLIC_NAMES
from website.tests.test_seo import DASHES, meta
from website.tools import CALCULATOR_TITLE_MAX, SHUFFLER_TITLE_MAX

POST = "/blog/a-live-post/"
CALCULATOR = "/tools/class-position-calculator/"


class EveryPublicPageHeadTests(BlogSetUp):
    def setUp(self):
        from django.urls import reverse

        self.published(slug="a-live-post")
        self.paths = [reverse(name, urlconf="urls_site") for name in PUBLIC_NAMES] + [POST]
        self.pages = {path: self.site(path).content.decode() for path in self.paths}

    def test_the_html_element_says_english_for_nigeria(self):
        for path, page in self.pages.items():
            with self.subTest(path=path):
                self.assertRegex(page, r'<html lang="en-NG">')
                self.assertEqual(meta(page, "property", "og:locale"), ["en_NG"])

    def test_each_title_is_under_60_characters_and_unique(self):
        seen = {}
        for path, page in self.pages.items():
            (title,) = re.findall(r"<title>([^<]*)</title>", page)
            title = html.unescape(title)
            with self.subTest(path=path):
                self.assertTrue(title.strip())
                # The calculator's title is the owner's own wording, longer on purpose (`website.tools`).
                self.assertLess(len(title), {CALCULATOR: CALCULATOR_TITLE_MAX, "/tools/exam-paper-shuffler/": SHUFFLER_TITLE_MAX}.get(path, 60))
                self.assertNotRegex(title, DASHES)
                self.assertNotIn(title, seen, f"{path} and {seen.get(title)} share a title")
            seen[title] = path

    def test_each_description_is_under_155_characters_and_unique(self):
        seen = {}
        for path, page in self.pages.items():
            (description,) = meta(page, "name", "description")
            with self.subTest(path=path):
                self.assertGreaterEqual(len(description), 40)
                self.assertLess(len(description), 155)
                self.assertNotRegex(description, DASHES)
                self.assertNotIn(description, seen, f"{path} and {seen.get(description)} share a description")
            seen[description] = path

    def test_one_h1_first_and_no_heading_level_skipped(self):
        for path, page in self.pages.items():
            levels = [int(n) for n in re.findall(r"<h([1-6])\b", page)]
            with self.subTest(path=path):
                self.assertEqual(levels.count(1), 1)
                self.assertEqual(levels[0], 1)
                for before, after in zip(levels, levels[1:]):
                    self.assertLessEqual(after, before + 1, levels)

    def test_one_canonical_address_that_is_the_page_itself_on_www(self):
        for path, page in self.pages.items():
            with self.subTest(path=path):
                self.assertEqual(re.findall(r'<link rel="canonical" href="([^"]*)">', page), [f"https://{SITE}{path}"])
                self.assertEqual(meta(page, "property", "og:url"), [f"https://{SITE}{path}"])

    def test_open_graph_and_twitter_tags_are_all_there(self):
        for path, page in self.pages.items():
            with self.subTest(path=path):
                (title,) = [html.unescape(t) for t in re.findall(r"<title>([^<]*)</title>", page)]
                (description,) = meta(page, "name", "description")
                self.assertEqual(meta(page, "property", "og:title"), [title])
                self.assertEqual(meta(page, "property", "og:description"), [description])
                self.assertEqual(meta(page, "property", "og:site_name"), ["Classnode"])
                self.assertEqual(meta(page, "property", "og:type"), ["article" if path == POST else "website"])
                self.assertEqual(meta(page, "name", "twitter:card"), ["summary_large_image"])
                self.assertEqual(meta(page, "name", "twitter:title"), [title])
                self.assertEqual(meta(page, "name", "twitter:description"), [description])
                (image,) = meta(page, "property", "og:image")
                self.assertEqual(meta(page, "name", "twitter:image"), [image])
                self.assertTrue(image.startswith(f"https://{SITE}/"), image)
                self.assertEqual(meta(page, "property", "og:image:width"), ["1200"])
                self.assertEqual(meta(page, "property", "og:image:height"), ["630"])
                self.assertTrue(meta(page, "property", "og:image:alt")[0].strip())
                self.assertTrue(meta(page, "name", "twitter:image:alt")[0].strip())

    def test_the_share_picture_of_a_page_without_one_is_1200_by_630_and_real(self):
        page = self.pages["/pricing/"]
        (image,) = meta(page, "property", "og:image")
        path = served_files()[image.removeprefix(f"https://{SITE}")]
        with Image.open(STATIC / path) as picture:
            self.assertEqual(picture.size, (1200, 630))

    def test_a_posts_picture_is_its_own_cover_at_1200_by_630(self):
        (image,) = meta(self.pages[POST], "property", "og:image")
        response = self.site(image.removeprefix(f"https://{SITE}"))
        body = b"".join(response.streaming_content) if response.streaming else response.content
        with Image.open(io.BytesIO(body)) as picture:
            self.assertEqual(picture.size, (1200, 630))

    def test_the_blog_editor_holds_a_writer_under_the_limits(self):
        from blog.forms import PostForm
        from blog.models import SEO_DESCRIPTION_LIMIT, SEO_TITLE_LIMIT

        self.assertEqual((SEO_TITLE_LIMIT, SEO_DESCRIPTION_LIMIT), (59, 154))
        form = PostForm({"seo_title": "t" * 60, "seo_description": "d" * 155})
        self.assertFalse(form.is_valid())
        self.assertEqual(set(form.errors), {"seo_title", "seo_description"})
        self.assertTrue(PostForm({"seo_title": "t" * 59, "seo_description": "d" * 154}).is_valid())
