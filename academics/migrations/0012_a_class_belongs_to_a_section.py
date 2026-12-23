"""A class says which section it is in (`docs/sections.md`).

Every class a school already has becomes junior or senior secondary, from its own name and
failing that its number, and none becomes nursery or primary whatever it is called: nothing
changes for a school until its administrator switches a section on.
"""

import academics.models
from django.db import migrations, models


#: `schools.sections.secondary_section()` as it stood when this ran.
NAME_THE_SECTION = r"""
UPDATE academics_classgroup SET section = CASE
    WHEN name ~* '^\s*(j\.?\s*s\.?|junior|basic\s*[789]\y)' THEN 'junior'
    WHEN name ~* '^\s*(s\.?\s*s\.?|senior)' THEN 'senior'
    WHEN level BETWEEN 4 AND 6 THEN 'senior'
    ELSE 'junior'
END
WHERE section = '';
"""


class Migration(migrations.Migration):

    dependencies = [
        ("academics", "0011_a_name_as_on_the_birth_certificate"),
    ]

    operations = [
        migrations.CreateModel(
            name="SectionChoice",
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
                ("user_id", models.PositiveBigIntegerField(unique=True)),
                ("choice", models.CharField(max_length=10)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
        ),
        migrations.AddField(
            model_name="classgroup",
            name="hidden_by_section",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="classgroup",
            name="section",
            field=academics.models.SectionField(
                blank=True,
                choices=[
                    ("nursery", "Nursery"),
                    ("primary", "Primary"),
                    ("junior", "Junior secondary"),
                    ("senior", "Senior secondary"),
                ],
                max_length=8,
            ),
        ),
        migrations.AlterField(
            model_name="classgroup",
            name="level",
            field=models.SmallIntegerField(
                default=0,
                help_text="The school's own ordering, smallest first. Arms of one year share a level.",
            ),
        ),
        migrations.RunSQL(NAME_THE_SECTION, migrations.RunSQL.noop),
        migrations.AddConstraint(
            model_name="classgroup",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("level__lt", 0), ("section__in", ("nursery", "primary"))),
                    models.Q(("level__gte", 0), ("section__in", ("junior", "senior"))),
                    _connector="OR",
                ),
                name="a_class_sits_in_its_sections_levels",
            ),
        ),
        migrations.AddConstraint(
            model_name="classgroup",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("hidden_by_section", False), ("is_active", False), _connector="OR"
                ),
                name="a_class_hidden_by_its_section_is_closed",
            ),
        ),
    ]
