"""The CA ledger's records, and what a submitted sheet locks. `docs/ca-ledger.md`.

Four append-only tables (submission, its terms, its reopen, and the session chosen
for a repeated year), the class year on CA from a previous school, and three locks
that ask what a submission in force carried, never where a student sits today:

- a CA mark in the sheet's subject and one of its terms (INSERT, UPDATE, DELETE);
- CA from a previous school in that subject (INSERT, the only write it has);
- the session chosen for a year the sheet carries (INSERT, the same).

The service refuses first with a sentence; these hold for a shell, an import or a
bulk update.
"""

import django.db.models.deletion
from django.db import migrations, models


KEEP = """
CREATE OR REPLACE FUNCTION @FUNCTION@() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION
        '@TABLE@ is append-only; % is not allowed. @SAYS@',
        TG_OP
        USING ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER @FUNCTION@
BEFORE UPDATE OR DELETE ON @TABLE@
FOR EACH ROW EXECUTE FUNCTION @FUNCTION@();
"""
UNKEEP = """
DROP TRIGGER IF EXISTS @FUNCTION@ ON @TABLE@;
DROP FUNCTION IF EXISTS @FUNCTION@();
"""


def _append_only(table, function, says):
    """`(forwards, backwards)` for a trigger refusing UPDATE and DELETE on `table`."""
    return tuple(
        sql.replace("@FUNCTION@", function).replace("@TABLE@", table).replace("@SAYS@", says)
        for sql in (KEEP, UNKEEP)
    )


APPEND_ONLY = (
    _append_only(
        "results_casheetsubmission", "results_ca_sheets_are_append_only",
        "It says which CA sheet was submitted, by whom and when.",
    ),
    _append_only(
        "results_casheetterm", "results_ca_sheet_terms_are_append_only",
        "It says what CA a submitted sheet carried.",
    ),
    _append_only(
        "results_casheetreopen", "results_ca_sheet_reopens_are_append_only",
        "It says who reopened a submitted CA sheet, and why.",
    ),
    _append_only(
        "results_cayearchoice", "results_ca_year_choices_are_append_only",
        "It says which session of a repeated year was chosen, by whom and why.",
    ),
)

#: Is this mark CA that a submitted sheet carried, and nobody has reopened? Any
#: paper not named Exam is CA, the rule `results.broadsheet._is_exam` keeps.
MARK_LOCK = """
CREATE OR REPLACE FUNCTION gradebook_scores_stop_at_ca_sheet() RETURNS trigger AS $$
DECLARE
    subject gradebook_score%ROWTYPE;
    sheet text;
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

    SELECT s.class_group_name INTO sheet
    FROM results_casheetterm t
    JOIN results_casheetsubmission s ON s.id = t.submission_id
    JOIN gradebook_assessment a ON a.id = subject.assessment_id
    WHERE t.student_membership_id = subject.student_membership_id
      AND t.term_id = a.term_id
      AND s.subject_id = a.subject_id
      AND lower(btrim(a.name)) <> 'exam'
      AND NOT EXISTS (SELECT 1 FROM results_casheetreopen r WHERE r.submission_id = s.id)
    LIMIT 1;

    IF sheet IS NOT NULL THEN
        RAISE EXCEPTION
            'this CA mark is on a submitted CA sheet for %; % is not allowed until '
            'the principal reopens it.',
            sheet, TG_OP
            USING ERRCODE = 'restrict_violation';
    END IF;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER gradebook_scores_stop_at_ca_sheet
BEFORE INSERT OR UPDATE OR DELETE ON gradebook_score
FOR EACH ROW EXECUTE FUNCTION gradebook_scores_stop_at_ca_sheet();
"""
MARK_UNLOCK = """
DROP TRIGGER IF EXISTS gradebook_scores_stop_at_ca_sheet ON gradebook_score;
DROP FUNCTION IF EXISTS gradebook_scores_stop_at_ca_sheet();
"""

