"""What a search engine may and may not index: the public list stays open, the private list stays shut.

**The public list** (`PUBLIC_NAMES`, plus every published blog post) is the
marketing site on `www.`: the homepage, pricing, the questions, about, the facts
page, the blog and the solution pages. Each answers 200, carries no `noindex` (in
a header or in the page), names itself canonical and is in the sitemap with a
date. A change that puts `noindex` on any of them fails here.

**The private list** (`PRIVATE`) is everything behind a login or a door: the
portal and its sign-in and password reset pages, a school's dashboard, its result
checker, the CBT door `/sit/`, a demo school and a school's own website host. Each
says `noindex, nofollow` in a header, says it in the page too when it is a page,
and is nowhere in the sitemap. A change that loses it on any of them fails here.

The privacy notice and the terms are in neither list: they are `noindex` and out
of the sitemap while the lawyer's wording is awaited (`website.views.LEGAL_IN_DRAFT`),
and a test below holds them to that.
"""

import os
import re
from unittest import mock
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree

from django.db import connection
from django.http import HttpResponse

from blog.tests.fixtures import SCHOOLS, BlogSetUp
from website.tests.sitemaps import sitemap_xml
from schools.models import Domain
from schools.paths import NEVER_INDEXED, robots_path
from schools.tests.tenants import make_school
from website.crawlers import NOINDEX, PRIVATE_PATHS
from website.views import LEGAL_PAGES, public_pages

SITE = "www.classnode.testserver"
PORTAL = "app.classnode.testserver"
SUNRISE = "sunrise.classnode.testserver"
DEMO = "crestfield-demo.classnode.testserver"

#: The public list, by route name: written out, so a page quietly dropped from
#: `public_pages()` is a failure here and not a smaller list.
PUBLIC_NAMES = [
    "site-home",
    "site-pricing",
    "site-faq",
    "site-about",
    "site-facts",
    "site-blog",
    "site-tools",
    "site-tool-class-position",
    "site-tool-exam-paper-shuffler",
    "site-tool-result-sheet",
    "site-tool-comments",
    "site-cbt-practice",
    "site-cbt-practice-mock",
    "site-cbt-practice-use-of-english",
    "site-cbt-practice-mathematics",
    "site-cbt-practice-physics",
    "site-cbt-practice-chemistry",
    "site-cbt-practice-biology",
    "site-cbt-practice-economics",
    "site-cbt-practice-government",
    "site-cbt-practice-literature-in-english",
    "site-cbt-practice-commerce",
    "site-cbt-practice-principles-of-accounts",
    "site-cbt-practice-geography",
    "site-cbt-practice-christian-religious-studies",
    "site-cbt-practice-islamic-studies",
    "site-cbt-practice-agricultural-science",
    "site-result-computation",
    "site-cbt",
    "site-school-result-checker",
    "site-fees",
    "site-school-website",
    "site-lagos",
    "site-excel-vs-software",
    "site-accounting",
    "site-admissions",
    "site-timetable",
    "site-attendance",
    "site-id-cards",
    "site-app",
    "site-nursery-primary",
    "site-best-software",
    "site-cbt-centre",
    "site-ibadan",
    "site-ibadan-cbt",
    "site-ibadan-results",
    "site-ibadan-website",
]

#: `(host, path)` of everything private. A path under a host that has no route for
#: it (a 404) is still noindex: the rule is the host's, not the page's.
PRIVATE = [
    # The portal: Classnode's own doors, the platform's screens and the admin.
    (PORTAL, "/"),
    (PORTAL, "/sign-in/"),
    (PORTAL, "/staff-sign-in/"),
    (PORTAL, "/forgot-password/"),
    (PORTAL, "/reset-password/not-a-real-token/"),
    (PORTAL, "/write/sign-in/"),
    (PORTAL, "/write/"),
    (PORTAL, "/platform/"),
    (PORTAL, "/platform/handover/"),
    (PORTAL, "/admin/"),
    # A school: its website host, its dashboard, its doors and everything behind them.
    (SUNRISE, "/"),
    (SUNRISE, "/home/"),
    (SUNRISE, "/sign-in/"),
    (SUNRISE, "/staff-sign-in/"),
    (SUNRISE, "/forgot-password/"),
    (SUNRISE, "/reset-password/not-a-real-token/"),
    (SUNRISE, "/check/"),
    (SUNRISE, "/sit/"),
    (SUNRISE, "/cards/"),
    (SUNRISE, "/register/"),
    (SUNRISE, "/fees/"),
    (SUNRISE, "/results/"),
    (SUNRISE, "/tests/"),
    (SUNRISE, "/about/"),
    (SUNRISE, "/admissions/"),
    (SUNRISE, "/sitemap.xml"),
    # A demo school is a school like any other.
    (DEMO, "/"),
    (DEMO, "/sign-in/"),
    (DEMO, "/staff-sign-in/"),
    (DEMO, "/check/"),
    (DEMO, "/sit/"),
    # A host nobody owns.
    ("nobody.classnode.testserver", "/"),
]

