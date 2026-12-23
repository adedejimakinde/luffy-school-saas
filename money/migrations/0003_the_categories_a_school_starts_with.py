"""The categories every school starts with, in each school's own schema.

Written once: a school renames any of them and adds its own (`money.expenses`)."""

from django.db import migrations

DEFAULTS = (
    "Salaries",
    "Diesel and power",
    "Repairs and maintenance",
    "Teaching materials",
    "Transport",
    "Food",
    "Utilities and internet",
    "Exams and registration fees",
    "Levies and taxes",
    "Other",
)


def seed(apps, schema_editor):
    Category = apps.get_model("money", "ExpenseCategory")
    if Category.objects.exists():
        return
    Category.objects.bulk_create(
        Category(name=name, is_salaries=name == "Salaries", position=900 if name == "Other" else n * 10)
        for n, name in enumerate(DEFAULTS, start=1)
    )


class Migration(migrations.Migration):

    dependencies = [("money", "0002_money_records_are_never_changed")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
