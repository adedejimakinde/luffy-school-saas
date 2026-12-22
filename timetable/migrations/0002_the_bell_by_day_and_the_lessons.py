"""The bell schedule by day, the lessons, and the published versions. `docs/timetable.md`.

Additive: T1's two tables are left as they are, because a deploy runs this while the
old code is still serving (`docs/deployment.md`, "Migration order"). 0003 copies them.

`btree_gist`, which the exclusions over plain columns need, is in `public` already
(0001 says why it is installed by name).

**Three foreign keys Django cannot declare**, because it has no composite key:

- a lesson's first and last periods are periods its day has. Deferred, so a day's
  schedule can be replaced in one transaction and is judged as it ends up;
- a class's booking repeats its lesson exactly. `ON UPDATE CASCADE`, so the copies the
  class clash rule reads can never disagree with the lesson.

**A published version does not change and is not deleted**: a trigger refuses both, on
both tables. The one exception is deleting the staff-only version 0003 makes, which no
school published: "Start again" (`onboarding.again`) clears it with the rest.
"""

import django.contrib.postgres.constraints
import django.contrib.postgres.fields
import django.db.models.deletion
import django.db.models.expressions
import django.db.models.functions.text
import timetable.models
from django.db import migrations, models


#: What the composite keys point at. `id` alone is unique already; a foreign key needs
#: a unique index over exactly the columns it names.
KEYS = """
ALTER TABLE timetable_lesson
    ADD CONSTRAINT a_lesson_and_when_it_is UNIQUE (id, term_id, weekday, first_period, last_period, is_split);
ALTER TABLE timetable_lesson
    ADD CONSTRAINT a_lesson_starts_in_a_period_of_the_day FOREIGN KEY (term_id, weekday, first_period)
    REFERENCES timetable_bellslot (term_id, weekday, number) DEFERRABLE INITIALLY DEFERRED;
ALTER TABLE timetable_lesson
    ADD CONSTRAINT a_lesson_ends_in_a_period_of_the_day FOREIGN KEY (term_id, weekday, last_period)
    REFERENCES timetable_bellslot (term_id, weekday, number) DEFERRABLE INITIALLY DEFERRED;
ALTER TABLE timetable_lessonclass
    ADD CONSTRAINT a_class_booking_matches_its_lesson
    FOREIGN KEY (lesson_id, term_id, weekday, first_period, last_period, is_split)
    REFERENCES timetable_lesson (id, term_id, weekday, first_period, last_period, is_split)
    ON UPDATE CASCADE ON DELETE CASCADE;
"""

NO_KEYS = """
ALTER TABLE timetable_lessonclass DROP CONSTRAINT a_class_booking_matches_its_lesson;
ALTER TABLE timetable_lesson DROP CONSTRAINT a_lesson_ends_in_a_period_of_the_day;
ALTER TABLE timetable_lesson DROP CONSTRAINT a_lesson_starts_in_a_period_of_the_day;
ALTER TABLE timetable_lesson DROP CONSTRAINT a_lesson_and_when_it_is;
"""

FROZEN = """
CREATE OR REPLACE FUNCTION timetable_a_published_version_does_not_change() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF TG_TABLE_NAME = 'timetable_publication' THEN
            IF (to_jsonb(OLD) ->> 'staff_only')::boolean THEN RETURN OLD; END IF;
        ELSIF EXISTS (
            SELECT 1 FROM timetable_publication p
            WHERE p.id = (to_jsonb(OLD) ->> 'publication_id')::bigint AND p.staff_only
        ) THEN
            RETURN OLD;
        END IF;
    END IF;
    RAISE EXCEPTION
        '% is a published timetable and does not change. Change the draft and publish again.',
        TG_TABLE_NAME
        USING ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER timetable_publications_do_not_change
BEFORE UPDATE OR DELETE ON timetable_publication
FOR EACH ROW EXECUTE FUNCTION timetable_a_published_version_does_not_change();
CREATE TRIGGER timetable_published_lessons_do_not_change
BEFORE UPDATE OR DELETE ON timetable_publishedlesson
FOR EACH ROW EXECUTE FUNCTION timetable_a_published_version_does_not_change();
"""

NOT_FROZEN = """
DROP TRIGGER timetable_published_lessons_do_not_change ON timetable_publishedlesson;
DROP TRIGGER timetable_publications_do_not_change ON timetable_publication;
DROP FUNCTION timetable_a_published_version_does_not_change();
"""


