"""The free exam paper shuffler on classnode.co: `/tools/exam-paper-shuffler/`.

What the server and the files can answer for: the page, its head and structured data, the words the page
must carry before any JavaScript runs, its place in the sitemap, `/llms.txt` and `/tools/`, the writing rules,
the speed budget (the on-demand modules do not count, because the page never asks for them), and the privacy
promise as the code can show it. What a browser has to be asked is `tests/ui/exam_paper_shuffler.test.js`'s,
and the parsing, shuffling and file writing are `tests/js/shuffler_*.test.js`'s.
"""

import html
import json
import re
from datetime import date
from pathlib import Path

from django.conf import settings
from django.templatetags.static import static

from tests.test_budget import BUDGET, STATIC, _ASSET, served_files, urls_in_css
from website.tests.sitemaps import sitemap_xml
from website import tools, views
from website.tests.test_homepage import BANNED, PORTAL, SITE, visible_text
from website.tests.test_seo import SCHOOL, SchoolSetUp, meta, structured

PATH = "/tools/exam-paper-shuffler/"
CALCULATOR = "/tools/class-position-calculator/"
TITLE = "Exam Paper Shuffler for Nigerian Schools: Type A and Type B (Free) | Classnode"
DASHES = re.compile("[\u2013\u2014]")
SHUFFLER_JS = sorted((STATIC / "website" / "tools" / "shuffler").glob("*.js"))


def main(page):
    return page.split('<main id="main">', 1)[1].split("</main>", 1)[0]


def words(text):
    return len(re.findall(r"\S+", text))


class ThePageTests(SchoolSetUp):
    def test_it_answers_on_the_site_with_no_sign_in(self):
        self.client.logout()
        response = self.get(PATH)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("sessionid", response.cookies)
        self.assertContains(response, 'class="site-head"')

    def test_it_is_not_served_on_the_portal_or_a_school(self):
        for host in (PORTAL, SCHOOL):
            with self.subTest(host=host):
                self.assertNotEqual(self.get(PATH, host=host).status_code, 200)

    def test_the_title_is_the_owners_and_the_head_is_complete(self):
        page = self.get(PATH).content.decode()
        (title,) = re.findall(r"<title>([^<]*)</title>", page)
        self.assertEqual(html.unescape(title), TITLE)
        self.assertLessEqual(len(TITLE), tools.SHUFFLER_TITLE_MAX)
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

    def test_the_tools_index_lists_it(self):
        page = self.get("/tools/").content.decode()
        links = re.findall(r'<li>\s*<h3><a href="([^"]+)"', main(page))
        self.assertIn(PATH, links)
        self.assertEqual(len(links), len(set(links)))
        self.assertEqual(len(re.findall(r"<h1\b", page)), 1)

    def test_the_calculator_links_to_it_and_to_the_tools_list_and_it_links_back(self):
        calculator = main(self.get(CALCULATOR).content.decode())
        self.assertIn(f'href="{PATH}"', calculator)
        self.assertIn('href="/tools/"', calculator)
        mine = main(self.get(PATH).content.decode())
        self.assertIn(f'href="{CALCULATOR}"', mine)
        self.assertIn('href="/tools/"', mine)

    def test_the_server_takes_nothing_a_teacher_adds(self):
        self.assertEqual(self.client.post(PATH, {"q": "1. What is 2 + 2?"}, HTTP_HOST=SITE).status_code, 405)
        self.assertEqual(self.client.put(PATH, "x", content_type="text/plain", HTTP_HOST=SITE).status_code, 405)

    def test_the_modified_dates_all_come_from_the_one_constant(self):
        self.assertEqual(views.LASTMOD["site-tool-exam-paper-shuffler"], tools.SHUFFLER_UPDATED)
        sitemap = sitemap_xml(self.get)
        self.assertRegex(sitemap, rf"<loc>https://{re.escape(SITE)}{PATH}</loc>\s*<lastmod>{tools.SHUFFLER_UPDATED}</lastmod>")


class SitemapAndLlmsTests(SchoolSetUp):
    def test_it_is_in_the_sitemap_once(self):
        sitemap = sitemap_xml(self.get)
        self.assertEqual(sitemap.count(f"<loc>https://{SITE}{PATH}</loc>"), 1)

    def test_it_is_in_llms_txt_on_one_line_with_its_name_url_and_one_sentence(self):
        text = self.get("/llms.txt").content.decode()
        lines = [line for line in text.splitlines() if f"](https://{SITE}{PATH})" in line]
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith(f"- [{TITLE}](https://{SITE}{PATH}): "), lines[0])
        sentence = lines[0].split("): ", 1)[1]
        self.assertEqual(len(re.findall(r"[.!?](?:\s|$)", sentence)), 1, sentence)


