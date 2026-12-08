"""An answer the school cannot read is refused, and the refusal is logged.

Audit part 3, finding H-03 (`docs/audit/2026-12-part3-offline-limits-backups.md`). An
answer naming no item on the paper, or an option the item does not have, used to get no
answer at all: neither acked nor refused, so the exam computer sent it on every sync and
forgot it at the submit. `cbt.sitting` now refuses it by sequence number with the reason
`unreadable`. There is no `AnswerEvent` to keep it in, because that row names a real
item, so the refusal is counted on the attempt's log as this new event kind, which the
sitting page lists by its label. Never the answer itself, as for every event.
"""


from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("cbt", "0006_a_slip_print_says_if_it_was_only_for_students_without_a_pin"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="attemptevent",
            name="an_attempt_event_is_of_a_known_kind",
        ),
        migrations.AlterField(
            model_name="attemptevent",
            name="kind",
            field=models.CharField(
                choices=[
                    ("start", "Started"),
                    ("not_me", "Said “This is not me”"),
                    ("resume", "Signed in again"),
                    ("replaced", "Another computer took over"),
                    ("disconnect", "Lost the connection"),
                    ("reconnect", "Back online"),
                    ("left_page", "Left the test's tab or window"),
                    ("submit", "Submitted"),
                    ("clock_submit", "Time ran out"),
                    ("teacher_submit", "Ended when the sitting was closed"),
                    ("late_refused", "An answer arrived too late"),
                    ("unreadable", "An answer the school could not read was refused"),
                    ("extra_time", "Given extra time"),
                    ("retake", "Allowed a retake"),
                ],
                max_length=16,
            ),
        ),
        migrations.AddConstraint(
            model_name="attemptevent",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    (
                        "kind__in",
                        [
                            "start",
                            "not_me",
                            "resume",
                            "replaced",
                            "disconnect",
                            "reconnect",
                            "left_page",
                            "submit",
                            "clock_submit",
                            "teacher_submit",
                            "late_refused",
                            "unreadable",
                            "extra_time",
                            "retake",
                        ],
                    )
                ),
                name="an_attempt_event_is_of_a_known_kind",
            ),
        ),
    ]
