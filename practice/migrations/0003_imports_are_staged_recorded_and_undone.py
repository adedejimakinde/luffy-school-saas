# The staged import (`practice/staging.py`, `docs/cbt-practice.md`, "Questions: the admin").
# Uploads wait in their own tables for a day; each import done is recorded, and each
# question links to the import that made it. Both new question fields are added blank:
# every question already in the bank keeps no import and no date it was first served,
# so nothing about it changes.

import django.db.models.deletion
import practice.models
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("practice", "0002_a_question_and_its_options_can_carry_a_picture"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="practicequestion",
            name="first_served_on",
            field=models.DateField(
                blank=True,
                editable=False,
                null=True,
                verbose_name="First put in a paper",
            ),
        ),
        migrations.CreateModel(
            name="QuestionImport",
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
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("file_names", models.JSONField(default=list)),
                ("created", models.PositiveIntegerField(default=0)),
                ("skipped", models.PositiveIntegerField(default=0)),
                ("pictures", models.PositiveIntegerField(default=0)),
                ("picture_keys", models.JSONField(default=list)),
                ("undone_at", models.DateTimeField(blank=True, null=True)),
                ("removed", models.PositiveIntegerField(default=0)),
                (
                    "by",
                    models.ForeignKey(
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "undone_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ["-created_at", "-id"],
            },
        ),
        migrations.AddField(
            model_name="practicequestion",
            name="source_import",
            field=models.ForeignKey(
                blank=True,
                editable=False,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="questions",
                to="practice.questionimport",
                verbose_name="Imported in",
            ),
        ),
        migrations.CreateModel(
            name="StagedImport",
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
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "expires_at",
                    models.DateTimeField(default=practice.models._staged_until),
                ),
                ("version", models.PositiveIntegerField(default=1)),
                ("report", models.JSONField(blank=True, null=True)),
                ("report_version", models.PositiveIntegerField(default=0)),
                ("thumbs", models.JSONField(blank=True, default=dict)),
                (
                    "user",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="StagedFile",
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
                ("upload_id", models.UUIDField(unique=True)),
                ("name", models.CharField(max_length=255)),
                ("size", models.PositiveIntegerField()),
                ("chunks", models.PositiveIntegerField()),
                (
                    "role",
                    models.CharField(
                        blank=True,
                        choices=[
                            ("csv", "CSV of questions"),
                            ("pictures", "Zip of pictures"),
                            ("bundle", "Zip with the CSV and the pictures"),
                        ],
                        max_length=8,
                    ),
                ),
                ("csv_name", models.CharField(blank=True, max_length=255)),
                ("data", models.BinaryField(blank=True, null=True)),
                ("complete", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
                (
                    "staging",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="files",
                        to="practice.stagedimport",
                    ),
                ),
            ],
            options={
                "ordering": ["completed_at", "id"],
            },
        ),
        migrations.CreateModel(
            name="StagedChunk",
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
                ("index", models.PositiveIntegerField()),
                ("data", models.BinaryField()),
                (
                    "file",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="pieces",
                        to="practice.stagedfile",
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=("file", "index"), name="practice_staged_chunk_once"
                    )
                ],
            },
        ),
    ]
