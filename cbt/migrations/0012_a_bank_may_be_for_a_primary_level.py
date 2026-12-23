from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("cbt", "0011_an_invigilator_is_named_for_one_test_and_kept"),
    ]

    operations = [
        migrations.AlterField(
            model_name="questionbank",
            name="level",
            field=models.SmallIntegerField(),
        ),
    ]
