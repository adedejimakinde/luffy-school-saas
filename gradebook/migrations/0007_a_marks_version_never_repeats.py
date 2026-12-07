"""A mark's version never repeats for one cell, and a refused write is written down.

Audit finding H-01 (`docs/audit/2026-12-part3-offline-limits-backups.md`).

## What was wrong

A clear deleted the `Score` row and the next mark entered was a new row at
`version = 1`. The version is the only thing that tells "the mark you were shown"
from "a mark entered since", so reusing it let two stale writes land with a 200:

- a phone shown 10 at version 1 queued 17 offline; meanwhile somebody cleared the 10
  and entered 12, at version 1 again; the queued 17 matched and replaced the 12;
- a phone cleared the 10 and lost the answer; somebody entered 18, at version 1;
  the outbox sent the clear again and the 18 was deleted.

## What this does, in the database

`gradebook_a_marks_version_never_repeats`, BEFORE INSERT, UPDATE or DELETE on
`gradebook_score`:

- **DELETE** writes the cell's `gradebook_clearedmark` row, or moves it forward:
  `version` becomes the deleted row's version plus one (the clear is a version too),
  and `value` the mark taken back. The `Score` row still goes, so "not marked yet" is
  still the absence of a row and nothing that reads marks changes.
- **INSERT** starts the new row above the cell's cleared version, whatever version the
  writer asked for. Raising it rather than refusing the insert is deliberate: every
  writer, the service included, inserts with the column's default of 1, and the
  database is the one place that knows the floor without a second read racing a clear.
- **UPDATE** refuses a version that goes backwards, and moves the version on by one
  when the value changes and the writer did not move it (a shell `UPDATE ... SET
  value = 3`), so a phone holding the old version is refused afterwards rather than
  matching a mark it never saw.

Named so that it sorts before `gradebook_scores_stop_at_release`: Postgres fires BEFORE
triggers on one table in name order. Nothing depends on that order, because a delete
the release trigger refuses rolls back the cleared-mark row this one wrote, but it is
the order the two are easiest to read in.

`gradebook_score_conflicts_are_append_only` refuses UPDATE and DELETE on
`gradebook_scoreconflict`, as `0005` does for the subject-teacher log: it records a
refusal, and a record of what happened that can be edited is not one.
"""

import django.db.models.deletion
from django.db import migrations, models


VERSIONS = """
CREATE OR REPLACE FUNCTION gradebook_a_marks_version_never_repeats() RETURNS trigger AS $$
DECLARE
    cleared_at_version integer;
BEGIN
    IF TG_OP = 'DELETE' THEN
        INSERT INTO gradebook_clearedmark
            (assessment_id, student_membership_id, version, value, cleared_at)
        VALUES
            (OLD.assessment_id, OLD.student_membership_id, OLD.version + 1, OLD.value, now())
        ON CONFLICT (assessment_id, student_membership_id) DO UPDATE
            SET version = GREATEST(gradebook_clearedmark.version, EXCLUDED.version),
                value = EXCLUDED.value,
                cleared_at = EXCLUDED.cleared_at,
                cleared_by_id = NULL;
        RETURN OLD;
    END IF;

    IF TG_OP = 'UPDATE' THEN
        IF NEW.version < OLD.version THEN
            RAISE EXCEPTION
                'a mark''s version never goes back: % would follow %',
                NEW.version, OLD.version
                USING ERRCODE = 'restrict_violation';
        END IF;
        IF NEW.value IS DISTINCT FROM OLD.value AND NEW.version = OLD.version THEN
            NEW.version := OLD.version + 1;
        END IF;
        RETURN NEW;
    END IF;

    -- INSERT. `SELECT INTO` with no matching row nulls the target, so a cell that has
    -- never been cleared keeps whatever version the writer asked for.
    SELECT c.version INTO cleared_at_version
    FROM gradebook_clearedmark c
    WHERE c.assessment_id = NEW.assessment_id
      AND c.student_membership_id = NEW.student_membership_id;

    IF cleared_at_version IS NOT NULL AND NEW.version <= cleared_at_version THEN
        NEW.version := cleared_at_version + 1;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

VERSIONS_TRIGGER = """
CREATE TRIGGER gradebook_a_marks_version_never_repeats
BEFORE INSERT OR UPDATE OR DELETE ON gradebook_score
FOR EACH ROW EXECUTE FUNCTION gradebook_a_marks_version_never_repeats();
"""

DROP_VERSIONS_TRIGGER = (
    "DROP TRIGGER IF EXISTS gradebook_a_marks_version_never_repeats ON gradebook_score;"
)
DROP_VERSIONS = "DROP FUNCTION IF EXISTS gradebook_a_marks_version_never_repeats();"

CONFLICTS = """
CREATE OR REPLACE FUNCTION gradebook_score_conflicts_are_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION
        'gradebook_scoreconflict is append-only; % is not allowed', TG_OP
        USING ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;
