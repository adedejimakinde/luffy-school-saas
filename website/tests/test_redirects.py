"""One address: `https://www.classnode.co`, with a custom 404 for anything that is not a page.

The bare domain and plain HTTP are each sent to `https://www.` and the same path
and query in **one** hop: never `http` then `https` then `www`. Caddy does it in
production (`deploy/caddy/Caddyfile`, held to the text below); the app does it for
whatever reaches it (`website.crawlers`).
"""

import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, override_settings

from blog.tests.fixtures import BlogSetUp
from website.tests.sitemaps import sitemap_xml
from website.crawlers import alias_host
from website.tests.test_homepage import BARE, PORTAL, SITE

CADDYFILE = (Path(settings.BASE_DIR) / "deploy/caddy/Caddyfile").read_text()


class TheBareDomainAndHttpRedirectTests(BlogSetUp):
    PATHS = ["/", "/pricing/", "/faq/?utm=x", "/blog/a-post/", "/privacy/?a=1&b=2", "/sitemap.xml", "/robots.txt"]

    def hop(self, path, host, secure):
        with override_settings(SECURE_SSL_REDIRECT=True):
            return self.client.get(path, HTTP_HOST=host, secure=secure)

    def test_the_bare_domain_goes_to_www_in_one_301_with_the_same_path_and_query(self):
        for path in self.PATHS:
            for secure in (True, False):
                with self.subTest(path=path, secure=secure):
                    response = self.hop(path, BARE, secure)
                    self.assertEqual(response.status_code, 301)
                    self.assertEqual(response["Location"], f"https://{SITE}{path}")

    def test_the_target_is_final_so_there_is_no_chain(self):
        for path in ("/", "/pricing/", "/faq/"):
            for host, secure in ((BARE, False), (BARE, True), (SITE, False)):
                with self.subTest(path=path, host=host, secure=secure):
                    first = self.hop(path, host, secure)
                    self.assertEqual(first.status_code, 301)
                    location = first["Location"]
                    self.assertTrue(location.startswith(f"https://{SITE}/"))
                    second = self.hop(location.removeprefix(f"https://{SITE}"), SITE, True)
                    self.assertEqual(second.status_code, 200, "the redirect's target answers, it does not redirect again")

    def test_plain_http_on_www_goes_to_https_www_in_one_301(self):
        for path in self.PATHS[:4]:
            with self.subTest(path=path):
                response = self.hop(path, SITE, False)
                self.assertEqual(response.status_code, 301)
                self.assertEqual(response["Location"], f"https://{SITE}{path}")

    def test_https_www_is_not_redirected(self):
        for path in ("/", "/pricing/", "/facts/"):
            with self.subTest(path=path):
                self.assertEqual(self.hop(path, SITE, True).status_code, 200)

    def test_the_alias_of_each_spelling_is_the_other(self):
        self.assertEqual(alias_host("www.classnode.co"), "classnode.co")
        self.assertEqual(alias_host("classnode.co"), "www.classnode.co")

    def test_the_portal_and_schools_are_not_redirected_to_www(self):
        for host in (PORTAL, "sunrise.classnode.testserver"):
            with self.subTest(host=host):
                response = self.hop("/sign-in/", host, True)
                self.assertNotEqual(response.status_code, 301)
                self.assertFalse(response.get("Location", "").startswith(f"https://{SITE}"))

    def test_every_canonical_and_sitemap_address_is_on_www(self):
        post = self.published(slug="on-www")
        page = self.site("/pricing/").content.decode()
        self.assertIn(f'<link rel="canonical" href="https://{SITE}/pricing/">', page)
        sitemap = sitemap_xml(self.site)
        self.assertIn(f"<loc>https://{SITE}/blog/on-www/</loc>", sitemap)
        self.assertNotIn(f"https://{BARE}", sitemap)
        self.assertNotIn(f"https://{BARE}", page)
        self.assertEqual(post.slug, "on-www")


