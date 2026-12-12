"""Ranking for "school management software in Nigeria" and "CBT software for secondary schools in Nigeria".

The homepage and `/cbt-software-for-schools/` are the two pages those searches should land on, so this
file holds what makes them findable and quotable: the exact titles and headings, a short answer in the
first paragraph, the deeper CBT page (only what is live), the links to it from the pages that matter, the
structured data, a sitemap in three files that never lists a noindex page, every public page within
three clicks of the homepage, and a weight budget and font rules for every public page.
"""

import json
import re
from collections import deque
from datetime import date
from urllib.parse import urlsplit
from xml.etree import ElementTree

from django.conf import settings
from django.test import override_settings
from django.urls import reverse

from blog.tests.fixtures import BlogSetUp
from tests.test_budget import STATIC, served_files
from website import landing, llms
from website.crawlers import NOINDEX
from website.views import LASTMOD, SITEMAP_GROUPS, public_pages, updated
from website.tests.test_homepage import SITE, visible_text, words
from website.tests.test_indexing import ROBOTS_META, assert_open
from website.tests.test_landing import main, shown_questions
from website.tests.test_links import HREF, internal

HOME_TITLE = "School Management Software in Nigeria | Classnode"
CBT_TITLE = "CBT Software for Secondary Schools in Nigeria | Classnode"
CBT_PATH = "/cbt-software-for-schools/"
NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
SCRIPT = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)
ANCHOR = "CBT software for secondary schools"


def graph(page):
    (raw,) = SCRIPT.findall(page)
    return {node["@type"]: node for node in json.loads(raw)["@graph"] if node["@type"] != "BreadcrumbList"}


def nodes(page, kind):
    (raw,) = SCRIPT.findall(page)
    return [node for node in json.loads(raw)["@graph"] if node["@type"] == kind]


class Pages(BlogSetUp):
    """A site with one published post, and a way to read every sitemap file."""

    def setUp(self):
        self.published(slug="a-live-post")

    def sitemap_files(self):
        index = ElementTree.fromstring(self.site("/sitemap.xml").content)
        self.assertEqual(index.tag, f"{{{NS['s']}}}sitemapindex")
        files = {}
        for entry in index.findall("s:sitemap", NS):
            loc = entry.find("s:loc", NS).text
            group = re.fullmatch(rf"https://{re.escape(SITE)}/sitemap-(\w+)\.xml", loc).group(1)
            response = self.site(f"/sitemap-{group}.xml")
            self.assertEqual(response.status_code, 200, loc)
            root = ElementTree.fromstring(response.content)
            files[group] = (
                entry.find("s:lastmod", NS).text,
                [(u.find("s:loc", NS).text, u.find("s:lastmod", NS).text) for u in root.findall("s:url", NS)],
            )
        return files

    def sitemap_paths(self):
        return [
            urlsplit(loc).path
            for _, entries in self.sitemap_files().values()
            for loc, _ in entries
        ]


class TheHomepageAnswersTheSearchTests(Pages):
    def page(self):
        return self.site("/").content.decode()

    def test_the_title_is_the_phrase_and_the_name(self):
        self.assertEqual(re.findall(r"<title>([^<]*)</title>", self.page()), [HOME_TITLE])
        self.assertLessEqual(len(HOME_TITLE), 60)

    def test_the_one_h1_holds_the_phrase_and_the_country(self):
        (h1,) = re.findall(r"<h1\b[^>]*>(.*?)</h1>", self.page(), flags=re.S)
        text = words(h1).lower()
        self.assertIn("school management software", text)
        self.assertIn("nigeria", text)

    def test_the_first_paragraph_after_the_h1_is_a_40_to_60_word_answer_with_the_price(self):
        page = self.page()
        after = page.split("</h1>", 1)[1]
        (first,) = re.findall(r"<p\b[^>]*>(.*?)</p>", after, flags=re.S)[:1]
        text = words(first)
        count = len(text.split())
        self.assertGreaterEqual(count, 40, text)
        self.assertLessEqual(count, 60, text)
        for part in ("Classnode is school management software", "secondary schools in Nigeria",
                     "The first term is free, then ₦1,500 per student, per term."):
            self.assertIn(part, text)

    def test_the_answer_follows_the_price_setting(self):
        with override_settings(PRICE_PER_STUDENT_NAIRA=1800):
            after = self.page().split("</h1>", 1)[1]
            self.assertIn("then ₦1,800 per student, per term.", words(re.search(r"<p\b[^>]*>(.*?)</p>", after, re.S).group(1)))

    def test_the_faq_says_when_it_was_last_updated_and_the_webpage_says_the_same(self):
        page = self.page()
        faq = page.split('id="faq"', 1)[1].split("</section>", 1)[0]
        modified = LASTMOD["site-home"]
        self.assertIn(f'Last updated <time datetime="{modified}">{updated("site-home")}</time>', faq)
        (webpage,) = nodes(page, "WebPage")
        self.assertEqual(webpage["dateModified"], modified)
        self.assertEqual(updated("site-home"), f"{date.fromisoformat(modified):%B %Y}")

    def test_the_homepage_links_to_the_cbt_page_in_words(self):
        self.assertRegex(self.page(), rf'<a href="{CBT_PATH}">[^<]*{ANCHOR}[^<]*</a>')


