"""The practice's pages on www.classnode.co: what each says, its head and structured data, its
place in the sitemap, `/llms.txt` and `/tools/`, the writing rules, and the speed budget."""

import html
import json
import posixpath
import re
from pathlib import Path

from django.conf import settings

from practice import views
from practice.subjects import CTA, HOME_FAQ, MOCK_FAQ, MOCK_OPTIONS, NOT_AFFILIATED, SUBJECTS
from practice.tests.fixtures import PORTAL, SCHOOL, SITE, SchoolSetUp
from tests.test_budget import BUDGET, STATIC, _ASSET, served_files, urls_in_css
from tests.test_pages import reachable
from website.tests.test_homepage import BANNED, visible_text
from website.tests.test_seo import meta, structured

HOME = "/tools/cbt-practice/"
MOCK = "/tools/cbt-practice/mock/"
PAGES = [HOME, MOCK, *(s.path for s in SUBJECTS)]
DASHES = re.compile("[\u2013\u2014]")


#: A static import only: `import("./exam.js")` is fetched at Start, not with the page.
_STATIC_IMPORT = re.compile(r'from\s+"(\.[^"]+)"')


def asked_for(entry):
    """Every module the browser fetches with `entry` before it runs: the static imports, and not `import()`."""
    seen, queue = set(), [entry]
    while queue:
        module = queue.pop()
        if module in seen:
            continue
        seen.add(module)
        here = posixpath.dirname(module)
        queue += [posixpath.normpath(posixpath.join(here, rel)) for rel in _STATIC_IMPORT.findall((STATIC / module).read_text())]
    return seen


def main(page):
    return page.split('<main id="main">', 1)[1].split("</main>", 1)[0]


def node(page, kind):
    return next(n for n in structured(page)["@graph"] if n["@type"] == kind)


class PageSetUp(SchoolSetUp):
    def page(self, path):
        response = self.get(path)
        self.assertEqual(response.status_code, 200, path)
        return response.content.decode()


class ThePagesTests(PageSetUp):
    def test_every_page_answers_on_the_site_with_no_sign_in_and_nowhere_else(self):
        self.assertEqual(len(PAGES), 16)
        for path in PAGES:
            with self.subTest(path=path):
                response = self.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(list(response.cookies), [])
                for host in (PORTAL, SCHOOL):
                    self.assertNotEqual(self.get(path, host=host).status_code, 200)

    def test_every_subject_page_says_what_it_is_and_has_its_test(self):
        for subject in SUBJECTS:
            page = self.page(subject.path)
            with self.subTest(subject=subject.slug):
                self.assertEqual(re.findall(r"<h1\b[^>]*>([^<]*)</h1>", page), [subject.h1])
                self.assertIn(subject.name, subject.h1)
                self.assertIn(subject.intro, html.unescape(page))
                root = re.search(r'<div id="practice"[^>]*>', page).group(0)
                for attribute in (
                    'data-mode="subject"', f'data-subject="{subject.slug}"', f'data-questions="{subject.questions}"',
                    f'data-duration="{subject.duration}"', 'data-paper="/tools/cbt-practice/paper/"',
                    'data-count="/tools/cbt-practice/count/"', 'data-cta-href="/cbt-software-for-schools/"',
                ):
                    self.assertIn(attribute, root)
                self.assertIn(f'data-cta="{html.escape(CTA)}"', root)

    def test_english_is_60_questions_in_40_minutes_and_the_rest_40_in_26_minutes_40(self):
        for subject in SUBJECTS:
            with self.subTest(subject=subject.slug):
                if subject.slug == "use-of-english":
                    self.assertEqual((subject.questions, subject.duration), (60, "40 minutes"))
                else:
                    self.assertEqual((subject.questions, subject.duration), (40, "26 minutes 40 seconds"))

    def test_the_mock_offers_every_subject_but_english_and_takes_english_always(self):
        page = self.page(MOCK)
        root = re.search(r'<div id="practice"[^>]*>', page).group(0)
        self.assertIn('data-mode="mock"', root)
        self.assertIn('data-english="use-of-english"', root)
        options = json.loads(html.unescape(re.search(r'data-options="([^"]*)"', root).group(1)))
        self.assertEqual([o["slug"] for o in options], [s.slug for s in MOCK_OPTIONS])
        self.assertEqual(len(options), 13)
        self.assertIn("180 questions", visible_text(page))
        self.assertIn("2 hours", visible_text(page))

    def test_the_choice_links_every_subject_and_the_mock(self):
        page = main(self.page(HOME))
        for path in [MOCK, *(s.path for s in SUBJECTS)]:
            self.assertIn(f'href="{path}"', page)

    def test_every_subject_page_links_the_mock_and_the_other_subjects(self):
        for subject in SUBJECTS:
            page = main(self.page(subject.path))
            with self.subTest(subject=subject.slug):
                self.assertIn(f'href="{MOCK}"', page)
                for other in SUBJECTS:
                    if other is not subject:
                        self.assertIn(f'href="{other.path}"', page)

    def test_tools_links_the_practice(self):
        page = main(self.page("/tools/"))
        self.assertIn(f'<h3><a href="{HOME}">Free JAMB CBT practice</a></h3>', page)

    def test_the_page_has_no_form_and_loads_nothing_from_another_host(self):
        for path in PAGES:
            page = self.page(path)
            with self.subTest(path=path):
                self.assertNotRegex(main(page), r"<form\b|\baction=")
                for url in _ASSET.findall(re.sub(r'<link rel="canonical" href="[^"]*">', "", page)):
                    self.assertNotRegex(url, r"^(?:[a-z]+:)?//")