ROBOTS_META = re.compile(r'<meta name="robots" content="([^"]*)">')
#: What a public page says to search engines, in its own meta tag.
INDEX = "index, follow"
LASTMOD = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def assert_open(test, response):
    """`response` is a page a search engine may index: 200, no header and no meta tag saying otherwise."""
    test.assertEqual(response.status_code, 200)
    test.assertFalse(response.has_header("X-Robots-Tag"), response.get("X-Robots-Tag"))
    page = response.content.decode()
    # A page says so in so many words; a file (the sitemap, robots.txt, llms.txt) has no meta tag.
    test.assertEqual(ROBOTS_META.findall(page), [INDEX] if "<html" in page else [])
    test.assertNotRegex(page.lower(), r"noindex")


def assert_shut(test, response):
    """`response` tells a search engine to leave it alone, in its header and, if it is a page, in its markup."""
    test.assertEqual(response["X-Robots-Tag"], NOINDEX)
    if response.status_code == 200 and response["Content-Type"].startswith("text/html"):
        test.assertEqual(ROBOTS_META.findall(response.content.decode()), [NOINDEX])


class IndexingSetUp(BlogSetUp):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        with mock.patch.dict(os.environ, {"DEMO_SERVER": "1"}):
            demo = make_school("Crestfield Demo College", "crestfield-demo", "crestfield_demo")
        Domain.objects.create(tenant=demo, domain=DEMO, is_primary=True)
        connection.set_schema_to_public()

    def sitemap(self):
        root = ElementTree.fromstring(sitemap_xml(self.site))
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        return {
            url.find("s:loc", ns).text: url.find("s:lastmod", ns).text
            for url in root.findall("s:url", ns)
        }


class ThePublicListStaysOpenTests(IndexingSetUp):
    def setUp(self):
        self.post = self.published(slug="a-public-post")
        self.in_sitemap = self.sitemap()

    def addresses(self):
        from django.urls import reverse

        paths = [reverse(name, urlconf="urls_site") for name in PUBLIC_NAMES]
        return [*paths, "/blog/a-public-post/"]

    def test_the_list_is_what_the_site_says_is_public(self):
        self.assertEqual(sorted(public_pages()), sorted(PUBLIC_NAMES))

    def test_every_public_page_answers_200_with_no_noindex_anywhere(self):
        for path in self.addresses():
            with self.subTest(path=path):
                assert_open(self, self.site(path))

    def test_every_public_page_is_in_the_sitemap_with_a_date_and_is_its_own_canonical(self):
        for path in self.addresses():
            url = f"https://{SITE}{path}"
            with self.subTest(path=path):
                self.assertIn(url, self.in_sitemap)
                self.assertRegex(self.in_sitemap[url], LASTMOD)
                self.assertIn(f'<link rel="canonical" href="{url}">', self.site(path).content.decode())

    def test_the_sitemap_lists_those_and_nothing_else(self):
        self.assertEqual(
            sorted(self.in_sitemap), sorted(f"https://{SITE}{path}" for path in self.addresses())
        )

    def test_robots_txt_lets_every_named_crawler_fetch_each_of_them(self):
        robots = RobotFileParser()
        robots.parse(self.site("/robots.txt").content.decode().splitlines())
        for agent in ("Googlebot", "Bingbot", "GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot",
                      "Claude-SearchBot", "PerplexityBot", "Google-Extended", "SomeOtherBot"):
            for path in self.addresses():
                with self.subTest(agent=agent, path=path):
                    self.assertTrue(robots.can_fetch(agent, f"https://{SITE}{path}"))

    def test_a_post_that_is_taken_down_is_gone_from_all_three(self):
        from blog import workflow

        workflow.unpublish(self.editor, self.post)
        self.assertEqual(self.site("/blog/a-public-post/").status_code, 404)
        self.assertNotIn(f"https://{SITE}/blog/a-public-post/", self.sitemap())