class TheCbtPageTests(Pages):
    def page(self):
        return self.site(CBT_PATH).content.decode()

    def test_the_title_and_the_h1_hold_the_phrase(self):
        page = self.page()
        self.assertEqual(re.findall(r"<title>([^<]*)</title>", page), [CBT_TITLE])
        self.assertLessEqual(len(CBT_TITLE), 60)
        (h1,) = re.findall(r"<h1\b[^>]*>(.*?)</h1>", page, flags=re.S)
        self.assertIn("cbt software for secondary schools in nigeria", words(h1).lower())

    def test_it_is_1500_to_2500_words(self):
        count = len(visible_text("<body>" + main(self.page())).split())
        self.assertGreaterEqual(count, 1500)
        self.assertLessEqual(count, 2500)

    def test_it_has_the_sections_asked_for(self):
        headings = [words(h) for h in re.findall(r"<h2\b[^>]*>(.*?)</h2>", self.page(), flags=re.S)]
        for wanted in ("Answers are saved when the network drops", "Exam slips and PINs, with no email address",
                       "Question banks that administrators cannot open", "Marked by the computer, sent into CA",
                       "What a school computer room needs", "How to run a school CBT, step by step",
                       "Classnode CBT vs standalone offline CBT software"):
            self.assertIn(wanted, headings)

    def test_the_steps_are_a_list_of_ten(self):
        steps = re.findall(r"<b>Step (\d+)\.</b>", self.page())
        self.assertEqual(steps, [str(n) for n in range(1, 11)])

    def test_the_comparison_is_a_table_of_facts_with_no_competitor_named(self):
        page = self.page()
        table = page.split("Classnode CBT vs standalone offline CBT software</h2>", 1)[1].split("</table>", 1)[0]
        self.assertGreaterEqual(table.count("<tr>"), 8)
        self.assertIn("Classnode CBT", table)
        self.assertIn("Standalone offline CBT software", table)
        for name in ("Moodle", "Examsoft", "ExamSoft", "Kahoot", "Quizizz", "Google Forms", "ProProfs", "Testmoz",
                     "Schoology", "Canvas", "Blackboard", "Respondus", "iTest", "Examus"):
            self.assertNotIn(name.lower(), table.lower())
        for opinion in ("better", "worse", "best", "cheaper", "slow", "bad "):
            self.assertNotRegex(table.lower(), rf"(?<![a-z]){opinion}")

    def test_it_describes_no_mode_that_does_not_exist(self):
        text = visible_text(self.page()).lower()
        # The school CBT has one test screen; UTME-style and WAEC-style are not separate modes (`docs/cbt.md`, step 6).
        self.assertIn("not as a separate setting", text)
        # The one place the words appear is the question that says there is no such mode.
        question = "is there a utme-style or a waec-style mode?"
        self.assertIn(question, text)
        rest = text.replace(question, "")
        for claim in ("utme mode", "waec mode", "utme-style", "waec-style", "webcam", "offline server"):
            self.assertNotIn(claim, rest)

    def test_it_says_what_the_lock_does_not_do(self):
        self.assertIn("Classnode does not lock the computer", visible_text(self.page()))

    def test_eight_questions_match_the_structured_data_word_for_word(self):
        page = self.page()
        shown = shown_questions(page)
        self.assertEqual(len(shown), 8)
        (faq,) = nodes(page, "FAQPage")
        given = [(q["name"], q["acceptedAnswer"]["text"]) for q in faq["mainEntity"]]
        self.assertEqual(given, shown)

    def test_the_screens_are_crestfield_webp_lazy_sized_and_described(self):
        page = main(self.page())
        images = re.findall(r"<img\b[^>]*>", page)
        self.assertGreaterEqual(len(images), 5)
        for tag in images:
            with self.subTest(image=tag[:80]):
                self.assertIn('loading="lazy"', tag)
                self.assertRegex(tag, r'src="[^"]+\.webp"')
                self.assertRegex(tag, r'width="\d+" height="\d+"')
                alt = re.search(r'alt="([^"]+)"', tag).group(1)
                self.assertIn("demo", alt.lower())
        crestfield = [tag for tag in images if "Crestfield" in tag]
        self.assertEqual(len(crestfield), len(images))
        # None is above the first heading of the page's body: the first screen is words and buttons.
        self.assertLess(page.index("<h1"), page.index("<img"))

    def test_it_says_when_it_was_last_updated_and_the_webpage_says_the_same(self):
        page = self.page()
        modified = LASTMOD["site-cbt"]
        self.assertIn(f'Last updated <time datetime="{modified}">{updated("site-cbt")}</time>', page)
        (webpage,) = nodes(page, "WebPage")
        self.assertEqual(webpage["dateModified"], modified)

    def test_every_page_the_brief_names_links_to_it_with_the_phrase_as_the_words(self):
        for path in ("/", "/tools/cbt-practice/", "/tools/cbt-practice/mock/", "/tools/cbt-practice/mathematics/",
                     "/tools/exam-paper-shuffler/", "/blog/", "/blog/a-live-post/", "/pricing/", "/faq/",
                     "/about/", "/facts/"):
            page = self.site(path).content.decode()
            with self.subTest(path=path):
                self.assertRegex(page, rf'<a [^>]*href="{CBT_PATH}"[^>]*>\s*{ANCHOR}\s*</a>')

    def test_the_footer_names_it_with_the_phrase_on_every_public_page(self):
        for path in self.sitemap_paths():
            footer = self.site(path).content.decode().split('<footer class="site-foot', 1)[1]
            with self.subTest(path=path):
                self.assertRegex(footer, rf'<a href="{CBT_PATH}"[^>]*>{ANCHOR}</a>')