#: CA from a previous school: a new row would add to or replace what the sheet
#: carried. A row that says it is a JSS year cannot reach a WAEC sheet, nor an SS
#: year a NECO one; a row that does not say is stopped by either.
PRIOR_LOCK = """
CREATE OR REPLACE FUNCTION results_prior_ca_stops_at_ca_sheet() RETURNS trigger AS $$
DECLARE
    sheet text;
BEGIN
    SELECT s.class_group_name INTO sheet
    FROM results_casheetterm t
    JOIN results_casheetsubmission s ON s.id = t.submission_id
    WHERE t.student_membership_id = NEW.student_membership_id
      AND (s.subject_id = NEW.subject_id OR lower(btrim(s.subject_name)) = lower(btrim(NEW.subject_name)))
      AND (NEW.class_year = '' OR (NEW.class_year LIKE 'jss%') = (s.exam = 'neco'))
      AND NOT EXISTS (SELECT 1 FROM results_casheetreopen r WHERE r.submission_id = s.id)
    LIMIT 1;
    IF sheet IS NOT NULL THEN
        RAISE EXCEPTION
            'this subject is on a submitted CA sheet for %; CA from a previous school '
            'is not added to it (% refused) until the principal reopens it.',
            sheet, TG_OP
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER results_prior_ca_stops_at_ca_sheet
BEFORE INSERT ON results_priorschoolca
FOR EACH ROW EXECUTE FUNCTION results_prior_ca_stops_at_ca_sheet();
"""
PRIOR_UNLOCK = """
DROP TRIGGER IF EXISTS results_prior_ca_stops_at_ca_sheet ON results_priorschoolca;
DROP FUNCTION IF EXISTS results_prior_ca_stops_at_ca_sheet();
"""

CHOICE_LOCK = """
CREATE OR REPLACE FUNCTION results_ca_year_choice_stops_at_ca_sheet() RETURNS trigger AS $$
DECLARE
    sheet text;
BEGIN
    SELECT s.class_group_name INTO sheet
    FROM results_casheetterm t
    JOIN results_casheetsubmission s ON s.id = t.submission_id
    WHERE t.student_membership_id = NEW.student_membership_id
      AND t.class_year = NEW.class_year
      AND NOT EXISTS (SELECT 1 FROM results_casheetreopen r WHERE r.submission_id = s.id)
    LIMIT 1;
    IF sheet IS NOT NULL THEN
        RAISE EXCEPTION
            'this year is on a submitted CA sheet for %; its session is not changed '
            '(% refused) until the principal reopens it.',
            sheet, TG_OP
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER results_ca_year_choice_stops_at_ca_sheet
BEFORE INSERT ON results_cayearchoice
FOR EACH ROW EXECUTE FUNCTION results_ca_year_choice_stops_at_ca_sheet();
"""
CHOICE_UNLOCK = """
DROP TRIGGER IF EXISTS results_ca_year_choice_stops_at_ca_sheet ON results_cayearchoice;
DROP FUNCTION IF EXISTS results_ca_year_choice_stops_at_ca_sheet();
"""


