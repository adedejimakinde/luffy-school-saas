"""`manage.py indexnow`: tell IndexNow which public pages changed.

    manage.py indexnow                 # pages whose sitemap date is today or yesterday
    manage.py indexnow --days 7        # ... in the last 7 days
    manage.py indexnow --all           # every public page and post (only after a move, such as the domain)
    manage.py indexnow https://www.classnode.co/faq/ ...   # these addresses

`deploy/deploy.sh` runs the first after a healthy deploy. It never fails the
deploy: a search engine that cannot be told waits for its next visit.
"""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from website import indexnow
from website.views import sitemap_entries


class Command(BaseCommand):
    help = "Send the public pages that changed (or the ones named) to IndexNow."

    def add_arguments(self, parser):
        parser.add_argument("urls", nargs="*", help="addresses to send, instead of the changed pages")
        parser.add_argument("--days", type=int, default=1, help="pages changed in the last N days (default 1)")
        parser.add_argument("--all", action="store_true", help="every public page and post")

    def handle(self, *args, urls, days, all, **options):
        if not urls:
            since = (timezone.localdate() - timedelta(days=days)).isoformat()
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
