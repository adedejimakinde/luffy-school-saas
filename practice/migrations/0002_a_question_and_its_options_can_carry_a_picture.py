# A question's stem and each of its options may carry a picture (`docs/cbt-practice.md`,
# "Pictures"). Every field is added blank, so every question already in the bank reads
# as it did: no picture, and options that keep their words. The new checks hold for every
# existing row, which has words in every option and no picture to describe.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("practice", "0001_practice_questions_and_anonymous_counts"),
    ]

    operations = [
        migrations.AddField(
            model_name="practicequestion",
            name="option_a_image",
            field=models.CharField(
                blank=True,
                default="",
                help_text="The picture's key, set by the CSV import. Blank when there is none.",
                max_length=32,
                verbose_name="Option A picture",
            ),
        ),
        migrations.AddField(
            model_name="practicequestion",
            name="option_a_image_alt",
            field=models.CharField(
                blank=True,
                default="",
                help_text="What the picture shows, for a candidate who cannot see it. Needed whenever there is a picture.",
                max_length=200,
                verbose_name="Option A picture description",
            ),
        ),
        migrations.AddField(
            model_name="practicequestion",
            name="option_b_image",
            field=models.CharField(
                blank=True,
                default="",
                help_text="The picture's key, set by the CSV import. Blank when there is none.",
                max_length=32,
                verbose_name="Option B picture",
            ),
        ),
        migrations.AddField(
            model_name="practicequestion",
            name="option_b_image_alt",
            field=models.CharField(
                blank=True,
                default="",
                help_text="What the picture shows, for a candidate who cannot see it. Needed whenever there is a picture.",
                max_length=200,
                verbose_name="Option B picture description",
            ),
        ),
        migrations.AddField(
            model_name="practicequestion",
            name="option_c_image",
            field=models.CharField(
                blank=True,
                default="",
                help_text="The picture's key, set by the CSV import. Blank when there is none.",
                max_length=32,
                verbose_name="Option C picture",
            ),
        ),
        migrations.AddField(
            model_name="practicequestion",
            name="option_c_image_alt",
            field=models.CharField(
                blank=True,
                default="",
                help_text="What the picture shows, for a candidate who cannot see it. Needed whenever there is a picture.",
                max_length=200,
                verbose_name="Option C picture description",
            ),
        ),
        migrations.AddField(
            model_name="practicequestion",
            name="option_d_image",
            field=models.CharField(
                blank=True,
                default="",
                help_text="The picture's key, set by the CSV import. Blank when there is none.",
                max_length=32,
                verbose_name="Option D picture",
            ),
        ),
        migrations.AddField(
            model_name="practicequestion",
            name="option_d_image_alt",
            field=models.CharField(
                blank=True,
                default="",
                help_text="What the picture shows, for a candidate who cannot see it. Needed whenever there is a picture.",
                max_length=200,
                verbose_name="Option D picture description",
            ),
        ),
        migrations.AddField(
            model_name="practicequestion",
            name="stem_image",
            field=models.CharField(
                blank=True,
                default="",
                help_text="The picture's key, set by the CSV import. Blank when there is none.",
                max_length=32,
                verbose_name="Stem picture",
            ),
        ),
        migrations.AddField(
            model_name="practicequestion",
            name="stem_image_alt",
            field=models.CharField(
                blank=True,
                default="",
                help_text="What the picture shows, for a candidate who cannot see it. Needed whenever there is a picture.",
                max_length=200,
                verbose_name="Stem picture description",
            ),
        ),
        migrations.AlterField(
            model_name="practicequestion",
            name="option_a",
            field=models.TextField(blank=True, verbose_name="Option A"),
        ),
        migrations.AlterField(
            model_name="practicequestion",
            name="option_b",
            field=models.TextField(blank=True, verbose_name="Option B"),
        ),
        migrations.AlterField(
            model_name="practicequestion",
            name="option_c",
            field=models.TextField(blank=True, verbose_name="Option C"),
        ),
        migrations.AlterField(
            model_name="practicequestion",
            name="option_d",
            field=models.TextField(blank=True, verbose_name="Option D"),
        ),
        migrations.AddConstraint(
            model_name="practicequestion",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("option_a", ""), _negated=True),
                    models.Q(("option_a_image", ""), _negated=True),
                    _connector="OR",
                ),
                name="practice_q_option_a_has_words_or_a_picture",
            ),
        ),
        migrations.AddConstraint(
            model_name="practicequestion",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("option_b", ""), _negated=True),
                    models.Q(("option_b_image", ""), _negated=True),
                    _connector="OR",
                ),
                name="practice_q_option_b_has_words_or_a_picture",
            ),
        ),
        migrations.AddConstraint(
            model_name="practicequestion",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("option_c", ""), _negated=True),
                    models.Q(("option_c_image", ""), _negated=True),
                    _connector="OR",
                ),
                name="practice_q_option_c_has_words_or_a_picture",
            ),
        ),
        migrations.AddConstraint(
            model_name="practicequestion",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("option_d", ""), _negated=True),
                    models.Q(("option_d_image", ""), _negated=True),
                    _connector="OR",
                ),
                name="practice_q_option_d_has_words_or_a_picture",
            ),
        ),
        migrations.AddConstraint(
            model_name="practicequestion",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(
                        ("stem_image", ""),
                        models.Q(("stem_image_alt", ""), _negated=True),
                        _connector="OR",
                    ),
                    models.Q(
                        ("option_a_image", ""),
                        models.Q(("option_a_image_alt", ""), _negated=True),
                        _connector="OR",
                    ),
                    models.Q(
                        ("option_b_image", ""),
                        models.Q(("option_b_image_alt", ""), _negated=True),
                        _connector="OR",
                    ),
                    models.Q(
                        ("option_c_image", ""),
                        models.Q(("option_c_image_alt", ""), _negated=True),
                        _connector="OR",
                    ),
                    models.Q(
                        ("option_d_image", ""),
                        models.Q(("option_d_image_alt", ""), _negated=True),
                        _connector="OR",
                    ),
                ),
                name="practice_q_every_picture_is_described",
            ),
        ),
    ]
