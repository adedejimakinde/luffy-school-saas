"""Structured data (JSON-LD) on every page type: valid, complete, and never about ratings.

One `<script type="application/ld+json">` per page (`website.schema`): an
`@graph` of the Organization and the WebSite on every page, then what the page
type adds. `PAGE_TYPES` says which type each page carries; each type's fields
are checked against what Google and schema.org ask for.
"""

import json
import re
from datetime import datetime

from django.test import SimpleTestCase

from blog.tests.fixtures import BlogSetUp
from website import schema
from website.tests.test_homepage import SITE
from website.tests.test_seo import DASHES

SCRIPT = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)
URL = re.compile(r"^https://[^\s]+$")

#: Every kind of public page, by address, and the node types its graph holds after the first two.
PAGE_TYPES = {
    "/": ["WebPage", "FAQPage"],
    "/pricing/": ["WebPage", "FAQPage", "BreadcrumbList"],
    "/faq/": ["FAQPage", "BreadcrumbList"],
    "/about/": ["BreadcrumbList"],
    "/facts/": ["BreadcrumbList"],
    "/blog/": ["BreadcrumbList"],
    "/tools/": ["BreadcrumbList"],
    "/tools/class-position-calculator/": ["WebApplication", "FAQPage", "BreadcrumbList"],
    "/result-computation-software/": ["WebPage", "FAQPage", "BreadcrumbList"],
    "/cbt-software-for-schools/": ["WebPage", "FAQPage", "BreadcrumbList"],
    "/school-result-checker/": ["WebPage", "FAQPage", "BreadcrumbList"],
    "/school-fees-management-software/": ["WebPage", "FAQPage", "BreadcrumbList"],
    "/school-website-design/": ["WebPage", "FAQPage", "BreadcrumbList"],
    "/school-management-software-lagos/": ["WebPage", "FAQPage", "BreadcrumbList"],
    "/excel-vs-school-software/": ["WebPage", "FAQPage", "BreadcrumbList"],
    "/blog/a-live-post/": ["Article", "BreadcrumbList"],
    # While they wait for the lawyer these are noindex, and still say who publishes them.
    "/privacy/": [],
    "/terms/": [],
}

#: What no page may say about Classnode itself.
FORBIDDEN = ("aggregateRating", "AggregateRating", '"Review"', '"review"', "ratingValue", "reviewRating", '"Rating"',
             "streetAddress", "postalCode")