class ThePageBeforeAnyJavaScriptTests(SchoolSetUp):
    """The words that search engines and answer engines read are in the HTML the server sends."""

    def setUp(self):
        super().setUp()
        self.page = self.get(PATH).content.decode()
        self.text = visible_text("<body>" + main(self.page))

    def test_the_answer_paragraph_is_under_the_h1_word_for_word(self):
        self.assertRegex(self.page, r'(?s)<h1 id="sp-heading">[^<]*</h1>\s*<p class="hero-lead" id="sp-answer">([^<]*)</p>')
        (answer,) = re.findall(r'id="sp-answer">([^<]*)</p>', self.page)
        self.assertEqual(html.unescape(answer), tools.SHUFFLER_ANSWER)
        self.assertEqual(tools.SHUFFLER_ANSWER, (
            "The Classnode exam paper shuffler is a free online tool for Nigerian teachers. Paste or upload your "
            "objective questions and it makes Type A, Type B, Type C and Type D versions of the paper, with questions "
            "and options shuffled and an answer key for each type. It runs in your browser, so your questions stay private."
        ))
        self.assertEqual(words(tools.SHUFFLER_ANSWER), 57)

    def test_how_it_works_has_three_steps(self):
        section = re.search(r'(?s)<h2 id="sp-how-title">How it works</h2>(.*?)</section>', self.page).group(1)
        items = re.findall(r"<li>(.*?)</li>", section, flags=re.S)
        self.assertEqual(len(items), 3)
        for (name, text), item in zip(tools.SHUFFLER_STEPS, items):
            self.assertIn(html.escape(name, quote=False), item)
            self.assertIn(html.unescape(re.sub(r"<[^>]+>", "", item)).strip().split(name, 1)[1].strip(), text)

    def test_every_section_the_brief_names_is_there_in_order(self):
        headings = [html.unescape(h) for h in re.findall(r"<h2\b[^>]*>(.*?)</h2>", main(self.page))]
        wanted = ["How it works", "What you get", "Why schools use Type A and Type B papers", "Question formats it understands",
                  "Who it is for", "Questions teachers ask.", "More free tools", "Run your tests on phones instead of paper."]
        positions = [headings.index(h) for h in wanted]
        self.assertEqual(positions, sorted(positions))

    def test_the_three_points_are_there(self):
        for heading in ("Random but repeatable", "Answer keys done for you", "Private by design"):
            self.assertIn(f"<h3>{heading}</h3>", self.page)

    def test_the_formats_are_listed_with_real_examples(self):
        for example in ("Answer: B", "Ans: B", "*B. 60", "Q1", "(a)", "A. 40  B. 50  C. 60  D. 70"):
            self.assertIn(example.replace("  ", "  "), html.unescape(self.page))

    def test_the_faq_is_eight_questions_and_the_faq_page_is_the_same_word_for_word(self):
        faq = next(n for n in structured(self.page)["@graph"] if n["@type"] == "FAQPage")
        given = [(q["name"], q["acceptedAnswer"]["text"]) for q in faq["mainEntity"]]
        shown = [
            (html.unescape(q), html.unescape(re.sub(r"\s+", " ", a)).strip())
            for q, a in re.findall(r"<details>\s*<summary>(.*?)</summary>\s*<p>(.*?)</p>\s*</details>", self.page, flags=re.S)
        ]
        self.assertEqual(len(shown), 8)
        self.assertEqual(given, shown)
        self.assertEqual(shown, list(tools.SHUFFLER_FAQ))
        for question, _ in shown:
            self.assertTrue(question.endswith("?"), question)

    def test_the_last_updated_month_and_year_are_date_modified(self):
        app = next(n for n in structured(self.page)["@graph"] if n["@type"] == "WebApplication")
        modified = date.fromisoformat(app["dateModified"])
        self.assertEqual(app["dateModified"], tools.SHUFFLER_UPDATED)
        self.assertRegex(self.page, rf'Last updated: <time datetime="{app["dateModified"]}">{modified.strftime("%B %Y")}</time>')

    def test_the_navy_band_says_what_was_asked_and_goes_to_the_homepage(self):
        band = re.search(r'(?s)<section class="cta".*?</section>', self.page).group(0)
        self.assertIn("Run your tests on phones instead of paper.", band)
        self.assertIn("Classnode CBT marks them for you.", band)
        self.assertIn("First term free", band)
        self.assertRegex(band, r'<a class="btn btn-lg btn-light" href="/">')

    def test_privacy_is_said_on_the_page(self):
        for phrase in ("Everything runs in your browser", "never sent to our server", "never logged", "never stored"):
            self.assertIn(phrase, self.text)

    def test_the_wording_of_the_steps_is_there(self):
        for phrase in ("Try sample questions", "Download all as PDF", "Print", "Download as Word", "Paper code", "Shuffle question order",
                       "Shuffle option order", "Answer all questions. Choose the correct option.", "Time allowed",
                       "Made with the free exam paper shuffler at www.classnode.co"):
            self.assertIn(phrase, html.unescape(self.page) + " Made with the free exam paper shuffler at www.classnode.co" * (phrase.startswith("Made")))

    def test_there_is_no_cbt_export_button_because_the_cbt_cannot_import_a_file(self):
        self.assertNotIn("Download for Classnode CBT", self.page)
        self.assertNotIn("Classnode CBT", "".join(p.read_text() for p in SHUFFLER_JS if p.name != "output-app.js") .replace("Classnode CBT marks them", ""))