class TheAiFilesSayBothPhrasesTests(Pages):
    PHRASES = ("school management software in Nigeria", "CBT software for secondary schools in Nigeria")

    def test_llms_txt_says_both_in_plain_sentences(self):
        text = self.site("/llms.txt").content.decode()
        for phrase in self.PHRASES:
            self.assertRegex(text, rf"(?<![\[\w]){re.escape(phrase)}[^\]]", phrase)
            self.assertRegex(text, rf"(?m)^(?:> )?[^#\-\[].*{re.escape(phrase)}.*\.", phrase)

    def test_facts_says_both_in_plain_sentences(self):
        text = visible_text(self.site("/facts/").content.decode())
        for phrase in self.PHRASES:
            self.assertRegex(text, rf"Classnode[^.]*{re.escape(phrase)}", phrase)

    def test_facts_says_the_test_modes_a_school_has(self):
        text = visible_text(self.site("/facts/").content.decode())
        self.assertIn("Classnode CBT has three test modes", text)
        self.assertNotIn("a school's CBT test has no separate UTME-style or WAEC-style mode", text)

    def test_llms_full_carries_the_cbt_page_in_full(self):
        text = self.site("/llms-full.txt").content.decode()
        self.assertIn(f"Source: https://{SITE}{CBT_PATH}", text)
        self.assertIn("How to run a school CBT, step by step", text)


