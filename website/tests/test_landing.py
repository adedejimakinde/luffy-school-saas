"""The solution pages (`website.landing`): sixteen pages for what schools search for.

Each answers on the public site and nowhere else, with one h1 holding its main
search phrase, its own title (the phrase first, 60 characters or fewer) and
description (under 155), a canonical address, a share card, a place in the
sitemap, 700 to 1,200 words, four to six questions that are its FAQPage
structured data word for word, lazy WebP screens of a demo school, the two
calls to action, the contact email, and links to related pages and the
homepage. The homepage's cards link to the first eight, and the footer of every
page links to all of them.

A page any school may read gives both prices, secondary's and nursery and
primary's, and never the first alone (`TheWordsTests`).

The buyer's guide (`website.landing_school`) names other companies, so it is
held to more: what it says of them is `SURVEY` and no more, it says first that
Classnode is ours, and it ranks nobody.
"""

import html
import json
import re

from django.conf import settings
from django.test import override_settings
from django.urls import reverse

from website import landing
from website.landing import FOOTER, HOME_SOLUTIONS, LANDINGS, SHOTS, SOLUTIONS
from website.landing_school import CHECKED, SURVEY
from website.tests.sitemaps import sitemap_xml
from website.tests.test_homepage import BANNED, PORTAL, SITE, visible_text, without_drawings, words
from website.tests.test_seo import SCHOOL, SchoolSetUp, meta, structured
from website.views import LASTMOD
from tests.test_budget import STATIC

PATHS = {page.name: page.path for page in LANDINGS}
CBT = "/cbt-software-for-schools/"
GUIDE = "/best-school-management-software-nigeria/"
NURSERY = "/nursery-primary-school-management-software/"
DASHES = re.compile("[\u2013\u2014]")

#: How many words a page may have: a page is read on a phone. The CBT page answers a longer brief, and the
#: pricing page carries both prices' tables and the whole list of features, each with its line: a school reads it
#: to see whether the thing it needs is in the price, so the list is whole, and each line is short.
WORDS = {CBT: (1500, 2500), "/pricing/": (700, 2400)}
#: How many questions: four to six, bar the CBT page's ten and the pricing page's eight, one of them for each kind
#: of school it has a price for and two for what the price covers.
QUESTIONS = {CBT: (10, 10), "/pricing/": (4, 8)}


def main(page):
    return page.split('<main id="main">', 1)[1].split("</main>", 1)[0]


def shown_questions(page):
    return [
        (html.unescape(q), words(a))
        for q, a in re.findall(r"<details>\s*<summary>(.*?)</summary>\s*<p>(.*?)</p>\s*</details>", page, flags=re.S)
    ]


