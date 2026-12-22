"""The Ogun State and Standard cards print exactly what they printed before the Oyo sheet.

`docs/oyo-template.md`. `snapshots/ogun_card_text.json` is the text of these cards as
rendered on main before the Oyo State template was added (written by running this
module there with `WRITE_CARD_SNAPSHOT=1`). Each test renders the same cards on this
code and compares the text, word for word. Two schools: St Mary's on the Ogun card,
Grace on the Standard card.

Dates that move with the day the test runs (the release date, an age) are replaced
with a marker before comparing; nothing else is.
"""

import html as html_lib
import json
import os
import re
from pathlib import Path

from academics.models import TermName
from results import pdf
from results.models import ReleasedCard
from schools.tests.tenants import connected_to

from . import test_ogun_card as ogun_card_tests

SNAPSHOT = Path(__file__).parent / "snapshots" / "ogun_card_text.json"
FIRST, SECOND, THIRD = TermName.FIRST.value, TermName.SECOND.value, TermName.THIRD.value

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
MOVING = [
    re.compile(r"\b\d{1,2}(st|nd|rd|th)? (" + MONTHS + r"),? \d{4}\b"),
    re.compile(r"\b(" + MONTHS + r") \d{1,2},? \d{4}\b"),
    re.compile(r"\b\d{1,2}/\d{1,2}/\d{4}\b"),
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
]


def text_of(page: str) -> str:
    """The words a reader sees: no style, no tags, one space between words."""
    page = re.sub(r"<style.*?</style>", " ", page, flags=re.S)
    page = re.sub(r"<[^>]+>", " ", page)
    page = html_lib.unescape(page)
    words = " ".join(page.split())
    for pattern in MOVING:
        words = pattern.sub("<date>", words)
    return words


class TheOtherCardsAreUnchangedTests(ogun_card_tests.OgunCardSetUp):
    def setUp(self):
        super().setUp()
        self.release()
        self.release(self.grace)
        self.ogun_papers(SECOND, self.ada, "maths", 7, 7, 6, 50)
        self.ogun_papers(SECOND, self.bola, "maths", 5, 6, 4, 41)
        self.release(term_name=SECOND)
        self.ogun_papers(THIRD, self.ada, "maths", 9, 9, 9, 63)
        self.ogun_papers(THIRD, self.ada, "english", 8, 8, 8, 56)
        self.ogun_papers(THIRD, self.bola, "maths", 6, 7, 5, 44)
        self.ogun_papers(THIRD, self.bola, "english", 7, 6, 6, 40)
        self.release(term_name=THIRD)

    def rendered(self):
        out = {}
        for key, school, child, term_name in (
            ("ogun first term, Ada", self.stmarys, self.ada, FIRST),
            ("ogun first term, Bola", self.stmarys, self.bola, FIRST),
            ("ogun second term, Ada", self.stmarys, self.ada, SECOND),
            ("ogun third term, Ada", self.stmarys, self.ada, THIRD),
            ("ogun third term, Bola", self.stmarys, self.bola, THIRD),
            ("standard first term, Ngozi", self.grace, self.ngozi, FIRST),
        ):
            with connected_to(school):
                card = ReleasedCard.objects.get(student_membership_id=child.pk, term__name=term_name)
                out[key] = text_of(pdf.html_for(card))
        return out

    def test_the_rendered_text_is_what_main_rendered(self):
        now = self.rendered()
        if os.environ.get("WRITE_CARD_SNAPSHOT") == "1":
            SNAPSHOT.write_text(json.dumps(now, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        before = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
        self.assertEqual(sorted(now), sorted(before))
        for key in before:
            with self.subTest(card=key):
                self.assertEqual(now[key], before[key])
