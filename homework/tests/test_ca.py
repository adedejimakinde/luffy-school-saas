"""Marks into CA: scaled and rounded, shown first, and written only when confirmed."""

from gradebook import services as gradebook
from gradebook.models import Assessment, PaperPart, Score
from homework.models import SentToCA, SentToCALine
from schools.models import School
from schools.tests.tenants import connected_to

from . import base


class SendToCaTests(base.HomeworkSetUp):
    def setUp(self):
        super().setUp()
        self.post_id = self.marked(self.stmarys, self.teacher, {self.ada: (self.ada_mother, 7), self.bola: (self.bola_father, 0)})
        self.their_post = self.marked(self.grace, self.their_teacher, {self.ngozi: (self.their_parent, 5)})

    def marked(self, school, user, marks, **what):
        post_id = self.posted(school=school, max_mark=15, **what)
        for child, (parent, mark) in marks.items():
            self.ok(self.send_in(parent, child, post_id, school=school), 201)
            self.ok(self.mark(user, post_id, child, mark, school=school))
        return post_id

    def preview(self, user=None, *, post_id=None, part=None, existing="keep", school=None):
        school = school or self.stmarys
        return self.staff_ask(
            "post", f"posts/{post_id or self.post_id}/ca/preview/", user or self.teacher,
            {"part_id": part or self.ca[school.pk], "existing": existing}, school=school,
        )

    def send(self, body, user=None, *, post_id=None, confirm=False, school=None, part=None):
        shown = {line["id"]: {k: line[k] for k in ("earned", "mark", "current", "version")} for line in body["lines"]}
        return self.staff_ask(
            "post", f"posts/{post_id or self.post_id}/ca/send/", user or self.teacher,
            {"part_id": part or body["part"]["id"], "existing": body["existing"], "shown": shown, "confirm_replace": confirm},
            school=school,
        )

    def column(self, school=None, part=None):
        school = school or self.stmarys
        with connected_to(school):
            return dict(Score.objects.filter(assessment_id=part or self.ca[school.pk])
                        .values_list("student_membership_id", "value"))

    def test_marks_are_scaled_rounded_half_up_and_written_only_when_sent(self):
        body = self.ok(self.preview())
        lines = {line["name"]: (line["earned"], line["mark"], line["current"], line["will"]) for line in body["lines"]}
        # 7 of 15 is 9.33 of 20, and 0 is a mark somebody was given.
        self.assertEqual(lines, {"Ada Obi": (7, 9, None, "new"), "Bola Eze": (0, 0, None, "new")})
        self.assertEqual(self.column(), {}, "a preview writes nothing")
        self.assertEqual(self.rows(SentToCA), [])

        self.ok(self.send(body))
        self.assertEqual(self.column(), {self.ada.pk: 9, self.bola.pk: 0})
        self.assertEqual(self.column(self.grace), {}, "nothing moved at Grace")
        theirs = self.ok(self.preview(self.their_teacher, post_id=self.their_post, school=self.grace))
        self.ok(self.send(theirs, self.their_teacher, post_id=self.their_post, school=self.grace))
        self.assertEqual(self.column(self.grace), {self.ngozi.pk: 7}, "5 of 15 is 6.67 of 20")

    def test_a_half_goes_up(self):
        with connected_to(self.stmarys):
            Assessment.objects.filter(pk=self.ca[self.stmarys.pk]).update(max_score=15)
        for mark, wanted in ((9, 9), (15, 15), (1, 1)):
            self.ok(self.mark(self.teacher, self.post_id, self.ada, mark))
            line = next(x for x in self.ok(self.preview())["lines"] if x["name"] == "Ada Obi")
            self.assertEqual(line["mark"], wanted)
        ten = self.marked(self.stmarys, self.teacher, {self.ada: (self.ada_mother, 1)})
        with connected_to(self.stmarys):
            Assessment.objects.filter(pk=self.ca[self.stmarys.pk]).update(max_score=20)
            part = Assessment.objects.create(term_id=self.term_id(), subject_id=self.maths[self.stmarys.pk],
                                             name="Out of 30 halves", max_score=30, position=99).pk
        for mark, wanted in ((1, 2), (2, 4)):
            self.ok(self.mark(self.teacher, ten, self.ada, mark))
            self.assertEqual(self.line(ten, part)["mark"], wanted)
        # 3 of 10 into a part of 5 is 1.5, and goes to 2; 1 of 10 is 0.5, and goes to 1.
        with connected_to(self.stmarys):
            five = Assessment.objects.create(term_id=self.term_id(), subject_id=self.maths[self.stmarys.pk],
                                             name="Quiz", max_score=5, position=100).pk
        post_id = self.posted(max_mark=10)
        self.ok(self.send_in(self.ada_mother, self.ada, post_id), 201)
        for mark, wanted in ((1, 1), (3, 2), (2, 1), (4, 2), (5, 3)):
            with self.subTest(mark=mark):
                self.ok(self.mark(self.teacher, post_id, self.ada, mark))
                self.assertEqual(self.line(post_id, five)["mark"], wanted)

    def term_id(self):
        from academics.models import Term

        return Term.objects.get(is_current=True).pk

    def line(self, post_id, part):
        body = self.ok(self.preview(post_id=post_id, part=part))
        return next(x for x in body["lines"] if x["name"] == "Ada Obi")

    def test_no_mark_is_never_a_zero(self):
        unmarked = self.posted(max_mark=10)
        self.ok(self.send_in(self.ada_mother, self.ada, unmarked), 201)
        self.ok(self.send_in(self.bola_father, self.bola, unmarked), 201)
        nothing = self.send(self.ok(self.preview(post_id=unmarked)), post_id=unmarked)
        self.assertEqual(nothing.status_code, 422, "nobody has a mark")
        self.ok(self.mark(self.teacher, unmarked, self.ada, 10))
        body = self.ok(self.preview(post_id=unmarked))
        self.assertEqual({x["name"]: x["will"] for x in body["lines"]}, {"Ada Obi": "new", "Bola Eze": "no_mark"})
        self.ok(self.send(body, post_id=unmarked))
        self.assertEqual(self.column(), {self.ada.pk: 20})
        self.assertEqual({r.student_name: r.outcome for r in self.rows(SentToCALine)}, {"Ada Obi": "written", "Bola Eze": "no_mark"})

    def test_an_oyo_school_sends_to_the_school_test_or_the_teacher_test_and_no_other_part(self):
        parts = {}
        School.objects.filter(pk=self.stmarys.pk).update()
        with connected_to(self.stmarys):
            Assessment.objects.filter(pk=self.ca[self.stmarys.pk]).update(part=PaperPart.NOTEBOOK, max_score=10)
            for part in (PaperPart.SCHOOL_TEST, PaperPart.TEACHER_TEST, PaperPart.ATTENDANCE, PaperPart.OPEN_DAY):
                parts[part] = Assessment.objects.create(
                    term_id=self.term_id(), subject_id=self.maths[self.stmarys.pk], name=part.label, max_score=10, part=part).pk
        offered = self.ok(self.staff_ask("get", f"posts/{self.post_id}/ca/", self.teacher))["parts"]
        self.assertEqual({p["id"] for p in offered}, {parts[PaperPart.SCHOOL_TEST], parts[PaperPart.TEACHER_TEST]})

        good = self.ok(self.preview(part=parts[PaperPart.SCHOOL_TEST]))
        for refused in (self.ca[self.stmarys.pk], parts[PaperPart.ATTENDANCE], parts[PaperPart.OPEN_DAY]):
            for answer in (self.preview(part=refused), self.send(good, part=refused)):
                self.assertEqual(answer.status_code, 422, answer.content)
                self.assertIn("School test or the Teacher test", answer.json()["detail"])
        with connected_to(self.stmarys):
            self.assertEqual(Score.objects.count(), 0)
        self.ok(self.send(good))
        self.ok(self.send(self.ok(self.preview(part=parts[PaperPart.TEACHER_TEST]))))
        # 7 of 15 is 4.67 of 10.
        self.assertEqual(self.column(part=parts[PaperPart.SCHOOL_TEST]), {self.ada.pk: 5, self.bola.pk: 0})
        # Grace, which is not an Oyo school, has its own part as before.
        self.ok(self.preview(self.their_teacher, post_id=self.their_post, school=self.grace))

    def test_the_old_and_the_new_are_shown_and_a_replace_needs_its_own_yes(self):
        with connected_to(self.stmarys):
            part = Assessment.objects.get(pk=self.ca[self.stmarys.pk])
            gradebook.set_score_as(self.teacher, part, self.ada, 15)
        kept = self.ok(self.preview())
        self.assertEqual([(x["current"], x["mark"], x["will"]) for x in kept["lines"]], [(15, 9, "kept"), (None, 0, "new")])
        body = self.ok(self.preview(existing="replace"))
        self.assertEqual((body["lines"][0]["will"], body["replaces"]), ("replace", 1))

        refused = self.send(body)
        self.assertEqual(refused.status_code, 422)
        self.assertIn("old and the new mark", refused.json()["detail"])
        self.assertEqual(self.column(), {self.ada.pk: 15}, "nothing at all until it is confirmed")
        self.ok(self.send(body, confirm=True))
        self.assertEqual(self.column(), {self.ada.pk: 9, self.bola.pk: 0})
        ada = next(r for r in self.rows(SentToCALine) if r.student_name == "Ada Obi")
        self.assertEqual((ada.previous_value, ada.mark, ada.outcome), (15, 9, "written"))
        self.assertEqual(self.rows(SentToCA, self.grace), [])

    def test_what_is_sent_is_what_was_shown(self):
        body = self.ok(self.preview(existing="replace"))
        with connected_to(self.stmarys):
            gradebook.set_score_as(self.teacher, Assessment.objects.get(pk=self.ca[self.stmarys.pk]), self.ada, 15)
        self.assertEqual(self.send(body, confirm=True).status_code, 422, "a CA mark typed since the preview")
        body = self.ok(self.preview(existing="replace"))
        self.ok(self.mark(self.teacher, self.post_id, self.ada, 12))
        self.assertEqual(self.send(body, confirm=True).status_code, 422, "a mark changed since the preview")
        self.assertEqual(self.column(), {self.ada.pk: 15})
        self.ok(self.preview(self.their_teacher, post_id=self.their_post, school=self.grace))

    def test_who_may_send(self):
        body = self.ok(self.preview(self.principal))
        for user, status in ((self.vice, 403), (self.admin, 403), (self.other_teacher, 404), (self.bursar, 404), (self.ada_mother, 404)):
            for answer in (self.preview(user), self.send(body, user), self.staff_ask("get", f"posts/{self.post_id}/ca/", user)):
                self.assertEqual(answer.status_code, status)
        theirs = max(self.post_id, self.their_post) + 1000
        self.assertEqual(self.preview(self.their_teacher, post_id=theirs, school=self.grace).status_code, 404)
        self.assertEqual(self.column(), {})
        self.ok(self.send(body, self.principal))
        self.assertEqual(self.rows(SentToCA)[0].role, "principal")

    def test_a_class_whose_results_went_up_is_refused_by_the_gradebook(self):
        from academics.models import ClassGroup, Term
        from results.models import ResultSheet

        with connected_to(self.stmarys):
            sheet, _ = ResultSheet.objects.get_or_create(
                class_group=ClassGroup.objects.get(pk=self.jss2a), term=Term.objects.get(is_current=True))
            ResultSheet.objects.filter(pk=sheet.pk).update(state="submitted")
        body = self.ok(self.preview())
        self.assertEqual({x["will"] for x in body["lines"]}, {"locked"})
        sent = self.ok(self.send(body))
        self.assertEqual((len(sent["not_sent"]), self.column()), (2, {}))
        self.assertEqual({r.outcome for r in self.rows(SentToCALine)}, {"locked"})
        theirs = self.ok(self.preview(self.their_teacher, post_id=self.their_post, school=self.grace))
        self.assertEqual({x["will"] for x in theirs["lines"]}, {"new"})