class ThePagesTests(SchoolSetUp):
    def page(self, path):
        response = self.get(path)
        self.assertEqual(response.status_code, 200, path)
        return response.content.decode()

    def test_they_are_at_these_addresses(self):
        """Written out: an address that changes loses the place it has in a search."""
        self.assertEqual(sorted(PATHS.values()), sorted([
            "/result-computation-software/", "/cbt-software-for-schools/", "/school-result-checker/",
            "/pricing/", "/school-fees-management-software/", "/school-website-design/",
            "/school-management-software-lagos/", "/excel-vs-school-software/",
            "/school-accounting-software/", "/school-admission-software/", "/school-timetable-software/",
            "/school-attendance-software/", "/student-id-card-maker/",
            "/school-management-app/", "/nursery-primary-school-management-software/",
            "/best-school-management-software-nigeria/",
        ]))
        for name, path in PATHS.items():
            self.assertEqual(reverse(name, urlconf=settings.SITE_URLCONF), path)

    def test_each_answers_200_on_the_site_with_one_h1_holding_its_phrase(self):
        for page in LANDINGS:
            with self.subTest(path=page.path):
                found = re.findall(r"<h1\b[^>]*>(.*?)</h1>", self.page(page.path), flags=re.S)
                self.assertEqual(len(found), 1)
                self.assertIn(page.keyword.lower(), words(found[0]).lower())

    def test_each_names_its_canonical_address_once(self):
        for path in PATHS.values():
            with self.subTest(path=path):
                self.assertEqual(re.findall(r'<link rel="canonical" href="([^"]*)">', self.page(path)),
                                 [f"https://{SITE}{path}"])

    def test_each_is_in_the_sitemap(self):
        sitemap = sitemap_xml(self.get)
        for path in PATHS.values():
            with self.subTest(path=path):
                self.assertEqual(sitemap.count(f"<loc>https://{SITE}{path}</loc>"), 1)

    def test_none_is_served_on_a_school_subdomain_or_the_portal(self):
        for path in PATHS.values():
            for host in (SCHOOL, PORTAL):
                with self.subTest(path=path, host=host):
                    response = self.get(path, host=host)
                    self.assertNotEqual(response.status_code, 200)
                    self.assertNotIn(b"Start your free first term", response.content)

    def test_title_puts_the_phrase_first_and_fits_and_so_does_the_description(self):
        titles, descriptions = set(), set()
        for page in LANDINGS:
            with self.subTest(path=page.path):
                text = self.page(page.path)
                (title,) = [html.unescape(t) for t in re.findall(r"<title>([^<]*)</title>", text)]
                (description,) = meta(text, "name", "description")
                self.assertTrue(title.lower().startswith(page.keyword.lower()), title)
                self.assertLessEqual(len(title), 60)
                self.assertLess(len(description), 155)
                self.assertIn("Classnode", title + description)
                self.assertNotRegex(title + description, DASHES)
                titles.add(title)
                descriptions.add(description)
        self.assertEqual((len(titles), len(descriptions)), (len(LANDINGS), len(LANDINGS)))
        self.assertEqual(len({page.keyword.lower() for page in LANDINGS}), len(LANDINGS), "one search, one page")

    def test_each_has_a_share_card_with_an_image(self):
        for path in PATHS.values():
            with self.subTest(path=path):
                text = self.page(path)
                (image,) = meta(text, "property", "og:image")
                self.assertTrue(image.startswith(f"https://{SITE}/"), image)
                self.assertEqual(meta(text, "property", "og:url"), [f"https://{SITE}{path}"])
                self.assertEqual(meta(text, "name", "twitter:card"), ["summary_large_image"])

    def test_headings_never_skip_a_level(self):
        for path in PATHS.values():
            with self.subTest(path=path):
                levels = [int(n) for n in re.findall(r"<h([1-6])\b", self.page(path))]
                self.assertEqual(levels[0], 1)
                self.assertGreaterEqual(levels.count(2), 4)
                for before, after in zip(levels, levels[1:]):
                    self.assertLessEqual(after, before + 1, levels)