class TheHeadTests(PageSetUp):
    def test_titles_are_unique_under_60_and_end_with_the_name(self):
        titles, descriptions = [], []
        for path in PAGES:
            page = self.page(path)
            (title,) = [html.unescape(t) for t in re.findall(r"<title>([^<]*)</title>", page)]
            (description,) = meta(page, "name", "description")
            with self.subTest(path=path, title=title):
                self.assertLess(len(title), 60)
                self.assertTrue(title.endswith("| Classnode"))
                self.assertIn("JAMB", title)
                self.assertLess(len(description), 155)
                self.assertGreater(len(description), 80)
                self.assertEqual(re.findall(r'<link rel="canonical" href="([^"]*)">', page), [f"https://{SITE}{path}"])
                self.assertEqual(meta(page, "property", "og:title"), [title])
                self.assertNotIn("noindex", page)
            titles.append(title)
            descriptions.append(description)
        self.assertEqual(len(set(titles)), len(PAGES))
        self.assertEqual(len(set(descriptions)), len(PAGES))
        self.assertIn("Free JAMB Biology CBT Practice Test | Classnode", titles)


class StructuredDataTests(PageSetUp):
    def test_the_json_ld_parses_and_has_webapplication_faqpage_and_breadcrumbs(self):
        for path in PAGES:
            page = self.page(path)
            data = structured(page)
            with self.subTest(path=path):
                self.assertEqual(data["@context"], "https://schema.org")
                kinds = [n["@type"] for n in data["@graph"]]
                for kind in ("Organization", "WebSite", "WebApplication", "FAQPage", "BreadcrumbList"):
                    self.assertEqual(kinds.count(kind), 1, kinds)
                app = node(page, "WebApplication")
                self.assertEqual(app["url"], f"https://{SITE}{path}")
                self.assertEqual(app["applicationCategory"], "EducationalApplication")
                self.assertEqual(app["offers"], {"@type": "Offer", "price": "0", "priceCurrency": "NGN"})
                self.assertTrue(app["isAccessibleForFree"])
                self.assertEqual(app["publisher"]["@id"], node(page, "Organization")["@id"])
                self.assertTrue(app["name"] and app["description"])

    def test_the_faqpage_is_the_faq_on_the_page_word_for_word(self):
        for path in PAGES:
            page = self.page(path)
            given = [(q["name"], q["acceptedAnswer"]["text"]) for q in node(page, "FAQPage")["mainEntity"]]
            shown = [
                (html.unescape(q), html.unescape(re.sub(r"\s+", " ", a)).strip())
                for q, a in re.findall(r"<details>\s*<summary>(.*?)</summary>\s*<p>(.*?)</p>\s*</details>", page, flags=re.S)
            ]
            with self.subTest(path=path):
                self.assertGreaterEqual(len(shown), 4)
                self.assertEqual(given, shown)
                for q in node(page, "FAQPage")["mainEntity"]:
                    self.assertEqual((q["@type"], q["acceptedAnswer"]["@type"]), ("Question", "Answer"))
                    self.assertTrue(q["name"].endswith("?"))

    def test_every_subjects_questions_are_its_own(self):
        answers = [a for s in SUBJECTS for _, a in s.faq()] + [a for _, a in HOME_FAQ + MOCK_FAQ]
        questions = [q for s in SUBJECTS for q, _ in s.faq()] + [q for q, _ in HOME_FAQ + MOCK_FAQ]
        self.assertEqual(len(set(answers)), len(answers))
        self.assertEqual(len(set(questions)), len(questions))
        intros = [s.intro for s in SUBJECTS]
        self.assertEqual(len(set(intros)), len(intros))

    def test_the_breadcrumbs_go_home_tools_practice_subject(self):
        page = self.page("/tools/cbt-practice/biology/")
        items = node(page, "BreadcrumbList")["itemListElement"]
        self.assertEqual(
            [(i["position"], i["name"], i["item"]) for i in items],
            [
                (1, "Home", f"https://{SITE}/"),
                (2, "Free tools", f"https://{SITE}/tools/"),
                (3, "JAMB CBT practice", f"https://{SITE}{HOME}"),
                (4, "Biology", f"https://{SITE}/tools/cbt-practice/biology/"),
            ],
        )
        for item in items:
            self.assertEqual(self.get(item["item"].removeprefix(f"https://{SITE}")).status_code, 200)


