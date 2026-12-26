"""A locked payroll run is kept, and Postgres holds it.

The rule of the ledgers (`fees/migrations/0002`, `money/migrations/0002`), for payroll. Each
of these refuses from anywhere: the app, a bulk update, a shell or `psql`.

- **`payroll_run_is_kept`**: a locked run is not updated or deleted. A draft may be.
- **`payroll_line_is_kept`**: a payslip is not updated or deleted, ever, and one is added only
  to a run that is still a draft, which it is for the length of the approval alone.
- **`payroll_adjustment_is_kept`**: an adjustment a locked run used is not updated or deleted,
  and a waiting one is never stamped with a run already locked.
- **`payroll_change_is_kept`**: who changed whose pay is not deleted, and nothing in it moves
  but what came of its email.
- **`payroll_staff_is_kept`**: a staff record is not deleted. It is given an end date.

The functions read through `TG_TABLE_SCHEMA`, never the `search_path`, so each looks only at
its own school. `TRUNCATE` is not covered, for the reason `fees/migrations/0002` gives.
"""

from django.db import migrations

KEPT = """
CREATE OR REPLACE FUNCTION payroll_is_kept() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION '% is a payroll record that is kept: % is not allowed. Put it right in the next run.',
        TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER payroll_run_is_kept
BEFORE UPDATE OR DELETE ON payroll_payrollrun
FOR EACH ROW WHEN (OLD.state = 'locked')
EXECUTE FUNCTION payroll_is_kept();

CREATE TRIGGER payroll_line_is_kept
BEFORE UPDATE OR DELETE ON payroll_payrollline
FOR EACH ROW EXECUTE FUNCTION payroll_is_kept();

CREATE TRIGGER payroll_adjustment_is_kept
BEFORE UPDATE OR DELETE ON payroll_adjustment
FOR EACH ROW WHEN (OLD.run_id IS NOT NULL)
EXECUTE FUNCTION payroll_is_kept();

CREATE TRIGGER payroll_staff_is_kept
BEFORE DELETE ON payroll_staffrecord
FOR EACH ROW EXECUTE FUNCTION payroll_is_kept();

CREATE TRIGGER payroll_change_is_kept
BEFORE DELETE ON payroll_paychange
FOR EACH ROW EXECUTE FUNCTION payroll_is_kept();

CREATE TRIGGER payroll_change_only_its_email_moves
BEFORE UPDATE ON payroll_paychange
FOR EACH ROW WHEN (to_jsonb(OLD) - 'email' IS DISTINCT FROM to_jsonb(NEW) - 'email')
EXECUTE FUNCTION payroll_is_kept();
"""

DROP_KEPT = """
DROP TRIGGER IF EXISTS payroll_run_is_kept ON payroll_payrollrun;
DROP TRIGGER IF EXISTS payroll_line_is_kept ON payroll_payrollline;
DROP TRIGGER IF EXISTS payroll_adjustment_is_kept ON payroll_adjustment;
DROP TRIGGER IF EXISTS payroll_staff_is_kept ON payroll_staffrecord;
DROP TRIGGER IF EXISTS payroll_change_is_kept ON payroll_paychange;
DROP TRIGGER IF EXISTS payroll_change_only_its_email_moves ON payroll_paychange;
DROP FUNCTION IF EXISTS payroll_is_kept();
"""

DRAFT_ONLY = """
CREATE OR REPLACE FUNCTION payroll_run_is_a_draft() RETURNS trigger AS $$
DECLARE
    run_state text;
BEGIN
    EXECUTE format('SELECT state FROM %I.payroll_payrollrun WHERE id = $1', TG_TABLE_SCHEMA)
    INTO run_state USING NEW.run_id;
    IF run_state = 'locked' THEN
        RAISE EXCEPTION 'That payroll run is locked: nothing is added to it. Put it right in the next run.'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER payroll_line_joins_a_draft
BEFORE INSERT ON payroll_payrollline
FOR EACH ROW EXECUTE FUNCTION payroll_run_is_a_draft();

CREATE TRIGGER payroll_adjustment_joins_a_draft
BEFORE INSERT OR UPDATE ON payroll_adjustment
FOR EACH ROW WHEN (NEW.run_id IS NOT NULL)
EXECUTE FUNCTION payroll_run_is_a_draft();
"""

DROP_DRAFT_ONLY = """
DROP TRIGGER IF EXISTS payroll_line_joins_a_draft ON payroll_payrollline;
DROP TRIGGER IF EXISTS payroll_adjustment_joins_a_draft ON payroll_adjustment;
DROP FUNCTION IF EXISTS payroll_run_is_a_draft();
"""


class Migration(migrations.Migration):

    dependencies = [("payroll", "0001_staff_pay_and_monthly_runs")]

    operations = [
        migrations.RunSQL(sql=KEPT, reverse_sql=DROP_KEPT),
        migrations.RunSQL(sql=DRAFT_ONLY, reverse_sql=DROP_DRAFT_ONLY),
    ]