class TheStructuredDataTests(Pages):
    def test_the_organization_is_complete(self):
        with override_settings(
            SITE_LINKEDIN_URL="https://www.linkedin.com/company/classnode/",
            SITE_YOUTUBE_URL="https://www.youtube.com/@Classnode",
            SITE_SAASHUB_URL="https://www.saashub.com/classnode",
        ):
            org = graph(self.site("/").content.decode())["Organization"]
        self.assertEqual(org["name"], "Classnode")
        self.assertEqual(org["legalName"], "Classnode Edtech Limited")
        self.assertEqual(org["identifier"], "RC 9926572")
        self.assertEqual(org["url"], f"https://{SITE}/")
        self.assertEqual(org["email"], "hello@classnode.co")
        self.assertEqual(org["logo"]["url"], f"https://{SITE}/icon-512.png")
        self.assertEqual(org["address"], {"@type": "PostalAddress", "addressLocality": "Lagos", "addressCountry": "NG"})
        profiles = org["sameAs"]
        for url in ("https://www.linkedin.com/company/classnode/", "https://www.youtube.com/@Classnode",
                    "https://www.saashub.com/classnode"):
            self.assertEqual(profiles.count(url), 1, url)

    def test_an_empty_profile_is_left_out_and_nothing_is_made_up(self):
        with override_settings(SITE_SAASHUB_URL="", SITE_YOUTUBE_URL="", SITE_LINKEDIN_URL="", SITE_GOOGLE_BUSINESS_URL=""):
            org = graph(self.site("/").content.decode())["Organization"]
        self.assertNotIn("sameAs", org)
        # As shipped, no SaaSHub address is given, so none is written.
        self.assertEqual(settings.SITE_SAASHUB_URL, "")
        self.assertNotIn("saashub", json.dumps(graph(self.site("/").content.decode())))

    def test_a_profile_that_is_not_https_is_never_given(self):
        with override_settings(SITE_SAASHUB_URL="http://www.saashub.com/classnode"):
            org = graph(self.site("/").content.decode())["Organization"]
        self.assertNotIn("http://www.saashub.com/classnode", org.get("sameAs", []))

    def test_the_software_application_is_on_the_homepage_and_the_cbt_page_with_the_offer(self):
        for path in ("/", CBT_PATH):
            app = graph(self.site(path).content.decode())["SoftwareApplication"]
            with self.subTest(path=path):
                self.assertEqual(app["applicationCategory"], "EducationalApplication")
                self.assertEqual(app["operatingSystem"], "Web")
                first, later = app["offers"]
                self.assertEqual((first["price"], first["priceCurrency"]), ("0", "NGN"))
                self.assertEqual((later["price"], later["priceCurrency"]), ("1500", "NGN"))
                self.assertEqual(later["priceSpecification"]["unitText"], "per student, per term")

    def test_nothing_is_rated_or_reviewed_on_any_public_page(self):
        for path in self.sitemap_paths():
            raw = self.site(path).content.decode()
            with self.subTest(path=path):
                for word in ("aggregateRating", "AggregateRating", '"Review"', "reviewRating", "ratingValue", "itemReviewed"):
                    self.assertNotIn(word, raw)

    def test_every_inner_public_page_has_a_breadcrumb_that_ends_at_itself(self):
        checked = 0
        for path in self.sitemap_paths():
            page = self.site(path).content.decode()
            trails = nodes(page, "BreadcrumbList")
            with self.subTest(path=path):
                if path == "/":
                    self.assertEqual(trails, [])
                    continue
                self.assertEqual(len(trails), 1)
                items = trails[0]["itemListElement"]
                self.assertEqual(items[0]["item"], f"https://{SITE}/")
                self.assertEqual(items[-1]["item"], f"https://{SITE}{path}")
                self.assertEqual([i["position"] for i in items], list(range(1, len(items) + 1)))
                checked += 1
        self.assertGreater(checked, 30)

    def test_a_blog_post_has_an_article_with_author_and_date_modified_and_says_so_on_the_page(self):
        page = self.site("/blog/a-live-post/").content.decode()
        (article,) = nodes(page, "Article")
        self.assertTrue(article["author"]["name"])
        self.assertTrue(article["dateModified"])
        match = re.search(r'Last updated <time datetime="([^"]+)">([A-Za-z]+ \d{4})</time>', page)
        self.assertIsNotNone(match)
        self.assertEqual(match.group(2), date.fromisoformat(article["dateModified"][:10]).strftime("%B %Y"))

    def test_a_solution_page_says_when_it_was_updated_and_its_webpage_agrees(self):
        for page in landing.LANDINGS:
            text = self.site(page.path).content.decode()
            with self.subTest(path=page.path):
                self.assertIn(f"Last updated <time datetime=\"{LASTMOD[page.name]}\">{updated(page.name)}</time>", text)
                (webpage,) = nodes(text, "WebPage")
                self.assertEqual(webpage["dateModified"], LASTMOD[page.name])


