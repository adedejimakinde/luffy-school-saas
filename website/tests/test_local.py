"""The Ibadan and Oyo State pages (`website.local`): a hub and three pages under it.

Each answers 200 on the public site and 404 on a school's host and on the portal,
with one h1 holding its main search phrase, a canonical address on
`https://www.`, `index, follow`, a share card of its own, a place in the sitemap,
800 to 1,300 words, a visible "Last updated" that is its WebPage's `dateModified`,
and JSON-LD that parses and carries WebPage, BreadcrumbList (Home, Ibadan, the page)
and FAQPage, plus Service on the three child pages. The questions on the page are
the FAQPage word for word. The answer under the h1 names Classnode, Ibadan and Oyo
State, and the price. `/facts/` and `/llms.txt` link all four in the same words.
The case study draws nothing at all unless the owner turns it on.
"""

import html
import json
import re
from pathlib import Path
from urllib.robotparser import RobotFileParser

from django.conf import settings
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from blog.models import Post, Status
from website import local
from website.crawlers import AI_CRAWLERS
from website.tests.sitemaps import sitemap_xml
from website.facts import AREAS_SERVED, IN_PERSON, SETUP_TIME
from website.landing import BY_NAME as SOLUTIONS
from website.tests.test_homepage import BANNED, BARE, PORTAL, SITE, visible_text, without_drawings, words
from website.tests.test_seo import SCHOOL, SchoolSetUp, meta

PATHS = {page.name: page.path for page in local.PAGES}
DASHES = re.compile("[\u2013\u2014]")
CANONICAL = re.compile(r'<link rel="canonical" href="([^"]*)">')


def main(page):
    return page.split('<main id="main">', 1)[1].split("</main>", 1)[0]


def graph(page):
    (raw,) = re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, flags=re.S)
    return json.loads(raw)["@graph"]


def by_type(page):
    nodes = {}
    for node in graph(page):
        nodes.setdefault(node["@type"], []).append(node)
    return nodes


def shown_questions(page):
    return [
        (html.unescape(q).strip(), words(a))
        for q, a in re.findall(
            r'<div class="lp-qa">\s*<h3>(.*?)</h3>\s*<p>(.*?)</p>\s*</div>', page, flags=re.S
        )
    ]


class LocalSetUp(SchoolSetUp):
    def page(self, path, **kwargs):
        response = self.get(path, **kwargs)
        self.assertEqual(response.status_code, 200, path)
        return response.content.decode()


