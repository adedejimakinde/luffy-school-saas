"""State and LGA of origin on a child's record: the form, the import, the printed blank.

`docs/oyo-template.md`. Both optional. Two schools in every test, on the details
fixture (`test_student_details`) and the roll import fixture (`test_roll_import`),
imported by module so their tests are not collected twice.
"""

from academics.models import StudentDetails
from accounts.models import Membership
from schools.tests.tenants import connected_to

from accounts.tests import test_roll_import as roll_import
from . import test_student_details as student_details


class TheRecordTests(student_details.DetailsSetUp):
    def test_the_office_records_them_and_reads_them_back(self):
        response = self.put(self.admin, self.ada, state_of_origin=" Oyo ", lga_of_origin="Ibadan North")

        self.assertEqual(response.status_code, 200, response.content)
        body = self.get(self.admin, self.ada).json()
        self.assertEqual((body["state_of_origin"], body["lga_of_origin"]), ("Oyo", "Ibadan North"))

    def test_absent_leaves_them_and_blank_clears_them(self):
        self.put(self.admin, self.ada, state_of_origin="Oyo", lga_of_origin="Ibadan North")
        self.put(self.admin, self.ada, sex="female")
        kept = self.get(self.admin, self.ada).json()
        self.put(self.admin, self.ada, state_of_origin="", lga_of_origin="")
        cleared = self.get(self.admin, self.ada).json()

        self.assertEqual((kept["state_of_origin"], kept["lga_of_origin"]), ("Oyo", "Ibadan North"))
        self.assertEqual((cleared["state_of_origin"], cleared["lga_of_origin"]), ("", ""))

    def test_a_child_with_none_reads_blank_never_none(self):
        body = self.get(self.admin, self.emeka).json()
        self.assertEqual((body["state_of_origin"], body["lga_of_origin"]), ("", ""))

    def test_too_long_is_refused_with_a_sentence(self):
        response = self.put(self.admin, self.ada, state_of_origin="O" * 41)
        self.assertEqual(response.status_code, 422, response.content)
        self.assertIn("state of origin", response.json()["detail"])

    def test_the_other_school_cannot_write_them(self):
        response = self.put(self.their_admin, self.ada, host=student_details.THEIR_HOST, state_of_origin="Oyo")
        self.assertIn(response.status_code, (403, 404))
        with connected_to(self.stmarys):
            self.assertFalse(StudentDetails.objects.filter(student_membership_id=self.ada.pk).exclude(state_of_origin="").exists())


class TheImportTests(roll_import.RollImportSetUp):
    def test_the_import_reads_the_two_columns_and_a_blank_is_blank(self):
        body = self.post(roll_import.FILE, self.admin, roll_import.workbook(
            ["Chike Obi", "JSS 1A", "0100", "", "", "", "", "", "", "Oyo", "Ogbomosho North"],
            ["Ngozi Abah", "JSS 1B", "0101"],
        )).json()

        self.assertEqual((body["admitted"], body["problems"]), (2, []))
        chike = Membership.objects.get(school=self.stmarys, reference="0100")
        ngozi = Membership.objects.get(school=self.stmarys, reference="0101")
        with connected_to(self.stmarys):
            row = StudentDetails.objects.get(student_membership_id=chike.pk)
            theirs = StudentDetails.objects.filter(student_membership_id=ngozi.pk).first()
        self.assertEqual((row.state_of_origin, row.lga_of_origin), ("Oyo", "Ogbomosho North"))
        self.assertTrue(theirs is None or (theirs.state_of_origin, theirs.lga_of_origin) == ("", ""))
        with connected_to(self.grace):
            self.assertFalse(StudentDetails.objects.exclude(state_of_origin="").exists())

    def test_the_template_names_the_two_columns(self):
        from accounts import bulk

        headings = [heading for _, heading in bulk.TEMPLATE_COLUMNS]
        self.assertEqual(headings[-2:], ["State of origin", "LGA of origin"])
