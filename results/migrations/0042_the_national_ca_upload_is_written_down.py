"""The national CA upload is written down, and the CA it covered stops changing.

`docs/national-ca.md`. Four records, append-only at both layers like every other
record in this app (`docs/operating-rules.md` rule 3):

- `NationalCaUpload` and its cells: a class's CA for a term went up to the exam
  bodies' portal, and which child's which paper it covered;
- `NationalCaReopen`: the principal reopened one, with a reason;
- `PriorSchoolCa`: CA a child earned at the school they came from.

And one lock: a mark on a CA paper (any paper not named Exam) that an upload
covers, and that no reopen has released, refuses INSERT, UPDATE and DELETE. It
asks the upload's own cells, never the child's class now (rule 1). The service
refuses first with a sentence (`gradebook.services`); this is what holds for a
shell, an import or a bulk `.update()`. An UPDATE that changes nothing about the
mark (a version step the gradebook's own trigger makes) passes.

Each trigger's sentence names its table and the operation, so a test can name
the refusal rather than accept any (#89).
"""

import django.db.models.deletion
from django.db import migrations, models


#: Is this child's mark on this paper covered by an upload nobody has reopened?
#: Only papers not named Exam are CA (`results.broadsheet._is_exam`, the rule the
#: cards and the broadsheet split on), and only the paper's own term counts.
CA_LOCK = """
CREATE OR REPLACE FUNCTION gradebook_scores_stop_at_national_upload() RETURNS trigger AS $$
DECLARE
    subject gradebook_score%ROWTYPE;
    uploaded_class text;
BEGIN
    IF TG_OP = 'UPDATE'
       AND NEW.value = OLD.value
       AND NEW.assessment_id = OLD.assessment_id
       AND NEW.student_membership_id = OLD.student_membership_id THEN
        RETURN NEW;
    END IF;
    IF TG_OP = 'INSERT' THEN
        subject := NEW;
    ELSE
        subject := OLD;
    END IF;

    SELECT u.class_group_name INTO uploaded_class
    FROM results_nationalcauploadcell c
    JOIN results_nationalcaupload u ON u.id = c.upload_id
    JOIN gradebook_assessment a ON a.id = c.assessment_id
    WHERE c.assessment_id = subject.assessment_id
      AND c.student_membership_id = subject.student_membership_id
      AND a.term_id = u.term_id
      AND lower(btrim(a.name)) <> 'exam'
      AND NOT EXISTS (SELECT 1 FROM results_nationalcareopen r WHERE r.upload_id = u.id)
    LIMIT 1;

    IF uploaded_class IS NOT NULL THEN
        RAISE EXCEPTION
            'this CA mark was uploaded to the national portal with %; past CA must '
            'not be altered and % is not allowed until the principal reopens it.',
            uploaded_class, TG_OP
            USING ERRCODE = 'restrict_violation';
    END IF;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER gradebook_scores_stop_at_national_upload
BEFORE INSERT OR UPDATE OR DELETE ON gradebook_score
FOR EACH ROW EXECUTE FUNCTION gradebook_scores_stop_at_national_upload();
"""

CA_LOCK_DROP = """
DROP TRIGGER IF EXISTS gradebook_scores_stop_at_national_upload ON gradebook_score;
DROP FUNCTION IF EXISTS gradebook_scores_stop_at_national_upload();
"""