class TheFourPagesTests(LocalSetUp):
    def test_they_are_at_the_addresses_asked_for(self):
        self.assertEqual(list(PATHS.values()), [
            "/ibadan/", "/ibadan/cbt-software-for-schools/", "/ibadan/result-computation-software/",
            "/ibadan/school-website-design/",
        ])
        for name, path in PATHS.items():
            self.assertEqual(reverse(name, urlconf=settings.SITE_URLCONF), path)

    def test_each_answers_200_on_www_with_exactly_one_h1_holding_its_phrase(self):
        for page in local.PAGES:
            with self.subTest(path=page.path):
                found = re.findall(r"<h1\b[^>]*>(.*?)</h1>", self.page(page.path), flags=re.S)
                self.assertEqual(len(found), 1)
                self.assertIn(page.keyword.lower(), words(found[0]).lower())

    def test_each_names_its_canonical_on_www_with_a_trailing_slash_and_says_index_follow(self):
        for path in PATHS.values():
            with self.subTest(path=path):
                text = self.page(path)
                (canonical,) = CANONICAL.findall(text)
                self.assertEqual(canonical, f"https://{SITE}{path}")
                self.assertTrue(canonical.startswith(f"https://{SITE}/") and canonical.endswith("/"))
                self.assertEqual(meta(text, "name", "robots"), ["index, follow"])
                self.assertIn('<html lang="en-NG">', text)
                self.assertNotIn("X-Robots-Tag", self.get(path))

    def test_each_is_in_the_sitemap_once_with_its_date(self):
        sitemap = sitemap_xml(self.get)
        for path in PATHS.values():
            with self.subTest(path=path):
                entry = f"<loc>https://{SITE}{path}</loc>"
                self.assertEqual(sitemap.count(entry), 1)
                modified = local.BY_PATH[path].modified
                self.assertIn(f"{entry}<lastmod>{modified}</lastmod>", re.sub(r"\s+", "", sitemap))

    def test_none_is_served_on_a_school_subdomain_or_the_portal(self):
        for path in PATHS.values():
            for host in (SCHOOL, PORTAL):
                with self.subTest(path=path, host=host):
                    response = self.get(path, host=host)
                    self.assertEqual(response.status_code, 404)
                    self.assertNotIn(b"Ibadan", response.content)

    def test_the_bare_domain_is_one_301_to_www(self):
        for path in PATHS.values():
            for secure in (False, True):
                with self.subTest(path=path, secure=secure):
                    response = self.get(path, host=BARE, secure=secure)
                    self.assertEqual(response.status_code, 301)
                    self.assertEqual(response["Location"], f"https://{SITE}{path}")
                    # The target is final: it answers 200 with no second hop.
                    self.assertEqual(self.get(path, secure=True).status_code, 200)

    def test_without_the_trailing_slash_is_one_301_to_with_it(self):
        response = self.get("/ibadan")
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response["Location"], "/ibadan/")

    def test_title_and_description_fit_and_put_the_phrase_first(self):
        seen = set()
        for page in local.PAGES:
            with self.subTest(path=page.path):
                text = self.page(page.path)
                (title,) = [html.unescape(t) for t in re.findall(r"<title>([^<]*)</title>", text)]
                (description,) = meta(text, "name", "description")
                self.assertTrue(title.lower().startswith(page.keyword.lower()), title)
                self.assertLess(len(title), 60)
                self.assertLess(len(description), 155)
                seen |= {title, description}
        self.assertEqual(len(seen), 8)

    def test_each_has_its_own_open_graph_and_twitter_card(self):
        images = set()
        for name, path in PATHS.items():
            with self.subTest(path=path):
                text = self.page(path)
                (image,) = meta(text, "property", "og:image")
                self.assertEqual(meta(text, "property", "og:url"), [f"https://{SITE}{path}"])
                self.assertEqual(meta(text, "property", "og:type"), ["website"])
                self.assertEqual(meta(text, "property", "og:locale"), ["en_NG"])
                self.assertEqual(meta(text, "property", "og:site_name"), ["Classnode"])
                self.assertEqual(meta(text, "property", "og:image:width"), ["1200"])
                self.assertEqual(meta(text, "property", "og:image:height"), ["630"])
                self.assertEqual(meta(text, "property", "og:image:type"), ["image/png"])
                self.assertEqual(meta(text, "name", "twitter:card"), ["summary_large_image"])
                self.assertTrue(image.startswith(f"https://{SITE}/"), image)
                self.assertIn(f"/{name}", image)
                images.add(image)
                from PIL import Image

                with Image.open(Path(settings.BASE_DIR) / "static/website/share" / f"{name}.png") as picture:
                    self.assertEqual(picture.size, (1200, 630))
        self.assertEqual(len(images), 4)

    def test_headings_never_skip_a_level(self):
        for path in PATHS.values():
            with self.subTest(path=path):
                levels = [int(n) for n in re.findall(r"<h([1-6])\b", self.page(path))]
                self.assertEqual((levels[0], levels.count(1)), (1, 1))
                for before, after in zip(levels, levels[1:]):
                    self.assertLessEqual(after, before + 1, levels)


