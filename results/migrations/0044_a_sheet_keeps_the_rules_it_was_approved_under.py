"""A class's results keep the grade bands and the tie rule they were approved under.

A school can now change both. Nothing on an approved or released result may move
when it does, so each sheet carries its own copy (`ResultSheet.grade_bands`,
`ResultSheet.tie_rule`), and the database, not the model, looks after it:

- **becoming `approved`** (or being written as `approved` or `released` in the first
  place) copies the school's bands and tie rule in, whatever the writer offered. A
  bulk `.update()`, a `psql` session and the release before this one, if a deploy is
  rolled back, all get it;
- **while it is `approved` or `released`** nothing changes the copy;
- **a send-back**, `approved` to `draft` with its transition row already written, is
  the only way it is cleared. That row is append-only (0002) and names who did it,
  when and why, so the copy cannot go without a record.

The settings row is locked `FOR SHARE` while the copy is taken, and `grades.set_scale()`
locks it `FOR UPDATE` while the bands are replaced, so an approval gets the old bands
and the old rule or the new bands and the new rule, and never a mixture.

**What is already there.** Every approved or released sheet is given its school's bands
as they are now and `follows_on`, the only rule there has ever been. No screen could
change the bands before this, so for every released class those are the bands its cards
were graded by. The frozen cards themselves are not touched.
"""

from django.db import migrations, models

#: The school's bands as a sheet keeps them, highest first.
BANDS = """
    SELECT COALESCE(
        jsonb_agg(
            jsonb_build_object('minimum', b.minimum::text, 'letter', b.letter, 'remark', b.remark)
            ORDER BY b.minimum DESC
        ),
        '[]'::jsonb
    ) FROM results_gradeband b
"""

BACKFILL = f"""
UPDATE results_resultsheet
SET grade_bands = ({BANDS}), tie_rule = 'follows_on'
WHERE state IN ('approved', 'released');
"""

# Named to run after `results_release_is_final` (0003): triggers fire in name order,
# and a released sheet asked to move should be refused by the rule about that.
FUNCTION = f"""
CREATE OR REPLACE FUNCTION results_the_rules_stay_with_the_sheet() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'INSERT' OR OLD.state NOT IN ('approved', 'released') THEN
        IF NEW.state IN ('approved', 'released') THEN
            PERFORM 1 FROM results_reportcardsettings WHERE id = 1 FOR SHARE;
            NEW.grade_bands := ({BANDS});
            NEW.tie_rule := COALESCE(
                (SELECT s.tie_rule FROM results_reportcardsettings s WHERE s.id = 1), 'follows_on'
            );
        END IF;
        RETURN NEW;
    END IF;

    IF NEW.state IN ('approved', 'released') THEN
        IF NEW.grade_bands IS DISTINCT FROM OLD.grade_bands OR NEW.tie_rule IS DISTINCT FROM OLD.tie_rule THEN
            RAISE EXCEPTION
                'the_rules_stay_with_the_sheet: result sheet % is % and keeps the grade bands '
                'and tie rule it was approved under.', OLD.id, OLD.state
                USING ERRCODE = 'restrict_violation';
        END IF;
        RETURN NEW;
    END IF;

    IF OLD.state = 'approved' AND NEW.state = 'draft' AND EXISTS (
        SELECT 1 FROM results_resultsheettransition t
        WHERE t.sheet_id = OLD.id AND t.cycle = OLD.cycle
          AND t.from_state = 'approved' AND t.to_state = 'draft'
    ) THEN
        NEW.grade_bands := NULL;
        NEW.tie_rule := '';
        RETURN NEW;
    END IF;

    RAISE EXCEPTION
        'the_rules_stay_with_the_sheet: result sheet % cannot move from % to %. Only a recorded '
        'send-back clears the grade bands and tie rule a class was approved under.',
        OLD.id, OLD.state, NEW.state
        USING ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;
"""

TRIGGER = """
CREATE TRIGGER results_the_rules_stay_with_the_sheet
BEFORE INSERT OR UPDATE ON results_resultsheet
FOR EACH ROW EXECUTE FUNCTION results_the_rules_stay_with_the_sheet();
"""

DROP = """
DROP TRIGGER IF EXISTS results_the_rules_stay_with_the_sheet ON results_resultsheet;
DROP FUNCTION IF EXISTS results_the_rules_stay_with_the_sheet();
"""

RULES = [
    ("follows_on", "Next position follows on (1st, 2nd, 2nd, 3rd)"),
    ("skipped", "Next position is skipped (1st, 2nd, 2nd, 4th)"),
]


class Migration(migrations.Migration):

    dependencies = [
        ("results", "0043_the_oyo_state_sheet"),
    ]

    operations = [
        migrations.AddField(
            model_name="reportcardsettings",
            name="tie_rule",
            field=models.CharField(choices=RULES, db_default="follows_on", default="follows_on", max_length=16),
        ),
        migrations.AddField(
            model_name="resultsheet",
            name="grade_bands",
            field=models.JSONField(blank=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="resultsheet",
            name="tie_rule",
            field=models.CharField(
                blank=True, choices=RULES, db_default="", default="", editable=False, max_length=16
            ),
        ),
        migrations.RunSQL(sql=BACKFILL, reverse_sql=migrations.RunSQL.noop),
        migrations.AddConstraint(
            model_name="reportcardsettings",
            constraint=models.CheckConstraint(
                condition=models.Q(("tie_rule__in", ["follows_on", "skipped"])),
                name="a_tie_rule_is_one_this_reckons",
            ),
        ),
        migrations.AddConstraint(
            model_name="resultsheet",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(
                        ("grade_bands__isnull", False),
                        ("state__in", ["approved", "released"]),
                        ("tie_rule__in", ["follows_on", "skipped"]),
                    ),
                    models.Q(
                        ("grade_bands__isnull", True),
                        ("state__in", ["draft", "submitted", "checked"]),
                        ("tie_rule", ""),
                    ),
                    _connector="OR",
                ),
                name="a_sheet_keeps_its_rules_from_approval",
            ),
        ),
        migrations.RunSQL(sql=FUNCTION + TRIGGER, reverse_sql=DROP),
    ]
