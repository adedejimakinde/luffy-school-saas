"""IndexNow: tell Bing and the other IndexNow search engines when a public page changes.

A search engine otherwise learns of a new or changed page on its next visit,
which can be days away. IndexNow lets the site say so at once: one POST of the
changed addresses and the site's key to `settings.INDEXNOW_ENDPOINT`, which
shares it with every engine that takes part. The key is public by design: the
engines read it back from `https://www.classnode.co/<key>.txt` (`key_file`, routed in
`urls_site.py`) to check the site's owner sent it.

**What is sent, and when.**

- A blog post: when it is published, saved while published, given a new cover, or
  unpublished (so the engines see it gone), together with `/blog/`, whose list
  changed with it (`blog.workflow`). After the transaction commits, queued
  (`website.tasks`), and a failure is logged and never fails the writer's save.
- The other public pages: `manage.py indexnow`, which `deploy/deploy.sh` runs after a
  healthy deploy for the pages whose sitemap date (`website.views.LASTMOD`) is
  recent, and which anyone can run for a page by name.

**Only the public site's addresses are ever sent.** `public_only` drops anything
that is not on `settings.SITE_HOST` over https and anything under a private path
(`website.crawlers.PRIVATE_PATHS`), so a school's portal or a sign-in page cannot
reach an engine by this door either, whatever calls it.

Off unless `settings.INDEXNOW_ENABLED`, so development, the demo and the test
suite never call out. Standard library only, as `messaging.termii` does, and the
tests mock `urllib.request.urlopen`.
"""

import json
import logging
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from django.conf import settings
from django.db import transaction
from django.http import HttpResponse
from django.urls import reverse
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_http_methods

from .crawlers import PRIVATE_PATHS, site_url

logger = logging.getLogger(__name__)

#: IndexNow takes at most 10,000 addresses in one request.
MAX_URLS = 10_000

#: A reply is waited for this long. The caller is a worker, never a request.
TIMEOUT_SECONDS = 10


def key():
    return settings.INDEXNOW_KEY


def key_path():
    return f"/{key()}.txt"


def key_location():
    """Where the engines read the key back: the public site's `/<key>.txt`."""
    return site_url() + key_path()


@require_http_methods(["GET", "HEAD"])
@cache_control(public=True, max_age=86400)
def key_file(request):
    """The key, as plain text and nothing else: what IndexNow's check reads."""
    return HttpResponse(key(), content_type="text/plain; charset=utf-8")


def public_only(urls):
    """`urls` that are pages of the public site, once each and in order; anything else is dropped."""
    site = urlsplit(site_url())
    kept, seen = [], set()
    for url in urls:
        parts = urlsplit(url)
        if (parts.scheme, parts.netloc) != (site.scheme, site.netloc):
            continue
        if any(parts.path.startswith(prefix) for prefix in PRIVATE_PATHS):
            continue
        if url not in seen:
            seen.add(url)
            kept.append(url)
    return kept[:MAX_URLS]


def submit(urls):
    """Send `urls` to IndexNow. `True` if it took them; `False` (and logged) if not, or if there is nothing to send.

    Never raises: a search engine that cannot be told is the engine's loss.
    """
    urls = public_only(urls)
    if not urls or not settings.INDEXNOW_ENABLED:
        return False
    body = json.dumps({
        "host": urlsplit(site_url()).netloc,
        "key": key(),
        "keyLocation": key_location(),
        "urlList": urls,
    }).encode()
    request = urllib.request.Request(
        settings.INDEXNOW_ENDPOINT,
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as reply:  # noqa: S310, fixed https endpoint
            ok = 200 <= reply.status < 300
    except (urllib.error.URLError, OSError, ValueError):
        logger.exception("IndexNow did not take %s address(es)", len(urls))
        return False
    if not ok:
        logger.warning("IndexNow refused %s address(es)", len(urls))
    return ok


def notify(urls):
    """After the current transaction commits, queue `urls` for IndexNow. Never raises."""
    urls = public_only(urls)
    if not urls or not settings.INDEXNOW_ENABLED:
        return
    transaction.on_commit(lambda: _queue(urls))


def _queue(urls):
    from .tasks import ping_indexnow

    try:
        ping_indexnow.apply_async(args=[urls], retry=False)
    except Exception:  # noqa: BLE001, a broker that is down must not fail a publish
        logger.exception("Could not queue IndexNow for %s address(es)", len(urls))


def page_address(name, *args):
    """The public address of the route `name` on the site, with `args`."""
    return site_url() + reverse(name, args=list(args), urlconf=settings.SITE_URLCONF)


def post_changed(post):
    """Tell IndexNow a blog post was published, changed or unpublished, and that `/blog/` moved with it."""
    notify([page_address("blog-post", post.slug), page_address("site-blog")])


__all__ = ["key", "key_file", "key_location", "key_path", "notify", "page_address", "post_changed",
           "public_only", "submit"]