class TheWordsTests(LocalSetUp):
    def test_each_has_800_to_1300_words(self):
        for path in PATHS.values():
            with self.subTest(path=path):
                count = len(visible_text("<body>" + without_drawings(main(self.page(path)))).split())
                self.assertGreaterEqual(count, 800)
                self.assertLessEqual(count, 1300)

    def test_the_writing_rules_hold(self):
        for path in PATHS.values():
            text = self.page(path)
            body = main(text)
            outside_questions = visible_text("<body>" + re.sub(r"<h3>[^<]*\?</h3>", " ", body))
            with self.subTest(path=path):
                self.assertNotRegex(text, DASHES, "an en or em dash anywhere in the page")
                self.assertNotIn("!", visible_text(text))
                self.assertNotIn("?", outside_questions, "a question mark outside the questions")
                self.assertNotRegex(text.lower(), r"click here|trusted by|rated \d")
                for word in BANNED:
                    self.assertNotRegex(visible_text(text).lower(), rf"(?<![a-z]){re.escape(word)}(?![a-z])", word)

    def test_no_real_school_or_street_address_is_named(self):
        for path in PATHS.values():
            text = visible_text(self.page(path))
            with self.subTest(path=path):
                # The only schools named are Classnode's two demo schools, each called a demo.
                for before, _ in re.findall(r"((?:[A-Z][\w()]* ){1,3})(College|Academy|High School|Grammar School)\b", text):
                    self.assertIn("Crestfield", before)
                self.assertNotRegex(text, r"\b\d+,? [A-Z][a-z]+ (Road|Street|Avenue|Close|Way)\b")

    def test_the_answer_block_names_classnode_the_places_and_the_price(self):
        for page in local.PAGES:
            text = self.page(page.path)
            (answer,) = re.findall(r'<p class="lp-answer">(.*?)</p>', text, flags=re.S)
            answer = words(answer)
            with self.subTest(path=page.path):
                self.assertTrue(answer.startswith("Classnode "), answer)
                self.assertIn("Ibadan", answer)
                self.assertIn("Oyo State", answer)
                self.assertIn("₦1,500 per student, per term", answer)
                self.assertIn("first term is free", answer)
                self.assertIn("no setup fee", answer)
                self.assertIn(len(re.findall(r"[.] (?=[A-Z])", answer)) + 1, (2, 3))

    def test_classnode_is_named_in_the_first_part_and_every_question_or_its_answer(self):
        for page in local.PAGES:
            text = self.page(page.path)
            first = re.search(r'<section class="lp-part[^"]*" id="part-1".*?</section>', text, flags=re.S).group(0)
            with self.subTest(path=page.path):
                self.assertIn("Classnode", visible_text("<body>" + first))
                for question, answer in shown_questions(text):
                    self.assertIn("Classnode", question + answer, question)

    def test_the_last_updated_date_is_the_webpages_date_modified(self):
        dates = {
            "/ibadan/": ("2026-12-24", "24 December 2026"),
            "/ibadan/cbt-software-for-schools/": ("2026-12-15", "15 December 2026"),
            "/ibadan/result-computation-software/": ("2026-12-23", "23 December 2026"),
            "/ibadan/school-website-design/": ("2026-12-15", "15 December 2026"),
        }
        for path in PATHS.values():
            text = self.page(path)
            (stamp,) = re.findall(r'Last updated <time datetime="([^"]+)">([^<]+)</time>', text)
            (webpage,) = by_type(text)["WebPage"]
            with self.subTest(path=path):
                self.assertEqual(stamp, dates[path])
                self.assertEqual(webpage["dateModified"], dates[path][0])

    def test_the_price_is_the_settings(self):
        with override_settings(PRICE_PER_STUDENT_NAIRA=2000, PRICE_PER_PUPIL_NAIRA=450):
            for path in PATHS.values():
                with self.subTest(path=path):
                    text = self.page(path)
                    self.assertIn("₦2,000", text)
                    self.assertNotIn("₦1,500", text)
                    self.assertNotIn("₦400", text)
            # The hub is for any school in Oyo State, so it gives both.
            self.assertIn("₦2,000 per student in secondary and ₦450 per pupil in nursery and primary",
                          visible_text(self.page("/ibadan/")))

    def test_the_cbt_page_cites_its_news_sources_with_visible_links(self):
        text = self.page("/ibadan/cbt-software-for-schools/")
        sources = re.search(r'<p class="lp-sources">(.*?)</p>', text, flags=re.S).group(1)
        self.assertIn('href="https://leadership.ng/oyo-to-procure-60000-laptops-for-waec-cbt-transition/"', sources)
        self.assertIn("60,000 laptops", visible_text(text))

    def test_the_oyo_cities_are_named_in_text_only(self):
        text = self.page("/ibadan/")
        for city in local.CITIES:
            self.assertIn(city, visible_text(text))
        self.assertNotRegex(text, r'href="[^"]*(ogbomoso|iseyin|saki)')


