"""The free tools on classnode.co: `/tools/` and the class position and grade calculator.

What the server and the files can answer for: the pages, their head and structured data,
their place in the sitemap and `/llms.txt`, the words and the writing rules, the speed budget
(pdf.js and the on-demand modules do not count, because a page never asks for them), and the
privacy promise as the code can show it: no module that reads a score can send, store or log one.
What a browser has to be asked is `tests/ui/class_position.test.js`'s, and the sums are
`tests/js/tools_*.test.js`'s.
"""

import html
import json
import re
from pathlib import Path

from django.conf import settings
from django.templatetags.static import static

from tests.test_budget import BUDGET, STATIC, _ASSET, served_files, urls_in_css
from website.tests.sitemaps import sitemap_xml

#: The calculator page's budget: the app's 170 KB plus 2 KB for the structured
#: data every public page now carries (the site-wide SoftwareApplication with
#: its price, about 1.3 KB before compression and well under half that on the
#: wire). The calculator's own files are held to 40 KB below.
PAGE_BUDGET = BUDGET + 2 * 1024
from website import tools
from website.tests.test_homepage import BANNED, PORTAL, SITE, SiteSetUp, visible_text
from website.tests.test_seo import SCHOOL, SchoolSetUp, meta, structured

PATH = "/tools/class-position-calculator/"
TITLE = "Class Position and Grade Calculator for Nigerian Schools (Free) | Classnode"
DASHES = re.compile("[–—]")
TOOLS_JS = sorted((STATIC / "website" / "tools").glob("*.js"))


def main(page):
    return page.split('<main id="main">', 1)[1].split("</main>", 1)[0]


class ThePagesTests(SchoolSetUp):
    def test_both_answer_on_the_site_with_no_sign_in(self):
        for path in ("/tools/", PATH):
            with self.subTest(path=path):
                self.client.logout()
                response = self.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("sessionid", response.cookies)
                self.assertContains(response, 'class="site-head"')

    def test_neither_is_served_on_the_portal_or_a_school(self):
        for path in ("/tools/", PATH):
            for host in (PORTAL, SCHOOL):
                with self.subTest(path=path, host=host):
                    self.assertNotEqual(self.get(path, host=host).status_code, 200)

    def test_the_title_is_the_owners_and_the_head_is_complete(self):
        page = self.get(PATH).content.decode()
        (title,) = re.findall(r"<title>([^<]*)</title>", page)
        self.assertEqual(html.unescape(title), TITLE)
        (description,) = meta(page, "name", "description")
        self.assertLess(len(description), 155)
        self.assertGreater(len(description), 50)
        self.assertEqual(re.findall(r'<link rel="canonical" href="([^"]*)">', page), [f"https://{SITE}{PATH}"])
        self.assertEqual(meta(page, "property", "og:title"), [TITLE])
        self.assertEqual(meta(page, "property", "og:description"), [description])
        self.assertEqual(meta(page, "property", "og:url"), [f"https://{SITE}{PATH}"])
        self.assertEqual(meta(page, "property", "og:type"), ["website"])
        self.assertEqual(meta(page, "name", "twitter:card"), ["summary_large_image"])
        self.assertNotIn("noindex", page)
        self.assertNotRegex(TITLE + description, DASHES)

    def test_the_index_lists_every_tool(self):
        page = self.get("/tools/").content.decode()
        links = re.findall(r'<li>\s*<h3><a href="([^"]+)"', main(page))
        self.assertEqual(links, ["/tools/school-result-sheet-template/", "/tools/report-sheet-comments/", PATH,
                                 "/tools/exam-paper-shuffler/", "/tools/cbt-practice/"])
        self.assertEqual(len(re.findall(r"<h1\b", page)), 1)

    def test_the_footer_of_every_page_has_a_free_tools_link(self):
        for path in ("/", "/pricing/", "/blog/", "/tools/", PATH):
            with self.subTest(path=path):
                footer = self.get(path).content.decode().split('<footer class="site-foot', 1)[1]
                self.assertRegex(footer, r'<a href="/tools/"[^>]*>Free tools</a>')