class TheWordsTests(SchoolSetUp):
    def text(self, path, **kwargs):
        return visible_text("<body>" + main(self.get(path).content.decode()), **kwargs)

    def test_each_has_700_to_1200_words_but_the_cbt_and_the_pricing_page(self):
        for path in PATHS.values():
            low, high = WORDS.get(path, (700, 1200))
            with self.subTest(path=path):
                page = without_drawings(main(self.get(path).content.decode()))
                count = len(visible_text("<body>" + page).split())
                self.assertGreaterEqual(count, low)
                self.assertLessEqual(count, high)

    def test_the_writing_rules_hold(self):
        for path in PATHS.values():
            page = self.get(path).content.decode()
            text = visible_text(page)
            with self.subTest(path=path):
                self.assertNotRegex(page, DASHES, "an en or em dash anywhere in the page")
                self.assertNotIn("!", text)
                outside = visible_text(page, questions=False)
                # The one heading the owner wrote as a question, for a parent or a student who landed here.
                note = landing.BY_NAME["site-school-result-checker"].note
                outside = outside.replace(note.heading, "")
                self.assertNotIn("?", outside, "a question outside the questions")
                self.assertNotRegex(text, r"(^|[.:] )Imagine\b")
                for word in BANNED:
                    self.assertNotRegex(text.lower(), rf"(?<![a-z]){re.escape(word)}(?![a-z])", word)

    def test_the_cbt_page_says_the_live_screen_and_not_the_sitting_log(self):
        """Since #396 the invigilator has a live screen (`docs/cbt.md`, "Live invigilation"):
        who started, who is writing, who is offline, answers counted and time left, refreshed on
        its own, with no answers shown, and any member of staff may be named for one test. The
        page claims that and no more, and still says it does not lock the computer."""
        page = self.get("/cbt-software-for-schools/").content.decode()
        text = self.text("/cbt-software-for-schools/").lower()
        self.assertNotIn("watches the sitting log", text)
        for said in ("live screen", "who has started", "who is writing", "who is offline", "how many questions",
                     "time is left", "refreshes on its own", "shows no answers",
                     "name any member of staff as invigilator for one test"):
            with self.subTest(said=said):
                self.assertIn(said, text)
        self.assertIn("classnode does not lock the computer", text)
        # The structured data and the visible questions are the same words, and neither
        # repeats the old claim.
        self.assertNotIn("sitting log", page.lower())

    def test_no_coming_soon_and_nothing_that_is_not_built(self):
        for path in PATHS.values():
            with self.subTest(path=path):
                text = self.text(path).replace(landing.ADD_ONS, "").lower()
                for phrase in ("coming soon", "not yet", "custom domain", "own domain", "school email", "news post",
                               "forgot password", "premium", "testimonial"):
                    self.assertNotIn(phrase, text)

    def test_the_nigerian_school_words_are_there(self):
        """Written for a Nigerian secondary school: its offices, its classes and its year."""
        everything = " ".join(self.text(path) for path in PATHS.values())
        for word in ("JSS", "SS 3", "CA", "exam", "term", "session", "broadsheet", "proprietor",
                     "principal", "bursar"):
            with self.subTest(word=word):
                self.assertRegex(everything, rf"(?<![A-Za-z]){re.escape(word)}(?![a-z])")

    def test_no_two_pages_share_a_paragraph(self):
        """Each page is its own, the Lagos page included: none is a renamed copy of another."""
        seen = {}
        for page in LANDINGS:
            for section in page.sections:
                for paragraph in (*section.body, *section.after):
                    with self.subTest(path=page.path, paragraph=paragraph[:40]):
                        self.assertNotIn(paragraph, seen, f"also on {seen.get(paragraph)}")
                    seen[paragraph] = page.path

    def test_the_lagos_page_is_about_lagos(self):
        text = self.text("/school-management-software-lagos/")
        for phrase in ("Lagos, Nigeria", "set up within 48 hours of receiving your student list",
                       "Staff trained in person at your school", "WhatsApp and email, Monday to Friday",
                       "+234 811 967 7219", "hello@classnode.co"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)
        self.assertGreaterEqual(text.count("Lagos"), 12)

    def test_the_lagos_page_promises_no_visit_and_no_local_support(self):
        text = self.text("/school-management-software-lagos/").lower()
        for phrase in ("visit", "local support", "face to face", "call us"):
            with self.subTest(phrase=phrase):
                self.assertNotIn(phrase, text)

    def test_the_add_ons_line_is_on_the_pricing_page_alone(self):
        for path in PATHS.values():
            with self.subTest(path=path):
                self.assertEqual(self.text(path).count(landing.ADD_ONS), 1 if path == "/pricing/" else 0)
        pricing = self.text("/pricing/")
        self.assertIn("Staff and parent logins are not charged.", pricing)
        self.assertIn("CBT, the result checker and your school website, on your school's classnode.co "
                      "address, are included at no extra cost.", pricing)

    def test_the_excel_page_says_what_excel_does_well_and_where_it_breaks(self):
        page = self.get("/excel-vs-school-software/").content.decode()
        headings = [words(h) for h in re.findall(r"<h2\b[^>]*>(.*?)</h2>", page, flags=re.S)]
        self.assertIn("What an Excel result template does well", headings)
        self.assertIn("Where the spreadsheet starts to break", headings)
        self.assertIn("<table>", page)

    def test_the_price_is_the_settings(self):
        # The guide's table has other companies' prices in it, and some of them charge ₦1,500 for a plan.
        theirs = " ".join(f"{product.price} {product.cbt}" for product in SURVEY).count("₦1,500")
        with override_settings(PRICE_PER_STUDENT_NAIRA=1800, PRICE_PER_PUPIL_NAIRA=450):
            for path in PATHS.values():
                with self.subTest(path=path):
                    page = self.get(path).content.decode()
                    text = visible_text(without_drawings(page))
                    self.assertIn("₦1,800", text)
                    self.assertEqual(text.count("₦1,500"), theirs if path == GUIDE else 0)
                    self.assertNotRegex(text + meta(page, "name", "description")[0], r"₦400(?![,\d])")
        for path, price in (("/pricing/", "then ₦1,500 per student, per term, or ₦400 in nursery and primary"),
                            (NURSERY, "₦400 per pupil, per term")):
            self.assertIn(price, meta(self.get(path).content.decode(), "name", "description")[0])

    def test_a_page_any_school_may_read_gives_both_prices_and_the_nursery_page_its_own(self):
        """₦1,500 is for secondary and ₦400 for nursery and primary (the founder, 24 December 2026). A page
        that says it is for every school must not leave a primary school reading the wrong one."""
        both = "₦1,500 per student in secondary and ₦400 per pupil in nursery and primary, per term"
        for page in LANDINGS:
            source = self.get(page.path).content.decode()
            text = visible_text(source)
            (note,) = re.findall(r'<p class="hero-note">(.*?)</p>', source, flags=re.S)
            with self.subTest(path=page.path):
                if page.audience == "For Nigerian secondary schools":
                    self.assertIn("then ₦1,500 per student, per term. No setup fee.", words(note))
                elif page.path == NURSERY:
                    self.assertIn("The first term is free, then ₦400 per pupil, per term. No setup fee.", words(note))
                    self.assertIn("A school of 200 pupils pays ₦80,000 a term", text)
                else:
                    self.assertIn(both, words(note) if page.price else text)
                    # Bar the pricing page, which sets the two out one by one, no price stands alone.
                    if not page.pricing:
                        self.assertNotIn("₦1,500 per student, per term", text)

    def test_location_is_lagos_nigeria(self):
        for path in PATHS.values():
            with self.subTest(path=path):
                text = self.text(path)
                self.assertIn("We are in Lagos, Nigeria.", text)
                self.assertNotIn("Abeokuta", self.get(path).content.decode())