class TheOyoSheetTests(LocalSetUp):
    PAGES = ("/ibadan/", "/ibadan/result-computation-software/")
    SLUG = "oyo-state-continuous-assessment-ca-60-to-30"

    def section(self, path):
        text = self.page(path)
        return re.search(
            r'<section class="lp-part[^"]*" id="oyo-state-report-sheet".*?</section>', text, flags=re.S
        ).group(0)

    def test_the_hub_and_the_results_page_say_what_the_sheet_is(self):
        for path in self.PAGES:
            shown = words(self.section(path))
            with self.subTest(path=path):
                for needed in (
                    "Oyo State report sheet", "six scores of 10", "attendance", "notebooks", "Open Day", "textbooks",
                    "school test", "teacher test", "halved to 30", "half marks kept exactly", "out of 70",
                    "class teacher enters the Open Day mark once", "from the register", "cumulative average",
                    "promotion status, which the principal sets",
                ):
                    self.assertIn(needed, shown)

    def test_no_page_says_there_is_no_oyo_template(self):
        for path in PATHS.values():
            with self.subTest(path=path):
                self.assertNotIn("does not have an Oyo State", self.page(path))

    def test_the_blog_post_is_linked_only_while_it_is_published(self):
        link = f'href="/blog/{self.SLUG}/"'
        for path in self.PAGES:
            with self.subTest(path=path):
                self.assertNotIn(link, self.section(path))
        author = User.objects.create_user("writer@blog.example", "a-long-password-1", full_name="Kemi Oladipo")
        Post.objects.create(
            author=author, title="Oyo State continuous assessment", slug=self.SLUG, status=Status.PUBLISHED,
            published_at=timezone.now(),
        )
        for path in self.PAGES:
            with self.subTest(path=path):
                self.assertIn(link, self.section(path))


class TheLinksTests(LocalSetUp):
    def links(self, path):
        return re.findall(r'<a\b[^>]*\bhref="([^"]+)"[^>]*>(.*?)</a>', main(self.page(path)), flags=re.S)

    def test_the_hub_links_every_child_and_pricing(self):
        hrefs = {href for href, _ in self.links("/ibadan/")}
        for name in local.CHILDREN:
            self.assertIn(PATHS[name], hrefs)
        self.assertIn("/pricing/", hrefs)

    def test_each_child_links_its_national_twin_the_hub_and_one_sibling(self):
        for name in local.CHILDREN:
            page = local.BY_NAME[name]
            hrefs = {href for href, _ in self.links(page.path)}
            with self.subTest(path=page.path):
                self.assertIn(SOLUTIONS[page.twin].path, hrefs)
                self.assertIn("/ibadan/", hrefs)
                self.assertIn(PATHS[page.sibling], hrefs)
                self.assertNotEqual(page.sibling, name)

    def test_link_words_say_where_they_go(self):
        for path in PATHS.values():
            for href, label in self.links(path):
                with self.subTest(path=path, href=href):
                    text = words(label).lower()
                    self.assertNotIn(text, {"click here", "here", "read more", "this page", "link", "more"})
                    self.assertGreaterEqual(len(text), 2)

    def test_every_footer_links_the_hub_as_ibadan_and_oyo(self):
        for path in ("/", "/pricing/", "/faq/", *PATHS.values()):
            with self.subTest(path=path):
                self.assertRegex(self.page(path), r'<a href="/ibadan/"[^>]*>Ibadan and Oyo</a>')

    def test_the_sticky_bar_offers_whatsapp_from_the_setting_and_the_free_first_term(self):
        digits = re.sub(r"\D", "", settings.SITE_PHONE)
        for path in PATHS.values():
            bar = re.search(r'<div class="lp-sticky">(.*?)</div>', self.page(path), flags=re.S).group(1)
            with self.subTest(path=path):
                self.assertIn(f'href="https://wa.me/{digits}"', bar)
                self.assertIn("Start your free first term", bar)
                self.assertIn("mailto:hello@classnode.co", self.page(path))


