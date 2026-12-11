"""`https://www.classnode.co` is the only public address, under its real names.

Every other test file uses `*.classnode.testserver`; this one runs the public
site, the portal and a school under the production hostnames, so what it holds
is the thing a crawler sees: the bare domain is a single 301 to `www.` with the
path and query kept, every public page, the sitemap, robots.txt, `/llms.txt` and
the structured data name `https://www.classnode.co` and nothing else, and
`app.` and a school's subdomain are not touched.
"""

import json
import re

from django.test import override_settings

from blog.tests.fixtures import BlogSetUp
from website.tests.sitemaps import sitemap_xml
from schools.models import Domain
from website.crawlers import site_url
from website.tests.test_seo import INDEXED_PATHS, PAGE_PATHS

ORIGIN = "https://www.classnode.co"
WWW, BARE, APP, SCHOOL = "www.classnode.co", "classnode.co", "app.classnode.co", "sunrise.classnode.co"


@override_settings(
    SITE_HOST=WWW,
    CANONICAL_ORIGIN=ORIGIN,
    ALLOWED_HOSTS=[".classnode.co", "testserver"],
    SECURE_SSL_REDIRECT=True,
)
class TheOneOriginTests(BlogSetUp):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        portal = Domain.objects.get(domain="app.classnode.testserver").tenant
        Domain.objects.create(tenant=portal, domain=APP, is_primary=False)
        school = next(iter(cls.schools.values()))
        Domain.objects.create(tenant=school, domain=SCHOOL, is_primary=False)

    def www(self, path, host=WWW, **extra):
        self.client.logout()
        return self.client.get(path, HTTP_HOST=host, secure=True, **extra)

    def pages(self):
        return [path for path in INDEXED_PATHS.values()]

    # -- the redirect ----------------------------------------------------------

    def test_the_bare_host_is_one_301_to_www_with_the_path_and_query(self):
        for path in ("/", "/school-website-design/", "/pricing/?utm_source=x&a=1", "/blog/a-post/", "/sitemap.xml"):
            for secure in (True, False):
                with self.subTest(path=path, secure=secure):
                    response = self.client.get(path, HTTP_HOST=BARE, secure=secure)
                    self.assertEqual(response.status_code, 301)
                    self.assertEqual(response["Location"], f"{ORIGIN}{path}")

    def test_the_redirect_needs_no_tenant_and_no_domain_row(self):
        self.assertFalse(Domain.objects.filter(domain__in=[BARE, WWW]).exists())
        self.assertEqual(self.client.get("/", HTTP_HOST=BARE, secure=True).status_code, 301)

    def test_plain_http_goes_straight_to_https_www(self):
        for host in (BARE, WWW):
            with self.subTest(host=host):
                response = self.client.get("/pricing/?x=1", HTTP_HOST=host, secure=False)
                self.assertEqual((response.status_code, response["Location"]), (301, f"{ORIGIN}/pricing/?x=1"))

    def test_www_is_not_redirected(self):
        for path in self.pages():
            with self.subTest(path=path):
                self.assertEqual(self.www(path).status_code, 200)

    def test_the_portal_and_a_school_are_not_redirected(self):
        for host in (APP, SCHOOL):
            with self.subTest(host=host):
                response = self.www("/", host=host)
                self.assertNotEqual(response.status_code, 301)
                self.assertFalse(response.get("Location", "").startswith(ORIGIN))
                self.assertNotIn(ORIGIN, self.www("/sign-in/", host=host).content.decode())

    def test_the_portal_still_answers_its_own_pages(self):
        self.assertEqual(self.www("/sign-in/", host=APP).status_code, 200)
        self.assertEqual(self.www("/", host=APP)["Location"], "/staff-sign-in/")

    # -- the tenant mapping ----------------------------------------------------

    def test_www_serves_the_site_even_with_a_domain_row_left_on_the_bare_domain(self):
        """django-tenants looks `www.classnode.co` up as `classnode.co`; a row there must not win."""
        portal = Domain.objects.get(domain=APP).tenant
        Domain.objects.create(tenant=portal, domain=BARE, is_primary=False)
        response = self.www("/pricing/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(f'<link rel="canonical" href="{ORIGIN}/pricing/">', response.content.decode())
        self.assertEqual(self.www("/admin/").status_code, 404, "the site is not the portal")
        self.assertEqual(self.www("/sign-in/").status_code, 404)

    def test_www_serves_the_site_and_not_the_portal(self):
        self.assertEqual(self.www("/sign-in/").status_code, 404)
        self.assertEqual(self.www("/staff-sign-in/").status_code, 404)

    # -- one origin ------------------------------------------------------------

    def test_every_public_page_canonical_starts_with_www(self):
        for path in self.pages():
            with self.subTest(path=path):
                page = self.www(path).content.decode()
                canonical = re.findall(r'<link rel="canonical" href="([^"]*)">', page)
                self.assertEqual(canonical, [f"{ORIGIN}{path}"])
                self.assertTrue(canonical[0].startswith(f"{ORIGIN}/"))
                self.assertIn(f'<meta property="og:url" content="{canonical[0]}">', page)

    def test_a_blog_post_and_the_blog_index_canonical_are_on_www(self):
        self.published(slug="on-www")
        for path in ("/blog/", "/blog/on-www/"):
            with self.subTest(path=path):
                page = self.www(path).content.decode()
                self.assertEqual(re.findall(r'<link rel="canonical" href="([^"]*)">', page), [f"{ORIGIN}{path}"])

    def test_no_public_page_names_the_bare_host_as_an_address(self):
        bare = re.compile(r'https?://classnode\.co(?![.\w-])')
        self.published(slug="on-www")
        for path in (*self.pages(), "/blog/on-www/", "/sitemap.xml", "/robots.txt", "/llms.txt", "/llms-full.txt"):
            with self.subTest(path=path):
                response = self.www(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(bare.findall(response.content.decode()), [])

    def test_the_structured_data_urls_and_ids_are_on_www(self):
        for path in self.pages():
            with self.subTest(path=path):
                page = self.www(path).content.decode()
                blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
                self.assertTrue(blocks)
                for block in blocks:
                    for node in json.loads(block)["@graph"]:
                        for key in ("url", "@id"):
                            if key in node:
                                self.assertTrue(node[key].startswith(ORIGIN), (key, node[key]))

    def test_the_sitemap_has_no_bare_host_url(self):
        self.published(slug="on-www")
        sitemap = sitemap_xml(self.www)
        locs = re.findall(r"<loc>([^<]*)</loc>", sitemap)
        self.assertIn(f"{ORIGIN}/blog/on-www/", locs)
        self.assertEqual([loc for loc in locs if not loc.startswith(f"{ORIGIN}/")], [])
        self.assertNotIn("https://classnode.co", sitemap)

    def test_robots_names_the_sitemap_on_www(self):
        body = self.www("/robots.txt").content.decode()
        self.assertEqual(re.findall(r"^Sitemap: (.*)$", body, re.M), [f"{ORIGIN}/{name}.xml" for name in ("sitemap", "sitemap-pages", "sitemap-blog", "sitemap-tools")])

    def test_llms_txt_addresses_are_absolute_on_www(self):
        for path in ("/llms.txt", "/llms-full.txt"):
            with self.subTest(path=path):
                body = self.www(path).content.decode()
                urls = re.findall(r"https?://(?:www\.)?classnode\.co[^\s)\]>\"',;]*", body)
                self.assertTrue(urls)
                self.assertEqual([url for url in urls if url != ORIGIN and not url.startswith(f"{ORIGIN}/")], [])

    def test_the_origin_is_the_setting_and_never_the_requests_host(self):
        self.assertEqual(site_url(), ORIGIN)
        with override_settings(ALLOWED_HOSTS=["*"]):
            # A port, or a Host header the site would still answer on, changes no address in the page.
            page = self.www("/pricing/", host=f"{WWW}:8443").content.decode()
        self.assertIn(f'<link rel="canonical" href="{ORIGIN}/pricing/">', page)
        self.assertNotIn("8443", page)
        self.assertEqual(set(PAGE_PATHS.values()) >= set(self.pages()), True)

    @override_settings(CANONICAL_ORIGIN="https://www.example.org")
    def test_changing_the_one_setting_moves_every_address(self):
        page = self.www("/pricing/").content.decode()
        self.assertIn('<link rel="canonical" href="https://www.example.org/pricing/">', page)
        self.assertNotIn(ORIGIN, page)
        sitemap = sitemap_xml(self.www)
        self.assertNotIn(ORIGIN, sitemap)
        self.assertIn("<loc>https://www.example.org/pricing/</loc>", sitemap)