class TheQuestionsTests(SchoolSetUp):
    def test_four_to_six_questions_bar_two_pages_and_the_structured_data_is_them_word_for_word(self):
        for page in LANDINGS:
            with self.subTest(path=page.path):
                text = self.get(page.path).content.decode()
                shown = shown_questions(text)
                low, high = QUESTIONS.get(page.path, (4, 6))
                self.assertGreaterEqual(len(shown), low)
                self.assertLessEqual(len(shown), high)
                for question, _ in shown:
                    self.assertTrue(question.endswith("?"), question)
                self.assertEqual(text.count("application/ld+json"), 1)
                data = structured(text)
                self.assertEqual(data["@context"], "https://schema.org")
                (faq,) = [item for item in data["@graph"] if item["@type"] == "FAQPage"]
                given = [(q["name"], q["acceptedAnswer"]["text"]) for q in faq["mainEntity"]]
                self.assertEqual(given, shown)

    def test_no_ratings_or_reviews_in_any_markup(self):
        for path in PATHS.values():
            with self.subTest(path=path):
                raw = json.dumps(structured(self.get(path).content.decode()))
                for word in ("aggregateRating", '"Review"', '"Rating"', "reviewRating", "ratingValue"):
                    self.assertNotIn(word, raw)

    def test_the_homepage_software_price_is_1500_naira_per_student_per_term(self):
        graph = {item["@type"]: item for item in structured(self.get().content.decode())["@graph"]}
        _, then, _ = graph["SoftwareApplication"]["offers"]
        self.assertEqual((then["price"], then["priceCurrency"]), ("1500", "NGN"))
        self.assertEqual(then["priceSpecification"]["unitText"], "per student, per term")


