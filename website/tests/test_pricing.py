"""Classnode's own price, and the pricing page that lists what it includes.

The price is the first term free, then ₦1,500 per student, per term, with no
setup fee: one setting (`settings.PRICE_PER_STUDENT_NAIRA`) read through
`website.price`, so every public page says the same and none says another. The
old ₦2,500 is on no public page. The pricing page groups every feature in the
price, from `website.features`, and lists only what is live.
"""

import html
import json
import re
from pathlib import Path

from django.conf import settings
from django.test import override_settings

from website import features, price
from website.landing import ADD_ONS
from website.tests.sitemaps import sitemap_xml
from website.tests.test_homepage import BANNED, SiteSetUp, visible_text

PRICE = "The first term is free, then ₦1,500 per student, per term. No setup fee."

#: Every public page that carries the price or says what is in it.
PAGES = ("/", "/pricing/", "/faq/", "/terms/", "/privacy/", "/llms.txt")

#: Figures that are not the price: the showcase school's own fees and payments, drawn in the
#: homepage's screens and floating cards (`schools/showcase.py`). The only other naira amounts
#: any public page may show.
DEMO_FIGURES = {"₦48.6m", "₦71.2m", "₦120,700", "₦125,000", "₦112,000", "₦48,620,500", "₦71,206,200"}

NAIRA = re.compile(r"₦\s?[\d][\d,]*(?:\.\d+)?m?")
OLD_PRICES = ("2,500", "2500", "1,250", "₦1500")


def naira_amounts(text):
    return [re.sub(r"\s", "", amount).rstrip(",") for amount in NAIRA.findall(text)]


class ThePriceTests(SiteSetUp):
    def public(self, path):
        page = self.get(path).content.decode()
        return page if path == "/llms.txt" else visible_text(page)

    def test_the_price_is_written_one_way_on_every_public_page(self):
        for path in ("/", "/pricing/", "/terms/"):
            with self.subTest(path=path):
                page = self.get(path).content.decode()
                self.assertIn("₦1,500", visible_text(page))
                for old in OLD_PRICES:
                    self.assertNotIn(old, page)

    def test_no_public_page_shows_a_price_other_than_the_setting(self):
        """Every amount on every public page is the setting's, or a demo school's figure."""
        for path in PAGES:
            for amount in (price.figure(), "₦2,000"):
                with self.subTest(path=path, setting=amount), override_settings(
                    PRICE_PER_STUDENT_NAIRA=int(amount[1:].replace(",", ""))
                ):
                    text = self.public(path)
                    table = {price.naira(a) for size in price.SIZES for a in price.cost(size)}
                    for shown in naira_amounts(text):
                        self.assertTrue(
                            shown == amount or shown in DEMO_FIGURES or (path in ("/pricing/", "/faq/") and shown in table),
                            f"{path} shows {shown}; the price is {amount}",
                        )
                    for old in OLD_PRICES:
                        self.assertNotIn(old, text)
                    if path in ("/", "/pricing/", "/terms/", "/llms.txt"):
                        self.assertIn(amount, text)

    def test_a_changed_setting_changes_every_page_and_nothing_is_left_behind(self):
        with override_settings(PRICE_PER_STUDENT_NAIRA=1800):
            for path in PAGES:
                with self.subTest(path=path):
                    text = self.public(path)
                    self.assertNotIn("₦1,500", text)
                    if path in ("/", "/pricing/", "/faq/", "/terms/", "/llms.txt"):
                        self.assertIn("₦1,800", text)
            for path in ("/", "/pricing/", "/faq/"):
                page = self.get(path).content.decode()
                self.assertNotIn("₦1500", page)
                self.assertNotIn("₦1,500", page)

    def test_the_homepage_hero_pricing_card_and_terms_say_the_same_thing(self):
        home = visible_text(self.get().content.decode())
        self.assertIn(PRICE, home)
        self.assertIn(
            "A school's first term is free. After that, schools pay ₦1,500 per student, per term. "
            "There is no setup fee.",
            visible_text(self.get("/terms/").content.decode()),
        )

    def test_the_price_sentences_come_from_the_setting(self):
        self.assertEqual(price.sentence(), PRICE)
        with override_settings(PRICE_PER_STUDENT_NAIRA=2000):
            self.assertEqual(price.figure(), "₦2,000")

    def test_the_pricing_page_has_the_price_and_its_meta(self):
        page = self.get("/pricing/").content.decode()
        text = visible_text(page)
        self.assertIn("The first term is free, then", text)
        self.assertIn("₦1,500", text)
        self.assertIn("per student, per term. No setup fee.", text)
        self.assertIn(PRICE, re.search(r'<meta name="description" content="([^"]*)">', page).group(1))

    def test_every_page_links_to_the_pricing_page(self):
        for path in ("/", "/pricing/", "/privacy/"):
            with self.subTest(path=path):
                self.assertIn('href="/pricing/"', self.get(path).content.decode())