class EveryPageTypeCarriesValidStructuredDataTests(BlogSetUp):
    def setUp(self):
        self.published(slug="a-live-post")

    def graph(self, path):
        page = self.site(path).content.decode()
        found = SCRIPT.findall(page)
        self.assertEqual(len(found), 1, f"{path} carries {len(found)} blocks")
        data = json.loads(found[0])
        self.assertEqual(data["@context"], "https://schema.org")
        return data["@graph"], found[0]

    def test_each_page_parses_and_holds_the_types_it_should_in_order(self):
        for path, extra in PAGE_TYPES.items():
            with self.subTest(path=path):
                graph, _ = self.graph(path)
                self.assertEqual([node["@type"] for node in graph],
                                 ["Organization", "WebSite", "SoftwareApplication", *extra])

    def test_the_script_cannot_be_broken_out_of_and_has_no_dash(self):
        for path in PAGE_TYPES:
            with self.subTest(path=path):
                _, raw = self.graph(path)
                self.assertNotIn("<", raw)
                self.assertNotIn(">", raw)
                self.assertNotRegex(raw, DASHES)

    def test_every_url_in_it_is_absolute_https_on_www(self):
        for path in PAGE_TYPES:
            with self.subTest(path=path):
                _, raw = self.graph(path)
                for url in re.findall(r'"(?:url|@id|item|sameAs)":"(https?://[^"]+)"', raw):
                    self.assertRegex(url, URL)
                    if "classnode.testserver" in url:
                        self.assertTrue(url.startswith(f"https://{SITE}/"), url)

    def test_the_organization_on_every_page(self):
        for path in PAGE_TYPES:
            with self.subTest(path=path):
                org = self.graph(path)[0][0]
                self.assertEqual(org["name"], "Classnode")
                self.assertEqual(org["legalName"], "Classnode Edtech Limited")
                self.assertEqual(org["url"], f"https://{SITE}/")
                self.assertEqual(org["email"], "hello@classnode.co")
                self.assertEqual(org["logo"]["url"], f"https://{SITE}/icon-512.png")
                self.assertEqual(org["address"], {"@type": "PostalAddress", "addressLocality": "Lagos", "addressCountry": "NG"})
                self.assertIn("https://www.linkedin.com/company/classnode/", org["sameAs"])
                self.assertEqual(org["@id"], f"https://{SITE}/#organization")

    def test_the_website_on_every_page(self):
        for path in PAGE_TYPES:
            with self.subTest(path=path):
                site = self.graph(path)[0][1]
                self.assertEqual(site["name"], "Classnode")
                self.assertEqual(site["url"], f"https://{SITE}/")
                self.assertEqual(site["inLanguage"], "en-NG")
                self.assertEqual(site["publisher"], {"@id": f"https://{SITE}/#organization"})

    def test_the_software_and_its_offer_on_the_homepage_and_pricing(self):
        for path in ("/", "/pricing/"):
            with self.subTest(path=path):
                app = {n["@type"]: n for n in self.graph(path)[0]}["SoftwareApplication"]
                first, then, primary = app["offers"]
                self.assertEqual((first["price"], first["priceCurrency"]), ("0", "NGN"))
                self.assertEqual((then["price"], then["priceCurrency"]), ("1500", "NGN"))
                self.assertEqual(then["name"], "Every term after the first, secondary")
                self.assertEqual(then["priceSpecification"]["unitText"], "per student, per term")
                self.assertEqual(then["description"], "₦1,500 per student, per term. No setup fee.")
                self.assertEqual((primary["price"], primary["priceCurrency"]), ("400", "NGN"))
                self.assertEqual(primary["name"], "Every term after the first, nursery and primary")
                self.assertEqual(primary["priceSpecification"]["unitText"], "per pupil, per term")
                self.assertEqual(primary["description"], "₦400 per pupil, per term. No setup fee.")
                self.assertEqual(app["publisher"], {"@id": f"https://{SITE}/#organization"})

    def test_the_software_is_the_same_one_node_on_every_page(self):
        """Site-wide, after the organization and the site: one product and its two prices, everywhere."""
        home = {n["@type"]: n for n in self.graph("/")[0]}["SoftwareApplication"]
        self.assertEqual(home["applicationCategory"], "EducationalApplication")
        self.assertEqual(home["operatingSystem"], "Web")
        self.assertEqual(home["areaServed"], {"@type": "Country", "name": "Nigeria"})
        self.assertEqual(home["@id"], f"https://{SITE}/#software")
        for path in PAGE_TYPES:
            with self.subTest(path=path):
                graph = self.graph(path)[0]
                apps = [n for n in graph if n["@type"] == "SoftwareApplication"]
                self.assertEqual(apps, [home])

    def test_the_faq_page_is_the_pages_visible_questions(self):
        graph, _ = self.graph("/faq/")
        faq = {n["@type"]: n for n in graph}["FAQPage"]
        self.assertEqual(len(faq["mainEntity"]), 11)
        page = self.site("/faq/").content.decode()
        for question in faq["mainEntity"]:
            self.assertEqual(question["@type"], "Question")
            self.assertIn(f"<h2>{question['name']}</h2>".replace("'", "&#x27;"), page.replace("'", "&#x27;"))
            self.assertTrue(question["acceptedAnswer"]["text"])

    def test_the_article_on_a_post_is_by_its_writer_as_a_person_and_published_by_classnode(self):
        graph, _ = self.graph("/blog/a-live-post/")
        article = {n["@type"]: n for n in graph}["Article"]
        post = self.reload_post("a-live-post")
        self.assertEqual(article["headline"], post.title)
        self.assertEqual(article["author"], {"@type": "Person", "name": "Kemi Oladipo"})
        self.assertIn("Kemi Oladipo", self.site("/blog/a-live-post/").content.decode(), "the byline says the same")
        self.assertEqual(article["publisher"]["@type"], "Organization")
        self.assertEqual(article["publisher"]["name"], "Classnode")
        self.assertEqual(article["publisher"]["legalName"], "Classnode Edtech Limited")
        self.assertEqual(article["publisher"]["logo"]["url"], f"https://{SITE}/icon-512.png")
        self.assertRegex(article["image"][0], URL)
        self.assertEqual(article["mainEntityOfPage"]["@id"], f"https://{SITE}/blog/a-live-post/")
        for field in ("datePublished", "dateModified"):
            datetime.fromisoformat(article[field])
        self.assertLessEqual(article["datePublished"][:19], article["dateModified"][:19])

    def test_a_post_with_no_writers_name_is_by_the_team_as_an_organization(self):
        post = self.reload_post("a-live-post")
        post.author.full_name = "  "
        post.author.save(update_fields=["full_name"])
        article = {n["@type"]: n for n in self.graph("/blog/a-live-post/")[0]}["Article"]
        self.assertEqual(article["author"], {"@type": "Organization", "name": "Classnode Team", "url": f"https://{SITE}/about/"})
        self.assertEqual(article["publisher"]["name"], "Classnode")

    def test_each_writer_is_their_own_posts_author(self):
        self.published(slug="by-the-other-writer")
        from blog.models import Post

        other = Post.objects.get(slug="by-the-other-writer")
        other.author = self.other_writer
        other.save(update_fields=["author"])
        article = {n["@type"]: n for n in self.graph("/blog/by-the-other-writer/")[0]}["Article"]
        self.assertEqual(article["author"], {"@type": "Person", "name": "Ifeoma Nwosu"})

    def test_the_breadcrumbs_on_a_post_run_from_home_through_the_blog(self):
        graph, _ = self.graph("/blog/a-live-post/")
        crumbs = {n["@type"]: n for n in graph}["BreadcrumbList"]["itemListElement"]
        self.assertEqual([c["position"] for c in crumbs], [1, 2, 3])
        self.assertEqual([c["item"] for c in crumbs],
                         [f"https://{SITE}/", f"https://{SITE}/blog/", f"https://{SITE}/blog/a-live-post/"])
        self.assertEqual([c["name"] for c in crumbs][:2], ["Home", "Blog"])
        self.assertEqual(crumbs[2]["name"], self.reload_post("a-live-post").title)

    def test_the_article_always_has_an_image_even_without_a_cover(self):
        post = self.reload_post("a-live-post")
        post.cover = None
        post.save(update_fields=["cover"])
        graph, _ = self.graph("/blog/a-live-post/")
        image = {n["@type"]: n for n in graph}["Article"]["image"]
        self.assertEqual(len(image), 1)
        self.assertRegex(image[0], rf"^https://{re.escape(SITE)}/static/website/share(\.[0-9a-f]+)?\.png$")

    def test_no_page_rates_or_reviews_classnode_or_gives_a_street(self):
        for path in PAGE_TYPES:
            with self.subTest(path=path):
                _, raw = self.graph(path)
                for word in FORBIDDEN:
                    self.assertNotIn(word, raw)

    def test_the_404_carries_none(self):
        self.assertNotIn("application/ld+json", self.site("/no-such-page/").content.decode())

    def reload_post(self, slug):
        from blog.models import Post

        return Post.objects.get(slug=slug)


class TheNodesAreBuiltRightTests(SimpleTestCase):
    """The shapes on their own, so a tool page can build its breadcrumbs the same way."""

    def test_breadcrumbs_for_a_tool_page(self):
        node = schema.breadcrumbs("https://www.classnode.co", [("Home", "/"), ("Tools", "/tools/"), ("Fee calculator", "/tools/fees/")])
        self.assertEqual(node["@type"], "BreadcrumbList")
        self.assertEqual(
            [(i["position"], i["name"], i["item"]) for i in node["itemListElement"]],
            [(1, "Home", "https://www.classnode.co/"), (2, "Tools", "https://www.classnode.co/tools/"),
             (3, "Fee calculator", "https://www.classnode.co/tools/fees/")],
        )

    def test_json_ld_is_safe_inside_a_script(self):
        text = schema.json_ld({"a": "</script><b>&"})
        self.assertNotIn("<", text)
        self.assertNotIn(">", text)
        self.assertNotIn("&", text)
        self.assertEqual(json.loads(text), {"a": "</script><b>&"})
