from django.core.management.base import BaseCommand

from practice.demo import seed


class Command(BaseCommand):
    help = "Add the CBT practice's demo questions, each marked DEMO and saved as a draft, so never served."

    def handle(self, *args, **options):
        added = seed()
        self.stdout.write(f"Added {added} demo practice question(s) as drafts.")