class TheStructuredDataTests(LocalSetUp):
    def test_it_parses_and_has_webpage_breadcrumbs_and_faq_and_service_on_children(self):
        for page in local.PAGES:
            nodes = by_type(self.page(page.path))
            with self.subTest(path=page.path):
                for kind in ("Organization", "WebSite", "SoftwareApplication", "WebPage", "BreadcrumbList", "FAQPage"):
                    self.assertEqual(len(nodes.get(kind, [])), 1, kind)
                self.assertEqual(len(nodes.get("Service", [])), 1 if page.name in local.CHILDREN else 0)

    def test_the_webpage(self):
        for page in local.PAGES:
            text = self.page(page.path)
            (node,) = by_type(text)["WebPage"]
            (title,) = re.findall(r"<title>([^<]*)</title>", text)
            with self.subTest(path=page.path):
                self.assertEqual(node["url"], f"https://{SITE}{page.path}")
                self.assertEqual(node["name"], html.unescape(title))
                self.assertEqual(node["description"], meta(text, "name", "description")[0])
                self.assertEqual(node["inLanguage"], "en-NG")
                self.assertEqual(node["datePublished"], local.PUBLISHED)
                self.assertEqual(node["isPartOf"], {"@id": f"https://{SITE}/#website"})
                self.assertEqual(node["about"], {"@id": f"https://{SITE}/#software"})

    def test_the_breadcrumbs_are_home_ibadan_and_the_page(self):
        for page in local.PAGES:
            (crumbs,) = by_type(self.page(page.path))["BreadcrumbList"]
            names = [item["name"] for item in crumbs["itemListElement"]]
            items = [item["item"] for item in crumbs["itemListElement"]]
            with self.subTest(path=page.path):
                expected = ["Home", "Ibadan"] + ([] if page.path == "/ibadan/" else [page.short])
                self.assertEqual(names, expected)
                self.assertEqual(items[0], f"https://{SITE}/")
                self.assertEqual(items[-1], f"https://{SITE}{page.path}")

    def test_four_to_six_questions_and_the_faq_page_is_them_word_for_word(self):
        for page in local.PAGES:
            text = self.page(page.path)
            shown = shown_questions(text)
            (faq,) = by_type(text)["FAQPage"]
            given = [(q["name"], q["acceptedAnswer"]["text"]) for q in faq["mainEntity"]]
            with self.subTest(path=page.path):
                self.assertGreaterEqual(len(shown), 4)
                self.assertLessEqual(len(shown), 6)
                self.assertEqual(given, shown)
                for question, _ in shown:
                    self.assertTrue(question.endswith("?"), question)

    def test_the_service_on_each_child(self):
        for name in local.CHILDREN:
            page = local.BY_NAME[name]
            (service,) = by_type(self.page(page.path))["Service"]
            with self.subTest(path=page.path):
                self.assertEqual(service["serviceType"], page.service_type)
                self.assertEqual(service["provider"]["legalName"], "Classnode Edtech Limited")
                self.assertEqual(service["areaServed"], [
                    {"@type": "City", "name": "Ibadan"},
                    {"@type": "AdministrativeArea", "name": "Oyo State"},
                    {"@type": "Country", "name": "Nigeria"},
                ])

    def test_the_organization_and_the_software(self):
        nodes = by_type(self.page("/ibadan/"))
        (org,), (software,) = nodes["Organization"], nodes["SoftwareApplication"]
        self.assertEqual((org["name"], org["legalName"]), ("Classnode", "Classnode Edtech Limited"))
        self.assertEqual(org["email"], "hello@classnode.co")
        self.assertEqual(org["telephone"], "+2348119677219")
        self.assertEqual(org["address"], {"@type": "PostalAddress", "addressLocality": "Lagos", "addressCountry": "NG"})
        self.assertEqual(org["areaServed"], {"@type": "Country", "name": "Nigeria"})
        self.assertIn("https://www.youtube.com/@Classnode", org["sameAs"])
        self.assertEqual(software["applicationCategory"], "EducationalApplication")
        self.assertEqual(software["operatingSystem"], "Web")
        self.assertEqual(software["areaServed"], {"@type": "Country", "name": "Nigeria"})
        later = [offer for offer in software["offers"] if offer["price"] != "0"]
        self.assertEqual([(o["price"], o["priceCurrency"]) for o in later], [("1500", "NGN"), ("400", "NGN")])
        self.assertEqual([o["priceSpecification"]["unitText"] for o in later],
                         ["per student, per term", "per pupil, per term"])

    def test_no_review_rating_local_business_or_street_address(self):
        for path in PATHS.values():
            raw = json.dumps(graph(self.page(path)))
            with self.subTest(path=path):
                for word in ("Review", "AggregateRating", "aggregateRating", "ratingValue", "LocalBusiness",
                             "streetAddress", "postalCode"):
                    self.assertNotIn(word, raw)
                self.assertNotRegex(raw, DASHES)


