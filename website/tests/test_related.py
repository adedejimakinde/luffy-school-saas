"""Internal links: a post links to the page it is about, and a page links to its posts."""

import re

from django.urls import reverse

from blog import workflow
from blog.tests.fixtures import BlogSetUp
from website import landing, related
from website.tests.test_homepage import SITE


def about(test, slug, *, title, tags=(), summary="A short summary of the post.", body="Some words."):
    """A published post with these words, and nothing else to say what it is about."""
    post = test.in_review(slug=slug)
    post.title, post.summary, post.body, post.tags = title, summary, body, list(tags)
    post.seo_title, post.seo_description = title[:59], summary[:150]
    post.save()
    return workflow.publish(test.editor, post)


class APostLinksToTheLandingPageItIsAboutTests(BlogSetUp):
    CASES = [
        ("Printing a whole class of report cards in one go", ("Results",), "site-result-computation"),
        ("Setting a CBT test your students can sit on a phone", ("CBT",), "site-cbt"),
        ("Collecting school fees without chasing parents", ("Fees",), "site-fees"),
        ("What a school website needs on its first page", ("Website",), "site-school-website"),
        ("Why Lagos schools start the term early", ("Lagos",), "site-lagos"),
        ("Excel or software for your broadsheet", ("Excel",), "site-excel-vs-software"),
    ]

    def test_each_post_links_to_the_page_it_is_most_about(self):
        for title, tags, name in self.CASES:
            with self.subTest(title=title):
                slug = re.sub(r"[^a-z]+", "-", title.lower())[:60].strip("-")
                about(self, slug, title=title, tags=tags)
                page = self.site(f"/blog/{slug}/").content.decode()
                block = page.split('id="related-title"', 1)[1].split("</section>", 1)[0]
                self.assertIn(f'<a href="{reverse(name, urlconf="urls_site")}">', block)

    def test_a_post_about_nothing_in_particular_links_to_the_homepage(self):
        about(self, "a-quiet-post", title="A note from the team", tags=(), body="Hello.")
        block = self.site("/blog/a-quiet-post/").content.decode().split('id="related-title"', 1)[1].split("</section>", 1)[0]
        self.assertIn('<a href="/">', block)

    def test_every_post_has_the_link_and_it_answers(self):
        for slug in ("one-post", "two-post"):
            self.published(slug=slug)
            page = self.site(f"/blog/{slug}/").content.decode()
            (href,) = re.findall(r'id="related-title">.*?<a href="([^"]+)"', page, re.S)
            self.assertEqual(self.site(href).status_code, 200)

    def test_the_best_match_wins_and_a_tie_goes_to_the_page_listed_first(self):
        post = about(self, "tie", title="Results and fees", tags=())
        found = related.scores(post)
        self.assertEqual(found["site-result-computation"], found["site-fees"])
        self.assertEqual(related.landing_for(post)["href"], "/result-computation-software/")


class ALandingPageLinksToItsPostsTests(BlogSetUp):
    def setUp(self):
        about(self, "report-cards-fast", title="Report cards for a whole class, fast", tags=("Results",))
        about(self, "chasing-fees", title="Fees: who still owes, and how to ask", tags=("Fees",))
        about(self, "cbt-in-class", title="Running a CBT test in class", tags=("CBT",))

    def posts_on(self, path):
        page = self.site(path).content.decode()
        if 'id="posts-title"' not in page:
            return []
        block = page.split('id="posts-title"', 1)[1].split("</section>", 1)[0]
        return re.findall(r'<a href="(/blog/[^"]+)"', block)

    def test_each_page_lists_the_posts_that_are_about_it_and_not_the_others(self):
        self.assertEqual(self.posts_on("/result-computation-software/"), ["/blog/report-cards-fast/"])
        self.assertEqual(self.posts_on("/school-fees-management-software/"), ["/blog/chasing-fees/"])
        self.assertEqual(self.posts_on("/cbt-software-for-schools/"), ["/blog/cbt-in-class/"])

    def test_a_page_with_no_post_about_it_draws_no_empty_block(self):
        self.assertEqual(self.posts_on("/school-management-software-lagos/"), [])
        self.assertNotIn("From the blog", self.site("/school-management-software-lagos/").content.decode())

    def test_at_most_three_best_first_and_never_a_draft(self):
        for number in range(4):
            about(self, f"more-results-{number}", title=f"Results and report cards, part {number}", tags=("Results",))
        self.draft(slug="a-draft-about-results")
        found = self.posts_on("/result-computation-software/")
        self.assertEqual(len(found), 3)
        self.assertNotIn("/blog/a-draft-about-results/", found)

    def test_every_link_answers(self):
        for path in ("/result-computation-software/", "/school-fees-management-software/", "/cbt-software-for-schools/"):
            for href in self.posts_on(path):
                with self.subTest(href=href):
                    self.assertEqual(self.site(href).status_code, 200)


class TheStemsNameRealPagesTests(BlogSetUp):
    def test_every_page_in_the_table_is_a_solution_page(self):
        names = {name for name, _, _ in landing.SOLUTIONS}
        self.assertLessEqual(set(related.STEMS), names)
        self.assertEqual(related.HOME[0], "site-home")
        self.assertEqual(SITE, "www.classnode.testserver")
