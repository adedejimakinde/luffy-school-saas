"""Standing a database guard down for one staging statement, and only that.

Some tests need a state the guards now make unreachable through Django: a live
mark that differs from the card that already went home, to prove that a reader
uses the card. Until audit finding H-11 was fixed, those tests reached it by
moving the child to another class and editing the mark there, which was the hole
itself (`gradebook/migrations/0008_the_release_trigger_asks_the_card`). Now the
trigger refuses that, so the scene is set the way `results/tests/test_comments.py`
sets its own: the one named trigger is disabled for the one statement and enabled
again, inside the test's transaction. The refusals themselves are asserted with
the trigger on, in `gradebook/tests/test_release_guard.py`,
`test_audit3_database_guards.py` and `test_versions_never_repeat.py`.
"""

from contextlib import contextmanager

from django.db import connection


@contextmanager
def trigger_stood_down(table, trigger):
    """`ALTER TABLE table DISABLE TRIGGER trigger` around the block, then enable it."""

    def alter(action):
        with connection.cursor() as cursor:
            # Django's foreign keys are DEFERRABLE INITIALLY DEFERRED, so earlier
            # writes leave constraint-trigger events queued, and Postgres refuses
            # to ALTER a table that has any. Firing them now clears the queue.
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
            cursor.execute(f"ALTER TABLE {table} {action} TRIGGER {trigger}")

    alter("DISABLE")
    try:
        yield
    finally:
        alter("ENABLE")


def a_released_mark_changed_anyway():
    """For staging a live mark under a card that went home. See the module."""
    return trigger_stood_down("gradebook_score", "gradebook_scores_stop_at_release")


__all__ = ["a_released_mark_changed_anyway", "trigger_stood_down"]
