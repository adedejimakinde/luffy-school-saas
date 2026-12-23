from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("gradebook", "0009_a_paper_says_what_it_is_on_the_oyo_sheet"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="subject",
            name="uniq_subject_code",
        ),
        migrations.RemoveConstraint(
            model_name="subject",
            name="uniq_subject_name",
        ),
        migrations.AddField(
            model_name="subject",
            name="levels",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name="subject",
            name="section",
            field=models.CharField(
                choices=[
                    ("nursery", "Nursery"),
                    ("primary", "Primary"),
                    ("secondary", "Secondary"),
                ],
                default="secondary",
                max_length=10,
            ),
        ),
        migrations.AddConstraint(
            model_name="subject",
            constraint=models.UniqueConstraint(
                fields=("section", "code"), name="uniq_subject_code"
            ),
        ),
        migrations.AddConstraint(
            model_name="subject",
            constraint=models.UniqueConstraint(
                fields=("section", "name"), name="uniq_subject_name"
            ),
        ),
    ]
