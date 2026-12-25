"""Speed on a phone: what a public page asks the network for, and how long it may keep it.

Core Web Vitals on a phone are decided by three things this file holds: the
biggest picture is not delayed and does not move the page (width and height set, so
nothing jumps; only the first picture at the top loads eagerly), no picture is
bigger than it is drawn (WebP, at the size shown), and nothing already fetched
is fetched again (a year's cache on hashed files, a week on the icons, gzip or zstd
on the wire). The measurements themselves are in `docs/seo-audit-2026-11.md`.
"""

import io
import re
from pathlib import Path

from django.conf import settings
from django.templatetags.static import static
from django.test import SimpleTestCase
from PIL import Image

from blog.tests.fixtures import BlogSetUp
from tests.test_budget import STATIC, served_files
from website.caching import ROOT_FILE_MAX_AGE, ROOT_FILES, add_headers

IMG = re.compile(r"<img\b[^>]*>")
CADDYFILE = (Path(settings.BASE_DIR) / "deploy/caddy/Caddyfile").read_text()

PAGES = [
    "/", "/pricing/", "/faq/", "/about/", "/facts/", "/blog/",
    "/result-computation-software/", "/cbt-software-for-schools/", "/school-result-checker/",
    "/school-fees-management-software/", "/school-website-design/", "/school-management-software-lagos/",
    "/excel-vs-school-software/", "/school-accounting-software/", "/school-admission-software/",
    "/school-timetable-software/", "/school-attendance-software/", "/student-id-card-maker/",
    "/school-management-app/", "/nursery-primary-school-management-software/",
    "/best-school-management-software-nigeria/", "/tools/school-result-sheet-template/",
    "/ibadan/", "/ibadan/cbt-software-for-schools/", "/ibadan/result-computation-software/",
    "/ibadan/school-website-design/", "/blog/a-live-post/", "/no-such-page/",
]


def attribute(tag, name):
    found = re.search(rf'\b{name}="([^"]*)"', tag)
    return found.group(1) if found else None


class PicturesAreLightAndStillTests(BlogSetUp):
    def setUp(self):
        self.published(slug="a-live-post")
        self.files = served_files()

    def images(self, path):
        page = self.site(path).content.decode()
        # The header's logo is an inline drawing; every `<img>` is a picture of the content.
        return IMG.findall(page)

    def test_a_screen_in_a_frame_keeps_its_place_before_it_arrives(self):
        """`website.css` gives a framed screen the shape of the homepage's, so its width and height alone keep no
        room for it: `landing.css` reads `--shape`, and without it a page jumps by the whole screen as it loads."""
        self.assertIn("aspect-ratio: var(--shape)", (STATIC / "website/landing.css").read_text())
        seen = 0
        for path in PAGES[1:]:
            page = self.site(path).content.decode()
            for frame in page.split('<div class="browser">')[1:]:
                tag = IMG.search(frame).group(0)
                seen += 1
                with self.subTest(path=path, image=tag[:90]):
                    self.assertEqual(attribute(tag, "style"), f"--shape: {attribute(tag, 'width')} / {attribute(tag, 'height')}")
        self.assertGreater(seen, 25)

    def test_every_picture_is_webp_with_its_width_and_height_set(self):
        seen = 0
        for path in PAGES:
            for tag in self.images(path):
                seen += 1
                with self.subTest(path=path, image=tag[:90]):
                    self.assertRegex(attribute(tag, "src") or "", r"\.webp$")
                    self.assertRegex(attribute(tag, "width") or "", r"^\d+$")
                    self.assertRegex(attribute(tag, "height") or "", r"^\d+$")
                    self.assertEqual(attribute(tag, "decoding"), "async")
        self.assertGreater(seen, 20)

    def test_every_picture_but_the_first_at_the_top_is_lazy(self):
        for path in PAGES:
            tags = self.images(path)
            for position, tag in enumerate(tags):
                with self.subTest(path=path, image=tag[:90]):
                    eager = 'loading="lazy"' not in tag
                    if path == "/":
                        # The homepage's hero is two pictures (`TheBudgetsTests`): the first two.
                        self.assertTrue(not eager or position < 3, "an eager picture below the top")
                    else:
                        self.assertTrue(not eager or position == 0, "an eager picture below the top")

    def test_a_picture_is_served_at_the_size_it_is_shown(self):
        """Its width and height are the picture's own shape, and the file behind `src` is that wide, no wider."""
        checked = 0
        for path in PAGES:
            for tag in self.images(path):
                src = attribute(tag, "src")
                if not src.startswith("/static/"):
                    continue  # a blog picture: `blog.tests.test_images` holds its size
                width, height = int(attribute(tag, "width")), int(attribute(tag, "height"))
                with self.subTest(path=path, src=src):
                    name = self.files[src]
                    with Image.open(STATIC / name) as picture:
                        self.assertEqual(picture.format, "WEBP")
                        self.assertEqual(picture.width, width, "the file is the size it is drawn at")
                        self.assertAlmostEqual(picture.height / picture.width, height / width, delta=0.01)
                    for part in (attribute(tag, "srcset") or "").split(","):
                        url, _, descriptor = part.strip().rpartition(" ")
                        if url.startswith("/static/"):
                            with Image.open(STATIC / self.files[url]) as larger:
                                self.assertLessEqual(larger.width, 2 * width, f"{url} is more than 2x")
                    checked += 1
        self.assertGreater(checked, 15)

    def test_a_blog_cover_is_webp_and_the_card_it_is_shared_as_is_1200_by_630(self):
        page = self.site("/blog/a-live-post/").content.decode()
        (cover,) = re.findall(r'<meta property="og:image" content="([^"]+)">', page)
        self.assertTrue(cover.endswith(".webp"))
        response = self.site(cover.removeprefix("https://www.classnode.testserver"))
        self.assertEqual(response["Content-Type"], "image/webp")
        body = b"".join(response.streaming_content) if response.streaming else response.content
        with Image.open(io.BytesIO(body)) as picture:
            self.assertEqual(picture.size, (1200, 630))

    def test_the_first_cover_on_a_post_is_preloaded_and_high_priority(self):
        page = self.site("/blog/a-live-post/").content.decode()
        self.assertRegex(page, r'<link rel="preload" as="image"[^>]*fetchpriority="high"')