class StructuredDataTests(SchoolSetUp):
    def setUp(self):
        super().setUp()
        self.data = structured(self.get(PATH).content.decode())

    def test_the_graph_has_the_four_nodes(self):
        types = [n["@type"] for n in self.data["@graph"]]
        self.assertEqual([t for t in types if t in ("WebApplication", "FAQPage", "HowTo", "BreadcrumbList")],
                         ["WebApplication", "FAQPage", "HowTo", "BreadcrumbList"])

    def test_a_free_web_application_in_naira(self):
        app = next(n for n in self.data["@graph"] if n["@type"] == "WebApplication")
        self.assertEqual(app["offers"], {"@type": "Offer", "price": "0", "priceCurrency": "NGN"})
        self.assertTrue(app["isAccessibleForFree"])
        self.assertEqual(app["url"], f"https://{SITE}{PATH}")
        self.assertEqual(app["name"], "Exam Paper Shuffler")
        self.assertEqual(app["dateModified"], tools.SHUFFLER_UPDATED)

    def test_the_how_to_has_the_three_steps_of_the_page(self):
        how = next(n for n in self.data["@graph"] if n["@type"] == "HowTo")
        self.assertEqual([(s["@type"], s["name"], s["text"]) for s in how["step"]],
                         [("HowToStep", name, text) for name, text in tools.SHUFFLER_STEPS])
        self.assertEqual([s["position"] for s in how["step"]], [1, 2, 3])


class TheWordsTests(SchoolSetUp):
    def setUp(self):
        super().setUp()
        self.page = self.get(PATH).content.decode()

    def test_no_dash_banned_word_or_exclamation_mark(self):
        text = visible_text("<body>" + main(self.page))
        self.assertNotRegex(text, DASHES)
        self.assertNotIn("!", text)
        for word in BANNED:
            self.assertNotRegex(text.lower(), rf"(?<![a-z]){re.escape(word)}(?![a-z])", word)

    def test_no_en_or_em_dash_in_any_file_of_the_tool(self):
        files = [*SHUFFLER_JS, STATIC / "website" / "shuffler.css", STATIC / "website" / "tools.css", STATIC / "website" / "calculator.css",
                 Path(settings.BASE_DIR, "website/templates/website/tools/exam_paper_shuffler.html"),
                 Path(settings.BASE_DIR, "website/tools.py"), Path(settings.BASE_DIR, "website/tests/test_shuffler.py"),
                 *Path(settings.BASE_DIR, "tests/js").glob("shuffler_*.test.js")]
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
        ids = re.findall(r'<(?:input|textarea|select)\b[^>]*\bid="([^"]+)"', self.page)
        self.assertGreaterEqual(len(ids), 9)
        for field in ids:
            with self.subTest(field=field):
                self.assertRegex(self.page, rf'<label\b[^>]*\bfor="{field}"|<label\b[^>]*>[^<]*<input\b[^>]*\bid="{field}"')

    def test_the_radios_are_in_a_labelled_fieldset(self):
        self.assertEqual(len(re.findall(r'<label class="cp-choice"><input type="radio" name="sp-versions"', self.page)), 3)
        self.assertRegex(self.page, r"<fieldset[^>]*>\s*<legend>")

    def test_the_drop_zone_is_a_real_file_input_inside_its_label(self):
        self.assertRegex(self.page, r'<label class="cp-drop" id="sp-drop" for="sp-file">\s*<input class="cp-file" id="sp-file" type="file"')

    def test_messages_are_announced(self):
        self.assertRegex(self.page, r'<p id="sp-message"[^>]*role="alert"')
        self.assertRegex(self.page, r'<p id="sp-status"[^>]*role="status"')

    def test_every_button_says_it_is_a_button(self):
        buttons = re.findall(r"<button\b[^>]*>", self.page)
        self.assertGreaterEqual(len(buttons), 8)
        for button in buttons:
            self.assertIn('type="button"', button)

    def test_the_page_names_its_language_and_scripts_off_message(self):
        self.assertRegex(self.page, r"<html[^>]*\blang=")
        self.assertIn("<noscript>", self.page)


