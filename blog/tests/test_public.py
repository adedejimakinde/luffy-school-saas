"""classnode.co/blog/: what is public, what never is, and what each post tells search engines."""

import json
import re
from datetime import datetime, timezone as dt_timezone
from importlib import import_module
from pathlib import Path
from unittest import mock

from django.apps import apps
from django.conf import settings
from django.utils import timezone

from blog import workflow
from blog.models import Post, Status
from blog.views import split_after_opening
from website.tests.sitemaps import sitemap_xml
from website.views import sitemap_entries

from .fixtures import BlogSetUp, SITE

STATIC = Path(settings.BASE_DIR) / "static"


class EmptyBlogTests(BlogSetUp):
    def test_it_says_the_first_posts_are_coming_and_nothing_else(self):
        response = self.site("/blog/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "First posts coming soon")
        self.assertNotContains(response, 'class="post-card"')
        self.assertNotContains(response, 'class="post-lead"')

    def test_drafts_and_posts_in_review_do_not_count(self):
        self.draft(slug="a-draft")
        self.in_review(slug="a-review")
        self.assertContains(self.site("/blog/"), "First posts coming soon")

    def test_nothing_is_seeded(self):
        """The blog ships empty: no migration or command makes a post or a writer."""
        from accounts.models import User
        from blog.models import Post

        self.assertEqual(
            set(User.objects.exclude(blog_role="").values_list("email", flat=True)),
            {self.writer.email, self.other_writer.email, self.editor.email},
        )
        self.assertFalse(Post.objects.exists())


class DraftsAreNeverPublicTests(BlogSetUp):
    def test_a_draft_or_a_post_in_review_is_a_404_everywhere_on_the_site(self):
        for post in (self.draft(slug="still-a-draft"), self.in_review(slug="still-in-review")):
            with self.subTest(status=post.status):
                self.assertEqual(self.site(f"/blog/{post.slug}/").status_code, 404)
                self.assertEqual(self.site(f"/blog/images/{post.cover.key}.webp").status_code, 404)
                self.assertEqual(self.site(f"/blog/images/{post.cover.key}-small.webp").status_code, 404)
                self.assertNotContains(self.site("/blog/"), post.slug)
                self.assertNotIn(post.slug, sitemap_xml(self.site))

    def test_only_published_posts_are_in_the_sitemap_and_each_once(self):
        live = self.published(slug="live")
        self.draft(slug="draft-two")
        self.in_review(slug="review-two")
        sitemap = sitemap_xml(self.site)
        listed = re.findall(r"<loc>https://www\.classnode\.testserver/blog/([^<]+)/</loc>", sitemap)
        self.assertEqual(listed, [live.slug])
        self.assertIn(f"<lastmod>{timezone.localtime(live.updated_at):%Y-%m-%d}</lastmod>", sitemap)
        self.assertIn("<loc>https://www.classnode.testserver/blog/</loc>", sitemap)

    def test_the_sitemap_lastmod_is_the_site_date_late_in_the_utc_evening(self):
        """23:30 UTC is already tomorrow in Africa/Lagos, and the sitemap says so."""
        with mock.patch("django.utils.timezone.now", return_value=datetime(2026, 10, 23, 23, 30, tzinfo=dt_timezone.utc)):
            live = self.published(slug="late")
        sitemap = sitemap_xml(self.site)
        self.assertIn("<lastmod>2026-10-24</lastmod>", sitemap)
        self.assertIn(f"<lastmod>{timezone.localtime(live.updated_at):%Y-%m-%d}</lastmod>", sitemap)

    def test_unpublished_is_off_the_site_list_and_sitemap(self):
        post = self.published(slug="for-now")
        workflow.unpublish(self.editor, post)
        self.assertEqual(self.site("/blog/for-now/").status_code, 404)
        self.assertNotIn("for-now", sitemap_xml(self.site))
        self.assertContains(self.site("/blog/"), "First posts coming soon")

    def test_the_writing_side_is_not_on_the_site(self):
        for path in ("/write/", "/write/sign-in/", "/write/review/", "/write/posts/1/"):
            with self.subTest(path=path):
                self.assertEqual(self.site(path).status_code, 404)


class APublishedPostTests(BlogSetUp):
    def setUp(self):
        self.post_ = self.published(slug="five-checks")
        self.page = self.site("/blog/five-checks/").content.decode()

    def head(self, prop):
        found = re.search(rf'<meta (?:property|name)="{re.escape(prop)}" content="([^"]*)">', self.page)
        return found.group(1) if found else None

    def test_its_own_title_description_and_canonical_address(self):
        self.assertIn("<title>A post for search</title>", self.page)
        self.assertEqual(self.head("description"), "What a search result says about the post.")
        self.assertIn('<link rel="canonical" href="https://www.classnode.testserver/blog/five-checks/">', self.page)
        self.assertIn('<meta name="robots" content="index, follow">', self.page)
        self.assertNotIn("noindex", self.page)
        self.assertNotIn("X-Robots-Tag", self.site("/blog/five-checks/"))

    def test_its_open_graph_image_is_its_cover(self):
        cover = f"https://www.classnode.testserver/blog/images/{self.post_.cover.key}.webp"
        self.assertEqual(self.head("og:type"), "article")
        self.assertEqual(self.head("og:image"), cover)
        self.assertEqual(self.head("og:image:width"), "1200")
        self.assertEqual(self.head("og:image:height"), "630")
        self.assertEqual(self.head("og:image:alt"), self.post_.cover_alt)
        self.assertEqual(self.head("twitter:image"), cover)
        self.assertEqual(self.head("og:url"), "https://www.classnode.testserver/blog/five-checks/")
        image = self.site(f"/blog/images/{self.post_.cover.key}.webp")
        self.assertEqual((image.status_code, image["Content-Type"]), (200, "image/webp"))

    def test_its_article_structured_data(self):
        (block,) = re.findall(r'<script type="application/ld\+json">(.*?)</script>', self.page, re.S)
        graph = {node["@type"]: node for node in json.loads(block)["@graph"]}
        self.assertEqual(set(graph), {"Organization", "WebSite", "SoftwareApplication", "Article", "BreadcrumbList"})
        data = graph["Article"]
        self.assertEqual(data["headline"], self.post_.title)
        self.assertEqual(data["description"], self.post_.seo_description)
        self.assertEqual(data["image"], [self.head("og:image")])
        self.assertEqual(data["author"], {"@type": "Person", "name": "Kemi Oladipo"})
        self.assertEqual(data["publisher"]["name"], "Classnode")
        self.assertEqual(data["publisher"]["legalName"], "Classnode Edtech Limited")
        self.assertEqual(data["mainEntityOfPage"]["@id"], "https://www.classnode.testserver/blog/five-checks/")
        self.assertTrue(data["datePublished"].startswith(f"{self.post_.first_published_at:%Y-%m-%d}"))
        self.assertTrue(data["dateModified"].startswith(f"{self.post_.updated_at:%Y-%m-%d}"))

    def test_one_h1_and_every_image_described(self):
        self.assertEqual(len(re.findall(r"<h1\b", self.page)), 1)
        for tag in re.findall(r"<img\b[^>]*>", self.page):
            self.assertRegex(tag, r'\balt="[^"]{12,}"', tag)

    def test_no_script_but_the_menus_and_the_structured_data(self):
        scripts = re.findall(r"<script\b([^>]*)>", self.page)
        self.assertEqual(sorted(s.strip() for s in scripts), ['type="application/ld+json"', 'type="module"'])
        for page in (self.page, self.site("/blog/").content.decode()):
            self.assertNotIn("write/app.js", page)
            self.assertNotIn("write/tools.js", page)
            self.assertNotIn("/write/", page)

    def test_the_editor_module_is_named_by_the_editor_page_only(self):
        hits = sorted(
            str(path.relative_to(settings.BASE_DIR))
            for path in Path(settings.BASE_DIR).glob("*/templates/**/*.html")
            if "{% static 'write/app.js' %}" in path.read_text()
        )
        self.assertEqual(hits, ["blog/templates/blog/write/editor.html"])


class TheListTests(BlogSetUp):
    def test_newest_first_twelve_to_a_page(self):
        posts = [self.published(slug=f"post-{n:02d}") for n in range(13)]
        first = self.site("/blog/").content.decode()
        self.assertIn("/blog/post-12/", first)
        self.assertNotIn('href="/blog/post-00/"', first)
        self.assertIn('href="/blog/page/2/"', first)
        second = self.site("/blog/page/2/")
        self.assertEqual(second.status_code, 200)
        self.assertContains(second, 'href="/blog/post-00/"')
        self.assertContains(second, '<link rel="canonical" href="https://www.classnode.testserver/blog/page/2/">')
        self.assertEqual(self.site("/blog/page/1/").status_code, 404)
        self.assertEqual(self.site("/blog/page/3/").status_code, 404)
        self.assertEqual(len(posts), 13)

    def test_the_blog_is_linked_from_the_homepages_nav_and_footer(self):
        home = self.site("/").content.decode()
        nav = home.split('<nav class="site-nav"', 1)[1].split("</nav>", 1)[0]
        menu = home.split('id="site-menu"', 1)[1].split("</div>", 1)[0]
        footer = home.split('<footer class="site-foot', 1)[1]
        for part in (nav, menu, footer):
            self.assertIn('href="/blog/"', part)


class ScriptsAreStrippedTests(BlogSetUp):
    def test_a_script_tag_in_markdown_never_reaches_the_page(self):
        post = workflow.new_post(self.writer)
        from .fixtures import complete

        body = (
            "Before.\n\n<script>alert('blog-xss')</script>\n\n"
            '<iframe src="https://example.com/frame"></iframe>\n\n'
            '<img src="x" onerror="alert(\'blog-onerror\')">\n\n'
            '<a href="javascript:alert(\'blog-js\')" onclick="alert(1)">a link</a>\n\n'
            "After."
        )
        post = complete(post, self.writer, slug="with-a-script", body=body)
        workflow.publish(self.editor, workflow.submit(self.writer, post))
        page = self.site("/blog/with-a-script/").content.decode()
        article = page.split('<div class="prose">', 1)[1].split("</article>", 1)[0]
        self.assertIn("Before.", article)
        self.assertIn("After.", article)
        for gone in ("<script", "blog-xss", "<iframe", "example.com/frame", "onerror", "blog-onerror",
                     "javascript:", "onclick", 'src="x"'):
            with self.subTest(gone=gone):
                self.assertNotIn(gone, article)

    def test_the_preview_is_sanitised_the_same_way(self):
        post = self.draft(slug="preview-me")
        response = self.post(
            f"/write/posts/{post.pk}/preview/", {"body": "<script>alert(1)</script>Hi <b onclick=x>there</b>"},
            user=self.writer,
        )
        self.assertEqual(response.status_code, 200)
        html = response.json()["html"]
        self.assertNotIn("<script", html)
        self.assertNotIn("onclick", html)
        self.assertIn("Hi", html)


SPOT_CHECK = (
    "## 6. Before\n\nIntro with `inline` code.\n\n"
    "## 7. Spot-check\n\nCheck that `100` is right.\n\n---\n\n"
    "> A quote with **bold** and [a link](https://example.com) →\n\n"
    "1. One\n2. Two with `code`\n\n- bullet **a**\n- bullet *b*\n\n"
    "### The end\n\nDone.\n\n<script>alert('blog-xss')</script>"
)
ELEMENTS = ("<code>100</code>", "<hr>", "<blockquote>", "<ol>", "<ul>", "<li>", "<h2>7. Spot-check</h2>",
            "<h3>The end</h3>", "<strong>bold</strong>", "<em>b</em>", 'href="https://example.com"')


class RenderedBodyIsNotEscapedTests(BlogSetUp):
    def setUp(self):
        from .fixtures import complete

        post = complete(workflow.new_post(self.writer), self.writer, slug="spot-check", body=SPOT_CHECK)
        self.post_ = workflow.publish(self.editor, workflow.submit(self.writer, post))

    def assert_drawn(self, page):
        article = page.split('<div class="prose">', 1)[1].split("</article>", 1)[0]
        self.assertNotIn("&lt;", article)
        self.assertNotIn("blog-xss", article)
        self.assertNotIn("<script", article)
        for element in ELEMENTS:
            with self.subTest(element=element):
                self.assertIn(element, article)

    def test_the_public_page_draws_every_element(self):
        self.assert_drawn(self.site("/blog/spot-check/").content.decode())

    def test_the_portal_view_page_draws_the_same_elements(self):
        response = self.get(f"/write/posts/{self.post_.pk}/view/", user=self.writer)
        self.assertEqual(response.status_code, 200)
        self.assert_drawn(response.content.decode())


class TheStylesheetTests(BlogSetUp):
    def test_tables_scroll_inside_the_article_and_long_words_wrap(self):
        css = (STATIC / "blog" / "blog.css").read_text()
        self.assertRegex(css, r"\.prose \.post-table \{[^}]*overflow-x: auto")
        self.assertRegex(css, r"\.prose \{[^}]*overflow-wrap: anywhere")
        self.assertRegex(css, r"\.prose pre \{[^}]*overflow-x: auto")

    def test_the_site_host_is_the_one_under_test(self):
        self.assertEqual(SITE, "www.classnode.testserver")
        self.assertEqual(Status.PUBLISHED, "published")


class FreeToolLinkTests(BlogSetUp):
    """The post about class positions offers the free calculator under it (`blog.views.FREE_TOOLS`)."""

    SLUG = "calculate-class-positions-nigerian-report-card"

    BODY = "The opening paragraph.\n\n## Step one\n\nMore words."
    NOTE = "how-to-check-secondary-school-results-online-nigeria"

    def page_of_it(self):
        post = self.published(slug=self.SLUG)
        workflow.save(self.editor, post, {"body": self.BODY})
        response = self.site(f"/blog/{self.SLUG}/")
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_the_calculator_is_offered_once_between_the_opening_and_the_first_heading(self):
        page = self.page_of_it()
        self.assertEqual(page.count('class="post-tool"'), 1)
        self.assertRegex(page, r'(?s)<aside class="post-tool"[^>]*>.*?<a class="btn btn-primary" '
                               r'href="/tools/class-position-calculator/">Open the free calculator</a>')
        # And, in the same block, the template for a class that is already in Excel.
        self.assertRegex(page, r'(?s)<aside class="post-tool"[^>]*>.*?<a href="/tools/school-result-sheet-template/">'
                               r'free result sheet template</a>\.</p>\s*</aside>')
        order = [page.index(part) for part in (
            "The opening paragraph.", 'class="post-tool"', "To calculate class position, add each student",
            "<h2>Step one</h2>")]
        self.assertEqual(order, sorted(order))
        self.assertEqual(page.count("<h1"), 1)
        self.assertIn(f'<link rel="canonical" href="https://{SITE}/blog/{self.SLUG}/">', page)
        (data,) = re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
        self.assertIn("Article", [node["@type"] for node in json.loads(data)["@graph"]])

    def test_the_opening_is_cut_at_the_first_paragraph_or_the_first_heading(self):
        self.assertEqual(split_after_opening("<p>a</p><p>b</p><h2>c</h2>"), ("<p>a</p>", "<p>b</p><h2>c</h2>"))
        self.assertEqual(split_after_opening("<h2>c</h2><p>a</p>"), ("", "<h2>c</h2><p>a</p>"))
        self.assertEqual(split_after_opening("<ul><li>a</li></ul>"), ("<ul><li>a</li></ul>", ""))

    def test_the_migration_sets_the_search_title_once_and_moves_the_date_once(self):
        migration = import_module("blog.migrations.0003_class_position_post_search_title")
        post = self.published(slug=self.SLUG)
        # Published in January too: the page and the sitemap show the later of the two dates, so
        # a post published on the real today would hide `later` from 24 December 2026 on.
        long_ago = datetime(2026, 1, 1, tzinfo=dt_timezone.utc)
        Post.objects.filter(pk=post.pk).update(
            updated_at=long_ago, published_at=long_ago, first_published_at=long_ago
        )
        later = datetime(2026, 12, 23, 9, tzinfo=dt_timezone.utc)
        with mock.patch("django.utils.timezone.now", return_value=later):
            migration.retitle(apps, None)
        with mock.patch("django.utils.timezone.now", return_value=later.replace(day=28)):
            migration.retitle(apps, None)
        found = self.reload(post)
        self.assertEqual((found.title, found.slug, found.html), (post.title, post.slug, post.html))
        self.assertEqual(found.updated_at, later)
        page = self.site(f"/blog/{self.SLUG}/").content.decode()
        title = "How to Calculate Class Position in Nigeria (Free Calculator)"
        self.assertIn(f"<title>{title}</title>", page)
        self.assertIn(f'<meta property="og:title" content="{title}">', page)
        self.assertIn('<meta name="description" content="Work out totals, averages and class positions', page)
        self.assertIn('"dateModified":"2026-12-23', page.replace('": "', '":"'))
        self.assertIn((f"https://{SITE}/blog/{self.SLUG}/", "2026-12-23"), sitemap_entries())

    def test_the_result_checker_links_to_the_post_only_while_it_is_live(self):
        link = f'<a href="/blog/{self.NOTE}/">How to check school results online</a>'
        page = self.site("/school-result-checker/").content.decode()
        self.assertIn("Checking your own or your child&#x27;s result?", page)
        self.assertIn("only your school can.", page)
        self.assertNotIn(self.NOTE, page)
        self.published(slug=self.NOTE)
        page = self.site("/school-result-checker/").content.decode()
        self.assertEqual(page.count(link), 1)
        self.assertEqual(page.count("<h1"), 1)
        self.assertIn(f'<link rel="canonical" href="https://{SITE}/school-result-checker/">', page)
        self.assertNotIn('id="note-title"', self.site("/pricing/").content.decode())

    def test_every_other_post_has_no_such_link(self):
        self.published(slug="some-other-post")
        page = self.site("/blog/some-other-post/").content.decode()
        self.assertNotIn("post-tool", page.split("<footer", 1)[0].split("<main", 1)[1])
        self.assertNotIn("/tools/class-position-calculator/", page.split('<main id="main">', 1)[1].split("</main>", 1)[0])

    def test_a_draft_of_it_is_still_a_404(self):
        self.draft(slug=self.SLUG)
        self.assertEqual(self.site(f"/blog/{self.SLUG}/").status_code, 404)
