"""The look of every public page but the homepage, and its drawings (`docs/website.md`, "The marketing pages").

Every page but the homepage wears the marketing look (`body.mk`) and none loads the homepage's own
sheet; the homepage loads that sheet and none of theirs. The drawings (`website/templates/website/parts/art/`)
are what `scripts/site_art.py` draws: described in words, in the design's own colours, and finished
while they are still. What moves them is in the sheets, under `prefers-reduced-motion: no-preference`
and nowhere else, so a reader who asked for less, and a page whose script never ran, see each one whole.
"""

import importlib.util
import re
from contextlib import redirect_stdout
from html import unescape
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.test import SimpleTestCase

from tests.test_budget import STATIC
from website import landing, local
from website.tests.test_homepage import _tokens, contrast, outside_media, without_comments
from website.tests.test_nigeria_seo import Pages

ROOT = Path(settings.BASE_DIR)
ART = ROOT / "website/templates/website/parts/art"
SHEET = re.compile(r'<link rel="stylesheet" href="/static/([^"?]+)')
#: Drawn by its own sheet from one end to the other (`website/cbt_centre.py`).
CENTRE = "/cbt-centre-setup/"
#: The sheets these pages are drawn with.
SHEETS = (
    "website/marketing.css", "website/art.css", "website/landing.css", "website/reader.css", "website/cost.css",
    "website/local.css", "website/tools.css", "website/calculator.css", "website/shuffler.css", "website/sheets.css",
    "blog/blog.css",
)


def sheets(page):
    """The stylesheets a page names, without the hash a deployment adds."""
    return [re.sub(r"\.[0-9a-f]{12}\.css$", ".css", name) for name in SHEET.findall(page)]


class EveryPageButTheHomepageTests(Pages):
    def body(self, page):
        return re.search(r'<body class="([^"]*)">', page).group(1).split()

    def test_the_homepage_keeps_its_own_look(self):
        page = self.site("/").content.decode()
        self.assertEqual(self.body(page), ["site"])
        self.assertEqual([s for s in sheets(page) if s.startswith("website/")], ["website/website.css", "website/home.css"])
        self.assertNotIn('class="art ', page)

    def test_every_other_page_wears_the_marketing_look_and_none_loads_the_homepages_sheet(self):
        for path in self.sitemap_paths():
            if path == "/":
                continue
            page = self.site(path).content.decode()
            with self.subTest(path=path):
                self.assertEqual(self.body(page), ["site", "mk"])
                self.assertNotIn("website/home.css", sheets(page))
                self.assertEqual("website/marketing.css" in sheets(page), path != CENTRE)

    def test_only_the_first_screens_drawing_starts_with_the_page(self):
        """The rest are played by the script, each while it is on screen."""
        for page in (*landing.LANDINGS, *local.PAGES):
            text = self.site(page.path).content.decode()
            drawings = re.findall(r'<div class="art ([^"]*)"', text)
            with self.subTest(path=page.path):
                self.assertGreaterEqual(len(drawings), 2, "the first screen's and the last band's")
                self.assertEqual([("play" in classes.split()) for classes in drawings], [True] + [False] * (len(drawings) - 1))

    def test_a_drawing_takes_no_words_from_the_page(self):
        """The words a page is searched for are in its own text, never only in a label or a picture that a new
        look can drop; and the words inside a drawing stay out of a search result's few lines
        (`data-nosnippet`, which Google reads on a div)."""
        said = {page.path: page.audience for page in landing.LANDINGS}
        self.assertEqual(sorted(set(said.values())), [
            "For Nigerian nursery and primary schools", "For Nigerian schools", "For Nigerian secondary schools",
        ])
        said |= {page.path: "Ibadan and Oyo State" for page in local.PAGES}
        said |= {
            "/tools/": "Free for teachers",
            "/tools/class-position-calculator/": "Free tool for teachers",
            "/tools/exam-paper-shuffler/": "Free tool for teachers",
            "/tools/school-result-sheet-template/": "Free for teachers",
            "/tools/report-sheet-comments/": "Free for teachers",
            "/tools/cbt-practice/": "Free for SSS 3 students",
        }
        for path, phrase in said.items():
            page = self.site(path).content.decode()
            with self.subTest(path=path):
                self.assertIn(phrase, re.sub(r"(?s)<svg\b.*?</svg>|<[^>]+>", "", page))
                self.assertEqual(page.count('<div class="art '), len(re.findall(r'<div class="art [^>]* data-nosnippet[ >]', page)))

    def test_no_page_has_one_id_twice(self):
        """Two drawings on a page each bring their own clips and roads."""
        for path in self.sitemap_paths():
            found = re.findall(r'\sid="([^"]+)"', self.site(path).content.decode())
            with self.subTest(path=path):
                self.assertEqual(sorted(i for i in set(found) if found.count(i) > 1), [])


