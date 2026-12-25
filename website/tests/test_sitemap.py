"""`/sitemap.xml` and the files it names: every public page and published post, each with the date it last changed."""

import re
from datetime import datetime, timezone as dt_timezone
from unittest import mock
from xml.etree import ElementTree

from django.utils import timezone

from blog import workflow
from blog.tests.fixtures import BlogSetUp
from website.tests.sitemaps import sitemap_xml
from website.tests.test_homepage import PORTAL, SITE
from website.views import LASTMOD, pages, public_pages

NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}


class TheSitemapTests(BlogSetUp):
    def entries(self):
        for path in ("/sitemap.xml", "/sitemap-pages.xml", "/sitemap-blog.xml", "/sitemap-tools.xml"):
            response = self.site(path)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "application/xml; charset=utf-8")
        root = ElementTree.fromstring(sitemap_xml(self.site))
        return [(u.find("s:loc", NS).text, u.find("s:lastmod", NS).text) for u in root.findall("s:url", NS)]

    def test_it_is_valid_xml_in_the_sitemap_namespace_with_a_loc_and_lastmod_for_each(self):
        index = ElementTree.fromstring(self.site("/sitemap.xml").content)
        self.assertEqual(index.tag, "{http://www.sitemaps.org/schemas/sitemap/0.9}sitemapindex")
        for entry in index.findall("s:sitemap", NS):
            self.assertEqual([child.tag.split("}")[1] for child in entry], ["loc", "lastmod"])
        for path in ("/sitemap-pages.xml", "/sitemap-blog.xml", "/sitemap-tools.xml"):
            root = ElementTree.fromstring(self.site(path).content)
            self.assertEqual(root.tag, "{http://www.sitemaps.org/schemas/sitemap/0.9}urlset")
            for url in root.findall("s:url", NS):
                self.assertEqual([child.tag.split("}")[1] for child in url], ["loc", "lastmod"])

    def test_every_address_is_https_on_www_with_no_query_or_fragment(self):
        for loc, _ in self.entries():
            with self.subTest(loc=loc):
                self.assertRegex(loc, rf"^https://{re.escape(SITE)}/[^?#]*$")

    def test_every_lastmod_is_a_real_date_that_is_not_in_the_future(self):
        today = timezone.localdate().isoformat()
        for loc, modified in self.entries():
            with self.subTest(loc=loc):
                self.assertRegex(modified, r"^\d{4}-\d{2}-\d{2}$")
                datetime.strptime(modified, "%Y-%m-%d")
                self.assertLessEqual(modified, today)

    def test_every_page_has_a_date_in_the_one_table_and_the_table_has_no_stranger(self):
        self.assertEqual(set(LASTMOD), set(pages()))
        self.assertEqual({loc for loc, _ in self.entries()}, {f"https://{SITE}{p}" for p in self.page_paths()})

    def page_paths(self):
        from django.urls import reverse

        return [reverse(name, urlconf="urls_site") for name in public_pages()]

    def test_each_page_is_listed_once(self):
        locs = [loc for loc, _ in self.entries()]
        self.assertEqual(len(locs), len(set(locs)))

    def test_the_pages_dates_are_the_tables(self):
        by_loc = dict(self.entries())
        for name in public_pages():
            if name == "site-blog":
                continue
            path = self.page_paths()[public_pages().index(name)]
            with self.subTest(name=name):
                self.assertEqual(by_loc[f"https://{SITE}{path}"], LASTMOD[name])

    def test_a_posts_date_is_the_day_it_last_changed_by_the_sites_clock(self):
        with mock.patch("django.utils.timezone.now", return_value=datetime(2026, 11, 20, 23, 30, tzinfo=dt_timezone.utc)):
            post = self.published(slug="changed-late")
        by_loc = dict(self.entries())
        # 23:30 UTC is already the 21st in Lagos.
        self.assertEqual(by_loc[f"https://{SITE}/blog/changed-late/"], "2026-11-21")
        with mock.patch("django.utils.timezone.now", return_value=datetime(2026, 11, 25, 9, 0, tzinfo=dt_timezone.utc)):
            workflow.save(self.editor, self.reload(post), {"summary": "A new summary for the post."})
        by_loc = dict(self.entries())
        self.assertEqual(by_loc[f"https://{SITE}/blog/changed-late/"], "2026-11-25")

    def test_the_blog_index_is_as_new_as_its_newest_post(self):
        with mock.patch("django.utils.timezone.now", return_value=datetime(2099, 1, 5, 9, 0, tzinfo=dt_timezone.utc)):
            self.published(slug="far-future")
        by_loc = dict(self.entries())
        self.assertEqual(by_loc[f"https://{SITE}/blog/"], "2099-01-05")

    def test_drafts_and_posts_in_review_are_never_listed(self):
        self.draft(slug="a-draft-post")
        self.in_review(slug="a-post-in-review")
        listed = " ".join(loc for loc, _ in self.entries())
        self.assertNotIn("a-draft-post", listed)
        self.assertNotIn("a-post-in-review", listed)

    def test_the_legal_pages_are_in_it(self):
        """Since 25 December 2026, the owner's decision."""
        listed = [loc for loc, _ in self.entries()]
        self.assertEqual(sum("/privacy/" in loc for loc in listed), 1)
        self.assertEqual(sum("/terms/" in loc for loc in listed), 1)

    def test_no_private_host_is_in_it_and_it_is_the_sites_alone(self):
        listed = " ".join(loc for loc, _ in self.entries())
        for host in (PORTAL, "sunrise.classnode.testserver"):
            self.assertNotIn(host, listed)
        for host in (PORTAL, "sunrise.classnode.testserver"):
            self.assertNotEqual(self.client.get("/sitemap.xml", HTTP_HOST=host).status_code, 200)

    def test_the_robots_txt_points_to_the_index_and_each_file(self):
        robots = self.site("/robots.txt").content.decode()
        for name in ("sitemap", "sitemap-pages", "sitemap-blog", "sitemap-tools"):
            self.assertIn(f"Sitemap: https://{SITE}/{name}.xml\n", robots)