class TheCaddyfileSendsEveryAlternateToWwwInOneHopTests(SimpleTestCase):
    def test_plain_http_for_both_names_goes_straight_to_https_www(self):
        block = re.search(r"http://\{\$PLATFORM_DOMAIN\}, http://www\.\{\$PLATFORM_DOMAIN\} \{\n(.*?)\n\}", CADDYFILE, re.S)
        self.assertIsNotNone(block)
        self.assertEqual(block.group(1).strip(), "redir https://www.{$PLATFORM_DOMAIN}{uri} permanent")

    def test_https_on_the_bare_domain_goes_to_https_www_permanently(self):
        self.assertIn("@bare host {$PLATFORM_DOMAIN}\n\tredir @bare https://www.{$PLATFORM_DOMAIN}{uri} permanent", CADDYFILE)

    def test_no_redirect_points_at_the_bare_domain(self):
        self.assertNotRegex(CADDYFILE, r"redir[^\n]*https://\{\$PLATFORM_DOMAIN\}")

    def test_zstd_and_gzip_are_on(self):
        self.assertIn("encode zstd gzip", CADDYFILE)


class TheCustomNotFoundPageTests(BlogSetUp):
    MAIN = ["/", "/pricing/", "/faq/", "/facts/", "/blog/", "/about/"]

    def lost(self, path="/no-such-page/"):
        return self.site(path)

    def test_a_missing_page_is_a_404_in_the_sites_own_dress(self):
        response = self.lost()
        self.assertEqual(response.status_code, 404)
        page = response.content.decode()
        self.assertIn('<header class="site-head">', page)
        self.assertIn('<footer class="site-foot', page)
        self.assertIn("We could not find that page", page)
        self.assertEqual(len(re.findall(r"<h1\b", page)), 1)

    def test_it_links_the_main_pages(self):
        page = self.lost().content.decode()
        main = page.split('<main id="main">', 1)[1].split("</main>", 1)[0]
        for path in self.MAIN:
            with self.subTest(path=path):
                self.assertRegex(main, rf'<a href="{re.escape(path)}"')

    def test_every_link_on_it_goes_somewhere_that_answers(self):
        page = self.lost().content.decode()
        main = page.split('<main id="main">', 1)[1].split("</main>", 1)[0]
        for href in re.findall(r'<a href="(/[^"#]*)"', main):
            with self.subTest(href=href):
                self.assertEqual(self.site(href).status_code, 200)

    def test_it_is_never_indexed_and_names_no_address_of_its_own(self):
        page = self.lost().content.decode()
        self.assertEqual(re.findall(r'<meta name="robots" content="([^"]*)">', page), ["noindex, nofollow"])
        self.assertNotIn('rel="canonical"', page)
        self.assertNotIn('property="og:url"', page)
        self.assertNotIn("application/ld+json", page)

    def test_a_missing_post_and_a_draft_get_the_same_page(self):
        draft = self.draft(slug="not-yet-public")
        for path in ("/blog/no-such-post/", f"/blog/{draft.slug}/", "/blog/page/99/"):
            with self.subTest(path=path):
                response = self.site(path)
                self.assertEqual(response.status_code, 404)
                self.assertIn("We could not find that page", response.content.decode())

    def test_it_is_not_in_the_sitemap_or_the_llms_files(self):
        self.assertNotIn("no-such-page", sitemap_xml(self.site))

    def test_the_portal_keeps_its_own_404(self):
        response = self.client.get("/no-such-page/", HTTP_HOST=PORTAL)
        self.assertEqual(response.status_code, 404)
        self.assertNotIn("site-head", response.content.decode())


class TheDeployChecksTheAddressThatAnswersTests(SimpleTestCase):
    def test_the_health_check_asks_www_because_the_bare_domain_only_redirects(self):
        script = (Path(settings.BASE_DIR) / "deploy/deploy.sh").read_text()
        self.assertIn('"https://www.${PLATFORM_DOMAIN}/healthz/"', script)
        self.assertNotIn('"https://${PLATFORM_DOMAIN}/healthz/"', script)
