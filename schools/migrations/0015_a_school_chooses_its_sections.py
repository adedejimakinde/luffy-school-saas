import schools.models
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("schools", "0014_self_signup"),
    ]

    operations = [
        migrations.AddField(
            model_name="school",
            name="section_setup",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="school",
            name="sections",
            field=models.JSONField(default=schools.models.both_secondary_sections),
        ),
    ]