class StructuredDataTests(SchoolSetUp):
    def test_a_free_web_application_in_naira(self):
        data = structured(self.get(PATH).content.decode())
        app = next(n for n in data["@graph"] if n["@type"] == "WebApplication")
        self.assertEqual(app["offers"], {"@type": "Offer", "price": "0", "priceCurrency": "NGN"})
        self.assertTrue(app["isAccessibleForFree"])
        self.assertEqual(app["url"], f"https://{SITE}{PATH}")
        self.assertEqual(app["name"], "Class Position and Grade Calculator")

    def test_the_faq_page_is_the_on_page_faq_word_for_word(self):
        page = self.get(PATH).content.decode()
        faq = next(n for n in structured(page)["@graph"] if n["@type"] == "FAQPage")
        given = [(q["name"], q["acceptedAnswer"]["text"]) for q in faq["mainEntity"]]
        shown = [
            (html.unescape(q), html.unescape(re.sub(r"\s+", " ", a)).strip())
            for q, a in re.findall(r"<details>\s*<summary>(.*?)</summary>\s*<p>(.*?)</p>\s*</details>", page, flags=re.S)
        ]
        self.assertEqual(len(shown), 5)
        self.assertEqual(given, shown)
        for question, _ in shown:
            self.assertTrue(question.endswith("?"), question)

    def test_the_five_questions_are_ties_blanks_pdfs_boundaries_and_privacy(self):
        questions = " ".join(q for q, _ in tools.FAQ).lower()
        for word in ("same total", "blank", "pdf", "boundaries", "private"):
            self.assertIn(word, questions)
        self.assertEqual(len(tools.FAQ), 5)


    def test_the_tie_choice_starts_on_skipped_and_the_answer_gives_both(self):
        page = self.get(PATH).content.decode()
        self.assertEqual(re.findall(r'name="cp-ties" value="(\w+)"( checked)?', page), [("skipped", " checked"), ("follows_on", "")])
        answer = dict(tools.FAQ)["How are students with the same total ranked?"]
        for words in ("the next is 6th", "or 4th if you choose \"Next position follows on\""):
            self.assertIn(words, answer)


class SitemapAndLlmsTests(SchoolSetUp):
    def test_both_pages_are_in_the_sitemap_once(self):
        sitemap = sitemap_xml(self.get)
        for path in ("/tools/", PATH):
            self.assertEqual(sitemap.count(f"<loc>https://{SITE}{path}</loc>"), 1, path)

    def test_both_are_in_llms_txt_with_their_own_words(self):
        text = self.get("/llms.txt").content.decode()
        self.assertIn(f"- [{TITLE}](https://{SITE}{PATH}):", text)
        self.assertIn(f"](https://{SITE}/tools/):", text)


class TheWordsTests(SchoolSetUp):
    def setUp(self):
        super().setUp()
        self.page = self.get(PATH).content.decode()

    def test_privacy_is_stated_on_the_page(self):
        text = visible_text("<body>" + main(self.page))
        for phrase in ("Everything runs in your browser", "never sent to our server", "never logged", "never stored",
                       "no analytics tool reads your table"):
            self.assertIn(phrase, text)

    def test_the_wording_asked_for_is_there(self):
        text = visible_text("<body>" + main(self.page), questions=False)
        for phrase in (
            "Tap to choose a file", "Try a sample class", "Use pasted scores", "Check the columns", "Show results",
            "Download Excel", "Download PDF", "Copy results", "Print broadsheet", "Start again",
            "After a tie", "Next position is skipped (1st, 2nd, 2nd, 4th)", "Next position follows on (1st, 2nd, 2nd, 3rd)",
            "One subject (CA and exam)", "Several subjects (one score each)", "JSS: A to F", "SSS: A1 to F9 (WAEC style)",
            "Class name (optional)", "Check these against your school's own scale",
            "Ties done right", "Blanks are not zeros", "Private by design",
            "Do this for every class, automatically.", "First term free",
            "Doing this for JSS 1 to SSS 3? Classnode works out every class's broadsheet and prints report cards "
            "for every student automatically. First term free.",
            "Made with the free calculator at www.classnode.co",
        ):
            self.assertIn(phrase, text)

    def test_the_closing_band_links_to_the_buyer_pages_and_the_promo_to_the_homepage(self):
        self.assertRegex(main(self.page), r'(?s)<section class="cta".*?<a class="btn btn-lg btn-light" href="/result-computation-software/">')
        self.assertRegex(main(self.page), r'(?s)<section class="cta".*?<a href="/pricing/">See pricing</a>')
        self.assertRegex(self.page, r'id="cp-promo">[^<]*<a href="/">See how Classnode works</a>')
        promo = self.page.index('id="cp-promo"')
        self.assertLess(self.page.index('id="cp-table-body"'), promo)
        self.assertLess(promo, self.page.index('id="cp-scale"'))

    def test_the_grade_boundaries_on_the_page_are_the_ones_the_code_uses(self):
        text = html.unescape(self.page)
        self.assertIn("A 70 and above, B 60, C 50, D 45, E 40, F below 40", text)
        self.assertIn("A1 75 and above, B2 70, B3 65, C4 60, C5 55, C6 50, D7 45, E8 40, F9 below 40", text)

    def test_no_dash_banned_word_or_exclamation_mark_on_either_page(self):
        for path in ("/tools/", PATH):
            text = visible_text("<body>" + main(self.get(path).content.decode()))
            with self.subTest(path=path):
                self.assertNotRegex(text, DASHES)
                self.assertNotIn("!", text)
                for word in BANNED:
                    self.assertNotRegex(text.lower(), rf"(?<![a-z]){re.escape(word)}(?![a-z])", word)

    def test_no_en_or_em_dash_in_any_file_of_the_tool(self):
        files = [*TOOLS_JS, STATIC / "website" / "tools.css", *Path(settings.BASE_DIR, "website/templates/website/tools").glob("*.html"),
                 Path(settings.BASE_DIR, "website/tools.py")]
        for file in files:
            with self.subTest(file=file.name):
                self.assertNotRegex(file.read_text(), DASHES)

    def test_one_h1_and_headings_never_skip_a_level(self):
        levels = [int(n) for n in re.findall(r"<h([1-6])\b", self.page)]
        self.assertEqual(levels.count(1), 1)
        for before, after in zip(levels, levels[1:]):
            self.assertLessEqual(after, before + 1, levels)


