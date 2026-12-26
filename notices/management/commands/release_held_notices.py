"""Queue every school's held notices and share emails whose time has come, and any pay
change alert the queue never took. Run by the server's cron.

`deploy/cron/classnode` runs this at 07:00 Lagos time and every quarter hour
through the day after, so a missed run is caught up. Safe to run as often as
anyone likes: every send is claimed before it goes (`notices.tasks`,
`fileshare.emails`, `payroll.alerts`).
"""

from django.core.management.base import BaseCommand

from fileshare.tasks import release_held_emails
from notices.tasks import release_held
from payroll.tasks import release_waiting_alerts


class Command(BaseCommand):
    help = "Queue the held notices whose time has come, at every school."

    def handle(self, *args, **options):
        queued = release_held()
        self.stdout.write(f"Queued {queued} held notice{'s' if queued != 1 else ''}.")
        emails = release_held_emails()
        self.stdout.write(f"Queued {emails} held share email{'s' if emails != 1 else ''}.")
        alerts = release_waiting_alerts()
        self.stdout.write(f"Queued {alerts} pay change alert{'s' if alerts != 1 else ''}.")
