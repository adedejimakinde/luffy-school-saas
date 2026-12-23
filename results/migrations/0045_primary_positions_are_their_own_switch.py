from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("results", "0044_the_ca_ledger"),
    ]

    operations = [
        migrations.AddField(
            model_name="reportcardsettings",
            name="show_position_primary",
            field=models.BooleanField(default=False),
        ),
    ]
