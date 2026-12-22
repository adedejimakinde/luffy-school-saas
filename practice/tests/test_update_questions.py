"""Correcting the words of questions already in the bank, and exporting them to do it
(`docs/cbt-practice.md`, `docs/maths.md`).

- **The update** matches a row by subject and exact current stem, changes only the cells
  filled in, never an answer (an `answer` column is refused whole), shows each change
  before and after, saves all or none, and can be undone even after a question was served.
- **The check names the cells with maths**, for the page to draw and judge.
- **The export** has the import's columns, and goes straight back through the update.
"""

import csv
import io

from django.db import connection

from accounts.models import User
from practice import exporting, importing
from practice.models import PracticeQuestion, QuestionImport
from practice.tests.fixtures import question

# The modules, not the classes: a class in this module's namespace is collected here too.
from . import test_admin as admin_tests
from . import test_picture_changes as picture_changes

LIST = admin_tests.LIST
EXPORT = LIST + "export/"
STATE = admin_tests.STATE
sheet = picture_changes.sheet
FORMULA = r"Evaluate \(\frac{3}{4} + \frac{1}{8}\)"


class UpdatingTheWordsTests(picture_changes.UpdateSetUp):
    def test_only_the_cells_filled_in_change_and_the_answer_never_does(self):
        q = question(status="draft", stem="What is 2x?")
        other = question("chemistry", status="draft", stem="What is 2x?")
        before, others = self.values(q), self.values(other)
        record = self.update(sheet(
            ["subject", "current_stem", "stem", "option_a", "option_b", "explanation", "topic"],
            ["Biology", "  What is 2x?  ", r"What is \(x^2\)?", r"\(\sqrt{x}\)", "", r"\[x \times x\]", ""],
        ))
        after = self.values(q)
        self.assertEqual({name for name in after if after[name] != before[name]}, {"stem", "option_a", "explanation"})
        self.assertEqual(after["stem"], r"What is \(x^2\)?")
        self.assertEqual(after["answer"], "C")
        self.assertEqual(self.values(other), others)
        self.assertEqual((record.kind, record.updated, record.pictures), ("update", 1, 0))
        self.assertEqual(record.changes[0]["fields"]["option_a"], [before["option_a"], r"\(\sqrt{x}\)"])

    def test_the_preview_shows_each_change_before_and_after_and_names_the_maths(self):
        q = question(status="draft", stem="Old stem")
        report = self.offer(sheet(
            ["subject", "current_stem", "stem", "option_b", "option_c", "explanation"],
            ["biology", "Old stem", r"New \(x\)", "plain words", r"\(\ce{H2O}\)", q.explanation],
        ))
        (update,) = report["updates"]
        self.assertEqual(update["parts"], [
            {"field": "stem", "label": "Question", "text": True, "old": "Old stem", "new": r"New \(x\)", "right": False},
            {"field": "option_b", "label": "Option B", "text": True, "old": q.option_b, "new": "plain words", "right": False},
            {"field": "option_c", "label": "Option C", "text": True, "old": q.option_c, "new": r"\(\ce{H2O}\)", "right": True},
        ])
        self.assertEqual(report["maths"], [
            {"row": 2, "column": "stem", "text": r"New \(x\)"},
            {"row": 2, "column": "option_c", "text": r"\(\ce{H2O}\)"},
        ])

    def test_a_row_that_matches_no_question_or_more_than_one_is_a_problem(self):
        question(status="draft", stem="Asked twice?")
        question(status="draft", stem="Asked twice?", n=2)
        before = list(PracticeQuestion.objects.order_by("pk").values())
        report = self.offer(sheet(
            ["subject", "current_stem", "option_a"],
            ["biology", "Asked twice?", "new"],
            ["biology", "Never asked?", "new"],
            ["biology", "", "new"],
        ))
        texts = self.texts(report)
        for line in (
            "Row 2, current_stem: matches 2 questions in Biology",
            "Row 3, current_stem: matches no question in Biology",
            "Row 4, current_stem: is blank",
        ):
            self.assertIn(line, texts)
        self.assertFalse(report["ready"])
        self.assertEqual(self.confirm(report["version"]).status_code, 422)
        self.assertEqual(list(PracticeQuestion.objects.order_by("pk").values()), before)

    def test_a_file_with_an_answer_column_is_refused_whole(self):
        q = question(status="draft")
        before = self.values(q)
        for answer in ("A", ""):
            with self.subTest(answer=answer):
                report = self.offer(sheet(
                    ["subject", "current_stem", "option_a", "Answer"], ["biology", q.stem, "new words", answer],
                ))
                self.assertIn("never changes an answer", self.texts(report))
                self.assertEqual(report["updates"], [])
                self.assertFalse(report["ready"])
                self.assertEqual(self.confirm(report["version"]).status_code, 422)
        self.assertEqual(self.values(q), before)

    def test_the_exported_answer_must_still_agree_with_the_bank(self):
        q = question(status="draft")
        columns = ["subject", "current_stem", "option_a", "answer_in_bank"]
        report = self.offer(sheet(columns, ["biology", q.stem, "new words", "A"]))
        self.assertIn("Row 2, answer_in_bank: says 'A', but the question's answer is C", self.texts(report))
        self.assertFalse(report["ready"])
        self.update(sheet(columns, ["biology", q.stem, "new words", "c"]))
        q.refresh_from_db()
        self.assertEqual((q.option_a, q.answer), ("new words", "C"))

    def test_a_new_stem_may_not_be_another_questions(self):
        first, second, third = (question(status="draft", n=n) for n in (1, 2, 3))
        report = self.offer(sheet(
            ["subject", "current_stem", "stem"],
            ["biology", first.stem, second.stem.upper()],
            ["biology", second.stem, "A new stem"],
            ["biology", third.stem, "a  new STEM"],
        ))
        texts = self.texts(report)
        self.assertIn("Row 2, stem: is already the stem of another question in Biology", texts)
        self.assertIn("Row 4, stem: is the same as row 3's new stem", texts)

    def test_a_question_can_recapitalise_its_own_stem(self):
        q = question(status="draft", stem="what is this?")
        self.update(sheet(["subject", "current_stem", "stem"], ["biology", q.stem, "What is this?"]))
        q.refresh_from_db()
        self.assertEqual(q.stem, "What is this?")

    def test_the_options_must_still_differ(self):
        q = question(status="draft")
        report = self.offer(sheet(["subject", "current_stem", "option_a"], ["biology", q.stem, q.option_b]))
        self.assertIn("The four options must all be different.", self.texts(report))

    def test_the_same_words_with_other_line_endings_change_nothing(self):
        q = question(status="draft", explanation="One.\r\nTwo.")
        report = self.offer(sheet(["subject", "current_stem", "explanation"], ["biology", q.stem, "One.\nTwo."]))
        self.assertEqual((report["updates"], report["unchanged"], report["ready"]), ([], 1, False))

    def test_an_update_of_words_is_undone_even_after_the_question_was_served(self):
        q = question(stem="Served?", first_served_on="2026-12-01")
        before = self.values(q)
        record = self.update(sheet(
            ["subject", "current_stem", "stem", "option_d", "explanation"],
            ["biology", "Served?", "Served already?", "new words", "new why"],
        ))
        entry = self.listed(record)
        self.assertEqual((entry["can_undo"], entry["why_not"]), (True, ""))
        response = self.undo(record)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.values(q), before)

    def test_words_changed_by_hand_since_are_not_overwritten_but_new_line_endings_are_not_a_change(self):
        q = question(status="draft")
        record = self.update(sheet(["subject", "current_stem", "explanation"], ["biology", q.stem, "One.\nTwo."]))
        # As the question's own page saves it, untouched.
        PracticeQuestion.objects.filter(pk=q.pk).update(explanation="One.\r\nTwo.")
        self.assertTrue(self.listed(record)["can_undo"])
        PracticeQuestion.objects.filter(pk=q.pk).update(explanation="Corrected by hand.")
        response = self.undo(record)
        self.assertEqual(response.status_code, 409)
        self.assertIn("were changed again since", response.json()["detail"])