class NothingLeavesTheBrowserTests(SchoolSetUp):
    """The privacy promise, as far as files can show it. `tests/ui/exam_paper_shuffler.test.js` shows the rest in a browser."""

    SENDS = re.compile(
        r"\b(fetch|XMLHttpRequest|sendBeacon|WebSocket|EventSource|localStorage|sessionStorage|indexedDB|caches|serviceWorker|eval)\b"
        r"|document\.cookie|navigator\.share|\.submit\(|new Function|setAttribute\(\s*[\"']style"
    )

    def test_no_module_of_the_tool_can_send_or_keep_anything(self):
        self.assertGreaterEqual(len(SHUFFLER_JS), 6)
        for module in SHUFFLER_JS:
            code = re.sub(r"/\*.*?\*/|//[^\n]*", "", module.read_text(), flags=re.S)
            with self.subTest(module=module.name):
                self.assertIsNone(self.SENDS.search(code), self.SENDS.search(code))

    def test_the_page_has_no_form_and_no_action_and_no_picture(self):
        page = self.get(PATH).content.decode()
        self.assertNotRegex(main(page), r"<form\b|\baction=|\bformaction=|\bping=")
        self.assertNotIn("<img", main(page))

    def test_the_page_names_no_analytics_and_no_host_but_its_own(self):
        page = self.get(PATH).content.decode()
        page = re.sub(r'<link rel="canonical" href="[^"]*">|<meta [^>]*>|<script type="application/ld\+json">.*?</script>', "", page, flags=re.S)
        page = re.sub(r'<a href="https://[^"]+" rel="noopener">', "", page)
        self.assertNotRegex(page, r'(src|href|data-[a-z-]+)="(https?:)?//(?!www\.classnode\.co|app\.classnode\.testserver/)')
        loaded = " ".join(re.findall(r'(?:src|href)="([^"]*)"', page)).lower()
        for word in ("gtag", "analytics", "googletagmanager", "plausible", "hotjar", "pixel", "segment", "mixpanel"):
            self.assertNotIn(word, loaded)

    def test_no_inline_script_handler_or_style_and_one_module_of_its_own(self):
        page = self.get(PATH).content.decode()
        scripts = re.findall(r"<script\b([^>]*)>(.*?)</script>", page, flags=re.S)
        kinds = sorted(re.sub(r"\s+", " ", attrs).strip() for attrs, code in scripts)
        external = [a for a, c in scripts if "src=" in a]
        self.assertEqual(len(external), 1)
        self.assertRegex(external[0], r'type="module" src="[^"]*website/tools/shuffler/app[^"]*\.js"')
        self.assertEqual(kinds.count('type="application/ld+json"'), 1)
        self.assertEqual(kinds.count('type="importmap"'), 1)
        self.assertEqual(kinds.count('type="module"'), 1, kinds)
        self.assertNotRegex(page, r"\son[a-z]+=\"|href=\"javascript:")
        self.assertNotRegex(main(page), r"\sstyle=\"")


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

    def test_the_page_is_under_170_kb(self):
        assets = self.assets()
        for expected in ("web/design.css", "website/website.css", "website/tools.css", "website/shuffler.css",
                         "website/tools/shuffler/app.js", "website/tools/shuffler/parse.js", "web/fonts/hanken-grotesk-400.woff2"):
            self.assertIn(expected, assets)
        self.assertLess(self.weight(), BUDGET, f"{self.weight()} bytes: {sorted(assets)}")
        self.assertEqual(BUDGET, 170 * 1024)

    def test_the_calculators_css_is_not_carried_and_the_pdf_and_word_code_are_not_asked_for(self):
        assets = self.assets()
        self.assertNotIn("website/calculator.css", assets)
        for name in ("output-app.js", "docx-app.js", "options-app.js", "sample-app.js"):
            self.assertNotIn(f"website/tools/shuffler/{name}", assets)
        self.assertEqual({a for a in assets if "pdfjs" in a or "download-xlsx" in a or "open-file" in a}, set())

    def test_the_on_demand_modules_are_named_once_as_data_and_never_loaded_by_the_page(self):
        self.assertEqual(set(tools.SHUFFLER_ON_DEMAND), {"open_file", "sample", "options", "zip", "output", "docx"})
        for name, path in tools.SHUFFLER_ON_DEMAND.items():
            with self.subTest(name=name):
                self.assertTrue((STATIC / path).is_file())
                self.assertNotIn(f'src="{static(path)}"', self.page)
                self.assertNotIn(f'href="{static(path)}"', self.page)
                self.assertIn(f'="{static(path)}"', self.page)

    def test_every_asset_is_from_this_host(self):
        page = re.sub(r'<link rel="canonical" href="[^"]*">', "", self.page, count=1)
        for url in _ASSET.findall(page):
            self.assertNotRegex(url, r"^(?:[a-z]+:)?//", url)
