"""Make "what was posted, sent in and marked is only ever added to" a rule Postgres holds.

The models refuse an edit; this is what a `psql` session or a service written in a hurry
runs into. Created unqualified, so each school's schema gets its own function and triggers,
as `fileshare/migrations/0002_a_share_is_never_rewritten` does.

`homework_pupilsession` and `homework_homesignin` are left out: a session ends and a count
goes up.
"""

from django.db import migrations

TABLES = (
    "homework_post",
    "homework_postfile",
    "homework_duechange",
    "homework_postremoval",
    "homework_submission",
    "homework_submissionfile",
    "homework_mark",
    "homework_markreturn",
    "homework_senttoca",
    "homework_senttocaline",
)

FUNCTION = """
CREATE OR REPLACE FUNCTION homework_is_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION '% is append-only; % is not allowed.', TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;
"""


class Migration(migrations.Migration):

    dependencies = [
        ("homework", "0001_notes_assignments_and_the_work_sent_in"),
    ]

    operations = [
        migrations.RunSQL(sql=FUNCTION, reverse_sql="DROP FUNCTION IF EXISTS homework_is_append_only();"),
        *[
            migrations.RunSQL(
                sql=(
                    f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
                    "FOR EACH ROW EXECUTE FUNCTION homework_is_append_only();"
                ),
                reverse_sql=f"DROP TRIGGER IF EXISTS {table}_append_only ON {table};",
            )
            for table in TABLES
        ],
    ]
