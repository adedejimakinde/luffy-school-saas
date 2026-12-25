"""Classnode's own two prices, and the pricing page that lists what they include.

The first term is free, with no setup fee, then it is ₦1,500 per student, per
term, in secondary and ₦400 per pupil, per term, in nursery and primary: two
settings (`settings.PRICE_PER_STUDENT_NAIRA`, `settings.PRICE_PER_PUPIL_NAIRA`)
read through `website.price`, so every public page says the same and none says
another. The homepage is for secondary schools and gives their price. The old
₦2,500 is on no public page. The pricing page groups every feature in the price,
from `website.features`, and lists only what is live.
"""

import html
import json
import re
from pathlib import Path

from django.conf import settings
from django.test import override_settings

from website import features, price
from website.landing import ADD_ONS
from website.landing_school import SURVEY
from website.tests.sitemaps import sitemap_xml
from website.tests.test_homepage import BANNED, SiteSetUp, visible_text

PRICE = "The first term is free, then ₦1,500 per student, per term. No setup fee."
BOTH = ("The first term is free, then ₦1,500 per student in secondary and ₦400 per pupil in nursery and primary, "
        "per term. No setup fee.")

#: Every public page that carries the price or says what is in it.
PAGES = ("/", "/pricing/", "/faq/", "/terms/", "/privacy/", "/llms.txt")

#: Figures that are not the price: the showcase school's own fees and payments, drawn in the
#: homepage's screens and floating cards (`schools/showcase.py`). The only other naira amounts
#: any public page may show.
DEMO_FIGURES = {"₦48.6m", "₦71.2m", "₦120,700", "₦125,000", "₦112,000", "₦48,620,500", "₦71,206,200"}