class ThePricingPageTests(SiteSetUp):
    def setUp(self):
        self.page = self.get("/pricing/").content.decode()

    def test_every_feature_is_listed_under_its_group(self):
        for heading, group_features in features.GROUPS:
            section = self.page.split(f">{heading}</h3>", 1)
            self.assertEqual(len(section), 2, heading)
            group = section[1].split("</ul>", 1)[0]
            self.assertEqual(
                [html.unescape(b) for b in re.findall(r"<b>([^<]*)</b>", group)],
                [feature.name for feature in group_features],
                heading,
            )

    def test_every_feature_shows_its_line_and_its_detail(self):
        text = visible_text(self.page)
        for feature in features.FEATURES:
            with self.subTest(feature=feature.key):
                self.assertIn(feature.name, text)
                self.assertIn(feature.line, text)
                self.assertIn(feature.detail, text)

    def test_nothing_that_is_not_built_is_listed(self):
        # Bar the one line naming custom domains and school email as optional
        # paid add-ons, outside the price (`website.landing.ADD_ONS`).
        self.assertEqual(visible_text(self.page).count(ADD_ONS), 1)
        text = visible_text(self.page).replace(ADD_ONS, "").lower()
        for word in ("custom domain", "news post", "admissions form", "email domain", "id card",
                     "forgot password", "premium", "mailbox"):
            self.assertNotIn(word, text)

    def test_the_writing_rules_hold(self):
        text = visible_text(self.page)
        self.assertNotRegex(text, "[–—]", "an en or em dash")
        self.assertNotIn("!", text)
        # Its questions (`website.landing`) are the one place a question mark belongs.
        self.assertNotIn("?", visible_text(self.page, questions=False))
        for word in BANNED:
            self.assertNotRegex(text.lower(), rf"(?<![a-z]){re.escape(word)}(?![a-z])", word)

    def test_the_page_is_in_the_sitemap(self):
        sitemap = sitemap_xml(self.get)
        self.assertIn("https://www.classnode.testserver/pricing/", sitemap)