class SitemapAndLlmsTests(PageSetUp):
    def test_every_page_is_in_the_sitemap_once_with_a_date(self):
        sitemap = self.get("/sitemap.xml").content.decode()
        for path in PAGES:
            self.assertEqual(len(re.findall(rf"<loc>https://{re.escape(SITE + path)}</loc><lastmod>\d{{4}}-\d\d-\d\d</lastmod>", sitemap)), 1, path)
        self.assertNotIn("/tools/cbt-practice/paper/", sitemap)
        self.assertNotIn("/tools/cbt-practice/count/", sitemap)

    def test_every_page_is_in_llms_txt_under_free_tools(self):
        text = self.get("/llms.txt").content.decode()
        tools = text.split("## Free tools", 1)[1].split("\n## ", 1)[0]
        for path in (HOME, MOCK):
            self.assertIn(f"](https://{SITE}{path}):", tools, path)
        (line,) = [l for l in tools.splitlines() if l.startswith("- JAMB CBT practice by subject")]
        for subject in SUBJECTS:
            self.assertIn(f"[{subject.name}](https://{SITE}{subject.path})", line)
        self.assertLess(len(text.splitlines()), 45, "and the file stays short")


class TheWordsTests(PageSetUp):
    def test_every_page_says_it_is_not_affiliated_with_jamb_in_so_many_words(self):
        self.assertEqual(NOT_AFFILIATED, "JAMB-style practice. Classnode is not affiliated with JAMB.")
        for path in [*PAGES, "/tools/"]:
            with self.subTest(path=path):
                self.assertIn(NOT_AFFILIATED, visible_text(self.page(path)))

    def test_the_call_to_action_is_the_owners_wording_and_links_the_cbt_page(self):
        self.assertEqual(
            CTA,
            "Want this for your SSS 3 class? Classnode CBT lets teachers set timed tests, mark them automatically "
            "and send scores into CA, even when the network drops. First term free.",
        )
        for path in PAGES:
            page = main(self.page(path))
            self.assertIn(CTA, html.unescape(visible_text("<body>" + page)))
            self.assertIn('href="/cbt-software-for-schools/"', page)
        self.assertEqual(self.get("/cbt-software-for-schools/").status_code, 200)

    def test_no_dash_banned_word_or_exclamation_mark_on_any_page(self):
        for path in PAGES:
            text = visible_text("<body>" + main(self.page(path)))
            with self.subTest(path=path):
                self.assertNotRegex(text, DASHES)
                self.assertNotIn("!", text)
                for word in BANNED:
                    self.assertNotRegex(text.lower(), rf"(?<![a-z]){re.escape(word)}(?![a-z])", word)

    def test_no_en_or_em_dash_in_any_file_of_the_practice(self):
        root = Path(settings.BASE_DIR)
        files = [
            *(root / "practice").rglob("*.py"), *(root / "practice").rglob("*.html"), *(STATIC / "practice").glob("*"),
            STATIC / "sit" / "screen.js", root / "templates/design/exam_icons.html", root / "docs/cbt-practice.md",
            root / "tests/js/practice.test.js", root / "tests/ui/cbt_practice.test.js",
        ]
        for file in files:
            with self.subTest(file=str(file.relative_to(root))):
                self.assertNotRegex(file.read_text(), DASHES)

    def test_the_site_is_written_www_classnode_co(self):
        copied = (STATIC / "practice" / "paper.js").read_text()
        self.assertIn('"www.classnode.co/tools/cbt-practice/"', copied)
        for file in [*(Path(settings.BASE_DIR) / "practice").rglob("*.*"), *(STATIC / "practice").glob("*")]:
            if file.suffix in (".py", ".html", ".js", ".css", ".md"):
                self.assertNotRegex(file.read_text(), r"(?<![\w.])classnode\.co\b", file.name)

    def test_one_h1_and_headings_never_skip_a_level(self):
        for path in PAGES:
            levels = [int(n) for n in re.findall(r"<h([1-6])\b", self.page(path))]
            with self.subTest(path=path):
                self.assertEqual(levels.count(1), 1)
                for before, after in zip(levels, levels[1:]):
                    self.assertLessEqual(after, before + 1, levels)


