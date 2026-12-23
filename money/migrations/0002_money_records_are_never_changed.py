"""An expense, its approval and an export are written once, and Postgres holds it.

The same rule as the fee ledger (`fees/migrations/0002` and `0010`, #369), for the
three tables here that are records of something that happened:

- **`money_expense_append_only`**, and its two twins, refuse `UPDATE` and `DELETE` from
  anywhere: the app, the admin, a shell or `psql`.
- **`money_reversal_is_exact`** refuses a reversal that is not the exact opposite of the
  expense it names: the opposite amount, the same category and salary month, and an
  expense that is not itself a reversal. "At most once" is a unique index, and the reason
  and the person are check constraints, all in `0001`.
- **`money_approval_is_a_second_person`** refuses an approval by the person who recorded
  the expense, of one that needed none, of a reversal, and of one already reversed.

Created unqualified, so each school's schema gets its own. The functions read their
target through `TG_TABLE_SCHEMA`, never the `search_path`, so they can only ever
compare against a row in the same school. `TRUNCATE` is not covered, for the reason
`fees/migrations/0002` gives.
"""

from django.db import migrations

APPEND_ONLY = """
CREATE OR REPLACE FUNCTION money_is_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION
        '% is append-only: % is not allowed. Post a reversal, with the reason, instead.',
        TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER money_expense_append_only
BEFORE UPDATE OR DELETE ON money_expense
FOR EACH ROW EXECUTE FUNCTION money_is_append_only();

CREATE TRIGGER money_expenseapproval_append_only
BEFORE UPDATE OR DELETE ON money_expenseapproval
FOR EACH ROW EXECUTE FUNCTION money_is_append_only();

CREATE TRIGGER money_moneyexport_append_only
BEFORE UPDATE OR DELETE ON money_moneyexport
FOR EACH ROW EXECUTE FUNCTION money_is_append_only();
"""

DROP_APPEND_ONLY = """
DROP TRIGGER IF EXISTS money_expense_append_only ON money_expense;
DROP TRIGGER IF EXISTS money_expenseapproval_append_only ON money_expenseapproval;
DROP TRIGGER IF EXISTS money_moneyexport_append_only ON money_moneyexport;
DROP FUNCTION IF EXISTS money_is_append_only();
"""

REVERSAL = """
CREATE OR REPLACE FUNCTION money_reversal_is_exact() RETURNS trigger AS $$
DECLARE
    target_amount bigint;
    target_category bigint;
    target_month date;
    target_reverses bigint;
BEGIN
    EXECUTE format(
        'SELECT amount_kobo, category_id, salary_month, reverses_id FROM %I.%I WHERE id = $1',
        TG_TABLE_SCHEMA, TG_TABLE_NAME
    )
    INTO target_amount, target_category, target_month, target_reverses
    USING NEW.reverses_id;

    IF target_amount IS NULL THEN
        -- No such expense: the foreign key refuses it, with its own message.
        RETURN NEW;
    END IF;
    IF target_reverses IS NOT NULL THEN
        RAISE EXCEPTION 'A reversal of an expense cannot itself be reversed.'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF NEW.amount_kobo IS DISTINCT FROM -target_amount
       OR NEW.category_id IS DISTINCT FROM target_category
       OR NEW.salary_month IS DISTINCT FROM target_month THEN
        RAISE EXCEPTION
            'A reversal must undo its expense exactly: the same category and the opposite amount.'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER money_reversal_is_exact
BEFORE INSERT ON money_expense
FOR EACH ROW WHEN (NEW.reverses_id IS NOT NULL)
EXECUTE FUNCTION money_reversal_is_exact();
"""

DROP_REVERSAL = """
DROP TRIGGER IF EXISTS money_reversal_is_exact ON money_expense;
DROP FUNCTION IF EXISTS money_reversal_is_exact();
"""

APPROVAL = """
CREATE OR REPLACE FUNCTION money_approval_is_a_second_person() RETURNS trigger AS $$
DECLARE
    recorder bigint;
    needed boolean;
    target_reverses bigint;
    undone boolean;
BEGIN
    EXECUTE format(
        'SELECT e.recorded_by_id, e.needs_approval, e.reverses_id, '
        'EXISTS (SELECT 1 FROM %1$I.money_expense r WHERE r.reverses_id = e.id) '
        'FROM %1$I.money_expense e WHERE e.id = $1',
        TG_TABLE_SCHEMA
    )
    INTO recorder, needed, target_reverses, undone
    USING NEW.expense_id;

    IF recorder IS NULL THEN
        RETURN NEW;
    END IF;
    IF recorder = NEW.approved_by_id THEN
        RAISE EXCEPTION 'An expense is approved by a second person, never by whoever recorded it.'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF target_reverses IS NOT NULL OR undone OR NOT needed THEN
        RAISE EXCEPTION 'Only an expense that is waiting for approval can be approved.'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER money_approval_is_a_second_person
BEFORE INSERT ON money_expenseapproval
FOR EACH ROW EXECUTE FUNCTION money_approval_is_a_second_person();
"""

DROP_APPROVAL = """
DROP TRIGGER IF EXISTS money_approval_is_a_second_person ON money_expenseapproval;
DROP FUNCTION IF EXISTS money_approval_is_a_second_person();
"""


class Migration(migrations.Migration):

    dependencies = [("money", "0001_initial")]

    operations = [
        migrations.RunSQL(sql=APPEND_ONLY, reverse_sql=DROP_APPEND_ONLY),
        migrations.RunSQL(sql=REVERSAL, reverse_sql=DROP_REVERSAL),
        migrations.RunSQL(sql=APPROVAL, reverse_sql=DROP_APPROVAL),
    ]
