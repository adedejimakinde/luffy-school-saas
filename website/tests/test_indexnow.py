"""IndexNow: the key file, what is sent, and when (`website.indexnow`). Nothing here reaches the network."""

import io
import json
import re
from datetime import datetime, timezone as dt_timezone
from pathlib import Path
from unittest import mock
import urllib.error

from django.conf import settings
from django.core.management import call_command
from django.test import SimpleTestCase, override_settings

from blog import workflow
from blog.tests.fixtures import BlogSetUp
from website import indexnow
from website.tests.test_homepage import PORTAL, SITE
from website.views import LASTMOD

URLOPEN = "website.indexnow.urllib.request.urlopen"
QUEUE = "website.tasks.ping_indexnow.apply_async"


def reply(status=200):
    answer = mock.MagicMock()
    answer.status = status
    answer.__enter__.return_value = answer
    return answer


class TheKeyFileTests(BlogSetUp):
    def test_the_key_is_a_valid_indexnow_key(self):
        self.assertRegex(settings.INDEXNOW_KEY, r"^[A-Za-z0-9-]{8,128}$")

    def test_it_is_served_at_slash_key_dot_txt_as_the_key_and_nothing_else(self):
        response = self.site(f"/{settings.INDEXNOW_KEY}.txt")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/plain; charset=utf-8")
        self.assertEqual(response.content.decode(), settings.INDEXNOW_KEY)
        self.assertFalse(response.has_header("X-Robots-Tag"))
        self.assertEqual(self.client.head(f"/{settings.INDEXNOW_KEY}.txt", HTTP_HOST=SITE).status_code, 200)
        self.assertEqual(self.client.post(f"/{settings.INDEXNOW_KEY}.txt", HTTP_HOST=SITE).status_code, 405)

    def test_it_is_the_public_sites_alone_and_not_a_page_in_the_sitemap(self):
        self.assertNotEqual(self.client.get(f"/{settings.INDEXNOW_KEY}.txt", HTTP_HOST=PORTAL).status_code, 200)
        self.assertNotIn(settings.INDEXNOW_KEY, self.site("/sitemap.xml").content.decode())

    def test_another_name_ending_in_txt_is_a_404(self):
        self.assertEqual(self.site("/not-the-key.txt").status_code, 404)

    def test_the_location_is_on_www(self):
        self.assertEqual(indexnow.key_location(), f"https://{SITE}/{settings.INDEXNOW_KEY}.txt")


class OnlyPublicAddressesAreEverSentTests(BlogSetUp):
    def test_anything_that_is_not_a_page_of_the_public_site_is_dropped(self):
        sent = indexnow.public_only([
            f"https://{SITE}/pricing/",
            f"https://{SITE}/pricing/",
            f"http://{SITE}/faq/",
            "https://classnode.testserver/",
            f"https://{PORTAL}/sign-in/",
            "https://sunrise.classnode.testserver/",
            f"https://{SITE}/sit/",
            f"https://{SITE}/check/",
            f"https://{SITE}/write/",
            f"https://{SITE}/blog/a-post/",
        ])
        self.assertEqual(sent, [f"https://{SITE}/pricing/", f"https://{SITE}/blog/a-post/"])