#: The lowest and the highest price other companies publish, which the pricing page gives as theirs
#: (`website.landing_school.SURVEY`, dated there). The guide has them all, and is held by `test_landing`.
_OTHERS = [naira for product in SURVEY for naira, _ in product.plans]
OTHERS_RANGE = {price.naira(min(_OTHERS)), price.naira(max(_OTHERS))}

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

    def test_no_public_page_shows_a_price_other_than_the_settings(self):
        """Every amount on every public page is a setting's, a demo school's figure, or named as somebody else's."""
        for path in PAGES:
            for student, pupil in ((1_500, 400), (2_000, 600)):
                with self.subTest(path=path, settings=(student, pupil)), override_settings(
                    PRICE_PER_STUDENT_NAIRA=student, PRICE_PER_PUPIL_NAIRA=pupil,
                ):
                    text = self.public(path)
                    ours = {price.naira(student), price.naira(pupil)}
                    table = {price.naira(a) for size in price.SIZES for a in price.cost(students=size)}
                    table |= {price.naira(a) for size in price.PUPIL_SIZES for a in price.cost(pupils=size)}
                    for shown in naira_amounts(text):
                        self.assertTrue(
                            shown in ours or shown in DEMO_FIGURES or (path in ("/pricing/", "/faq/") and shown in table)
                            or (path == "/pricing/" and shown in OTHERS_RANGE),
                            f"{path} shows {shown}; the prices are {ours}",
                        )
                    for old in OLD_PRICES:
                        self.assertNotIn(old, text)
                    if path in ("/", "/pricing/", "/faq/", "/terms/", "/llms.txt"):
                        self.assertIn(price.naira(student), text)
                    if path in ("/pricing/", "/faq/", "/terms/", "/llms.txt"):
                        self.assertIn(price.naira(pupil), text)

    def test_a_changed_setting_changes_every_page_and_nothing_is_left_behind(self):
        with override_settings(PRICE_PER_STUDENT_NAIRA=1800, PRICE_PER_PUPIL_NAIRA=450):
            for path in PAGES:
                with self.subTest(path=path):
                    text = self.public(path)
                    self.assertNotIn("₦1,500", text)
                    self.assertNotIn("₦400", naira_amounts(text))
                    if path in ("/", "/pricing/", "/faq/", "/terms/", "/llms.txt"):
                        self.assertIn("₦1,800", text)
                    if path in ("/pricing/", "/faq/", "/terms/", "/llms.txt"):
                        self.assertIn("₦450", text)
            for path in ("/", "/pricing/", "/faq/"):
                page = self.get(path).content.decode()
                self.assertNotIn("₦1500", page)
                self.assertNotIn("₦1,500", page)

    def test_the_homepage_gives_secondarys_price_and_the_terms_both(self):
        home = visible_text(self.get().content.decode())
        self.assertIn(PRICE, home)
        self.assertIn(
            "A school's first term is free. After that, schools pay ₦1,500 per student, per term, in secondary classes "
            "and ₦400 per pupil, per term, in nursery and primary classes. There is no setup fee.",
            visible_text(self.get("/terms/").content.decode()),
        )

    def test_the_price_sentences_come_from_the_settings(self):
        self.assertEqual(price.sentence(), PRICE)
        self.assertEqual(price.sentences(), BOTH)
        self.assertEqual(price.pupil_sentence(), "The first term is free, then ₦400 per pupil, per term. No setup fee.")
        with override_settings(PRICE_PER_STUDENT_NAIRA=2000, PRICE_PER_PUPIL_NAIRA=1050):
            self.assertEqual((price.figure(), price.pupil_figure()), ("₦2,000", "₦1,050"))

    def test_a_school_with_both_pays_each_section_at_its_own_price(self):
        self.assertEqual(price.cost(students=300), (450_000, 900_000, 1_350_000))
        self.assertEqual(price.cost(pupils=200), (80_000, 160_000, 240_000))
        self.assertEqual(price.cost(students=300, pupils=200), (530_000, 1_060_000, 1_590_000))

    def test_the_pricing_page_has_the_price_and_its_meta(self):
        page = self.get("/pricing/").content.decode()
        text = visible_text(page)
        card = visible_text("<body>" + page.split('<div class="price-card">', 1)[1].split("<section", 1)[0])
        self.assertIn("The first term is free, then ₦1,500 per student, per term, in secondary "
                      "₦400 per pupil, per term, in nursery and primary", card)
        self.assertIn("No setup fee.", card)
        self.assertIn(BOTH.removesuffix(" No setup fee."), text)
        description = re.search(r'<meta name="description" content="([^"]*)">', page).group(1)
        self.assertIn("first term free, then ₦1,500 per student, per term, or ₦400 in nursery and primary", description)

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
        for word in ("custom domain", "news post", "email domain", "forgot password", "premium", "mailbox",
                     "payroll", "hostel", "library", "bulk sms"):
            self.assertNotIn(word, text)
        # Built, and with no page a school can use them from, or in a payment company's test mode.
        for word in ("withh", "reminder", "account number", "text message"):
            self.assertNotIn(word, text)

    def test_the_list_opens_by_saying_that_all_of_it_is_in_both_prices(self):
        for (student, pupil), shown in (((1500, 400), "₦1,500 per student in secondary and ₦400 per pupil"),
                                        ((1800, 450), "₦1,800 per student in secondary and ₦450 per pupil")):
            with override_settings(PRICE_PER_STUDENT_NAIRA=student, PRICE_PER_PUPIL_NAIRA=pupil):
                intro = self.get("/pricing/").content.decode().split('id="included-title"', 1)[1].split("<nav", 1)[0]
                self.assertIn(f"Every feature here is in both prices, {shown} in nursery and primary, per term. "
                              "None of them is an extra.", html.unescape(intro))

    def test_a_link_above_the_list_goes_to_each_group(self):
        jump = self.page.split('class="included-jump"', 1)[1].split("</nav>", 1)[0]
        links = re.findall(r'<a href="#([^"]+)">([^<]+)</a>', jump)
        self.assertEqual([name for _, name in links], [heading for heading, _ in features.GROUPS])
        for target, name in links:
            self.assertIn(f'<h3 id="{target}">{name}</h3>', self.page)

    def test_what_a_proprietor_asks_about_is_answered_by_name(self):
        """The question that started it: is the timetable, and are ID cards, in the ₦1,500?"""
        text = visible_text(self.page)
        answer = text.split("Are the timetable, online admissions and ID cards in the price?", 1)[1][:260]
        self.assertTrue(answer.strip().startswith("Yes."), answer)
        for name in ("₦1,500 per student", "₦400 per pupil", "timetable", "ID cards", "promotion"):
            self.assertIn(name, answer)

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
    PUPIL_ROWS = [
        ("100", "₦40,000", "₦80,000", "₦120,000"),
        ("200", "₦80,000", "₦160,000", "₦240,000"),
        ("300", "₦120,000", "₦240,000", "₦360,000"),
        ("500", "₦200,000", "₦400,000", "₦600,000"),
    ]

    def section(self, of="students"):
        """The pricing page, and one of its two tables under its own heading."""
        page = self.get("/pricing/").content.decode()
        return page, page.split(f'id="cost-{of}"', 1)[1].split("</table>", 1)[0]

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
        _, table = self.section("pupils")
        self.assertEqual(
            [(c[0].removesuffix(" pupils"), *c[1:]) for c in self.cells(table)], self.PUPIL_ROWS)

    def test_each_is_named_with_its_price_and_so_are_its_columns(self):
        for of, heading, first, unit in (
            ("students", "Secondary, ₦1,500 per student", "Students", "students × ₦1,500"),
            ("pupils", "Nursery and primary, ₦400 per pupil", "Pupils", "pupils × ₦400"),
        ):
            page, table = self.section(of)
            with self.subTest(table=of):
                self.assertIn(f'<h3 id="cost-{of}">{heading}</h3>', page)
                self.assertIn(f'<table aria-labelledby="cost-{of}">', table)
                head = visible_text("<body>" + table.split("</thead>", 1)[0])
                for words in (first, "Per term", unit, "First session", "2 paid terms", "Every session after", "3 terms"):
                    self.assertIn(words, head)

    def test_it_is_computed_from_the_settings_and_never_stale(self):
        with override_settings(PRICE_PER_STUDENT_NAIRA=2000, PRICE_PER_PUPIL_NAIRA=700):
            page, table = self.section()
            rows = self.cells(table)
            self.assertEqual(rows[0][1:], ("₦200,000", "₦400,000", "₦600,000"))
            self.assertEqual(rows[4][1:], ("₦2,000,000", "₦4,000,000", "₦6,000,000"))
            self.assertIn("students × ₦2,000", html.unescape(page))
            _, pupils = self.section("pupils")
            self.assertEqual(self.cells(pupils)[0][1:], ("₦70,000", "₦140,000", "₦210,000"))
            self.assertIn("pupils × ₦700", html.unescape(page))
            self.assertEqual(re.findall(r'data-price="(\d+)"', page), ["2000", "700"])
            self.assertNotIn("₦450,000", page)

    def test_without_script_the_tables_show_and_the_calculator_waits(self):
        page, _ = self.section()
        self.assertRegex(page, r'<form class="cost-calc"[^>]*\bhidden\b')
        self.assertIn('<script type="module" src="', page.split('class="cost-calc"', 1)[1].split("</section>", 1)[0])
        self.assertNotRegex(page.split('class="cost-tables"', 1)[1].split('id="included-title"', 1)[0], r"\bhidden\b")

    def test_the_calculator_has_a_labelled_field_for_each_price(self):
        page, _ = self.section()
        for field, label, amount in (("students", "Secondary students", 1500), ("pupils", "Nursery and primary pupils", 400)):
            with self.subTest(field=field):
                found = page.split(f'<label for="calc-{field}">{label}</label>', 1)
                self.assertEqual(len(found), 2, label)
                self.assertRegex(found[0].rsplit('<div class="cost-field"', 1)[1], rf'data-price="{amount}"')
                self.assertRegex(found[1], rf'^\s*<input id="calc-{field}"[^>]*type="number"')
                self.assertRegex(found[1], rf'<input class="cost-slide"[^>]*aria-label="{label}, by sliding"')

    def test_the_tables_come_right_after_the_price_and_before_everything_in_it(self):
        page, _ = self.section()
        order = [page.index(mark) for mark in ('class="price-card', 'id="cost-title"', 'class="cost-calc"',
                                               'id="cost-students"', 'id="cost-pupils"', 'id="included-title"')]
        self.assertEqual(order, sorted(order))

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
        secondary, primary = [o for o in nodes["SoftwareApplication"]["offers"] if o["price"] != "0"]
        for offer, amount, unit in ((secondary, "1500", "per student, per term"), (primary, "400", "per pupil, per term")):
            with self.subTest(offer=offer["name"]):
                self.assertEqual((offer["price"], offer["priceCurrency"]), (amount, "NGN"))
                self.assertEqual(offer["priceSpecification"]["price"], amount)
                self.assertEqual(offer["priceSpecification"]["unitText"], unit)
                self.assertEqual(offer["url"], "https://www.classnode.testserver/pricing/")

    def test_the_offers_follow_the_settings(self):
        with override_settings(PRICE_PER_STUDENT_NAIRA=1800, PRICE_PER_PUPIL_NAIRA=450):
            _, nodes = self.graph()
            self.assertEqual([o["price"] for o in nodes["SoftwareApplication"]["offers"]], ["0", "1800", "450"])

    def test_the_300_student_question_is_shown_and_given_with_the_same_numbers(self):
        page, nodes = self.graph()
        shown = visible_text(page)
        self.assertIn(self.QUESTION, shown)
        answer = [q for q in nodes["FAQPage"]["mainEntity"] if q["name"] == self.QUESTION][0]["acceptedAnswer"]["text"]
        for figure in ("₦450,000", "₦900,000", "₦1,350,000"):
            self.assertIn(figure, answer)
        self.assertIn(html.unescape(answer), shown)

    def test_what_a_nursery_and_primary_school_pays_is_asked_and_answered(self):
        page, nodes = self.graph()
        question = "How much does Classnode cost for a nursery and primary school?"
        answer = [q for q in nodes["FAQPage"]["mainEntity"] if q["name"] == question][0]["acceptedAnswer"]["text"]
        self.assertIn("₦400 per pupil, per term. A school of 200 pupils pays ₦80,000 a term.", answer)
        self.assertIn(html.unescape(answer), visible_text(page))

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