class Migration(migrations.Migration):

    dependencies = [
        ("academics", "0010_a_term_has_an_open_day_and_a_child_an_origin"),
        ("gradebook", "0009_a_paper_says_what_it_is_on_the_oyo_sheet"),
        ("timetable", "0001_the_bell_and_the_week"),
    ]

    operations = [
        migrations.CreateModel(
            name="AutoFill",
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
                ("by_id", models.PositiveBigIntegerField(blank=True, null=True)),
                ("by_name", models.CharField(blank=True, max_length=255)),
                ("placed", models.PositiveIntegerField()),
                ("at", models.DateTimeField(auto_now_add=True)),
                ("undone_at", models.DateTimeField(blank=True, null=True)),
                (
                    "term",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="academics.term",
                    ),
                ),
            ],
            options={
                "ordering": ["-id"],
            },
        ),
        migrations.CreateModel(
            name="Publication",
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
                ("number", models.PositiveIntegerField()),
                ("bell", models.JSONField()),
                ("classes", models.JSONField()),
                ("lesson_count", models.PositiveIntegerField()),
                ("draft_revision", models.PositiveIntegerField()),
                ("staff_only", models.BooleanField(default=False)),
                ("by_id", models.PositiveBigIntegerField(blank=True, null=True)),
                ("by_name", models.CharField(blank=True, max_length=255)),
                ("at", models.DateTimeField(auto_now_add=True)),
                (
                    "term",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="academics.term",
                    ),
                ),
            ],
            options={
                "ordering": ["-number"],
            },
        ),
        migrations.CreateModel(
            name="PublishedLesson",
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
                ("weekday", models.PositiveSmallIntegerField()),
                ("first_period", models.PositiveSmallIntegerField()),
                ("last_period", models.PositiveSmallIntegerField()),
                ("subject_name", models.CharField(max_length=100)),
                ("subject_code", models.CharField(max_length=16)),
                ("teacher_membership_id", models.PositiveBigIntegerField()),
                ("teacher_name", models.CharField(max_length=255)),
                ("room_name", models.CharField(blank=True, max_length=40)),
                ("is_split", models.BooleanField(default=False)),
                (
                    "class_ids",
                    django.contrib.postgres.fields.ArrayField(
                        base_field=models.PositiveBigIntegerField(), size=None
                    ),
                ),
                (
                    "class_names",
                    django.contrib.postgres.fields.ArrayField(
                        base_field=models.CharField(max_length=64), size=None
                    ),
                ),
                (
                    "publication",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="lessons",
                        to="timetable.publication",
                    ),
                ),
            ],
            options={
                "ordering": ["weekday", "first_period", "id"],
            },
        ),
        migrations.CreateModel(
            name="Room",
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
                ("name", models.CharField(max_length=40)),
                ("is_active", models.BooleanField(default=True)),
            ],
            options={
                "ordering": ["name"],
                "constraints": [
                    models.UniqueConstraint(
                        django.db.models.functions.text.Upper("name"),
                        name="one_room_of_each_name",
                    )
                ],
            },
        ),
        migrations.CreateModel(
            name="Lesson",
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
                    "weekday",
                    models.PositiveSmallIntegerField(
                        choices=[
                            (1, "Monday"),
                            (2, "Tuesday"),
                            (3, "Wednesday"),
                            (4, "Thursday"),
                            (5, "Friday"),
                        ]
                    ),
                ),
                ("first_period", models.PositiveSmallIntegerField()),
                ("last_period", models.PositiveSmallIntegerField()),
                (
                    "teacher_membership_id",
                    models.PositiveBigIntegerField(db_index=True),
                ),
                ("is_split", models.BooleanField(default=False)),
                ("set_by_id", models.PositiveBigIntegerField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "fill",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="lessons",
                        to="timetable.autofill",
                    ),
                ),
                (
                    "subject",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="gradebook.subject",
                    ),
                ),
                (
                    "term",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="academics.term",
                    ),
                ),
                (
                    "room",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="timetable.room",
                    ),
                ),
            ],
            options={
                "ordering": ["term_id", "weekday", "first_period", "id"],
            },
        ),
        migrations.CreateModel(
            name="TimetableDraft",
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
                ("revision", models.PositiveIntegerField(default=0)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "term",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="academics.term",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="TimetableSettings",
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
                ("daily_maximum", models.PositiveSmallIntegerField(default=6)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(("pk", 1)),
                        name="one_row_of_timetable_settings",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("daily_maximum__gte", 1)),
                        name="a_daily_maximum_is_at_least_one",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="BellSlot",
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
                    "weekday",
                    models.PositiveSmallIntegerField(
                        choices=[
                            (1, "Monday"),
                            (2, "Tuesday"),
                            (3, "Wednesday"),
                            (4, "Thursday"),
                            (5, "Friday"),
                        ]
                    ),
                ),
                (
                    "kind",
                    models.CharField(
                        choices=[
                            ("period", "Period"),
                            ("assembly", "Assembly"),
                            ("short_break", "Short break"),
                            ("long_break", "Long break"),
                            ("lunch", "Lunch"),
                            ("other", "Other"),
                        ],
                        default="period",
                        max_length=16,
                    ),
                ),
                ("number", models.PositiveSmallIntegerField(blank=True, null=True)),
                ("label", models.CharField(blank=True, max_length=32)),
                ("starts_at", models.TimeField()),
                ("ends_at", models.TimeField()),
                (
                    "term",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="academics.term",
                    ),
                ),
            ],
            options={
                "ordering": ["term_id", "weekday", "starts_at"],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(("ends_at__gt", models.F("starts_at"))),
                        name="a_bell_slot_ends_after_it_starts",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("weekday__gte", 1), ("weekday__lte", 5)),
                        name="a_bell_slot_is_on_a_school_day",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            models.Q(
                                ("kind", "period"),
                                ("number__isnull", False),
                                ("number__gte", 1),
                            ),
                            models.Q(
                                models.Q(("kind", "period"), _negated=True),
                                ("number__isnull", True),
                            ),
                            _connector="OR",
                        ),
                        name="only_a_period_has_a_number",
                    ),
                    models.UniqueConstraint(
                        fields=("term", "weekday", "number"),
                        name="one_period_of_each_number_a_day",
                    ),
                    django.contrib.postgres.constraints.ExclusionConstraint(
                        expressions=[
                            ("term", "="),
                            ("weekday", "="),
                            (timetable.models.ClockSpan("starts_at", "ends_at"), "&&"),
                        ],
                        name="bell_slots_do_not_overlap",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="LessonClass",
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
                ("weekday", models.PositiveSmallIntegerField()),
                ("first_period", models.PositiveSmallIntegerField()),
                ("last_period", models.PositiveSmallIntegerField()),
                ("is_split", models.BooleanField(default=False)),
                (
                    "class_group",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="academics.classgroup",
                    ),
                ),
                (
                    "lesson",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="bookings",
                        to="timetable.lesson",
                    ),
                ),
                (
                    "term",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="academics.term",
                    ),
                ),
            ],
            options={
                "ordering": ["lesson_id", "class_group_id"],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("lesson", "class_group"),
                        name="a_class_is_in_a_lesson_once",
                    ),
                    django.contrib.postgres.constraints.ExclusionConstraint(
                        expressions=[
                            ("term", "="),
                            ("weekday", "="),
                            ("class_group", "="),
                            (
                                timetable.models.PeriodSpan(
                                    "first_period", "last_period"
                                ),
                                "&&",
                            ),
                            (
                                timetable.models.SplitSpan(
                                    models.Case(
                                        models.When(
                                            is_split=True, then=models.F("lesson_id")
                                        ),
                                        default=models.Value(None),
                                    ),
                                    models.Case(
                                        models.When(
                                            is_split=True, then=models.F("lesson_id")
                                        ),
                                        default=models.Value(None),
                                    ),
                                ),
                                "&&",
                            ),
                        ],
                        name="a_class_has_one_lesson_at_a_time",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="PeriodTarget",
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
                ("periods", models.PositiveSmallIntegerField()),
                (
                    "class_group",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="academics.classgroup",
                    ),
                ),
                (
                    "subject",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="gradebook.subject",
                    ),
                ),
                (
                    "term",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="academics.term",
                    ),
                ),
            ],
            options={
                "ordering": ["term_id", "class_group_id", "subject_id"],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("term", "class_group", "subject"),
                        name="one_target_per_class_and_subject",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("periods__gte", 1), ("periods__lte", 20)),
                        name="a_target_is_one_to_twenty_periods",
                    ),
                ],
            },
        ),
        migrations.AddConstraint(
            model_name="publication",
            constraint=models.UniqueConstraint(
                fields=("term", "number"), name="one_version_of_each_number_a_term"
            ),
        ),
        migrations.AddConstraint(
            model_name="lesson",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("last_period", models.F("first_period")),
                    (
                        "last_period",
                        django.db.models.expressions.CombinedExpression(
                            models.F("first_period"), "+", models.Value(1)
                        ),
                    ),
                    _connector="OR",
                ),
                name="a_lesson_is_one_period_or_two",
            ),
        ),
        migrations.AddConstraint(
            model_name="lesson",
            constraint=django.contrib.postgres.constraints.ExclusionConstraint(
                expressions=[
                    ("term", "="),
                    ("weekday", "="),
                    ("teacher_membership_id", "="),
                    (timetable.models.PeriodSpan("first_period", "last_period"), "&&"),
                ],
                name="a_teacher_has_one_lesson_at_a_time",
            ),
        ),
        migrations.AddConstraint(
            model_name="lesson",
            constraint=django.contrib.postgres.constraints.ExclusionConstraint(
                expressions=[
                    ("term", "="),
                    ("weekday", "="),
                    ("room", "="),
                    (timetable.models.PeriodSpan("first_period", "last_period"), "&&"),
                ],
                name="a_room_has_one_lesson_at_a_time",
            ),
        ),
        migrations.RunSQL(KEYS, NO_KEYS),
        migrations.RunSQL(FROZEN, NOT_FROZEN),
    ]
