"""Make the privacy notices and the applicants' history append-only in the database.

`_Kept.save()` and `.delete()` already refuse; this is what a `psql` session, a bulk
`.update()` or a service written in a hurry runs into. A notice that could be edited
would change what a parent agreed to after they agreed to it. Created unqualified, so
each school's schema gets its own, as `audit/migrations/0002` does, and per row on
UPDATE and DELETE, not on TRUNCATE.
"""

from django.db import migrations


#: Whole statements, not an f-string, so `tests/test_refusals_are_constraints.py` can read them.
CREATE = """
CREATE OR REPLACE FUNCTION {table}_is_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION
        '{table} is append-only; % is not allowed. Write a new row instead.', TG_OP
        USING ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER {table}_append_only
BEFORE UPDATE OR DELETE ON {table}
FOR EACH ROW EXECUTE FUNCTION {table}_is_append_only();
"""
DROP = """
DROP TRIGGER IF EXISTS {table}_append_only ON {table};
DROP FUNCTION IF EXISTS {table}_is_append_only();
"""


def _sql(table):
    return migrations.RunSQL(sql=CREATE.replace("{table}", table), reverse_sql=DROP.replace("{table}", table))


class Migration(migrations.Migration):

    dependencies = [
        ("admissions", "0001_the_applicants"),
    ]

    operations = [
        _sql("admissions_privacynotice"),
        _sql("admissions_applicationevent"),
    ]