class TheCostTableTests(SiteSetUp):
    ROWS = [
        ("100", "₦150,000", "₦300,000", "₦450,000"),
        ("200", "₦300,000", "₦600,000", "₦900,000"),
        ("300", "₦450,000", "₦900,000", "₦1,350,000"),
        ("500", "₦750,000", "₦1,500,000", "₦2,250,000"),
        ("1,000", "₦1,500,000", "₦3,000,000", "₦4,500,000"),
    ]

    def section(self, path="/pricing/"):
        page = self.get(path).content.decode()
        return page, page.split('id="cost-title"', 1)[1].split("</table>", 1)[0]

    def cells(self, table):
        body = table.split("<tbody>", 1)[1]
        return [
            tuple(re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip() for c in
                  re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, re.S))
            for row in re.findall(r"<tr>(.*?)</tr>", body, re.S)
        ]

    def test_it_is_titled_and_shows_every_row_with_the_real_numbers(self):
        page, table = self.section()
        self.assertIn(">What Classnode costs for your school</h2>", page)
        self.assertEqual(
            [(c[0].removesuffix(" students"), *c[1:]) for c in self.cells(table)], self.ROWS)

    def test_its_columns_are_named(self):
        _, table = self.section()
        head = visible_text("<body>" + table.split("</thead>", 1)[0])
        for words in ("Students", "Per term", "students × ₦1,500", "First session", "2 paid terms",
                      "Every session after", "3 terms"):
            self.assertIn(words, head)

    def test_it_is_computed_from_the_setting_and_never_stale(self):
        with override_settings(PRICE_PER_STUDENT_NAIRA=2000):
            page, table = self.section()
            rows = self.cells(table)
            self.assertEqual(rows[0][1:], ("₦200,000", "₦400,000", "₦600,000"))
            self.assertEqual(rows[4][1:], ("₦2,000,000", "₦4,000,000", "₦6,000,000"))
            self.assertIn("students × ₦2,000", html.unescape(page))
            self.assertIn('data-price="2000"', page)
            self.assertNotIn("₦450,000", page)

    def test_without_script_the_table_shows_and_the_calculator_waits(self):
        page, _ = self.section()
        self.assertRegex(page, r'<form class="cost-calc"[^>]*\bhidden\b')
        self.assertIn('<script type="module" src="', page.split('class="cost-calc"', 1)[1].split("</section>", 1)[0])
        self.assertNotRegex(page.split('id="cost-title"', 1)[1].split("<form", 1)[0], r"\bhidden\b")

    def test_the_calculator_has_a_labelled_students_field(self):
        page, _ = self.section()
        self.assertIn('<label for="calc-students">Number of students</label>', page)
        self.assertRegex(page, r'<input id="calc-students"[^>]*type="number"')

    def test_the_table_comes_right_after_the_price_and_before_everything_in_it(self):
        page, _ = self.section()
        self.assertLess(page.index('class="price-card'), page.index('id="cost-title"'))
        self.assertLess(page.index('id="cost-title"'), page.index('id="included-title"'))

    def test_price_pricing_and_cost_are_in_the_headings_and_copy(self):
        page = self.get("/pricing/").content.decode()
        for heading in ("School portal cost per student", "What Classnode costs for your school"):
            self.assertRegex(page, rf"<h2[^>]*>{heading}</h2>")
        text = visible_text(page).lower()
        for word in ("price", "pricing", "cost"):
            self.assertIn(word, text)

    def test_its_styles_load_on_the_pricing_page_alone(self):
        self.assertRegex(self.get("/pricing/").content.decode(), r"website/cost\.[0-9a-f]+\.css")
        for path in ("/", "/faq/", "/result-computation-software/"):
            self.assertNotIn("cost.css", self.get(path).content.decode())

    def test_the_page_holds_no_dash_no_gold_and_no_new_colour(self):
        page = self.get("/pricing/").content.decode()
        self.assertNotRegex(visible_text(page), "[–—]")
        css = (Path(settings.BASE_DIR) / "static/website/cost.css").read_text()
        block = css
        self.assertNotRegex(block, r"gold|amber|coral|teal|#[0-9a-fA-F]{3,8}\b|gradient|box-shadow|opacity")


class TheOfferAndTheQuestionTests(SiteSetUp):
    QUESTION = "How much does a school portal cost for 300 students?"

    def graph(self, path="/pricing/"):
        page = self.get(path).content.decode()
        data = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', page, re.S).group(1))
        return page, {node["@type"]: node for node in data["@graph"]}

    def test_the_software_offer_names_price_currency_and_unit(self):
        _, nodes = self.graph()
        offer = [o for o in nodes["SoftwareApplication"]["offers"] if o["price"] != "0"][0]
        self.assertEqual(offer["price"], "1500")
        self.assertEqual(offer["priceCurrency"], "NGN")
        self.assertEqual(offer["priceSpecification"]["unitText"], "per student, per term")
        self.assertEqual(offer["url"], "https://www.classnode.testserver/pricing/")

    def test_the_offer_follows_the_setting(self):
        with override_settings(PRICE_PER_STUDENT_NAIRA=1800):
            _, nodes = self.graph()
            offer = [o for o in nodes["SoftwareApplication"]["offers"] if o["price"] != "0"][0]
            self.assertEqual(offer["price"], "1800")

    def test_the_300_student_question_is_shown_and_given_with_the_same_numbers(self):
        page, nodes = self.graph()
        shown = visible_text(page)
        self.assertIn(self.QUESTION, shown)
        answer = [q for q in nodes["FAQPage"]["mainEntity"] if q["name"] == self.QUESTION][0]["acceptedAnswer"]["text"]
        for figure in ("₦450,000", "₦900,000", "₦1,350,000"):
            self.assertIn(figure, answer)
        self.assertIn(html.unescape(answer), shown)

    def test_the_answer_follows_the_setting(self):
        with override_settings(PRICE_PER_STUDENT_NAIRA=2000):
            page, nodes = self.graph()
            answer = [q for q in nodes["FAQPage"]["mainEntity"] if q["name"] == self.QUESTION][0]["acceptedAnswer"]["text"]
            self.assertIn("₦600,000", answer)
            self.assertNotIn("₦450,000", page)


class NoComingSoonTests(SiteSetUp):
    def test_nothing_public_says_coming_soon_for_a_feature_that_is_live(self):
        for path in PAGES:
            with self.subTest(path=path):
                text = self.get(path).content.decode().lower()
                self.assertNotIn("coming soon", text)
