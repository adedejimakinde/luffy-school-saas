"""Every place an Oyo State result is shown or exported: no figure out of 200, ever.

`docs/oyo-template.md`. The exam is stored at weight 2 so that the percentage the
card is ranked on is CA /30 + Exam; the subject's raw sum is then out of 200 and a
card's out of 200 per subject. Those sums are the machine's, and none of them may
reach a school, a parent or an exam body. Each test renders an output for an Oyo
school and fails if any of them, or a "marks obtained" figure, is in it. Two schools:
St Mary's on the Oyo State template, Grace on the Standard card.

The marks are chosen so that every forbidden figure is a number nothing else on the
outputs is: Ada's Mathematics sums to 149 of 200 and her card to 322 of 400.
"""

import io
import json
import re
import tempfile
from pathlib import Path

from openpyxl import load_workbook

from academics import national
from accounts.models import Membership, Role
from gradebook.models import Subject
from results import broadsheet, broadsheet_api, broadsheet_files, cards, checker, national_ca, ogun, pdf
from results.models import CardTemplate
from schools.tests.tenants import connected_to

from . import test_card_api as card_api
from . import test_oyo_sheet as oyo_sheet

FIRST, SECOND, THIRD = oyo_sheet.FIRST, oyo_sheet.SECOND, oyo_sheet.THIRD

#: `(child, subject) -> (six parts' total, exam)`.
MARKS = {
    ("ada", "maths"): (51, 49),  # 149 of 200; 74.5 of 100
    ("ada", "english"): (47, 63),  # 173 of 200; 86.5
    ("bola", "maths"): (38, 52),  # 142 of 200; 71
    ("bola", "english"): (44, 58),  # 160 of 200; 80
}
#: Every figure out of 200 or 400 above, and the two "out of" figures themselves.
FORBIDDEN = ("149", "173", "142", "160", "322", "302", "200", "400")


def words(page: str) -> str:
    page = re.sub(r"<style.*?</style>", " ", page, flags=re.S)
    return " ".join(re.sub(r"<[^>]+>", " ", page).split())


def shown(body):
    """A JSON body without its ids: a row's id is a database key, not a figure
    anybody reads, and one can be 160 by chance."""
    if isinstance(body, dict):
        return {k: shown(v) for k, v in body.items() if k != "id" and not k.endswith("_id")}
    if isinstance(body, list):
        return [shown(v) for v in body]
    return body


def pages(html):
    from weasyprint import HTML

    return len(HTML(string=html).render().pages)