class AccessibleMarkupTests(SchoolSetUp):
    def setUp(self):
        super().setUp()
        self.page = self.get(PATH).content.decode()

    def test_every_field_has_a_label(self):
        for tag in re.findall(r'<(?:input|textarea|select)\b[^>]*\bid="([^"]+)"', self.page):
            with self.subTest(field=tag):
                self.assertRegex(self.page, rf'<label\b[^>]*\bfor="{tag}"|<label\b[^>]*>[^<]*<input\b[^>]*\bid="{tag}"')

    def test_the_radios_are_in_labelled_fieldsets(self):
        self.assertEqual(len(re.findall(r'<fieldset>\s*<legend>', self.page)), 3)
        self.assertEqual(len(re.findall(r'<label class="cp-choice"><input type="radio"', self.page)), 7)

    def test_the_drop_zone_is_a_real_file_input_inside_its_label(self):
        self.assertRegex(self.page, r'<label class="cp-drop" id="cp-drop" for="cp-file">\s*<input class="cp-file" id="cp-file" type="file"')
        self.assertIn(".cp-drop:focus-within", (STATIC / "website" / "tools.css").read_text())

    def test_scrolling_boxes_can_be_reached_and_named_from_the_keyboard(self):
        for box in re.findall(r'<div class="cp-scroll"[^>]*>', self.page):
            self.assertIn('tabindex="0"', box)
            self.assertIn('role="region"', box)
            self.assertRegex(box, r"aria-label(ledby)?=")

    def test_messages_are_announced(self):
        self.assertRegex(self.page, r'<p id="cp-message"[^>]*role="alert"')
        self.assertRegex(self.page, r'<p id="cp-status"[^>]*role="status"')

    def test_every_button_says_it_is_a_button(self):
        for button in re.findall(r"<button\b[^>]*>", self.page):
            self.assertIn('type="button"', button)


class NothingLeavesTheBrowserTests(SchoolSetUp):
    """The privacy promise, as far as files can show it. `tests/ui/class_position.test.js` shows the rest in a browser."""

    SENDS = re.compile(r"\b(fetch|XMLHttpRequest|sendBeacon|WebSocket|EventSource|localStorage|sessionStorage|indexedDB|caches|serviceWorker)\b|document\.cookie|navigator\.share|\.submit\(")

    def test_no_module_of_the_tool_can_send_or_keep_anything(self):
        self.assertGreaterEqual(len(TOOLS_JS), 8)
        for module in TOOLS_JS:
            code = re.sub(r"/\*.*?\*/|//[^\n]*", "", module.read_text(), flags=re.S)
            with self.subTest(module=module.name):
                self.assertIsNone(self.SENDS.search(code), self.SENDS.search(code))

    def test_the_page_has_no_form_and_no_action(self):
        page = self.get(PATH).content.decode()
        self.assertNotRegex(main(page), r"<form\b|\baction=|\bformaction=|\bping=")
        self.assertNotIn("<img", main(page))

    def test_the_page_names_no_analytics_and_no_host_but_its_own(self):
        page = self.get(PATH).content.decode()
        page = re.sub(r'<link rel="canonical" href="[^"]*">|<meta [^>]*>|<script type="application/ld\+json">.*?</script>', "", page, flags=re.S)
        # The footer's two profile links (`website.contact`) are links a person follows, not something the page loads.
        page = re.sub(r'<a href="https://[^"]+" rel="noopener">', "", page)
        self.assertNotRegex(page, r'(src|href|data-[a-z-]+)="(https?:)?//(?!www\.classnode\.co|app\.classnode\.testserver/)')
        loaded = " ".join(re.findall(r'(?:src|href)="([^"]*)"', page)).lower()
        for word in ("gtag", "analytics", "googletagmanager", "plausible", "hotjar", "pixel", "segment", "mixpanel"):
            self.assertNotIn(word, loaded)

    def test_the_server_sees_the_page_and_nothing_a_teacher_adds(self):
        """The only routes are two GETs: nothing on the site takes a file or a score."""
        for path in ("/tools/", PATH):
            self.assertEqual(self.client.post(path, {"scores": "Ada 10 10"}, HTTP_HOST=SITE).status_code, 405)
            self.assertEqual(self.client.put(path, "x", content_type="text/plain", HTTP_HOST=SITE).status_code, 405)