"""

CONFLICTS_TRIGGER = """
CREATE TRIGGER gradebook_score_conflicts_are_append_only
BEFORE UPDATE OR DELETE ON gradebook_scoreconflict
FOR EACH ROW EXECUTE FUNCTION gradebook_score_conflicts_are_append_only();
"""

DROP_CONFLICTS_TRIGGER = (
    "DROP TRIGGER IF EXISTS gradebook_score_conflicts_are_append_only "
    "ON gradebook_scoreconflict;"
)
DROP_CONFLICTS = "DROP FUNCTION IF EXISTS gradebook_score_conflicts_are_append_only();"


class Migration(migrations.Migration):

    dependencies = [
        (
            "gradebook",
            "0006_a_restricted_term_stays_restricted_and_a_new_term_carries_its_teachers",
        ),
    ]

    operations = [
        migrations.CreateModel(
            name="ScoreConflict",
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
                ("assessment_id", models.PositiveBigIntegerField(db_index=True)),
                ("assessment_name", models.CharField(max_length=64)),
                ("student_membership_id", models.PositiveBigIntegerField()),
                (
                    "kind",
                    models.CharField(
                        choices=[("edit", "Edit"), ("clear", "Clear")], max_length=5
                    ),
                ),
                ("sent_value", models.PositiveSmallIntegerField(blank=True, null=True)),
                (
                    "expected_version",
                    models.PositiveIntegerField(blank=True, null=True),
                ),
                ("kept_value", models.PositiveSmallIntegerField(blank=True, null=True)),
                ("kept_version", models.PositiveIntegerField(blank=True, null=True)),
                ("detail", models.CharField(max_length=500)),
                ("by_id", models.PositiveBigIntegerField(blank=True, null=True)),
                ("at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "ordering": ["-at", "-id"],
            },
        ),
        migrations.CreateModel(
            name="ClearedMark",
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
                ("student_membership_id", models.PositiveBigIntegerField()),
                ("version", models.PositiveIntegerField()),
                ("value", models.PositiveSmallIntegerField()),
                (
                    "cleared_by_id",
                    models.PositiveBigIntegerField(blank=True, null=True),
                ),
                ("cleared_at", models.DateTimeField()),
                (
                    "assessment",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="cleared_marks",
                        to="gradebook.assessment",
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=("assessment", "student_membership_id"),
                        name="one_cleared_mark_per_student_per_assessment",
                    )
                ],
            },
        ),
        migrations.RunSQL(sql=VERSIONS, reverse_sql=DROP_VERSIONS),
        migrations.RunSQL(sql=VERSIONS_TRIGGER, reverse_sql=DROP_VERSIONS_TRIGGER),
        migrations.RunSQL(sql=CONFLICTS, reverse_sql=DROP_CONFLICTS),
        migrations.RunSQL(sql=CONFLICTS_TRIGGER, reverse_sql=DROP_CONFLICTS_TRIGGER),
    ]