class NoFigureOutOf200Tests(oyo_sheet.OyoSetUp):
    def setUp(self):
        super().setUp()
        Membership.objects.filter(pk=self.ada.pk).update(reference="SM/001")
        Membership.objects.filter(pk=self.bola.pk).update(reference="SM/002")
        for (who, subject), (parts, exam) in MARKS.items():
            self.marks(FIRST, getattr(self, who), subject, oyo_sheet.six(parts), exam)

    def assertNoFigureOutOf200(self, text, where):
        found = [n for n in FORBIDDEN if re.search(rf"(?<![\d.]){n}(?![\d]|\.\d)", text)]
        self.assertEqual(found, [], f"{where} carries a figure out of 200: {found}")
        self.assertNotIn("marks obtained", text.lower(), f"{where} prints a marks obtained figure")
        self.assertNotRegex(text, r"/\s*200\b", where)

    def test_the_figures_the_sums_are_ranked_on_are_out_of_200(self):
        """The control: the forbidden figures are really in the frozen sums, so a
        test that finds none of them is a test of the outputs, not of the marks."""
        self.release()
        card = self.card(self.ada)
        self.assertEqual((card.total_scored, card.total_available), (322, 400))
        self.assertEqual(self.line(self.ada, "maths").total_scored, 149)

    def test_the_sheet_the_family_page_and_the_checker(self):
        self.release()
        self.release(self.grace)
        with connected_to(self.stmarys):
            slips = checker.print_slips(
                self.sheet_of(), actor=self.principal, admission_number="SM/001"
            ).slips
            html = pdf.html_for(self.card_obj(self.ada))
        family = self.fetch(self.mama, self.stmarys, self.ada)
        self.client.logout()
        checked = self.client.post(
            "/api/results/check/", {"admission_number": "SM/001", "pin": slips[0].pin},
            content_type="application/json", HTTP_HOST=card_api.HOST, REMOTE_ADDR="10.0.0.1",
        )
        theirs = self.fetch(self.their_principal, self.grace, self.ngozi).json()

        self.assertEqual(family.status_code, 200, family.content)
        self.assertEqual(checked.status_code, 200, checked.content)
        self.assertEqual(checked.json(), family.json(), "the checker is the family page's payload")
        self.assertNoFigureOutOf200(json.dumps(shown(family.json())), "the family page")
        self.assertNoFigureOutOf200(words(html), "the report sheet PDF")
        self.assertIn("25.5", words(html))
        # Grace's Standard card still says what it always has.
        self.assertEqual((theirs["total_scored"], theirs["total_available"]), (90, 100))

    def test_the_broadsheet_on_screen_in_the_pdf_and_in_excel(self):
        for released in (False, True):
            with self.subTest(released=released):
                if released:
                    self.release()
                with connected_to(self.stmarys):
                    sheet = broadsheet.build(self.group_of(self.stmarys), self.term_of(self.stmarys, FIRST))
                    screen = broadsheet_api.payload(sheet).dict()
                    printed = words(broadsheet_files.html_for(sheet, "A4"))
                    with tempfile.TemporaryDirectory() as folder:
                        path = Path(folder) / "sheet.xlsx"
                        broadsheet_files.write_xlsx(sheet, path, title="Broadsheet")
                        book = load_workbook(path)
                cells = " ".join(
                    str(c.value) for row in book.active.iter_rows() for c in row if c.value is not None
                )
                self.assertEqual(screen["template"], "oyo")
                self.assertNoFigureOutOf200(json.dumps(shown(screen)), "the broadsheet page")
                self.assertNoFigureOutOf200(printed, "the broadsheet PDF")
                self.assertNoFigureOutOf200(cells, "the broadsheet Excel file")

                labels = [c["label"] for c in screen["columns"] if c["subject"] == "Mathematics"]
                self.assertEqual(
                    labels, ["Att", "NB", "OD", "TB", "ST", "TT", "CA /60", "CA /30", "Exam", "Total", "Grade"]
                )
                ada = next(r for r in screen["rows"] if r["name"] == "Ada Obi")
                maths = [i for i, c in enumerate(screen["columns"]) if c["subject"] == "Mathematics"]
                self.assertEqual(
                    [ada["cells"][i] for i in maths][6:], ["51", "25.5", "49", "74.5", "B2"]
                )
                self.assertEqual(ada["total"], "161", "the subjects' totals out of 100, added")
                self.assertIn("25.5", cells.split())

        with connected_to(self.grace):
            theirs = broadsheet.build(self.group_of(self.grace), self.term_of(self.grace, FIRST))
        self.assertEqual(theirs.template, "standard")
        self.assertEqual([c.label for c in theirs.columns], ["CA", "Exam", "%"])

    def test_the_national_ca_export_its_check_and_its_csv(self):
        with connected_to(self.stmarys):
            national.set_school_numbers_as(self.principal, self.stmarys, nsin="NS0001")
            group, term = self.group_of(self.stmarys), self.term_of(self.stmarys, FIRST)
            before = national_ca.readiness(term, [group])
        self.release()
        with connected_to(self.stmarys):
            after = national_ca.readiness(term, [group])
            export = national_ca.build_export(term, [group])
            csv_text = national_ca.write_csv(export).decode("utf-8-sig")
            book = load_workbook(io.BytesIO(national_ca.write_xlsx(export, title="CA")))
        cells = " ".join(str(c.value) for row in book.active.iter_rows() for c in row if c.value is not None)

        def told(problems):
            return " ".join([p.title for p in problems] + [str(i) for p in problems for i in p.items])

        self.assertNoFigureOutOf200(told(before), "the readiness check")
        self.assertNoFigureOutOf200(told(after), "the readiness check")
        self.assertNoFigureOutOf200(csv_text, "the national CA CSV")
        self.assertNoFigureOutOf200(cells, "the national CA Excel file")
        total, maximum = export.columns.index("CA total"), export.columns.index("CA maximum")
        ada = next(r for r in export.rows if r[7] == "Ada Obi" and r[8] == "Mathematics")
        self.assertEqual((str(ada[total]), ada[maximum]), ("25.5", 30))
        self.assertNotIn("Exam", export.columns)
        with connected_to(self.grace):
            theirs = national_ca.build_export(self.term_of(self.grace, FIRST), [self.group_of(self.grace)])
        self.assertEqual(theirs.columns.count("CA total"), 1)

    # -- helpers ---------------------------------------------------------------

    def sheet_of(self):
        from results.models import ResultSheet

        return ResultSheet.objects.get(class_group_id=self.group_id, term_id=self.terms[FIRST])

    def card_obj(self, child, term_name=FIRST):
        return cards.card_for(child, self.term_of(self.stmarys, term_name))


#: Seventeen subjects, the most a senior class takes, with the longest real names.
SEVENTEEN = (
    "Mathematics", "English", "Basic Science", "Basic Technology", "Civic Education",
    "Cultural and Creative Arts", "Christian Religious Studies", "Agricultural Science",
    "Business Studies", "Computer Studies", "French", "Yoruba", "History",
    "Home Economics", "Physical and Health Education", "Social Studies", "Security Education",
)


class SeventeenSubjectsTests(oyo_sheet.OyoSetUp):
    def setUp(self):
        super().setUp()
        with connected_to(self.stmarys):
            for n, name in enumerate(SEVENTEEN[2:]):
                self.subjects[f"s{n}"] = Subject.objects.create(name=name, code=f"S{n:02d}").pk
            # Choosing the sheet again gives the new subjects its papers.
            ogun.set_template_as(self.principal, self.stmarys, CardTemplate.OYO)
        self.keys = list(self.subjects)
        self.assertEqual(len(self.keys), 17)

    def mark_all(self, term_name):
        for n, key in enumerate(self.keys):
            self.marks(term_name, self.ada, key, oyo_sheet.six(41 + n), 40 + n)
            self.marks(term_name, self.bola, key, oyo_sheet.six(35 + n), 30 + n)

    def html_of(self, term_name):
        with connected_to(self.stmarys):
            return pdf.html_for(cards.card_for(self.ada, self.term_of(self.stmarys, term_name)))

    def test_the_first_term_sheet_with_17_subjects_is_one_page(self):
        self.mark_all(FIRST)
        self.release()
        self.release(self.grace)
        html = self.html_of(FIRST)
        self.assertIn("Security Education", html)
        self.assertEqual(pages(html), 1)

    def test_the_third_term_sheet_with_17_subjects_is_one_page(self):
        for term_name in (FIRST, SECOND, THIRD):
            self.mark_all(term_name)
            self.release(term_name=term_name)
        html = self.html_of(THIRD)
        for heading in ("Cum.", "C.Gr", "Security Education", "Promotion"):
            self.assertIn(heading, html)
        self.assertEqual(pages(html), 1)
        self.release(self.grace)
        self.assertIsNone(self.fetch(self.their_principal, self.grace, self.ngozi).json()["oyo"])
