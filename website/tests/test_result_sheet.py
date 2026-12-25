"""The free result sheets in Excel (`website.tool_sheet`, `scripts/result_sheet.py`): the page, and the files.

The files are held harder than the page, because a spreadsheet is opened by a teacher and read by nobody
here. Each is what the script writes, cell by cell, with its figures already worked out in it, so a phone
that only shows a file shows them too. Each uses functions every spreadsheet has, and nothing in one is a
macro, a password or a link to another file.
"""

import html
import importlib.util
import re
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from django.conf import settings
from django.test import SimpleTestCase
from openpyxl import load_workbook

from tests.test_budget import STATIC
from website import tool_sheet, tools
from website.tests.sitemaps import sitemap_xml
from website.tests.test_homepage import BANNED, SITE, visible_text, words
from website.tests.test_seo import DASHES, SchoolSetUp, meta, structured

PATH = tool_sheet.PATH


def the_script():
    spec = importlib.util.spec_from_file_location("result_sheet", Path(settings.BASE_DIR) / "scripts/result_sheet.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    return script


SCRIPT = the_script()
KINDS = tuple(SCRIPT.KINDS)

#: Every function in the files. All are in Excel 2007, LibreOffice and Google Sheets.
FUNCTIONS = {
    "AVERAGE", "COUNT", "COUNTIF", "IF", "INDEX", "ISNUMBER", "LEFT", "MAX", "MID", "MIN", "MOD", "OR", "RIGHT", "ROUND",
    "SUM", "SUMPRODUCT", "TEXT",
}


def cells(sheet):
    """Everything about a sheet that a teacher meets: what is in each cell, how it is shown and whether it is locked."""
    held = {
        cell.coordinate: (cell.value, cell.number_format, cell.protection.locked, cell.fill.fgColor.rgb, cell.font.b)
        for row in sheet.iter_rows() for cell in row
    }
    rules = sorted((str(rule.sqref), rule.type, rule.formula1, rule.formula2) for rule in sheet.data_validations.dataValidation)
    hidden = sorted(letter for letter, column in sheet.column_dimensions.items() if column.hidden)
    return held, rules, hidden, sorted(map(str, sheet.merged_cells.ranges)), sheet.protection.sheet, sheet.print_area


class TheFilesTests(SimpleTestCase):
    def committed(self, kind, **how):
        return load_workbook(SCRIPT.path(kind), **how)

    def test_each_is_what_the_script_writes(self):
        for kind in KINDS:
            fresh = BytesIO()
            SCRIPT.build(kind).save(fresh)
            fresh, held = load_workbook(fresh), self.committed(kind)
            self.assertEqual(held.sheetnames, fresh.sheetnames)
            self.assertEqual({name: each.attr_text for name, each in held.defined_names.items()},
                             {name: each.attr_text for name, each in fresh.defined_names.items()})
            for name in fresh.sheetnames:
                with self.subTest(kind=kind, sheet=name):
                    self.assertEqual(cells(held[name]), cells(fresh[name]), "run `python scripts/result_sheet.py`, then work it out")

    def test_each_has_its_figures_worked_out_in_it(self):
        """The one child in the file, added up here and read there."""
        for kind in KINDS:
            about, book = SCRIPT.KINDS[kind], self.committed(kind, data_only=True)
            grade = lambda mark: [(letter, remark) for start, letter, remark in about["grades"] if mark >= start][-1]  # noqa: E731, B023
            with self.subTest(kind=kind):
                for name, scores in zip(about["subjects"], about["scores"]):
                    row = [book[name][f"{letter}{SCRIPT.FIRST}"].value for letter in "FGHIJ"]
                    self.assertEqual(row, [sum(scores), sum(scores), grade(sum(scores))[0], "1st", grade(sum(scores))[1]], name)
                card = book["Report card"]
                self.assertEqual(card["B3"].value, SCRIPT.EXAMPLE[0])
                totals = [sum(scores) for scores in about["scores"]]
                shown = [cell.value for row in card.iter_rows() for cell in row if cell.value is not None]
                self.assertIn(f"{sum(totals) / len(totals):.2f}%", shown)
                self.assertIn("1st of 1", shown)
                self.assertEqual([value for sheet in book for row in sheet.iter_rows() for cell in row
                                  if isinstance(value := cell.value, str) and re.match(r"#(REF|DIV|N/A|NAME|VALUE|NUM|NULL)", value)], [])

    def test_a_subject_the_child_does_not_offer_is_left_off_the_card(self):
        about, card = SCRIPT.KINDS["sss"], self.committed("sss", data_only=True)["Report card"]
        listed = [card[f"A{row}"].value for row in range(10, 10 + len(about["subjects"]))]
        self.assertEqual([name for name in listed if name], list(about["subjects"][:len(about["scores"])]))
        self.assertLess(len(about["scores"]), len(about["subjects"]))

    def test_the_two_secondary_scales_are_the_calculators(self):
        """One school asks both tools, so they have to agree (`website.tools`)."""
        for kind, said in (("jss", tools.JSS_SCALE), ("sss", tools.SSS_SCALE)):
            (_, lowest, _), *rest = SCRIPT.KINDS[kind]["grades"]
            best, *others = reversed([(letter, start) for start, letter, _ in rest])
            line = ", ".join([f"{best[0]} {best[1]} and above", *(f"{letter} {start}" for letter, start in others),
                              f"{lowest} below {rest[0][0]}"])
            self.assertEqual(line, said)

    def test_each_uses_only_functions_every_spreadsheet_has(self):
        used = set()
        for kind in KINDS:
            for sheet in self.committed(kind):
                for row in sheet.iter_rows():
                    for cell in row:
                        if isinstance(cell.value, str) and cell.value.startswith("="):
                            # The words between quotation marks are not functions.
                            used |= set(re.findall(r"([A-Z][A-Z0-9.]*)\(", re.sub(r'"[^"]*"', "", cell.value)))
        self.assertEqual(used, FUNCTIONS)

    def test_no_macro_no_password_no_link_out_and_small(self):
        for kind in KINDS:
            with self.subTest(kind=kind), ZipFile(SCRIPT.path(kind)) as file:
                names = file.namelist()
                self.assertFalse([name for name in names if re.search(r"vba|externalLink|macro|connections", name, re.I)], names)
                for name in names:
                    if name.startswith("xl/worksheets/sheet"):
                        self.assertNotRegex(file.read(name).decode(), r"<sheetProtection[^>]*(?:password|hashValue)=")
                self.assertRegex(file.read("docProps/core.xml").decode(), r"<dc:creator[^>]*>Classnode</dc:creator>")
                self.assertLess(SCRIPT.path(kind).stat().st_size, 130 * 1000)

    def test_a_blank_is_a_blank_and_never_nought(self):
        """The rule the page is about, in the formulas themselves."""
        book = self.committed("jss")
        self.assertEqual(book["Mathematics"]["F7"].value, '=IF(COUNT(C7:E7)=3,SUM(C7:E7),"")')
        self.assertIn('"-"', book["Broadsheet"]["C7"].value)
        self.assertRegex(book["Broadsheet"]["P7"].value, r'^=IF\(OR\(COUNT\(C7:N7\)=0,COUNTIF\(C7:N7,"-"\)>0\),"",SUM\(C7:N7\)\)$')


class ThePageTests(SchoolSetUp):
    def setUp(self):
        super().setUp()
        self.page = self.get(PATH).content.decode()
        self.main = self.page.split('<main id="main">', 1)[1].split("</main>", 1)[0]

    def test_its_head_is_complete_and_starts_with_what_is_searched_for(self):
        (title,) = [html.unescape(t) for t in re.findall(r"<title>([^<]*)</title>", self.page)]
        (description,) = meta(self.page, "name", "description")
        self.assertTrue(title.startswith("School Result Sheet Template in Excel"), title)
        self.assertLessEqual(len(title), 60)
        self.assertLess(len(description), 155)
        self.assertEqual(re.findall(r'<link rel="canonical" href="([^"]*)">', self.page), [f"https://{SITE}{PATH}"])
        self.assertEqual(sitemap_xml(self.get).count(f"<loc>https://{SITE}{PATH}</loc>"), 1)
        (h1,) = re.findall(r"<h1\b[^>]*>(.*?)</h1>", self.page, flags=re.S)
        self.assertIn("school result sheet template in excel", words(h1).lower())

    def test_each_file_is_a_plain_link_to_a_file_that_is_there(self):
        links = re.findall(r'<a class="btn [^"]*" href="([^"]+)" download="([^"]+)">([^<]+)</a>', self.main)
        self.assertEqual([(name, label) for _, name, label in links], [(name, label) for label, _, name in tool_sheet.FILES])
        self.assertEqual({path for _, path, _ in tool_sheet.FILES},
                         {str(SCRIPT.path(kind).relative_to(STATIC)) for kind in KINDS})
        for (href, _, _), (_, path, _) in zip(links, tool_sheet.FILES):
            self.assertTrue((STATIC / path).exists(), path)
            self.assertIn(Path(path).stem, href)

    def test_the_formulas_are_printed_as_they_are_typed(self):
        shown = [html.unescape(code) for code in re.findall(r"<code>(.*?)</code>", self.main, flags=re.S)]
        self.assertEqual(shown, [formula for _, formula, _ in tool_sheet.FORMULAS])
        answers = dict(tool_sheet.FAQ)
        by_name = {what: formula for what, formula, _ in tool_sheet.FORMULAS}
        self.assertIn(by_name["Position"], answers["How do I calculate position in Excel?"])
        self.assertIn(by_name["Average"], answers["How do I calculate a student's average in Excel?"])

    def test_the_questions_are_the_structured_data_word_for_word(self):
        shown = [(html.unescape(q), html.unescape(a)) for q, a in re.findall(
            r"<details>\s*<summary>(.*?)</summary>\s*<p>(.*?)</p>\s*</details>", self.main, flags=re.S)]
        (faq,) = [node for node in structured(self.page)["@graph"] if node["@type"] == "FAQPage"]
        self.assertEqual([(q["name"], q["acceptedAnswer"]["text"]) for q in faq["mainEntity"]], shown)
        self.assertEqual(len(shown), 6)

    def test_the_picture_is_a_demo_schools_lazy_and_small(self):
        (image,) = re.findall(r"<img\b[^>]*>", self.main)
        self.assertIn('loading="lazy"', image)
        self.assertIn("a demo school", image)
        for file, _ in tool_sheet.PICTURE.files:
            self.assertLess((STATIC / file).stat().st_size, 60 * 1000)

    def test_the_writing_rules_hold(self):
        text = visible_text("<body>" + self.main)
        self.assertNotRegex(self.main, DASHES)
        self.assertNotIn("!", text)
        self.assertNotIn("?", visible_text("<body>" + self.main, questions=False))
        for word in BANNED:
            self.assertNotRegex(text.lower(), rf"(?<![a-z]){re.escape(word)}(?![a-z])", word)