class StaticFilesAreKeptLongTests(BlogSetUp):
    def hashed(self, name):
        return static(name)

    def test_a_hashed_file_is_kept_for_a_year_and_never_asked_again(self):
        for name in ("website/website.css", "web/design.css", "web/fonts/hanken-grotesk-400.woff2"):
            with self.subTest(name=name):
                url = self.hashed(name)
                self.assertRegex(url, r"\.[0-9a-f]{8,}\.")
                response = self.client.get(url, HTTP_HOST="www.classnode.testserver")
                self.assertEqual(response.status_code, 200)
                cache = response["Cache-Control"]
                self.assertIn("immutable", cache)
                self.assertGreaterEqual(int(re.search(r"max-age=(\d+)", cache).group(1)), 31536000)

    def test_a_file_that_compresses_is_sent_compressed(self):
        response = self.client.get(
            self.hashed("website/website.css"), HTTP_HOST="www.classnode.testserver",
            HTTP_ACCEPT_ENCODING="gzip",
        )
        self.assertEqual(response.get("Content-Encoding"), "gzip")
        self.assertEqual(response["Vary"], "Accept-Encoding")

    def test_the_icons_at_the_root_are_kept_for_a_week(self):
        for url in sorted(ROOT_FILES):
            with self.subTest(url=url):
                response = self.client.get(url, HTTP_HOST="www.classnode.testserver")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Cache-Control"], f"public, max-age={ROOT_FILE_MAX_AGE}")

    def test_the_icons_hold_on_every_host_and_no_other_file_is_touched(self):
        for host in ("app.classnode.testserver", "sunrise.classnode.testserver"):
            self.assertIn(f"max-age={ROOT_FILE_MAX_AGE}",
                          self.client.get("/icon-512.png", HTTP_HOST=host)["Cache-Control"])
        headers = {}
        add_headers(headers, "/x", "/static/web/design.css")
        add_headers(headers, "/x", "/sw.js")
        self.assertEqual(headers, {})


class TheCaddyfileCompressesTests(SimpleTestCase):
    def test_zstd_and_gzip_are_on_for_everything_it_serves(self):
        self.assertRegex(CADDYFILE, r"(?m)^\tencode zstd gzip$")

    def test_the_encoding_is_inside_the_site_block_not_after_a_reverse_proxy_of_something_else(self):
        site = CADDYFILE.split("{$PLATFORM_DOMAIN}, *.{$PLATFORM_DOMAIN} {", 1)[1]
        self.assertLess(site.index("encode zstd gzip"), site.index("reverse_proxy"))