class TheCaseStudyTests(LocalSetUp):
    STUDY = {"enabled": True, "quote": "Our results went home on the last day of term.", "name": "A. Principal",
             "role": "Principal", "school": "A School", "photos": []}

    def test_off_by_default_it_renders_nothing(self):
        self.assertFalse(settings.IBADAN_CASE_STUDY["enabled"])
        for path in PATHS.values():
            with self.subTest(path=path):
                text = self.page(path)
                self.assertNotIn("lp-case", text)
                self.assertNotIn("<blockquote", text)

    def test_on_without_a_quote_it_still_renders_nothing(self):
        with override_settings(IBADAN_CASE_STUDY={**self.STUDY, "quote": " "}):
            self.assertNotIn("lp-case", self.page("/ibadan/"))

    def test_on_with_a_quote_it_shows_the_slots(self):
        with override_settings(IBADAN_CASE_STUDY=self.STUDY):
            text = self.page("/ibadan/")
        self.assertIn("Our results went home on the last day of term.", text)
        self.assertIn("<b>A. Principal</b>, Principal, A School", text)


class TheSiteWideTests(LocalSetUp):
    def test_robots_txt_names_the_sitemap_and_lets_every_listed_crawler_in(self):
        body = self.get("/robots.txt").content.decode()
        for name in ("sitemap", "sitemap-pages", "sitemap-blog", "sitemap-tools"):
            self.assertIn(f"Sitemap: https://{SITE}/{name}.xml", body)
        expected = {
            "Googlebot", "Bingbot", "Google-Extended", "GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot",
            "Claude-SearchBot", "Claude-User", "PerplexityBot", "Perplexity-User", "Applebot", "Applebot-Extended",
        }
        self.assertEqual(set(AI_CRAWLERS), expected)
        parser = RobotFileParser()
        parser.parse(body.splitlines())
        for agent in expected:
            for path in ("/", *PATHS.values(), "/pricing/", "/facts/", "/llms.txt"):
                with self.subTest(agent=agent, path=path):
                    self.assertTrue(parser.can_fetch(agent, f"https://{SITE}{path}"))
                    self.assertIn(f"User-agent: {agent}\n", body)
            self.assertFalse(parser.can_fetch(agent, f"https://{SITE}/admin/"))

    def test_the_portal_and_a_school_stay_closed(self):
        for host in (PORTAL, SCHOOL):
            with self.subTest(host=host):
                parser = RobotFileParser()
                parser.parse(self.get("/robots.txt", host=host).content.decode().splitlines())
                self.assertFalse(parser.can_fetch("GPTBot", f"https://{host}/ibadan/"))
                self.assertEqual(self.get("/", host=host).get("X-Robots-Tag"), "noindex, nofollow")

    def test_llms_txt_lists_the_four_under_their_heading_in_the_facts_words(self):
        text = self.get("/llms.txt").content.decode()
        section = text.split("## Ibadan and Oyo State", 1)[1].split("\n## ", 1)[0]
        self.assertIn(f"{AREAS_SERVED} {IN_PERSON} {SETUP_TIME}", section)
        for page in local.PAGES:
            with self.subTest(path=page.path):
                self.assertIn(f"(https://{SITE}{page.path}): {page.description}", section)
                self.assertEqual(text.count(f"(https://{SITE}{page.path})"), 1)

    def test_facts_has_areas_served_and_links_the_four(self):
        text = self.page("/facts/")
        shown = visible_text(text)
        for line in (AREAS_SERVED, IN_PERSON, SETUP_TIME):
            self.assertIn(line, shown)
        for path in PATHS.values():
            self.assertIn(f'href="{path}"', text)

    def test_the_facts_the_pages_and_the_data_agree(self):
        """Price, setup time, contact and company name, said the same way everywhere. The homepage is for
        secondary schools and gives their price; the pages any school may read give both."""
        facts = visible_text(self.page("/facts/"))
        llms = self.get("/llms.txt").content.decode()
        home = visible_text(self.page("/"))
        pricing = visible_text(self.page("/pricing/"))
        secondary = "The first term is free, then ₦1,500 per student, per term. No setup fee."
        both = "The first term is free, then ₦1,500 per student in secondary and ₦400 per pupil in nursery and primary, per term."
        for name, text, sentence in (("facts", facts, both), ("llms", llms, both), ("home", home, secondary),
                                     ("pricing", pricing, both)):
            with self.subTest(source=name):
                self.assertIn(sentence, text)
                self.assertIn("hello@classnode.co", text)
                self.assertIn("Classnode Edtech Limited", text)
        for name, text in (("facts", facts), ("llms", llms), ("pricing", pricing)):
            with self.subTest(source=name):
                self.assertIn("+234 811 967 7219", text)
        self.assertIn("within 48 hours of sending its student list", facts)
        hub = visible_text(self.page("/ibadan/"))
        self.assertIn("within 48 hours of sending its student list", hub)
        (org,) = by_type(self.page("/"))["Organization"]
        self.assertEqual((org["email"], org["telephone"], org["legalName"]),
                         ("hello@classnode.co", "+2348119677219", "Classnode Edtech Limited"))

    def test_the_custom_404_is_a_real_404(self):
        response = self.get("/ibadan/no-such-page/")
        self.assertEqual(response.status_code, 404)
        self.assertNotIn(b'<link rel="canonical"', response.content)

    def test_the_first_screen_is_a_drawing_and_every_image_is_webp_sized_described_and_lazy(self):
        """The city is drawn inline, so the first screen waits for no picture."""
        for page in local.PAGES:
            text = main(self.page(page.path))
            tags = re.findall(r"<img\b[^>]*>", text)
            with self.subTest(path=page.path):
                self.assertGreaterEqual(len(tags), 1)
                self.assertLess(text.index(f'<div class="art art-{page.art} '), text.index("<img"))
                for tag in tags:
                    self.assertIn('loading="lazy"', tag)
                    self.assertNotIn("fetchpriority", tag)
                    self.assertRegex(tag, r'src="[^"]+\.webp"')
                    self.assertRegex(tag, r'\bwidth="\d+"')
                    self.assertRegex(tag, r'\bheight="\d+"')
                    self.assertRegex(tag, r'\balt="[^"]*(demo|Demo)[^"]*"')

    def test_motion_is_only_for_those_who_have_not_asked_for_less(self):
        css = re.sub(r"/\*.*?\*/", "", (Path(settings.BASE_DIR) / "static/website/local.css").read_text(), flags=re.S)
        outside = css.split("@media (prefers-reduced-motion: no-preference)", 1)[0]
        self.assertNotRegex(outside, r"\banimation(-timeline)?\s*:")
        self.assertNotRegex(css, r"\btransition\s*:")
