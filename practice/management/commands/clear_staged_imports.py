"""Remove the practice imports left waiting a day past their last file, from cron (`deploy/cron/classnode`).

The import page removes them too, at every visit (`practice.staging.current`): this is for
the uploads nobody comes back to. Safe to run at any time and as often as wanted.
"""

from django.core.management.base import BaseCommand

from practice.staging import clear_expired


class Command(BaseCommand):
    help = "Remove the practice question uploads left waiting a day without being imported."

    def handle(self, *args, **options):
        removed = clear_expired()
        self.stdout.write(f"Removed {removed} waiting practice import(s).")