class TheSpeedBudgetTests(PageSetUp):
    """The page as opened is under 170 KB, as every page is. The exam screen and its result are
    fetched at Start, with the paper, through the same import map: they are in the map, so
    a deploy cannot hand a browser a stale one, and not in what the page asks for."""

    def assets(self, page):
        served = served_files()
        found = {served[url] for url in _ASSET.findall(page) if url in served}
        (block,) = re.findall(r'<script type="importmap">(.*?)</script>', page, flags=re.S)
        mapped = {served[url] for url in json.loads(block)["imports"].values()}
        entry = next(m for m in mapped if m.endswith("practice/app.js"))
        found |= asked_for(entry)
        for path in list(found):
            if path.endswith(".css"):
                found.update(urls_in_css(path, text=page))
        return found, mapped

    def test_every_practice_page_is_under_170_kb_before_start(self):
        for path in PAGES[1:3]:
            page = self.page(path)
            assets, _ = self.assets(page)
            weight = len(page.encode()) + sum((STATIC / a).stat().st_size for a in assets)
            with self.subTest(path=path):
                self.assertEqual({a for a in assets if a.endswith(".js")}, set(views.BEFORE_START))
                for expected in ("web/design.css", "website/website.css", "sit/sit.css", "practice/practice.css"):
                    self.assertIn(expected, assets)
                self.assertLess(weight, BUDGET, f"{weight} bytes: {sorted(assets)}")

    def test_the_page_names_one_script_and_start_adds_the_exam_and_nothing_else(self):
        page = self.page("/tools/cbt-practice/biology/")
        _, mapped = self.assets(page)
        self.assertEqual(mapped, set(views.PRACTICE_MODULES))
        scripts = re.findall(r'<script type="module" src="([^"]*)"', page)
        self.assertEqual(len(scripts), 1)
        self.assertIn("practice/app", scripts[0])
        later = set(views.PRACTICE_MODULES) - set(views.BEFORE_START)
        self.assertEqual(reachable("practice/exam.js") - set(views.BEFORE_START), later)
        added = sum((STATIC / m).stat().st_size for m in later)
        self.assertLess(added, 48 * 1024, f"Start adds {added} bytes of code")

    def test_the_choice_page_carries_no_script_but_the_sites(self):
        page = self.page(HOME)
        self.assertNotIn('<script type="importmap">', page)
        self.assertLess(len(page.encode()) + sum((STATIC / a).stat().st_size for a in self.assets_of_plain(page)), BUDGET)

    def assets_of_plain(self, page):
        served = served_files()
        found = {served[url] for url in _ASSET.findall(page) if url in served}
        for path in list(found):
            if path.endswith(".css"):
                found.update(urls_in_css(path, text=page))
        return found