@override_settings(INDEXNOW_ENABLED=True)
class SubmitTests(BlogSetUp):
    def test_one_post_of_the_key_and_the_addresses_to_the_endpoint(self):
        with mock.patch(URLOPEN, return_value=reply()) as urlopen:
            ok = indexnow.submit([f"https://{SITE}/blog/a-post/", f"https://{SITE}/blog/"])
        self.assertTrue(ok)
        (request,), kwargs = urlopen.call_args
        self.assertEqual(request.full_url, settings.INDEXNOW_ENDPOINT)
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Content-type"), "application/json; charset=utf-8")
        self.assertEqual(json.loads(request.data), {
            "host": SITE,
            "key": settings.INDEXNOW_KEY,
            "keyLocation": f"https://{SITE}/{settings.INDEXNOW_KEY}.txt",
            "urlList": [f"https://{SITE}/blog/a-post/", f"https://{SITE}/blog/"],
        })
        self.assertLessEqual(kwargs["timeout"], 10)

    def test_the_endpoint_is_https(self):
        self.assertTrue(settings.INDEXNOW_ENDPOINT.startswith("https://"))

    def test_nothing_is_sent_for_nothing_or_for_private_addresses(self):
        with mock.patch(URLOPEN) as urlopen:
            self.assertFalse(indexnow.submit([]))
            self.assertFalse(indexnow.submit([f"https://{PORTAL}/sign-in/", f"https://{SITE}/sit/"]))
        urlopen.assert_not_called()

    def test_a_refusal_or_a_dead_network_is_false_and_never_raises(self):
        for failure in (urllib.error.URLError("down"), OSError("reset"), TimeoutError()):
            with self.subTest(failure=failure), mock.patch(URLOPEN, side_effect=failure), \
                    self.assertLogs("website.indexnow", "ERROR"):
                self.assertFalse(indexnow.submit([f"https://{SITE}/faq/"]))
        with mock.patch(URLOPEN, return_value=reply(429)), self.assertLogs("website.indexnow", "WARNING"):
            self.assertFalse(indexnow.submit([f"https://{SITE}/faq/"]))

    @override_settings(INDEXNOW_ENABLED=False)
    def test_off_it_calls_nothing(self):
        with mock.patch(URLOPEN) as urlopen:
            self.assertFalse(indexnow.submit([f"https://{SITE}/faq/"]))
        urlopen.assert_not_called()


class AnnouncingAPostTests(BlogSetUp):
    """A post published, saved while published, given a cover or unpublished is announced, once it commits."""

    def announced(self, action, enabled=True):
        with override_settings(INDEXNOW_ENABLED=enabled), mock.patch(QUEUE) as queue, \
                self.captureOnCommitCallbacks(execute=True):
            action()
        return [call.kwargs["args"][0] for call in queue.call_args_list]

    def test_publishing_announces_the_post_and_the_blog_index(self):
        post = self.in_review(slug="fresh")
        (urls,) = self.announced(lambda: workflow.publish(self.editor, post))
        self.assertEqual(urls, [f"https://{SITE}/blog/fresh/", f"https://{SITE}/blog/"])

    def test_saving_a_published_post_announces_it_again(self):
        post = self.published(slug="edited")
        (urls,) = self.announced(lambda: workflow.save(self.editor, post, {"summary": "A better summary."}))
        self.assertEqual(urls[0], f"https://{SITE}/blog/edited/")

    def test_a_new_cover_on_a_published_post_announces_it(self):
        from blog import images
        from blog.tests.fixtures import picture

        post = self.published(slug="recovered")
        cover = images.store(post, picture(), cover=True, by=self.editor)
        (urls,) = self.announced(lambda: workflow.set_cover(self.editor, post, cover))
        self.assertEqual(urls[0], f"https://{SITE}/blog/recovered/")

    def test_unpublishing_announces_it_so_the_engines_see_it_gone(self):
        post = self.published(slug="taken-down")
        (urls,) = self.announced(lambda: workflow.unpublish(self.editor, post))
        self.assertEqual(urls, [f"https://{SITE}/blog/taken-down/", f"https://{SITE}/blog/"])

    def test_a_draft_or_a_post_in_review_is_never_announced(self):
        draft = self.draft(slug="private-draft")
        self.assertEqual(self.announced(lambda: workflow.save(self.writer, draft, {"summary": "Still a draft."})), [])
        self.assertEqual(self.announced(lambda: workflow.submit(self.writer, self.reload(draft))), [])

    def test_off_nothing_is_queued(self):
        post = self.in_review(slug="quiet")
        self.assertEqual(self.announced(lambda: workflow.publish(self.editor, post), enabled=False), [])

    def test_nothing_is_queued_until_the_transaction_commits(self):
        post = self.in_review(slug="not-yet-committed")
        with override_settings(INDEXNOW_ENABLED=True), mock.patch(QUEUE) as queue:
            workflow.publish(self.editor, post)
            queue.assert_not_called()

    def test_a_broker_that_is_down_never_fails_the_publish(self):
        post = self.in_review(slug="broker-down")
        with self.assertLogs("website.indexnow", "ERROR"), override_settings(INDEXNOW_ENABLED=True), \
                mock.patch(QUEUE, side_effect=OSError("no broker")), self.captureOnCommitCallbacks(execute=True):
            published = workflow.publish(self.editor, post)
        self.assertEqual(published.status, "published")

    def test_the_task_sends_what_it_is_given(self):
        from website.tasks import ping_indexnow

        with override_settings(INDEXNOW_ENABLED=True), mock.patch(URLOPEN, return_value=reply()) as urlopen:
            self.assertTrue(ping_indexnow([f"https://{SITE}/faq/"]))
        urlopen.assert_called_once()


