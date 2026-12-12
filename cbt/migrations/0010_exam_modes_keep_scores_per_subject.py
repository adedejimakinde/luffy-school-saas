# UTME-style and WASSCE-style modes (`docs/cbt.md`, step 6). **No data changes**: every
# test there is stays a class test (`Test.kind` already defaults to `class` and already
# carries the two exam modes, and `a_set_test_keeps_its_paper` already freezes it once a
# test leaves draft), and no row is written or rewritten.
#
# - `ExamFormat`: a school's own numbers for a mode in a subject, beside the defaults in
#   `cbt.formats`. Empty until a school keeps some.
# - `CaTransfer.section` and `subject_name`: which subject's score a send carried. Null
#   and "" on every send before this, which carried the test's one subject.
# - `ReleasedTestScore.sections`: a UTME-style sitting's score per subject, frozen with
#   the total. Added with a database default of `[]`, as `TestItem.option_images` was, so
#   Postgres fills the old rows without an UPDATE and the append-only trigger on released
#   scores is never asked.
# - `a_test_draws_from_each_bank_once`: a sitting's subjects come from different banks.
#   Every test before this has one section, so nothing it holds can break it.
#
# `cbt/tests/test_exam_modes.py` asserts this migration issues no INSERT and no UPDATE.

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("cbt", "0009_an_option_can_carry_a_picture"),
        ("gradebook", "0008_the_release_trigger_asks_the_card"),
    ]

    operations = [
        migrations.CreateModel(
            name="ExamFormat",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "kind",
                    models.CharField(
                        choices=[
                            ("utme_style", "UTME-style practice"),
                            ("wassce_style", "WASSCE-style objectives"),
                        ],
                        max_length=16,
                    ),
                ),
                ("question_count", models.PositiveSmallIntegerField()),
                ("duration", models.PositiveSmallIntegerField(blank=True, null=True)),
                ("by_id", models.PositiveBigIntegerField()),
                ("by_name", models.CharField(max_length=255)),
                ("at", models.DateTimeField(auto_now=True)),
            ],
        ),
        migrations.AddField(
            model_name="catransfer",
            name="section",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="ca_transfers",
                to="cbt.testsection",
            ),
        ),
        migrations.AddField(
            model_name="catransfer",
            name="subject_name",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="releasedtestscore",
            name="sections",
            field=models.JSONField(
                blank=True,
                db_default=models.Value([], output_field=models.JSONField()),
                default=list,
            ),
        ),
        migrations.AddConstraint(
            model_name="testsection",
            constraint=models.UniqueConstraint(
                fields=("test", "bank"), name="a_test_draws_from_each_bank_once"
            ),
        ),
        migrations.AddField(
            model_name="examformat",
            name="subject",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="exam_formats",
                to="gradebook.subject",
            ),
        ),
        migrations.AddConstraint(
            model_name="examformat",
            constraint=models.UniqueConstraint(
                fields=("kind", "subject"), name="one_exam_format_per_mode_and_subject"
            ),
        ),
        migrations.AddConstraint(
            model_name="examformat",
            constraint=models.CheckConstraint(
                condition=models.Q(("kind__in", ["utme_style", "wassce_style"])),
                name="an_exam_format_is_of_an_exam_mode",
            ),
        ),
        migrations.AddConstraint(
            model_name="examformat",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("question_count__gte", 1), ("question_count__lte", 200)
                ),
                name="an_exam_format_has_one_to_200_questions",
            ),
        ),
        migrations.AddConstraint(
            model_name="examformat",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("duration__isnull", True),
                    models.Q(("duration__gte", 1), ("duration__lte", 300)),
                    _connector="OR",
                ),
                name="an_exam_format_gives_one_to_300_minutes",
            ),
        ),
    ]