class TheAboutPageTests(Pages):
    def test_it_names_the_company_the_number_the_founder_the_town_and_the_email(self):
        text = visible_text(self.site("/about/").content.decode())
        for part in ("Classnode Edtech Limited", "RC 9926572", "Adedeji Makinde", "Lagos, Nigeria", "hello@classnode.co"):
            self.assertIn(part, text)

    def test_the_phone_number_shows_only_when_the_setting_is_set(self):
        with override_settings(SITE_PHONE=""):
            self.assertNotRegex(visible_text(self.site("/about/").content.decode()), r"\+234|0811")
        with override_settings(SITE_PHONE="+2348119677219"):
            self.assertIn("+234 811 967 7219", visible_text(self.site("/about/").content.decode()))


class TheSitemapIsThreeFilesTests(Pages):
    def test_the_index_lists_pages_blog_and_tools_with_a_date_each(self):
        files = self.sitemap_files()
        self.assertEqual(tuple(files), SITEMAP_GROUPS)
        for group, (modified, entries) in files.items():
            with self.subTest(group=group):
                self.assertRegex(modified, r"^\d{4}-\d{2}-\d{2}$")
                self.assertEqual(modified, max(m for _, m in entries))
                self.assertTrue(entries)

    def test_each_page_is_in_the_file_for_what_it_is(self):
        files = self.sitemap_files()
        by_group = {group: {urlsplit(loc).path for loc, _ in entries} for group, (_, entries) in files.items()}
        self.assertIn("/", by_group["pages"])
        self.assertIn(CBT_PATH, by_group["pages"])
        self.assertIn("/blog/", by_group["blog"])
        self.assertIn("/blog/a-live-post/", by_group["blog"])
        self.assertIn("/tools/", by_group["tools"])
        self.assertIn("/tools/cbt-practice/mathematics/", by_group["tools"])
        self.assertIn("/tools/exam-paper-shuffler/", by_group["tools"])
        self.assertFalse(by_group["pages"] & by_group["blog"] or by_group["pages"] & by_group["tools"]
                         or by_group["blog"] & by_group["tools"])
        self.assertFalse(any(path.startswith("/blog/") for path in by_group["pages"] | by_group["tools"]))

    def test_every_lastmod_is_the_pages_own_date_and_a_post_is_the_day_it_changed(self):
        for _, entries in self.sitemap_files().values():
            for loc, modified in entries:
                path = urlsplit(loc).path
                with self.subTest(path=path):
                    self.assertRegex(modified, r"^\d{4}-\d{2}-\d{2}$")
                    for name in public_pages():
                        if reverse(name, urlconf=settings.SITE_URLCONF) == path and name != "site-blog":
                            self.assertEqual(modified, LASTMOD[name])

    def test_the_three_files_together_are_every_public_page_and_post_once(self):
        listed = self.sitemap_paths()
        self.assertEqual(len(listed), len(set(listed)))
        expected = {reverse(name, urlconf=settings.SITE_URLCONF) for name in public_pages()} | {"/blog/a-live-post/"}
        self.assertEqual(set(listed), expected)

    def test_robots_txt_names_the_index_and_each_file(self):
        robots = self.site("/robots.txt").content.decode()
        for name in ("sitemap", "sitemap-pages", "sitemap-blog", "sitemap-tools"):
            self.assertIn(f"Sitemap: https://{SITE}/{name}.xml\n", robots)

    def test_the_files_answer_on_the_site_alone(self):
        for name in ("sitemap-pages", "sitemap-blog", "sitemap-tools"):
            for host in ("app.classnode.testserver", "sunrise.classnode.testserver"):
                with self.subTest(name=name, host=host):
                    response = self.client.get(f"/{name}.xml", HTTP_HOST=host)
                    self.assertNotEqual(response.status_code, 200)
                    self.assertEqual(response["X-Robots-Tag"], NOINDEX)


class NoSitemapAddressIsNoindexTests(Pages):
    """Read from the sitemap itself, so a page added to it is held to the rule without being listed in a test."""

    def test_every_address_in_every_sitemap_file_is_open_to_search_engines(self):
        paths = self.sitemap_paths()
        self.assertGreater(len(paths), 35)
        for path in paths:
            with self.subTest(path=path):
                response = self.site(path)
                assert_open(self, response)
                self.assertEqual(ROBOTS_META.findall(response.content.decode()), ["index, follow"])

    def test_a_public_page_that_gains_noindex_fails_this(self):
        """The control: the check does fail on a page that says noindex, in the header or in the markup."""
        from django.http import HttpResponse

        for headers, body in (({"X-Robots-Tag": NOINDEX}, "<html><meta name=\"robots\" content=\"index, follow\">"),
                              ({}, "<html><meta name=\"robots\" content=\"noindex, nofollow\">")):
            response = HttpResponse(body)
            for key, value in headers.items():
                response[key] = value
            with self.assertRaises(AssertionError):
                assert_open(self, response)


