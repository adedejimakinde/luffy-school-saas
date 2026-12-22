"""The links from the most read pages to the buyer pages, and no link to the bare domain."""

import importlib
import json
import re
from html import unescape

from django.apps import apps
from django.urls import reverse

from blog import extras, workflow
from blog.tests.fixtures import BlogSetUp
from website.tests.sitemaps import sitemap_xml
from website.tests.test_homepage import SITE
from website.tests.test_indexing import PUBLIC_NAMES
from website.views import LASTMOD

migration = importlib.import_module("blog.migrations.0004_www_links_and_buyer_links")

BARE = re.compile(r"(?:https?:)?//classnode\.co(?![\w-]|\.\w)", re.I)
CALCULATE = migration.CALCULATE
SSS, OGUN, BEST = migration.TEMPLATE_CHANGED
LD = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)


class BuyerLinkTests(BlogSetUp):
    def setUp(self):
        for slug in (CALCULATE, SSS, OGUN, BEST):
            self.published(slug=slug)

    def page(self, path):
        response = self.site(path)
        self.assertEqual(response.status_code, 200, path)
        return response.content.decode()

    def test_changed_pages_have_one_h1_their_canonical_and_valid_json_ld(self):
        paths = [f"/blog/{s}/" for s in (CALCULATE, SSS, OGUN, BEST)] + ["/tools/class-position-calculator/"]
        for path in paths:
            with self.subTest(path=path):
                page = self.page(path)
                self.assertEqual(page.count("<h1"), 1)
                self.assertIn(f'<link rel="canonical" href="https://{SITE}{path}">', page)
                for data in LD.findall(page):
                    json.loads(data)

    def test_the_buyer_links_are_there_and_resolve(self):
        calculator = self.page("/tools/class-position-calculator/")
        self.assertRegex(calculator, r'href="/result-computation-software/">See result computation in Classnode<')
        self.assertIn('href="/pricing/">See pricing<', calculator)
        self.assertIn(f'"dateModified": "{LASTMOD["site-tool-class-position"]}"', calculator.replace('":"', '": "'))
        for slug in (SSS, OGUN):
            page = self.page(f"/blog/{slug}/")
            block = page.index("Still working this out by hand every term?")
            self.assertLess(block, page.index("Related on Classnode"))
            self.assertIn('href="/result-computation-software/">See how it works<', page)
            self.assertIn("₦1,500 per student per term", page)
        for slug in (CALCULATE, BEST):
            self.assertNotIn("Still working this out", self.page(f"/blog/{slug}/"))
        for path in ("/result-computation-software/", "/pricing/"):
            self.page(path)

    def test_the_questions_shown_are_the_questions_given_to_search_engines(self):
        page = self.page(f"/blog/{BEST}/")
        shown = [(unescape(q), unescape(a)) for q, a in
                 re.findall(r"<summary>(.*?)</summary>\s*<p>(.*?)</p>", page, re.S)]
        graph = json.loads(LD.search(page).group(1))["@graph"]
        (faq,) = [node for node in graph if node["@type"] == "FAQPage"]
        given = [(q["name"], q["acceptedAnswer"]["text"]) for q in faq["mainEntity"]]
        self.assertEqual(len(shown), 4)
        self.assertEqual(shown, given)

    def test_the_two_screenshots_are_lazy_sized_webp(self):
        page = self.page(f"/blog/{BEST}/")
        shots = [tag for tag in re.findall(r"<img\b[^>]*>", page) if "/website/shots/" in tag]
        self.assertEqual(len(shots), 2)
        for tag in shots:
            for needed in ('loading="lazy"', 'width="640"', 'height="400"', 'alt="', ".webp"):
                self.assertIn(needed, tag)

    def test_no_public_page_or_post_links_to_the_bare_domain(self):
        post = self.published(slug="a-bare-link")
        workflow.save(self.editor, post, {"body": "[one](https://classnode.co) and <http://classnode.co/pricing/>."})
        paths = [f"/blog/{s}/" for s in (CALCULATE, SSS, OGUN, BEST, "a-bare-link")] + [
            "/blog/", "/facts/", "/privacy/", "/terms/", "/llms.txt", "/llms-full.txt",
        ]
        paths += [reverse(name, urlconf="urls_site") for name in PUBLIC_NAMES]
        for path in paths:
            with self.subTest(path=path):
                self.assertNotRegex(self.page(path), BARE)
        self.assertNotRegex(sitemap_xml(self.site), BARE)


class TheMigrationTests(BlogSetUp):
    def test_it_rewrites_the_posts_and_is_safe_to_run_twice(self):
        post = self.published(slug=CALCULATE)
        post.body = (
            "Your first term is completely free.\n\n[classnode.co](https://classnode.co) "
            "[pricing](https://classnode.co/pricing/) yourschool.classnode.co hello@classnode.co "
            "https://app.classnode.co/x Classnode (classnode.co)."
        )
        post.html = '<p>Your first term is completely free.</p><a href="https://classnode.co">classnode.co</a>'
        post.save()
        migration.relink(apps, None)
        post.refresh_from_db()
        first = (post.body, post.html, post.updated_at)
        self.assertNotRegex(post.body + post.html, BARE)
        self.assertIn("[www.classnode.co](https://www.classnode.co/) [pricing](/pricing/)", post.body)
        self.assertIn("yourschool.classnode.co hello@classnode.co https://app.classnode.co/x", post.body)
        self.assertIn("Classnode (www.classnode.co).", post.body)
        self.assertIn("[result computation software](/result-computation-software/)", post.body)
        self.assertIn('<a href="/pricing/" rel="noopener noreferrer">first term free</a>', post.html)
        self.assertIn('<a href="https://www.classnode.co/">www.classnode.co</a>', post.html)
        self.assertEqual(extras.PROPRIETOR, {SSS, OGUN})
        migration.relink(apps, None)
        post.refresh_from_db()
        self.assertEqual(first, (post.body, post.html, post.updated_at))