@override_settings(INDEXNOW_ENABLED=True)
class TheCommandTests(BlogSetUp):
    def run_command(self, *args, today=datetime(2026, 11, 30, 12, 0, tzinfo=dt_timezone.utc)):
        out = io.StringIO()
        with mock.patch("django.utils.timezone.now", return_value=today), \
                mock.patch(URLOPEN, return_value=reply()) as urlopen:
            call_command("indexnow", *args, stdout=out)
        sent = [json.loads(call.args[0].data)["urlList"] for call in urlopen.call_args_list]
        return sent, out.getvalue()

    def test_by_default_it_sends_the_pages_changed_today_or_yesterday(self):
        sent, said = self.run_command()
        (urls,) = sent
        self.assertIn(f"https://{SITE}/facts/", urls)
        self.assertIn("sent", said)
        with mock.patch.dict("website.views.LASTMOD", {"site-faq": "2026-01-01"}):
            sent, _ = self.run_command()
        self.assertNotIn(f"https://{SITE}/faq/", sent[0])

    def test_since_sends_every_page_changed_on_or_after_that_day(self):
        with mock.patch.dict("website.views.LASTMOD", {"site-faq": "2026-11-20", "site-about": "2026-11-19"}):
            sent, _ = self.run_command("--since", "2026-11-20")
        self.assertIn(f"https://{SITE}/faq/", sent[0])
        self.assertNotIn(f"https://{SITE}/about/", sent[0])
        self.assertIn(f"https://{SITE}/ibadan/", sent[0])

    def test_all_sends_every_public_page_and_post(self):
        self.published(slug="a-live-post")
        sent, _ = self.run_command("--all")
        self.assertIn(f"https://{SITE}/blog/a-live-post/", sent[0])
        self.assertIn(f"https://{SITE}/pricing/", sent[0])
        self.assertIn(f"https://{SITE}/privacy/", sent[0])
        self.assertIn(f"https://{SITE}/terms/", sent[0])

    def test_named_addresses_are_sent_and_private_ones_are_not(self):
        sent, _ = self.run_command(f"https://{SITE}/faq/", f"https://{PORTAL}/sign-in/")
        self.assertEqual(sent, [[f"https://{SITE}/faq/"]])

    @override_settings(INDEXNOW_ENABLED=False)
    def test_off_it_says_so_and_sends_nothing(self):
        sent, said = self.run_command("--all")
        self.assertEqual(sent, [])
        self.assertIn("IndexNow is off", said)

    def test_nothing_changed_is_said_and_nothing_is_sent(self):
        with mock.patch.dict("website.views.LASTMOD", {name: "2020-01-01" for name in LASTMOD}):
            sent, said = self.run_command()
        self.assertEqual(sent, [])
        self.assertIn("nothing changed", said)


class TheSettingsAndTheDeployTests(SimpleTestCase):
    ROOT = Path(settings.BASE_DIR)

    def test_it_is_on_only_where_production_turns_it_on(self):
        self.assertIn("INDEXNOW_ENABLED=1", (self.ROOT / "deploy/production.env").read_text())
        self.assertFalse(settings.INDEXNOW_ENABLED, "the test suite never calls out")

    def test_the_deploy_tells_indexnow_after_it_is_healthy_and_never_fails_on_it(self):
        script = (self.ROOT / "deploy/deploy.sh").read_text()
        self.assertLess(script.index('echo "DEPLOYED $SHA"'), script.index("manage.py indexnow"))
        self.assertRegex(script, r'if ! docker compose exec -T web python manage.py indexnow "\$\{INDEXNOW_SINCE\[@\]\}"; then')
        # Since the day of the commit that ran before, or today and yesterday when there was none.
        self.assertIn('git -C .. log -1 --format=%cs "$PREVIOUS"', script)
        self.assertIn("INDEXNOW_SINCE=(--days 1)", script)
        self.assertNotRegex(re.sub(r"if ! docker compose exec[^\n]*\n[^\n]*\nfi", "", script),
                            r"(?m)^docker compose exec -T web python manage.py indexnow")