class Migration(migrations.Migration):

    dependencies = [
        ("academics", "0009_a_child_has_national_ids_and_a_school_its_numbers"),
        ("results", "0041_a_decision_may_say_graduated"),
        # The lock reads `gradebook_assessment` and sits on `gradebook_score`.
        ("gradebook", "0008_the_release_trigger_asks_the_card"),
    ]

    operations = [
        migrations.CreateModel(
            name="NationalCaUpload",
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
                ("class_group_name", models.CharField(max_length=64)),
                ("term_label", models.CharField(max_length=64)),
                ("marked_by_id", models.PositiveBigIntegerField()),
                ("marked_by_name", models.CharField(max_length=255)),
                ("at", models.DateTimeField(auto_now_add=True)),
                (
                    "class_group",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="academics.classgroup",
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
                "ordering": ["-at", "-id"],
            },
        ),
        migrations.CreateModel(
            name="NationalCaReopen",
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
                ("by_id", models.PositiveBigIntegerField()),
                ("by_name", models.CharField(max_length=255)),
                ("reason", models.TextField()),
                ("at", models.DateTimeField(auto_now_add=True)),
                (
                    "upload",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="reopen",
                        to="results.nationalcaupload",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="NationalCaUploadCell",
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
                ("assessment_id", models.PositiveBigIntegerField()),
                ("student_membership_id", models.PositiveBigIntegerField()),
                (
                    "upload",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="cells",
                        to="results.nationalcaupload",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="PriorSchoolCa",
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
                    "student_membership_id",
                    models.PositiveBigIntegerField(db_index=True),
                ),
                ("student_name", models.CharField(max_length=255)),
                ("session", models.CharField(max_length=9)),
                (
                    "term_name",
                    models.CharField(
                        choices=[
                            ("first", "First term"),
                            ("second", "Second term"),
                            ("third", "Third term"),
                        ],
                        max_length=16,
                    ),
                ),
                ("subject_id", models.PositiveBigIntegerField(blank=True, null=True)),
                ("subject_name", models.CharField(max_length=100)),
                ("ca_total", models.PositiveSmallIntegerField()),
                ("ca_maximum", models.PositiveSmallIntegerField()),
                ("previous_school_name", models.CharField(max_length=200)),
                (
                    "previous_school_nsin",
                    models.CharField(blank=True, default="", max_length=64),
                ),
                (
                    "teacher_name",
                    models.CharField(blank=True, default="", max_length=255),
                ),
                ("recorded_by_id", models.PositiveBigIntegerField()),
                ("recorded_by_name", models.CharField(max_length=255)),
                ("at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "ordering": ["-session", "term_name", "subject_name", "-at", "-id"],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(("session__regex", "^[0-9]{4}/[0-9]{4}$")),
                        name="a_prior_ca_session_is_a_session",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            ("term_name__in", ["first", "second", "third"])
                        ),
                        name="a_prior_ca_term_is_a_term",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("ca_maximum__gte", 1)),
                        name="a_prior_ca_is_out_of_something",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("ca_total__lte", models.F("ca_maximum"))),
                        name="a_prior_ca_fits_its_maximum",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("previous_school_name__regex", "\\S")),
                        name="a_prior_ca_names_its_school",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("subject_name__regex", "\\S")),
                        name="a_prior_ca_names_its_subject",
                    ),
                ],
            },
        ),
        migrations.AddIndex(
            model_name="nationalcaupload",
            index=models.Index(
                fields=["term", "class_group"], name="results_nat_term_id_79909e_idx"
            ),
        ),
        migrations.AddConstraint(
            model_name="nationalcareopen",
            constraint=models.CheckConstraint(
                condition=models.Q(("reason__regex", "\\S")),
                name="a_ca_reopen_says_why",
            ),
        ),
        migrations.AddIndex(
            model_name="nationalcauploadcell",
            index=models.Index(
                fields=["assessment_id", "student_membership_id"],
                name="results_nat_assessm_b88e9c_idx",
            ),
        ),
        migrations.AddConstraint(
            model_name="nationalcauploadcell",
            constraint=models.UniqueConstraint(
                fields=("upload", "assessment_id", "student_membership_id"),
                name="an_upload_covers_a_cell_once",
            ),
        ),
    
        migrations.RunSQL(
            sql="""
CREATE OR REPLACE FUNCTION results_national_ca_uploads_are_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION
        'results_nationalcaupload is append-only; % is not allowed. It says a class''s CA went up to the national portal, by whom and when.',
        TG_OP
        USING ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER results_national_ca_uploads_append_only
BEFORE UPDATE OR DELETE ON results_nationalcaupload
FOR EACH ROW EXECUTE FUNCTION results_national_ca_uploads_are_append_only();
""",
            reverse_sql="""
DROP TRIGGER IF EXISTS results_national_ca_uploads_append_only ON results_nationalcaupload;
DROP FUNCTION IF EXISTS results_national_ca_uploads_are_append_only();
""",
        ),
        migrations.RunSQL(
            sql="""
CREATE OR REPLACE FUNCTION results_national_ca_upload_cells_are_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION
        'results_nationalcauploadcell is append-only; % is not allowed. It says which CA an upload covered.',
        TG_OP
        USING ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER results_national_ca_upload_cells_append_only
BEFORE UPDATE OR DELETE ON results_nationalcauploadcell
FOR EACH ROW EXECUTE FUNCTION results_national_ca_upload_cells_are_append_only();
""",
            reverse_sql="""
DROP TRIGGER IF EXISTS results_national_ca_upload_cells_append_only ON results_nationalcauploadcell;
DROP FUNCTION IF EXISTS results_national_ca_upload_cells_are_append_only();
""",
        ),
        migrations.RunSQL(
            sql="""
CREATE OR REPLACE FUNCTION results_national_ca_reopens_are_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION
        'results_nationalcareopen is append-only; % is not allowed. It says who reopened uploaded CA, and why.',
        TG_OP
        USING ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER results_national_ca_reopens_append_only
BEFORE UPDATE OR DELETE ON results_nationalcareopen
FOR EACH ROW EXECUTE FUNCTION results_national_ca_reopens_are_append_only();
""",
            reverse_sql="""
DROP TRIGGER IF EXISTS results_national_ca_reopens_append_only ON results_nationalcareopen;
DROP FUNCTION IF EXISTS results_national_ca_reopens_are_append_only();
""",
        ),
        migrations.RunSQL(
            sql="""
CREATE OR REPLACE FUNCTION results_prior_school_ca_is_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION
        'results_priorschoolca is append-only; % is not allowed. It is a child''s CA from the school they came from, kept as history.',
        TG_OP
        USING ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER results_prior_school_ca_append_only
BEFORE UPDATE OR DELETE ON results_priorschoolca
FOR EACH ROW EXECUTE FUNCTION results_prior_school_ca_is_append_only();
""",
            reverse_sql="""
DROP TRIGGER IF EXISTS results_prior_school_ca_append_only ON results_priorschoolca;
DROP FUNCTION IF EXISTS results_prior_school_ca_is_append_only();
""",
        ),
        migrations.RunSQL(sql=CA_LOCK, reverse_sql=CA_LOCK_DROP),
    ]
