"""The name as on the birth certificate: the student form and the import.

Two schools in every test, on the details fixture (`test_student_details`) and
the roll import fixture (`test_roll_import`), imported by module so their tests
are not collected twice.
"""

from academics.models import StudentDetails
from accounts.models import Membership
from accounts.tests import test_roll_import as roll_import
from schools.tests.tenants import connected_to

from . import test_student_details as student_details

FIELD = "name_as_on_birth_certificate"


class TheRecordTests(student_details.DetailsSetUp):
    def theirs_has_none(self):
        with connected_to(self.grace):
            self.assertFalse(StudentDetails.objects.exclude(name_as_on_birth_certificate="").exists())

    def test_it_is_kept_as_typed_but_for_the_spaces(self):
        response = self.put(self.admin, self.ada, **{FIELD: "  ADAEZE  Chi-Obi  o'Neil "})

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.get(self.admin, self.ada).json()[FIELD], "ADAEZE Chi-Obi o'Neil")
        self.theirs_has_none()

    def test_a_save_without_it_keeps_it_and_blank_clears_it(self):
        self.put(self.admin, self.ada, **{FIELD: "Adaeze Obi"})
        self.put(self.admin, self.ada, sex="female")
        kept = self.get(self.admin, self.ada).json()[FIELD]
        self.put(self.admin, self.ada, **{FIELD: ""})
        cleared = self.get(self.admin, self.ada).json()[FIELD]

        self.assertEqual((kept, cleared), ("Adaeze Obi", ""))
        self.theirs_has_none()

    def test_too_long_is_refused_with_a_sentence(self):
        response = self.put(self.admin, self.ada, **{FIELD: "A" * 201})

        self.assertEqual(response.status_code, 422, response.content)
        self.assertIn("birth certificate", response.json()["detail"])
        self.theirs_has_none()

    def test_the_other_school_cannot_write_it(self):
        response = self.put(self.their_admin, self.ada, host=student_details.THEIR_HOST, **{FIELD: "Not Theirs"})

        self.assertIn(response.status_code, (403, 404))
        with connected_to(self.stmarys):
            self.assertFalse(StudentDetails.objects.exclude(name_as_on_birth_certificate="").exists())


class TheImportTests(roll_import.RollImportSetUp):
    HEADINGS = ["Full name", "Class group", "Reference", "Name as on birth certificate"]

    def test_the_import_reads_the_column_and_a_blank_is_blank(self):
        body = self.post(roll_import.FILE, self.admin, roll_import.workbook(
            ["Chike Obi", "JSS 1A", "0100", "Chukwuemeka Obi"],
            ["Ngozi Abah", "JSS 1B", "0101"],
            headings=self.HEADINGS,
        )).json()

        self.assertEqual((body["admitted"], body["problems"]), (2, []))
        chike = Membership.objects.get(school=self.stmarys, reference="0100")
        ngozi = Membership.objects.get(school=self.stmarys, reference="0101")
        with connected_to(self.stmarys):
            named = StudentDetails.objects.get(student_membership_id=chike.pk).name_as_on_birth_certificate
            blank = StudentDetails.objects.filter(student_membership_id=ngozi.pk).first()
        self.assertEqual(named, "Chukwuemeka Obi")
        self.assertTrue(blank is None or blank.name_as_on_birth_certificate == "")
        with connected_to(self.grace):
            self.assertFalse(StudentDetails.objects.exclude(name_as_on_birth_certificate="").exists())

    def test_a_second_file_fills_a_blank_and_keeps_what_is_recorded(self):
        first = roll_import.workbook(["Chike Obi", "JSS 1A", "0100"], headings=self.HEADINGS)
        self.post(roll_import.FILE, self.admin, first)
        fill = roll_import.workbook(["Chike Obi", "JSS 1A", "0100", "Chukwuemeka Obi"], headings=self.HEADINGS)
        self.post(roll_import.FILE, self.admin, fill)
        other = roll_import.workbook(["Chike Obi", "JSS 1A", "0100", "Someone Else"], headings=self.HEADINGS)
        self.post(roll_import.FILE, self.admin, other)

        chike = Membership.objects.get(school=self.stmarys, reference="0100")
        with connected_to(self.stmarys):
            row = StudentDetails.objects.get(student_membership_id=chike.pk)
        self.assertEqual(row.name_as_on_birth_certificate, "Chukwuemeka Obi")
        with connected_to(self.grace):
            self.assertFalse(StudentDetails.objects.exists())

    def test_the_template_has_the_column_and_says_how_to_fill_it(self):
        from accounts import bulk

        self.assertIn(("name_as_on_birth_certificate", "Name as on birth certificate"), bulk.TEMPLATE_COLUMNS)
        self.assertTrue(any("exactly as the certificate has it" in line for line in bulk._HOW_TO))