class TheActionsAndLinksTests(SchoolSetUp):
    def test_each_offers_the_free_first_term_whatsapp_and_the_email(self):
        for path in PATHS.values():
            with self.subTest(path=path):
                page = main(self.get(path).content.decode())
                self.assertGreaterEqual(
                    len(re.findall(r'<a class="btn[^"]*" href="/#demo">Start your free first term</a>', page)), 2)
                self.assertGreaterEqual(page.count('href="https://wa.me/2348119677219" rel="noopener"'), 2)
                self.assertIn('href="mailto:hello@classnode.co"', page)

    def test_whatsapp_is_the_support_phone_setting(self):
        with override_settings(SITE_PHONE="+2348000000000"):
            self.assertIn('href="https://wa.me/2348000000000"', self.get("/pricing/").content.decode())
        with override_settings(SITE_PHONE=""):
            self.assertNotIn("wa.me", self.get("/pricing/").content.decode())

    def test_each_links_two_or_three_related_pages_and_the_homepage(self):
        for page in LANDINGS:
            with self.subTest(path=page.path):
                self.assertIn(len(page.related), (2, 3))
                self.assertNotIn(page.name, page.related)
                related = self.get(page.path).content.decode().split('class="land-related"', 1)[1].split("</nav>", 1)[0]
                links = re.findall(r'<a href="([^"]+)">', related)
                self.assertEqual(links, [PATHS[name] for name in page.related] + ["/"])

    def solution_links(self, path):
        """The addresses in the footer's lists of solution pages, in order."""
        footer = self.get(path).content.decode().split('<footer class="site-foot', 1)[1]
        lists = footer.split('class="foot-col foot-solutions"')[1:]
        return [link for part in lists for link in re.findall(r'<a href="([^"]+)"', part.split("</div>", 1)[0])]

    def test_the_homepages_cards_link_to_the_first_eight(self):
        home = main(self.get().content.decode())
        eight = [PATHS[name] for name, _, _ in HOME_SOLUTIONS]
        self.assertEqual(len(eight), 8)
        for path in eight:
            with self.subTest(path=path):
                self.assertIn(f'href="{path}"', home)

    def test_the_footer_of_every_page_links_to_all_of_them(self):
        self.assertCountEqual([name for name, _, _ in SOLUTIONS], PATHS, "each has its short name")
        grouped = [name for _, names in FOOTER for name in names]
        self.assertEqual(sorted([*grouped, "site-pricing"]), sorted(PATHS), "the price is under Product")
        for path in ["/", *PATHS.values(), "/faq/", "/about/", "/blog/", "/tools/", "/ibadan/"]:
            page = self.get(path).content.decode()
            with self.subTest(path=path):
                # Then the Ibadan and Oyo hub (`website.local`), then CBT centre setup.
                self.assertEqual(self.solution_links(path), [PATHS[n] for n in grouped] + ["/ibadan/", "/cbt-centre-setup/"])
                self.assertIn('<a href="/pricing/"', page.split('<footer class="site-foot', 1)[1])


