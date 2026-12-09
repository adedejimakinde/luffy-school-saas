"""Keep the sign-up's background state right, from cron (`deploy/cron/classnode`).

Celery refills the pool after every claim, so this is the net under it: a
refill lost with a broker restart, a confirmed sign-up whose school was never
made, and the week-old unconfirmed sign-ups to empty. Safe to run at any time
and as often as wanted: the filler holds a lock, and making a waiting
sign-up's school checks it has none first.
"""

from django.core.management.base import BaseCommand

from signup import pool, service


class Command(BaseCommand):
    help = "Prepare waiting sign-ups, refill the pool of ready schools, empty old unconfirmed sign-ups."

    def handle(self, *args, **options):
        prepared = 0
        for signup_id in list(service.waiting().values_list("pk", flat=True)):
            from signup.tasks import tell_classnode

            if service.prepare(signup_id) is not None:
                tell_classnode(signup_id)
                prepared += 1
        made = pool.fill()
        removed = service.remove_unconfirmed()
        self.stdout.write(
            f"Prepared {prepared} waiting, made {made} ready, emptied {removed} unconfirmed. "
            f"Ready now: {pool.size()}."
        )
