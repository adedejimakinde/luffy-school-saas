# An option can carry a picture (`docs/cbt.md`, "Pictures in options"). The rules that
# hold it live here, in the database, named for them (`docs/operating-rules.md` rule 3):
#
# - an option has words, a picture, or both (`an_option_has_text_or_a_picture`, which
#   replaces `an_option_has_text`), and a picture in an option is always described for a
#   student who cannot see it (`an_option_picture_is_described`);
# - a test keeps its options' pictures as it keeps their words: `TestItem.option_images`
#   is frozen with the rest of the copy by `a_published_item_is_frozen`, replaced here by
#   the same function with three checks more: the list is empty or has one entry per
#   option, every option has words or a picture, and every picture is described.
#
# **No paper is rewritten.** `option_images` is added with a database default of `[]`
# (`db_default`), so Postgres fills every existing row from the column's default without
# an UPDATE: the frozen-item trigger, which refuses every UPDATE of a test's copy, is
# never asked, and an old item reads `[]`, "no option has a picture", exactly as it was
# set. `cbt/tests/test_option_pictures.py` asserts this migration issues no UPDATE.
#
# No question is written by this migration (`cbt/tests` asserts it).

from django.db import migrations, models

ITEM_IS_FROZEN = """
CREATE OR REPLACE FUNCTION cbt_a_published_item_is_frozen() RETURNS trigger AS $$
DECLARE
    test_state text;
    option_count integer;
    picture jsonb;
BEGIN
    IF TG_OP = 'UPDATE' THEN
        RAISE EXCEPTION
            'a_published_item_is_frozen: a test carries its own copy of a question, and the copy never changes.'
            USING ERRCODE = 'restrict_violation';
    END IF;
    EXECUTE format('SELECT state FROM %I.cbt_test WHERE id = $1', TG_TABLE_SCHEMA)
        INTO test_state
        USING CASE WHEN TG_OP = 'DELETE' THEN OLD.test_id ELSE NEW.test_id END;
    IF test_state IS DISTINCT FROM 'draft' THEN
        RAISE EXCEPTION
            'a_published_item_is_frozen: a question is added to or taken from a test only while it is a draft.'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    IF jsonb_typeof(NEW.options) IS DISTINCT FROM 'array'
       OR jsonb_array_length(NEW.options) NOT IN (4, 5)
       OR NEW.correct_index >= jsonb_array_length(NEW.options) THEN
        RAISE EXCEPTION
            'a_published_item_is_frozen: a test question has four or five options, and its answer is one of them.'
            USING ERRCODE = 'restrict_violation';
    END IF;
    option_count := jsonb_array_length(NEW.options);
    IF jsonb_typeof(NEW.option_images) IS DISTINCT FROM 'array'
       OR jsonb_array_length(NEW.option_images) NOT IN (0, option_count) THEN
        RAISE EXCEPTION
            'a_published_item_is_frozen: a test question has no option pictures, or one entry for each option.'
            USING ERRCODE = 'restrict_violation';
    END IF;
    FOR i IN 0 .. option_count - 1 LOOP
        picture := NEW.option_images -> i;
        IF COALESCE(NEW.options ->> i, '') = '' AND COALESCE(picture ->> 'key', '') = '' THEN
            RAISE EXCEPTION
                'a_published_item_is_frozen: each option of a test question has words, a picture, or both.'
                USING ERRCODE = 'restrict_violation';
        END IF;
        IF COALESCE(picture ->> 'key', '') <> '' AND COALESCE(picture ->> 'alt', '') = '' THEN
            RAISE EXCEPTION
                'a_published_item_is_frozen: a picture in an option is described for a student who cannot see it.'
                USING ERRCODE = 'restrict_violation';
        END IF;
    END LOOP;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

# Migration 0002's function, as it was, for a migration backwards. The trigger itself is
# 0002's and is untouched: only the function it runs is replaced.
ITEM_WAS_FROZEN = """
CREATE OR REPLACE FUNCTION cbt_a_published_item_is_frozen() RETURNS trigger AS $$
DECLARE
    test_state text;
BEGIN
    IF TG_OP = 'UPDATE' THEN
        RAISE EXCEPTION
            'a_published_item_is_frozen: a test carries its own copy of a question, and the copy never changes.'
            USING ERRCODE = 'restrict_violation';
    END IF;
    EXECUTE format('SELECT state FROM %I.cbt_test WHERE id = $1', TG_TABLE_SCHEMA)
        INTO test_state
        USING CASE WHEN TG_OP = 'DELETE' THEN OLD.test_id ELSE NEW.test_id END;
    IF test_state IS DISTINCT FROM 'draft' THEN
        RAISE EXCEPTION
            'a_published_item_is_frozen: a question is added to or taken from a test only while it is a draft.'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    IF jsonb_typeof(NEW.options) IS DISTINCT FROM 'array'
       OR jsonb_array_length(NEW.options) NOT IN (4, 5)
       OR NEW.correct_index >= jsonb_array_length(NEW.options) THEN
        RAISE EXCEPTION
            'a_published_item_is_frozen: a test question has four or five options, and its answer is one of them.'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""


class Migration(migrations.Migration):

    dependencies = [
        ("cbt", "0008_a_draft_keeps_how_its_questions_are_chosen"),
    ]

    operations = [
        migrations.AddField(
            model_name="questionoption",
            name="image_key",
            field=models.CharField(blank=True, default="", max_length=32),
        ),
        migrations.AddField(
            model_name="questionoption",
            name="image_alt",
            field=models.CharField(blank=True, default="", max_length=200),
        ),
        migrations.AlterField(
            model_name="questionoption",
            name="text",
            field=models.CharField(blank=True, default="", max_length=300),
        ),
        migrations.RemoveConstraint(
            model_name="questionoption",
            name="an_option_has_text",
        ),
        migrations.AddConstraint(
            model_name="questionoption",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("text", ""), _negated=True),
                    models.Q(("image_key", ""), _negated=True),
                    _connector="OR",
                ),
                name="an_option_has_text_or_a_picture",
            ),
        ),
        migrations.AddConstraint(
            model_name="questionoption",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("image_key", ""),
                    models.Q(("image_alt", ""), _negated=True),
                    _connector="OR",
                ),
                name="an_option_picture_is_described",
            ),
        ),
        migrations.AddField(
            model_name="testitem",
            name="option_images",
            field=models.JSONField(
                blank=True,
                db_default=models.Value([], output_field=models.JSONField()),
                default=list,
            ),
        ),
        migrations.RunSQL(ITEM_IS_FROZEN, reverse_sql=ITEM_WAS_FROZEN),
    ]
