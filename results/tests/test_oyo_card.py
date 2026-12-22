"""The Oyo State sheet as families and schools read it: the payload, the PDF, the page.

`docs/oyo-template.md`. Two schools in every test, on `test_oyo_sheet.OyoSetUp`:
St Mary's on the Oyo State template, Grace on the Standard card.
"""

import io
import re

from academics.models import StudentDetails
from results import cards, pdf
from schools.tests.tenants import connected_to

from . import test_oyo_sheet as oyo_sheet

FIRST, SECOND, THIRD = oyo_sheet.FIRST, oyo_sheet.SECOND, oyo_sheet.THIRD


def pages(html):
    from weasyprint import HTML

    return len(HTML(string=html).render().pages)


class TheSheetTests(oyo_sheet.OyoSetUp):
    def test_the_payload_carries_the_sheet_and_the_standard_card_does_not(self):
        self.marks(FIRST, self.ada, "maths", oyo_sheet.six(51), 49)
        self.marks(FIRST, self.ada, "english", oyo_sheet.six(60), 70)
        self.release()
        self.release(self.grace)

        body = self.payload_of(self.ada)
        theirs = self.fetch(self.their_principal, self.grace, self.ngozi).json()

        sheet = body["oyo"]
        maths = next(s for s in sheet["subjects"] if s["name"] == "Mathematics")
        self.assertEqual(maths["ca_60"], "51")
        self.assertEqual(maths["ca_30"], "25.5")
        self.assertEqual(maths["total"], "74.5")
        self.assertEqual(maths["grade"], "B2")
        self.assertIsNone(body["total_scored"])
        self.assertIsNone(theirs["oyo"])
        self.assertIsNotNone(theirs["total_scored"])

    def payload_of(self, child, term_name=FIRST):
        response = self.fetch(self.principal, self.stmarys, child, term_name)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def html_of(self, child, term_name=FIRST, school=None):
        school = school or self.stmarys
        with connected_to(school):
            card = cards.card_for(child, self.term_of(school, term_name))
            return pdf.html_for(card)

    def test_smoke_pdf(self):
        self.marks(FIRST, self.ada, "maths", oyo_sheet.six(51), 49)
        self.release()
        html = self.html_of(self.ada)
        self.assertIn("25.5", html)
        self.assertEqual(pages(html), 1)

    def test_a_blank_state_or_lga_of_origin_prints_as_a_blank_line_never_none(self):
        with connected_to(self.stmarys):
            StudentDetails.objects.create(
                student_membership_id=self.bola.pk, state_of_origin="Oyo", lga_of_origin="Ibadan North"
            )
        self.marks(FIRST, self.ada, "maths", oyo_sheet.six(51), 49)
        self.marks(FIRST, self.bola, "maths", oyo_sheet.six(40), 40)
        self.release()
        self.release(self.grace)

        ada, bola = self.payload_of(self.ada)["oyo"], self.payload_of(self.bola)["oyo"]
        html = self.html_of(self.ada)
        text = re.sub(r"<[^>]+>", " ", re.sub(r"<style.*?</style>", " ", html, flags=re.S))

        self.assertEqual((ada["state_of_origin"], ada["lga_of_origin"]), ("", ""))
        self.assertEqual((bola["state_of_origin"], bola["lga_of_origin"]), ("Oyo", "Ibadan North"))
        self.assertNotIn("None", text)
        self.assertIn('class="fill"', html)
        self.assertIn("Ibadan North", self.html_of(self.bola))
        self.assertNotIn("None", self.html_of(self.ngozi, school=self.grace))
