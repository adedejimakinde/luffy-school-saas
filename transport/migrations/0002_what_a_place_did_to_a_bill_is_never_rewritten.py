"""Make "nothing about a charge is ever deleted" a rule Postgres holds.

What a place put on a bill, and the credit given when it ended, are never changed and never
deleted, and a place itself is never deleted: a move ends one and starts another
(`docs/transport.md`). The models refuse too; this is what a `psql` session or a service
written in a hurry runs into. Created unqualified, so each school's schema gets its own
function and triggers, as `homework/migrations/0002` does.
"""

from django.db import migrations

FUNCTION = """
CREATE OR REPLACE FUNCTION transport_is_kept() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION '% is a record; % is not allowed.', TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;
"""

TRIGGERS = (
    ("transport_ridercharge", "UPDATE OR DELETE"),
    ("transport_ridercredit", "UPDATE OR DELETE"),
    ("transport_rider", "DELETE"),
)


class Migration(migrations.Migration):

    dependencies = [
        ("transport", "0001_routes_buses_and_riders"),
    ]

    operations = [
        migrations.RunSQL(sql=FUNCTION, reverse_sql="DROP FUNCTION IF EXISTS transport_is_kept();"),
        *[
            migrations.RunSQL(
                sql=(
                    f"CREATE TRIGGER {table}_is_kept BEFORE {when} ON {table} "
                    "FOR EACH ROW EXECUTE FUNCTION transport_is_kept();"
                ),
                reverse_sql=f"DROP TRIGGER IF EXISTS {table}_is_kept ON {table};",
            )
            for table, when in TRIGGERS
        ],
    ]
