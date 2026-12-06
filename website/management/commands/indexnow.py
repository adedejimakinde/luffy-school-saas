"""`manage.py indexnow`: tell IndexNow which public pages changed.

    manage.py indexnow                 # pages whose sitemap date is today or yesterday
    manage.py indexnow --days 7        # ... in the last 7 days
    manage.py indexnow --since 2026-12-01   # ... on or after that day (the last deploy's, from deploy.sh)
    manage.py indexnow --all           # every public page and post (only after a move, such as the domain)
    manage.py indexnow https://www.classnode.co/faq/ ...   # these addresses

`deploy/deploy.sh` runs it after a healthy deploy with `--since` the day of the
commit that was running before, so a page added or changed since the last deploy
is sent however long ago it was merged (deploys are manual), and `--days 1` when
there was no deploy before. It never fails the
deploy: a search engine that cannot be told waits for its next visit.
"""

from datetime import date, timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from website import indexnow
from website.views import sitemap_entries


class Command(BaseCommand):
    help = "Send the public pages that changed (or the ones named) to IndexNow."

    def add_arguments(self, parser):
        parser.add_argument("urls", nargs="*", help="addresses to send, instead of the changed pages")
        parser.add_argument("--days", type=int, default=1, help="pages changed in the last N days (default 1)")
        parser.add_argument("--since", type=date.fromisoformat, default=None,
                            help="pages changed on or after this day, YYYY-MM-DD (instead of --days)")
        parser.add_argument("--all", action="store_true", help="every public page and post")

    def handle(self, *args, urls, days, since, all, **options):
        if not urls:
            since = (since or timezone.localdate() - timedelta(days=days)).isoformat()
            urls = [url for url, modified in sitemap_entries() if all or modified >= since]
        urls = indexnow.public_only(urls)
        if not urls:
            self.stdout.write("IndexNow: nothing changed.")
            return
        if not indexnow.settings.INDEXNOW_ENABLED:
            self.stdout.write(f"IndexNow is off (INDEXNOW_ENABLED is not 1): {len(urls)} address(es) not sent.")
            return
        sent = indexnow.submit(urls)
        self.stdout.write(f"IndexNow: {len(urls)} address(es) {'sent' if sent else 'NOT taken'}.")
