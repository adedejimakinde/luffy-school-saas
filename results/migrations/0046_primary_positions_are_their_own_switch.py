from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("results", "0045_a_sheet_keeps_the_rules_it_was_approved_under"),
    ]

    operations = [
        migrations.AddField(
            model_name="reportcardsettings",
            name="show_position_primary",
            field=models.BooleanField(default=False),
        ),
    ]
