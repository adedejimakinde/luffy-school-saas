"""No broken internal link on the public site, and the footer links the pages that matter.

Every `href` that stays on the site (a path, or an address on `www.`) in every public page, the
404 page and a blog post is fetched and must answer 200 (a page, a file or the sitemap), never
a 404 and never a redirect, so no link adds a hop. Links to the portal's doors (`//app.`)
and to other sites are not fetched here.
"""

import re
from urllib.parse import urlsplit

from blog.tests.fixtures import BlogSetUp
from website.tests.test_homepage import SITE
from website.tests.test_indexing import PUBLIC_NAMES

HREF = re.compile(r'\bhref="([^"]*)"')
SRC = re.compile(r'\b(?:src|data-src)="(/[^"]*)"')


def internal(href):
    """The path to fetch for `href`, or `None` if it leaves the site or is not a page to fetch."""
    if href.startswith(("mailto:", "tel:", "#", "javascript:", "//")):
        return None
    parts = urlsplit(href)
    if parts.scheme and f"{parts.scheme}://{parts.netloc}" != f"https://{SITE}":
        return None
    return (parts.path or "/") + (f"?{parts.query}" if parts.query else "")


class NoInternalLinkIsBrokenTests(BlogSetUp):
    def setUp(self):
        from django.urls import reverse

        self.published(slug="a-live-post")
        self.paths = [reverse(name, urlconf="urls_site") for name in PUBLIC_NAMES] + [
            "/blog/a-live-post/", "/no-such-page/", "/privacy/", "/terms/",
        ]

    def links_of(self, path):
        page = self.site(path).content.decode()
        found = {internal(href) for href in HREF.findall(page)}
        found |= {internal(src) for src in SRC.findall(page)}
        return {link for link in found if link}

    def test_every_internal_link_on_every_public_page_answers_200_without_a_redirect(self):
        checked = set()
        for path in self.paths:
            for link in sorted(self.links_of(path)):
                if link in checked:
                    continue
                checked.add(link)
                with self.subTest(page=path, link=link):
                    response = self.site(link)
                    self.assertEqual(response.status_code, 200, f"{path} links to {link}")
        self.assertGreater(len(checked), 25)

    def test_the_anchors_the_pages_point_at_exist(self):
        """`/#demo`, `/#features` and the rest: the homepage has an element with that id."""
        home = self.site("/").content.decode()
        ids = set(re.findall(r'\bid="([^"]+)"', home))
        for path in self.paths:
            page = self.site(path).content.decode()
            for href in HREF.findall(page):
                if href.startswith("/#"):
                    with self.subTest(page=path, anchor=href):
                        self.assertIn(href[2:], ids)

    def test_no_link_goes_to_the_bare_domain_or_plain_http(self):
        for path in self.paths:
            page = self.site(path).content.decode()
            with self.subTest(path=path):
                self.assertNotRegex(page, r'href="https://classnode\.testserver')
                self.assertNotRegex(page, r'href="http://[^"]*classnode\.testserver')

    def test_the_footer_links_the_facts_pricing_faq_and_the_blog_on_every_page(self):
        for path in self.paths[:-3]:
            footer = self.site(path).content.decode().split('<footer class="site-foot', 1)[1]
            for needed in ("/facts/", "/pricing/", "/faq/", "/blog/"):
                with self.subTest(page=path, link=needed):
                    self.assertRegex(footer, rf'<a href="{needed}"')

    def test_the_404_links_the_same_pages_as_the_footer(self):
        footer = self.site("/no-such-page/").content.decode().split('<footer class="site-foot', 1)[1]
        for needed in ("/facts/", "/pricing/", "/faq/", "/blog/"):
            self.assertRegex(footer, rf'<a href="{needed}"')
