"""`/facts/`, "Classnode at a glance": short statements, only what is live today."""

import html
import re
from urllib.parse import urlsplit

from django.test import override_settings

from blog.tests.fixtures import BlogSetUp
from website.tests.sitemaps import sitemap_xml
from website import facts, features, price
from website.tests.test_homepage import BANNED, SITE, visible_text
from website.tests.test_seo import DASHES, meta
from website.views import pages


class TheFactsPageTests(BlogSetUp):
    def setUp(self):
        self.response = self.site("/facts/")
        self.page = self.response.content.decode()
        self.text = visible_text(self.page)

    def section(self, key):
        body = re.search(rf'<section id="{key}">(.*?)</section>', self.page, re.S).group(1)
        return [
            re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", item))).strip()
            for item in re.findall(r"<li>(.*?)</li>", body, re.S)
        ]

    def test_it_is_a_public_page_called_classnode_at_a_glance(self):
        self.assertEqual(self.response.status_code, 200)
        self.assertEqual(re.findall(r"<h1>(.*?)</h1>", self.page), ["Classnode at a glance"])
        self.assertIn("site-facts", pages())
        self.assertFalse(self.response.has_header("X-Robots-Tag"))

    def test_the_sections_come_in_the_order_the_brief_gives(self):
        self.assertEqual(
            re.findall(r"<h2>(.*?)</h2>", self.page),
            ["What Classnode is", "Live today", "Price", "Where it works", "Areas served",
             "Data protection and backups",
             "The company", "Contact", "Not available yet", "More"],
        )

    def test_what_it_is_and_who_it_is_for(self):
        statements = self.section("what")
        self.assertIn("Classnode is school management software for secondary schools in Nigeria.", statements)
        self.assertTrue(any("JSS 1 to SSS 3" in s for s in statements))
        self.assertTrue(any("Classnode Edtech Limited" in s and "Lagos" in s for s in statements))

    def test_the_cbt_test_modes_are_said_as_live_and_not_as_missing(self):
        """`docs/cbt.md`, step 6: UTME-style practice and WASSCE-style objectives are built."""
        what = " ".join(self.section("what"))
        self.assertIn("UTME-style practice of up to four subjects", what)
        self.assertIn("WASSCE-style objectives", what)
        self.assertNotIn("mode", " ".join(self.section("not-available")).lower())

    def test_every_live_feature_is_there_and_nothing_else_is_claimed_as_live(self):
        live = " ".join(self.section("live"))
        for feature in features.FEATURES:
            with self.subTest(feature=feature.key):
                self.assertIn(feature.name, live)
        self.assertEqual(len(self.section("live")), len(features.FEATURES))

    def test_the_price_is_the_pricing_pages_first_term_free_and_no_setup_fee(self):
        statements = self.section("price")
        self.assertEqual(statements[0], price.sentences())
        self.assertIn("first term is free", statements[0])
        self.assertIn("No setup fee", statements[0])
        with override_settings(PRICE_PER_STUDENT_NAIRA=1800, PRICE_PER_PUPIL_NAIRA=450):
            text = visible_text(self.site("/facts/").content.decode())
            self.assertIn("₦1,800 per student in secondary and ₦450 per pupil in nursery and primary", text)

    def test_where_it_works_says_any_phone_browser_and_offline_for_registers_scores_and_cbt(self):
        works = " ".join(self.section("works"))
        self.assertIn("browser on any phone", works)
        self.assertIn("nothing to install", works.lower())
        self.assertRegex(works, r"Registers and score entry keep working offline")
        self.assertRegex(works, r"CBT test saves each answer through a network drop or a power cut")

    def test_data_protection_and_backups(self):
        data = self.section("data")
        for needle in ("kept apart from every other school's", "by role", "only their own children",
                       "backed up every night", "reversed with a reason"):
            with self.subTest(needle=needle):
                self.assertTrue(any(needle in s for s in data), needle)

    def test_the_company_details(self):
        company = " ".join(self.section("company"))
        for needle in ("Classnode Edtech Limited", "RC 9926572", "Lagos"):
            self.assertIn(needle, company)

    def test_the_contact_details_are_links_that_work(self):
        contact = " ".join(self.section("contact"))
        self.assertIn("hello@classnode.co", contact)
        self.assertIn("+234 811 967 7219", contact)
        self.assertIn("LinkedIn", contact)
        self.assertIn('href="mailto:hello@classnode.co"', self.page)
        self.assertIn('href="tel:+2348119677219"', self.page)
        self.assertIn('href="/#demo"', self.page)

    def test_the_three_things_that_are_not_available_are_listed_and_only_there(self):
        statements = self.section("not-available")
        self.assertEqual(len(statements), 3)
        for needle in ("Custom domains", "Third-term cumulative average",
                       "SSS electives switch"):
            with self.subTest(needle=needle):
                self.assertEqual(sum(needle in s for s in statements), 1)
        elsewhere = " ".join(s for key in ("what", "live", "price", "works", "data", "company", "contact")
                             for s in self.section(key)).lower()
        for needle in ("custom domain", "cumulative", "electives"):
            self.assertNotIn(needle, elsewhere)

    def test_each_statement_stands_on_its_own_short_and_plain(self):
        statements = [s for key in ("what", "live", "price", "works", "data", "company", "contact", "not-available")
                      for s in self.section(key)]
        self.assertGreater(len(statements), 25)
        for statement in statements:
            with self.subTest(statement=statement[:50]):
                self.assertLessEqual(len(statement), 260)
                self.assertNotIn("?", statement)

    def test_the_writing_rules_hold(self):
        self.assertNotRegex(self.page, DASHES)
        self.assertNotIn("!", self.text)
        for word in BANNED:
            self.assertNotRegex(self.text.lower(), rf"(?<![a-z]){re.escape(word)}(?![a-z])", word)
        self.assertNotRegex(self.text.lower(), r"coming soon|available soon|launching soon|will soon")

    def test_it_is_in_the_footer_of_every_page_the_sitemap_and_the_llms_files(self):
        for path in ("/", "/pricing/", "/faq/", "/about/", "/blog/", "/facts/", "/cbt-software-for-schools/"):
            with self.subTest(path=path):
                footer = self.site(path).content.decode().split('<footer class="site-foot', 1)[1]
                self.assertRegex(footer, r'<a href="/facts/"')
        self.assertIn(f"https://{SITE}/facts/", sitemap_xml(self.site))
        self.assertIn(f"(https://{SITE}/facts/)", self.site("/llms.txt").content.decode())
        self.assertIn(f"Source: https://{SITE}/facts/", self.site("/llms-full.txt").content.decode())

    def test_its_title_and_description_and_no_other_page_shares_them(self):
        title, description = pages()["site-facts"]
        self.assertIn(f"<title>{title}</title>", self.page)
        self.assertEqual(meta(self.page, "name", "description"), [description])
        others = [t for name, (t, d) in pages().items() if name != "site-facts"]
        self.assertNotIn(title, others)

    def test_every_link_on_it_answers(self):
        main = self.page.split('<main id="main">', 1)[1].split("</main>", 1)[0]
        for href in re.findall(r'<a href="(/[^"#]*)"', main):
            with self.subTest(href=href):
                self.assertEqual(self.site(href).status_code, 200)
        self.assertEqual(urlsplit(f"https://{SITE}/facts/").path, "/facts/")

    def test_the_not_available_list_is_one_place_in_the_code(self):
        self.assertEqual(len(facts.NOT_AVAILABLE), 3)
