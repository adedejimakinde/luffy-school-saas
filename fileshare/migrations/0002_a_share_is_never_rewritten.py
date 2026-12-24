"""Make "a share's history is only ever added to" a rule Postgres holds.

The models refuse an edit; this is what a `psql` session or a service written in a
hurry runs into. Created unqualified, so each school's schema gets its own function
and triggers, as `audit/migrations/0002_a_change_is_never_rewritten` does.

`fileshare_shareemail` is left out: it is a queue, not a record.
"""

from django.db import migrations

TABLES = (
    "fileshare_share",
    "fileshare_sharefile",
    "fileshare_sharerecipient",
    "fileshare_fileopening",
    "fileshare_sharewithdrawal",
    "fileshare_sharereminder",
)

FUNCTION = """
CREATE OR REPLACE FUNCTION fileshare_is_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION '% is append-only; % is not allowed.', TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;
"""


class Migration(migrations.Migration):

    dependencies = [
        ("fileshare", "0001_a_school_shares_files"),
    ]

    operations = [
        migrations.RunSQL(sql=FUNCTION, reverse_sql="DROP FUNCTION IF EXISTS fileshare_is_append_only();"),
        *[
            migrations.RunSQL(
                sql=(
                    f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
                    "FOR EACH ROW EXECUTE FUNCTION fileshare_is_append_only();"
                ),
                reverse_sql=f"DROP TRIGGER IF EXISTS {table}_append_only ON {table};",
            )
            for table in TABLES
        ],
    ]