class AddPreviewTests(picture_changes.UpdateSetUp):
    def test_the_preview_has_every_row_with_its_explanation_and_names_the_maths_to_be_saved(self):
        question(status="draft", stem=FORMULA)
        rows = "".join(
            admin_tests.csv_row(stem=f"Question {n}: \\(x^{n}\\)") for n in range(importing.PEEK_ROWS + 2)
        )
        self.stage("questions.csv", (admin_tests.HEADER + rows + admin_tests.csv_row(stem=FORMULA)).encode())
        report = self.report()
        connection.set_schema_to_public()
        self.assertEqual(len(report["peek"]), importing.PEEK_ROWS + 3, "every row, not only the first")
        self.assertEqual(report["peek"][0]["explanation"], "Red cells carry oxygen.")
        self.assertEqual(report["maths"][0], {"row": 2, "column": "stem", "text": r"Question 0: \(x^0\)"})
        self.assertEqual(len(report["maths"]), importing.PEEK_ROWS + 2, "a skipped row is not saved, so not checked")


def read_csv(data):
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))


class ExportTests(picture_changes.UpdateSetUp):
    def export(self, subject="biology"):
        response = self.get(f"{EXPORT}?subject={subject}")
        connection.set_schema_to_public()
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn(f'attachment; filename="practice-{subject}.csv"', response["Content-Disposition"])
        return response.content

    def test_a_subject_is_exported_with_the_imports_columns(self):
        q = question(
            status="live", stem="The price is ₦500 or $2: \\(x\\)?\nSay which.", option_a="-5", option_b="=1+1",
        )
        pictured = self.pictured(stem="Second?")
        question("chemistry", stem="Not exported")
        data = self.export()
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"), "a byte order mark")
        first, second = read_csv(data)
        self.assertEqual(list(first), list(exporting.COLUMNS))
        self.assertLessEqual(set(importing.COLUMNS) - {"answer"}, set(exporting.COLUMNS))
        self.assertLessEqual(set(importing.PICTURE_COLUMNS), set(exporting.COLUMNS))
        self.assertNotIn("answer", exporting.COLUMNS)
        self.assertEqual((first["subject"], first["current_stem"], first["stem"]), ("Biology", q.stem, q.stem))
        self.assertEqual((first["option_a"], first["option_b"]), ("'-5", "'=1+1"), "never run as a formula")
        self.assertEqual((first["answer_in_bank"], first["status"], first["reviewed_on"]), ("C", "live", "2026-11-30"))
        self.assertEqual((second["current_stem"], second["stem_image"], second["stem_image_alt"]),
                         (pictured.stem, "", "A labelled cell"))

    def test_an_export_sent_straight_back_changes_nothing_and_a_corrected_one_only_that(self):
        first = question(status="draft", stem="=x, what is x?", option_a="-5", option_b="'quoted'")
        second = self.pictured(stem="Second?")
        before, second_before = self.values(first), self.values(second)
        data = self.export()
        report = self.offer(data)
        self.assertEqual((report["problems"], report["updates"], report["unchanged"]), ([], [], 2))

        rows = read_csv(data)
        rows[0]["option_c"] = "'-7"
        rows[1]["explanation"] = r"Because \(x^2\)."
        corrected = sheet(exporting.COLUMNS, *([row[c] for c in exporting.COLUMNS] for row in rows)).decode()
        record = self.update(corrected.encode("utf-8-sig"))
        self.assertEqual(record.updated, 2)
        self.assertEqual(self.values(first), {**before, "option_c": "-7"})
        self.assertEqual(self.values(second), {**second_before, "explanation": r"Because \(x^2\)."})

    def test_the_selected_questions_are_exported(self):
        first, _, third = (question(status="draft", n=n) for n in (1, 2, 3))
        response = self.post(LIST, {"action": "export_selected", "_selected_action": [first.pk, third.pk]})
        connection.set_schema_to_public()
        self.assertEqual([row["current_stem"] for row in read_csv(response.content)], [first.stem, third.stem])

    def test_the_list_offers_the_export_of_a_subject_and_only_to_a_staff_superuser(self):
        question()
        page = self.get(LIST).content.decode()
        self.assertIn("Export all for a subject as CSV", page)
        self.assertIn("Export selected as CSV", page)
        self.assertEqual(self.get(f"{EXPORT}?subject=knitting").status_code, 302)
        for who in (self.staff, User.objects.create_user("plain", "a-long-password-2")):
            self.client.force_login(who)
            with self.subTest(who=who.username):
                response = self.get(f"{EXPORT}?subject=biology")
                self.assertIn(response.status_code, (302, 403))
                self.assertNotIn(b"current_stem", response.content)
        self.assertEqual(QuestionImport.objects.count(), 0)