class TheDrawingsTests(SimpleTestCase):
    def drawings(self):
        for path in sorted(ART.glob("*.html")):
            yield path.stem, path.read_text()

    def test_each_is_what_the_script_draws(self):
        spec = importlib.util.spec_from_file_location("site_art", ROOT / "scripts/site_art.py")
        script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(script)
        with TemporaryDirectory() as folder, redirect_stdout(StringIO()):
            script.OUT = script.SHEETS = Path(folder)
            for draw in script.DRAWINGS.values():
                draw()
            drawn = {p.stem: p.read_text() for p in script.OUT.glob("*.html")}
            timed = {p.name: p.read_text() for p in script.SHEETS.glob("*.css")}
        self.assertEqual(drawn, dict(self.drawings()), "run `python scripts/site_art.py`")
        self.assertEqual(timed, {p.name: p.read_text() for p in (STATIC / "website").glob("art-*.css")})
        self.assertEqual(script.OUR_PRICES, (settings.PRICE_PER_PUPIL_NAIRA, settings.PRICE_PER_STUDENT_NAIRA),
                         "the guide's drawing puts us at our prices")

    def test_each_says_what_it_shows_or_is_hidden(self):
        for name, drawing in self.drawings():
            with self.subTest(drawing=name):
                label = re.search(r'role="img" aria-label="([^"]*)"', drawing)
                if label is None:
                    self.assertRegex(drawing, r'<div class="art [^>]* aria-hidden="true">')
                    continue
                self.assertGreaterEqual(len(unescape(label.group(1))), 40)
                self.assertNotRegex(label.group(1), r"(?i)\b(image|picture|illustration|drawing) of\b")

    def test_each_is_inline_small_and_in_the_designs_colours(self):
        for name, drawing in self.drawings():
            with self.subTest(drawing=name):
                self.assertLess(len(drawing.encode()), 16 * 1024)
                self.assertNotRegex(drawing, r"#[0-9A-Fa-f]{3,8}\b(?=[\"; ])|\b(?:rgba?|hsla?)\(|[Gg]radient")
                self.assertNotRegex(drawing, r'(?:fill|stroke)="(?!none"|url\(#)|fill:|stroke:')
                self.assertNotRegex(drawing, r"<animate|<image|<script|<style|https?://(?!www\.w3\.org)")

    def test_a_figure_that_counts_up_is_a_figure(self):
        """The page's script counts to `data-n`: with a sign in it, a reader watches it count to "NaN"."""
        counted = [(name, figure) for name, drawing in self.drawings() for figure in re.findall(r'data-n="([^"]*)"', drawing)]
        self.assertGreater(len(counted), 20)
        for name, figure in counted:
            with self.subTest(drawing=name, figure=figure):
                self.assertRegex(figure, r"^\d+(\.\d+)?$")

    def test_every_drawing_a_page_names_is_there(self):
        named = {page.art or page.place for page in landing.LANDINGS} | {page.art for page in local.PAGES}
        for page in (*landing.LANDINGS, *local.PAGES):
            for part in getattr(page, "sections", None) or page.parts:
                if part.art:
                    named.add(part.art)
        self.assertLessEqual(named, {name for name, _ in self.drawings()})


class TheMotionTests(SimpleTestCase):
    def test_nothing_moves_for_a_reader_who_asked_for_less(self):
        moving = 0
        for name in SHEETS:
            css = without_comments((STATIC / name).read_text())
            still = re.sub(r"@keyframes[^{]*{(?:[^{}]*{[^{}]*})*[^{}]*}", "", outside_media(
                css, "prefers-reduced-motion: no-preference"))
            moving += len(re.findall(r"\b(?:animation|transition)[a-z-]*\s*:", css))
            with self.subTest(sheet=name):
                self.assertNotRegex(still, r"(?<![\w-])(?:animation|transition)[a-z-]*\s*:")
        # The control: the count finds the motion the cut takes out.
        self.assertGreater(moving, 40)

    def test_a_drawing_is_emptied_only_while_motion_is_allowed(self):
        """`armed` hides what is about to be drawn; still, no rule may read it."""
        css = without_comments((STATIC / "website/art.css").read_text())
        self.assertNotRegex(outside_media(css, "prefers-reduced-motion: no-preference"), r"\.(?:armed|rest)\b")
        self.assertRegex(css, r"\.armed \.m-in")


class TheContrastTests(SimpleTestCase):
    def test_words_on_white_and_on_the_sky_are_4_5_to_1_or_better(self):
        look = "".join(without_comments((STATIC / "website" / name).read_text()) for name in ("website.css", "marketing.css"))
        token = _tokens(look)
        for text in ("text", "soft", "muted", "brand", "bright", "stop"):
            for ground in ("card", "sky"):
                with self.subTest(text=text, ground=ground):
                    self.assertGreaterEqual(contrast(token(text), token(ground)), 4.5)