class Migration(migrations.Migration):

    dependencies = [
        ("academics", "0010_a_term_has_an_open_day_and_a_child_an_origin"),
        ("gradebook", "0009_a_paper_says_what_it_is_on_the_oyo_sheet"),
        ("results", "0043_the_oyo_state_sheet"),
    ]

    operations = [
        migrations.CreateModel(
            name="CaSheetReopen",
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
            ],
        ),
        migrations.CreateModel(
            name="CaSheetSubmission",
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
                    "exam",
                    models.CharField(
                        choices=[("waec", "WAEC CASS"), ("neco", "NECO BECE")],
                        max_length=8,
                    ),
                ),
                ("class_group_name", models.CharField(max_length=64)),
                ("session", models.CharField(max_length=9)),
                ("subject_name", models.CharField(max_length=100)),
                ("marked_by_id", models.PositiveBigIntegerField()),
                ("marked_by_name", models.CharField(max_length=255)),
                ("at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "ordering": ["-at", "-id"],
            },
        ),
        migrations.CreateModel(
            name="CaSheetTerm",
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
                ("student_membership_id", models.PositiveBigIntegerField()),
                ("student_name", models.CharField(max_length=255)),
                (
                    "class_year",
                    models.CharField(
                        choices=[
                            ("jss1", "JSS 1"),
                            ("jss2", "JSS 2"),
                            ("jss3", "JSS 3"),
                            ("ss1", "SS 1"),
                            ("ss2", "SS 2"),
                            ("ss3", "SS 3"),
                        ],
                        max_length=4,
                    ),
                ),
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
                ("term_id", models.PositiveBigIntegerField(blank=True, null=True)),
                (
                    "score",
                    models.DecimalField(
                        blank=True, decimal_places=2, max_digits=7, null=True
                    ),
                ),
                (
                    "maximum",
                    models.DecimalField(
                        blank=True, decimal_places=2, max_digits=7, null=True
                    ),
                ),
                (
                    "source_school",
                    models.CharField(blank=True, default="", max_length=200),
                ),
            ],
        ),
        migrations.CreateModel(
            name="CaYearChoice",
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
                ("student_membership_id", models.PositiveBigIntegerField()),
                ("student_name", models.CharField(max_length=255)),
                (
                    "class_year",
                    models.CharField(
                        choices=[
                            ("jss1", "JSS 1"),
                            ("jss2", "JSS 2"),
                            ("jss3", "JSS 3"),
                            ("ss1", "SS 1"),
                            ("ss2", "SS 2"),
                            ("ss3", "SS 3"),
                        ],
                        max_length=4,
                    ),
                ),
                ("session", models.CharField(max_length=9)),
                ("reason", models.TextField()),
                ("by_id", models.PositiveBigIntegerField()),
                ("by_name", models.CharField(max_length=255)),
                ("at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "ordering": ["-at", "-id"],
            },
        ),
        migrations.AddField(
            model_name="priorschoolca",
            name="class_year",
            field=models.CharField(
                blank=True,
                choices=[
                    ("jss1", "JSS 1"),
                    ("jss2", "JSS 2"),
                    ("jss3", "JSS 3"),
                    ("ss1", "SS 1"),
                    ("ss2", "SS 2"),
                    ("ss3", "SS 3"),
                ],
                db_default="",
                default="",
                max_length=4,
            ),
        ),
        migrations.AddConstraint(
            model_name="priorschoolca",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    (
                        "class_year__in",
                        ["", "jss1", "jss2", "jss3", "ss1", "ss2", "ss3"],
                    )
                ),
                name="a_prior_ca_year_is_a_class_year",
            ),
        ),
        migrations.AddField(
            model_name="casheetsubmission",
            name="class_group",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="academics.classgroup",
            ),
        ),
        migrations.AddField(
            model_name="casheetsubmission",
            name="subject",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="gradebook.subject",
            ),
        ),
        migrations.AddField(
            model_name="casheetreopen",
            name="submission",
            field=models.OneToOneField(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="reopen",
                to="results.casheetsubmission",
            ),
        ),
        migrations.AddField(
            model_name="casheetterm",
            name="submission",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="terms",
                to="results.casheetsubmission",
            ),
        ),
        migrations.AddIndex(
            model_name="cayearchoice",
            index=models.Index(
                fields=["student_membership_id", "class_year"],
                name="ca_year_choice_of_a_student",
            ),
        ),
        migrations.AddConstraint(
            model_name="cayearchoice",
            constraint=models.CheckConstraint(
                condition=models.Q(("reason__regex", "\\S")),
                name="a_ca_year_choice_says_why",
            ),
        ),
        migrations.AddConstraint(
            model_name="cayearchoice",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("class_year__in", ["jss1", "jss2", "jss3", "ss1", "ss2", "ss3"])
                ),
                name="a_ca_year_choice_is_a_class_year",
            ),
        ),
        migrations.AddIndex(
            model_name="casheetsubmission",
            index=models.Index(
                fields=["class_group", "session", "exam"], name="ca_sheet_of_a_class"
            ),
        ),
        migrations.AddConstraint(
            model_name="casheetsubmission",
            constraint=models.CheckConstraint(
                condition=models.Q(("exam__in", ["waec", "neco"])),
                name="a_ca_sheet_is_waec_or_neco",
            ),
        ),
        migrations.AddConstraint(
            model_name="casheetreopen",
            constraint=models.CheckConstraint(
                condition=models.Q(("reason__regex", "\\S")),
                name="a_ca_sheet_reopen_says_why",
            ),
        ),
        migrations.AddIndex(
            model_name="casheetterm",
            index=models.Index(
                fields=["student_membership_id", "term_id"],
                name="ca_sheet_term_of_a_student",
            ),
        ),
        migrations.AddConstraint(
            model_name="casheetterm",
            constraint=models.UniqueConstraint(
                fields=("submission", "student_membership_id", "session", "term_name"),
                name="a_ca_sheet_carries_a_term_once",
            ),
        ),
        migrations.AddConstraint(
            model_name="casheetterm",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("maximum__isnull", True), ("score__isnull", True)),
                    models.Q(("maximum__gt", 0), ("score__isnull", False)),
                    _connector="OR",
                ),
                name="a_submitted_ca_is_out_of_something",
            ),
        ),
        *[migrations.RunSQL(sql=up, reverse_sql=down) for up, down in APPEND_ONLY],
        migrations.RunSQL(sql=MARK_LOCK, reverse_sql=MARK_UNLOCK),
        migrations.RunSQL(sql=PRIOR_LOCK, reverse_sql=PRIOR_UNLOCK),
        migrations.RunSQL(sql=CHOICE_LOCK, reverse_sql=CHOICE_UNLOCK),
    ]