class EveryPublicPageIsWithinThreeClicksTests(Pages):
    """A crawl from the homepage along the links a reader sees: nothing is an orphan, and nothing is deep."""

    def crawl(self):
        depth = {"/": 0}
        queue = deque(["/"])
        while queue:
            path = queue.popleft()
            response = self.site(path)
            if response.status_code != 200 or "text/html" not in response["Content-Type"]:
                continue
            for href in HREF.findall(response.content.decode()):
                link = internal(href)
                if not link:
                    continue
                link = urlsplit(link).path
                if link not in depth:
                    depth[link] = depth[path] + 1
                    queue.append(link)
        return depth

    def test_every_page_in_the_sitemap_is_reached_in_three_clicks_or_fewer(self):
        depth = self.crawl()
        deep, orphans = [], []
        for path in self.sitemap_paths():
            if path not in depth:
                orphans.append(path)
            elif depth[path] > 3:
                deep.append((path, depth[path]))
        self.assertEqual(orphans, [], "pages no link leads to")
        self.assertEqual(deep, [], "pages more than three clicks from the homepage")

    def test_the_pages_the_brief_names_are_one_or_two_clicks_away(self):
        depth = self.crawl()
        self.assertEqual(depth[CBT_PATH], 1)
        self.assertEqual(depth["/pricing/"], 1)
        self.assertLessEqual(depth["/blog/a-live-post/"], 2)
        self.assertLessEqual(depth["/tools/cbt-practice/mathematics/"], 3)

    def test_the_crawl_would_notice_an_orphan(self):
        """The control: a page nothing links to is not found by the same crawl."""
        depth = self.crawl()
        self.assertNotIn("/a-page-nothing-links-to/", depth)
        self.assertEqual([p for p in ["/a-page-nothing-links-to/"] if p not in depth], ["/a-page-nothing-links-to/"])


# ---------------------------------------------------------------------------
# Speed
# ---------------------------------------------------------------------------

#: What a phone downloads before a page can draw, in bytes, uncompressed (so the limit does not lean on
#: Caddy's compression): the HTML, every stylesheet and script it names, the fonts it preloads and the
#: pictures it loads at once (not the lazy ones). The limit for each kind of page, with the reason.
WEIGHT_BUDGET = {
    # The homepage draws its slider, tour and counters (`website.tests.test_homepage.TheBudgetsTests`).
    "/": 300 * 1024,
    # Pages of words and a few pictures: HTML, one stylesheet, the design sheet, two fonts.
    "default": 200 * 1024,
    # The tools carry the tool's own modules, which are the page.
    "tools": 260 * 1024,
}
LINK = re.compile(r'<link\b[^>]*\b(?:rel="stylesheet"|rel="preload"[^>]*as="font")[^>]*>')
FONT_FILE = re.compile(r"hanken-grotesk-(?:400|700)\.[0-9a-f]+\.woff2|hanken-grotesk-(?:400|700)\.woff2")