class NoInlineScriptTests(SchoolSetUp):
    def test_the_page_adds_no_script_of_its_own_beyond_data_and_the_import_map(self):
        page = self.get(PATH).content.decode()
        scripts = re.findall(r"<script\b([^>]*)>(.*?)</script>", page, flags=re.S)
        kinds = sorted(re.sub(r"\s+", " ", attrs).strip() for attrs, code in scripts)
        site = 'type="module"'  # the site's own, in `website/base.html`: the sticky header and the phone menu
        external = [a for a, c in scripts if "src=" in a]
        self.assertEqual(len(external), 1)
        self.assertRegex(external[0], r'type="module" src="[^"]*website/tools/app[^"]*\.js"')
        self.assertEqual(kinds.count('type="application/ld+json"'), 1)
        self.assertEqual(kinds.count('type="importmap"'), 1)
        self.assertEqual(kinds.count(site), 1, kinds)
        # And the page has no inline handler and no javascript: link.
        self.assertNotRegex(page, r"\son[a-z]+=\"|href=\"javascript:")


class TheSpeedBudgetTests(SchoolSetUp):
    """The page with everything it asks for before anyone can use it is under 170 KB, as every page is."""

    def setUp(self):
        super().setUp()
        self.page = self.get(PATH).content.decode()
        self.served = served_files()

    def assets(self):
        found = {self.served[url] for url in _ASSET.findall(self.page) if url in self.served}
        for block in re.findall(r'<script type="importmap">(.*?)</script>', self.page, flags=re.S):
            found.update(self.served[url] for url in json.loads(block)["imports"].values())
        for path in list(found):
            if path.endswith(".css"):
                found.update(urls_in_css(path, text=self.page))
        return found

    def weight(self):
        return len(self.page.encode()) + sum((STATIC / a).stat().st_size for a in self.assets())

    def test_the_page_is_under_its_budget(self):
        assets = self.assets()
        for expected in ("web/design.css", "website/website.css", "website/tools.css", "website/tools/app.js",
                         "website/tools/calc.js", "web/fonts/hanken-grotesk-400.woff2"):
            self.assertIn(expected, assets)
        self.assertLess(self.weight(), PAGE_BUDGET, f"{self.weight()} bytes: {sorted(assets)}")

    def test_pdf_js_and_the_on_demand_modules_are_not_asked_for_by_the_page(self):
        assets = self.assets()
        self.assertEqual({a for a in assets if "pdfjs" in a or a.endswith("-app.js") and a != "website/tools/app.js"}, set())
        for name, path in tools.ON_DEMAND.items():
            with self.subTest(name=name):
                self.assertTrue((STATIC / path).is_file())
                self.assertNotIn(f'src="{static(path)}"', self.page)
                self.assertNotIn(f'href="{static(path)}"', self.page)
                self.assertIn(f'="{static(path)}"', self.page, "named once, as data for the script to fetch later")

    def test_pdf_js_is_big_and_that_is_why_it_must_not_count(self):
        """The control: counting it would break the budget, so it is the page's not asking for it that holds."""
        size = (STATIC / "website/tools/pdfjs/pdf.min.mjs").stat().st_size + (STATIC / "website/tools/pdfjs/pdf.worker.min.mjs").stat().st_size
        self.assertGreater(size + self.weight(), BUDGET)

    def test_the_weight_is_what_the_page_says_it_costs(self):
        """The calculator's own files: small enough that no excuse is needed."""
        own = sum((STATIC / a).stat().st_size for a in self.assets() if a.startswith("website/tools"))
        self.assertLess(own, 40 * 1024, own)

    def test_every_asset_is_from_this_host(self):
        page = re.sub(r'<link rel="canonical" href="[^"]*">', "", self.page, count=1)
        for url in _ASSET.findall(page):
            self.assertNotRegex(url, r"^(?:[a-z]+:)?//", url)