class TheScreensTests(SchoolSetUp):
    def test_screens_are_lazy_webp_sized_described_and_small(self):
        used = set()
        for page in LANDINGS:
            text = main(self.get(page.path).content.decode())
            images = re.findall(r"<img\b[^>]*>", text)
            with self.subTest(path=page.path):
                self.assertGreaterEqual(len(images), 1)
                # The first screen is words and buttons only: nothing above the first section's heading.
                self.assertLess(text.index('<h1'), text.index("<img"))
                self.assertLess(text.index('class="hero-actions"'), text.index("<img"))
            for tag in images:
                with self.subTest(path=page.path, image=tag[:60]):
                    self.assertIn('loading="lazy"', tag)
                    self.assertRegex(tag, r'srcset="[^"]+\.webp \d+w, [^"]+\.webp \d+w"')
                    self.assertRegex(tag, r'width="\d+" height="\d+"')
                    alt = re.search(r'alt="([^"]+)"', tag).group(1)
                    self.assertGreaterEqual(len(alt), 40)
                    self.assertIn("demo", html.unescape(alt).lower())
        for shot in SHOTS.values():
            for file, _ in shot.files:
                used.add(file)
                with self.subTest(file=file):
                    self.assertTrue((STATIC / file).exists(), file)
                    self.assertLess((STATIC / file).stat().st_size, 60 * 1000)

    def test_every_shot_is_used_and_every_section_shot_exists(self):
        named = {section.shot for page in LANDINGS for section in page.sections if section.shot}
        self.assertEqual(named, set(SHOTS))

    def test_whatsapp_address_comes_from_the_setting(self):
        self.assertEqual(landing.whatsapp(), "https://wa.me/2348119677219")


class TheGuideTests(SchoolSetUp):
    """`/best-school-management-software-nigeria/`: other companies' prices, stated and not judged."""

    def setUp(self):
        super().setUp()
        self.page = main(self.get(GUIDE).content.decode())
        self.text = visible_text("<body>" + self.page)

    def test_it_says_first_that_classnode_is_ours_and_ranks_nobody(self):
        lead = words(re.search(r'<p class="hero-lead">(.*?)</p>', self.page, flags=re.S).group(1))
        self.assertTrue(lead.startswith("We make Classnode, one of the products on this page"), lead)
        self.assertIn("Classnode is not the cheapest product here.", self.text)
        for claim in ("number one", "no. 1", "#1", "top rated", "leading", "we recommend", "winner", "out of 5", "stars"):
            self.assertNotIn(claim, self.text.lower())

    def test_the_table_is_the_survey_in_the_order_of_the_alphabet(self):
        rows = re.findall(r'<tr><th scope="row">(.*?)</th><td>(.*?)</td><td>(.*?)</td><td>(.*?)</td></tr>', self.page)
        rows = [tuple(html.unescape(cell) for cell in row) for row in rows]
        names = [row[0].split(" (")[0] for row in rows]
        self.assertEqual(names, sorted([p.name for p in SURVEY] + ["Classnode"], key=str.lower))
        for product in SURVEY:
            with self.subTest(product=product.name):
                self.assertIn((f"{product.name} ({product.site})", product.price, product.cbt, product.start), rows)

    def test_a_price_is_dated_and_says_where_it_was_read(self):
        self.assertIn(f"on each company's own website on {CHECKED.day} {CHECKED:%B %Y}", self.text)
        self.assertIn("Prices change, so check with the company.", self.text)
        self.assertGreaterEqual(LASTMOD["site-best-software"], CHECKED.isoformat())
        self.assertEqual(re.findall(r'href="(https?://(?!wa\.me)[^"]+)"', self.page), [], "the addresses are read, not followed")

    def test_the_figures_in_the_words_are_the_surveys(self):
        """The range and the number of companies are written out in three places: all of them move with the table."""
        each = [naira for product in SURVEY for naira, _ in product.plans]
        self.assertIn(f"published prices ran from ₦{min(each):,} to ₦{max(each):,} for each student", self.text)
        self.assertIn("what eight companies charge", self.text)
        self.assertEqual(len(SURVEY) + 1, 8)
        pricing = visible_text("<body>" + main(self.get("/pricing/").content.decode()))
        self.assertIn(f"In {CHECKED:%B %Y} we read the prices seven other companies show", pricing)
        self.assertIn(f"They run from ₦{min(each):,} to ₦{max(each):,} for each student, each term", pricing)

    def test_a_plan_without_cbt_is_never_given_as_one_with_it(self):
        for product in SURVEY:
            first = next((naira for naira, tests in product.plans if tests), None)
            with self.subTest(product=product.name):
                if product.cbt_words:
                    continue
                self.assertEqual(product.cbt, f"₦{first:,}")