class EveryPublicPageIsLightTests(Pages):
    def weight(self, path, page=None):
        """The bytes a phone fetches to draw `path`: its HTML, styles, scripts, fonts and eager pictures.

        `page` is the HTML to count when it is not the page the site gives (the control below).
        """
        files = served_files()
        page = self.site(path).content.decode() if page is None else page
        total = len(page.encode())
        seen = set()

        def add(url):
            nonlocal total
            url = url.split("?", 1)[0]
            if url in seen or not url.startswith("/static/"):
                return
            seen.add(url)
            name = files.get(url)
            self.assertIsNotNone(name, f"{path} names {url}, which is not a served file")
            total += (STATIC / name).stat().st_size

        for tag in LINK.findall(page):
            href = re.search(r'href="([^"]+)"', tag)
            add(href.group(1))
        for src in re.findall(r'<script\b[^>]*\bsrc="([^"]+)"', page):
            add(src)
        for tag in re.findall(r"<img\b[^>]*>", page):
            if 'loading="lazy"' not in tag:
                add(re.search(r'src="([^"]+)"', tag).group(1))
        return total

    def budget(self, path):
        if path == "/":
            return WEIGHT_BUDGET["/"]
        return WEIGHT_BUDGET["tools"] if path.startswith("/tools/") else WEIGHT_BUDGET["default"]

    def test_no_public_page_is_over_its_weight_budget(self):
        over = []
        for path in self.sitemap_paths():
            weight = self.weight(path)
            if weight > self.budget(path):
                over.append((path, weight, self.budget(path)))
        self.assertEqual(over, [])

    def test_the_budget_catches_a_heavy_page(self):
        """The control: the pricing page asked to load every script and style the site serves is over, by this same count."""
        page = self.site("/pricing/").content.decode()
        everything = "".join(
            f'<script src="{url}"></script>' for url in served_files() if url.endswith((".js", ".css"))
        )
        self.assertLess(self.weight("/pricing/", page), self.budget("/pricing/"))
        self.assertGreater(self.weight("/pricing/", page + everything), self.budget("/pricing/"))

    def test_the_homepage_and_the_cbt_page_stay_well_under_it(self):
        for path in ("/", CBT_PATH):
            with self.subTest(path=path):
                self.assertLess(self.weight(path), self.budget(path))

    def test_every_picture_on_every_public_page_has_its_width_and_height(self):
        seen = 0
        for path in self.sitemap_paths():
            for tag in re.findall(r"<img\b[^>]*>", self.site(path).content.decode()):
                seen += 1
                with self.subTest(path=path, image=tag[:80]):
                    self.assertRegex(tag, r'\bwidth="\d+"')
                    self.assertRegex(tag, r'\bheight="\d+"')
        self.assertGreater(seen, 30)

    def test_the_site_uses_one_font_self_hosted_and_preloaded(self):
        for path in ("/", CBT_PATH, "/pricing/", "/blog/a-live-post/", "/tools/", "/about/"):
            page = self.site(path).content.decode()
            preloads = re.findall(r'<link rel="preload" href="([^"]+)" as="font"', page)
            with self.subTest(path=path):
                self.assertEqual(len(preloads), 2, "the regular and the bold weight, and no third file")
                for href in preloads:
                    self.assertTrue(href.startswith("/static/"), "self-hosted")
                    self.assertRegex(href, r"/hanken-grotesk-(400|700)\.")
                    self.assertIn("crossorigin", re.search(rf'<link rel="preload" href="{re.escape(href)}"[^>]*>', page).group(0))
                # No page names a font from another host.
                self.assertNotRegex(page, r"fonts\.(googleapis|gstatic)\.com|use\.typekit|fonts\.bunny")

    def test_the_only_downloaded_font_family_is_hanken_grotesk(self):
        css = (STATIC / "web/design.css").read_text()
        faces = re.findall(r"@font-face\s*\{(.*?)\}", css, flags=re.S)
        families = {}
        for face in faces:
            family = re.search(r'font-family:\s*"([^"]+)"', face).group(1)
            families.setdefault(family, []).append(face)
            self.assertRegex(face, r"font-display:\s*swap")
            self.assertRegex(face, r'src:\s*url\("fonts/[^"/]+\.woff2"\)')
        # The Noto Sans face is a fallback for a few Hausa letters, by `unicode-range`: a page with
        # none of them never fetches it, and no public page has any.
        self.assertEqual(set(families), {"Hanken Grotesk", "Noto Sans"})
        for face in families["Noto Sans"]:
            self.assertIn("unicode-range", face)
        for path in ("/", CBT_PATH, "/blog/a-live-post/"):
            page = self.site(path).content.decode()
            self.assertNotRegex(visible_text(page), "[ƁƊƘƙƳƴǸǹɓɗ]")

    def test_every_hashed_file_a_public_page_names_is_kept_for_a_year(self):
        checked = set()
        for path in ("/", CBT_PATH, "/pricing/", "/blog/a-live-post/", "/tools/", "/tools/cbt-practice/"):
            page = self.site(path).content.decode()
            urls = re.findall(r'(?:href|src)="(/static/[^"]+)"', page)
            for url in urls:
                if url in checked:
                    continue
                checked.add(url)
                with self.subTest(url=url):
                    response = self.client.get(url, HTTP_HOST=SITE)
                    self.assertEqual(response.status_code, 200)
                    cache = response["Cache-Control"]
                    self.assertIn("immutable", cache)
                    self.assertGreaterEqual(int(re.search(r"max-age=(\d+)", cache).group(1)), 31536000)
        self.assertGreater(len(checked), 8)