class ThePrivateListStaysShutTests(IndexingSetUp):
    def get_private(self, host, path):
        self.client.logout()
        return self.client.get(path, HTTP_HOST=host)

    def test_every_private_page_says_noindex_in_its_header(self):
        for host, path in PRIVATE:
            with self.subTest(host=host, path=path):
                self.assertEqual(self.get_private(host, path)["X-Robots-Tag"], NOINDEX)

    def test_and_in_the_page_itself_when_it_is_a_page(self):
        shown = 0
        for host, path in PRIVATE:
            response = self.get_private(host, path)
            if response.status_code == 200 and response["Content-Type"].startswith("text/html"):
                shown += 1
                with self.subTest(host=host, path=path):
                    self.assertEqual(ROBOTS_META.findall(response.content.decode()), [NOINDEX])
        self.assertGreater(shown, 8, "the sign-in, reset and door pages are pages")

    def test_a_signed_in_dashboard_says_noindex_too(self):
        teacher = self.teachers[SUNRISE]
        self.as_(teacher)
        response = self.client.get("/home/", HTTP_HOST=SUNRISE)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Robots-Tag"], NOINDEX)
        self.assertEqual(ROBOTS_META.findall(response.content.decode()), [NOINDEX])

    def test_none_is_in_the_sitemap_or_robots_open(self):
        listed = self.sitemap()
        for host, path in PRIVATE:
            with self.subTest(host=host, path=path):
                self.assertNotIn(f"https://{host}{path}", listed)
                self.assertNotIn(host, " ".join(listed))
        for host in (PORTAL, SUNRISE, DEMO):
            robots = RobotFileParser()
            robots.parse(self.get_private(host, "/robots.txt").content.decode().splitlines())
            for agent in ("Googlebot", "GPTBot", "ClaudeBot"):
                with self.subTest(host=host, agent=agent):
                    self.assertFalse(robots.can_fetch(agent, f"https://{host}/"))
                    self.assertFalse(robots.can_fetch(agent, f"https://{host}/sit/"))

    def test_the_public_sites_own_robots_txt_shuts_every_private_path_too(self):
        body = self.site("/robots.txt").content.decode()
        robots = RobotFileParser()
        robots.parse(body.splitlines())
        for name in sorted(NEVER_INDEXED):
            if "." in name:
                continue
            with self.subTest(path=name):
                self.assertIn(f"Disallow: {robots_path(name)}\n", body)
                self.assertFalse(robots.can_fetch("Googlebot", f"https://{SITE}{robots_path(name)}x"))
        self.assertEqual(len(PRIVATE_PATHS), len(set(PRIVATE_PATHS)))

    def test_the_sites_own_host_serves_none_of_the_private_pages(self):
        for path in ("/sign-in/", "/staff-sign-in/", "/forgot-password/", "/check/", "/sit/", "/home/",
                     "/admin/", "/platform/", "/write/", "/api/csrf/"):
            with self.subTest(path=path):
                self.assertEqual(self.site(path).status_code, 404)


class TheLegalPagesWaitForTheLawyerTests(IndexingSetUp):
    """In neither list: noindex and out of the sitemap while `LEGAL_IN_DRAFT`, and in both once it is flipped."""

    def test_in_draft_they_are_noindex_and_not_in_the_sitemap(self):
        listed = self.sitemap()
        for path in ("/privacy/", "/terms/"):
            with self.subTest(path=path):
                response = self.site(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["X-Robots-Tag"], NOINDEX)
                self.assertEqual(ROBOTS_META.findall(response.content.decode()), [NOINDEX])
                self.assertNotIn(f"https://{SITE}{path}", listed)
        self.assertEqual(LEGAL_PAGES, {"site-privacy", "site-terms"})

    def test_once_final_they_are_public_like_the_rest(self):
        with mock.patch("website.views.LEGAL_IN_DRAFT", False):
            listed = self.sitemap()
            for path in ("/privacy/", "/terms/"):
                with self.subTest(path=path):
                    response = self.site(path)
                    self.assertFalse(response.has_header("X-Robots-Tag"))
                    self.assertEqual(ROBOTS_META.findall(response.content.decode()), [INDEX])
                    self.assertIn(f"https://{SITE}{path}", listed)


class TheControlsTests(IndexingSetUp):
    """The checks above can fail: a public page that gains `noindex`, or a private one that loses it, is caught."""

    def test_a_public_page_with_noindex_in_its_header_fails(self):
        response = HttpResponse("<h1>Pricing</h1>")
        response["X-Robots-Tag"] = NOINDEX
        with self.assertRaises(AssertionError):
            assert_open(self, response)

    def test_a_public_page_with_noindex_in_its_markup_fails(self):
        response = HttpResponse(f'<meta name="robots" content="{NOINDEX}"><h1>Pricing</h1>')
        with self.assertRaises(AssertionError):
            assert_open(self, response)

    def test_a_private_page_without_noindex_fails(self):
        with self.assertRaises(KeyError):
            assert_shut(self, HttpResponse("<h1>Sign in</h1>"))
        response = HttpResponse("<h1>Sign in</h1>")
        response["X-Robots-Tag"] = NOINDEX
        with self.assertRaises(AssertionError):
            assert_shut(self, response)  # the header is there, the page's own tag is not

    def test_the_real_pages_pass_the_same_checks(self):
        assert_open(self, self.site("/pricing/"))
        assert_shut(self, self.get_private(SUNRISE, "/sit/"))
        assert_shut(self, self.get_private(PORTAL, "/staff-sign-in/"))

    def get_private(self, host, path):
        self.client.logout()
        return self.client.get(path, HTTP_HOST=host)

    def test_the_private_list_covers_the_school_door_and_the_exam_door(self):
        paths = {path for _, path in PRIVATE}
        for needed in ("/sit/", "/check/", "/sign-in/", "/forgot-password/", "/home/"):
            self.assertIn(needed, paths)
        self.assertEqual({host for host, _ in PRIVATE} & {SUNRISE, DEMO, PORTAL}, {SUNRISE, DEMO, PORTAL})
        self.assertEqual(SCHOOLS[0][1], "sunrise")
