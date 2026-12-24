"""Who may post what to whom, and what may change afterwards."""

from datetime import timedelta

from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from gradebook.models import SubjectTeacher
from homework.models import APPEND_ONLY, DueChange, NeverRewritten, Post, PostRemoval
from schools.tests.tenants import connected_to

from . import base


class WhoMayPostTests(base.HomeworkSetUp):
    def test_a_teacher_posts_only_to_the_arms_and_subjects_they_teach(self):
        self.posted(self.teacher)
        self.posted(self.other_teacher, class_id=self.jss2b)
        self.posted(school=self.grace)
        before = len(self.rows(Post))

        maths, primary = self.maths[self.stmarys.pk], self.primary_maths[self.stmarys.pk]
        for what, user, payload in (
            ("an arm they do not teach", self.teacher, self.assignment(class_id=self.jss2b)),
            ("another's arm", self.other_teacher, self.assignment()),
            ("a primary arm", self.teacher, self.assignment(class_id=self.primary3a, subject_id=primary)),
            ("a subject they do not teach", self.teacher, self.assignment(subject_id=primary)),
            ("a class at Grace", self.teacher, self.assignment(class_id=99_999)),
        ):
            with self.subTest(what=what):
                self.assertEqual(self.post(user, payload).status_code, 403)
        for user in (self.principal, self.vice, self.admin):
            with self.subTest(user=user.username):
                self.assertEqual(self.post(user).status_code, 403, "they read everything and post nothing")
        for user, status in ((self.bursar, 404), (self.ada_mother, 404), (None, 401)):
            answer = self.staff_ask("post", "posts/", user, self.assignment())
            self.assertIn(answer.status_code, (status, 403))
        # Tunde of Grace is a stranger at St Mary's, whatever his own school lets him do.
        self.assertIn(self.post(self.their_teacher, self.assignment()).status_code, (403, 404))
        self.assertEqual(len(self.rows(Post)), before)

        # The form offers exactly what the server takes.
        arms = self.ok(self.staff_ask("get", "", self.teacher))["arms"]
        self.assertEqual([(a["name"], [s["id"] for s in a["subjects"]]) for a in arms], [("JSS 2A", [maths])])

    def test_a_primary_class_teacher_posts_every_subject_to_their_own_arm_and_no_other(self):
        subject = self.primary_maths[self.stmarys.pk]
        self.posted(self.primary_teacher, class_id=self.primary3a, subject_id=subject)
        for class_id in (self.primary3b, self.nursery2, self.jss2a):
            with self.subTest(class_id=class_id):
                self.assertEqual(
                    self.post(self.primary_teacher, class_id=class_id, subject_id=subject).status_code, 403)
        self.posted(
            self.their_primary_teacher,
            self.theirs(class_id=self.their_primary3, subject_id=self.primary_maths[self.grace.pk]), school=self.grace,
        )
        # Where the class teacher does not enter every subject, the Subject teachers page decides.
        self.setting(base.PRIMARY, class_teacher=False)
        self.assertEqual(self.post(self.primary_teacher, class_id=self.primary3a, subject_id=subject).status_code, 403)

    def test_a_secondary_class_teacher_who_teaches_nothing_there_posts_nothing(self):
        self.make_class_teacher(self.other_teacher, self.jss2a)
        self.setting("junior", class_teacher=True)
        self.assertEqual(self.post(self.other_teacher).status_code, 403)
        self.posted(school=self.grace)

    def test_a_teacher_taken_off_the_subject_loses_it_and_the_next_one_has_it(self):
        post_id = self.posted()
        theirs = self.posted(school=self.grace)
        self.ok(self.staff_ask("get", f"posts/{post_id}/", self.teacher))
        with connected_to(self.stmarys):
            SubjectTeacher.objects.filter(class_group_id=self.jss2a).delete()
        self.teaches(self.other_teacher, self.jss2a)

        for path in (f"posts/{post_id}/", f"posts/{post_id}/pupils/{self.ada.pk}/", f"posts/?class_id={self.jss2a}"):
            self.assertEqual(self.staff_ask("get", path, self.teacher).status_code, 404)
        self.assertTrue(self.ok(self.staff_ask("get", f"posts/{post_id}/", self.other_teacher))["mine"])
        self.ok(self.staff_ask("get", f"posts/{theirs}/", self.their_teacher, school=self.grace))

    def test_the_office_reads_every_class_and_nobody_reads_another_schools(self):
        one, two = self.posted(), self.posted(self.other_teacher, class_id=self.jss2b)
        theirs = self.posted(school=self.grace)
        while theirs <= two:
            theirs = self.posted(school=self.grace)
        for user in (self.principal, self.vice, self.admin):
            for post_id in (one, two):
                self.assertFalse(self.ok(self.staff_ask("get", f"posts/{post_id}/", user))["mine"])
            # An id only Grace has.
            self.assertEqual(self.staff_ask("get", f"posts/{theirs}/", user).status_code, 404)
        self.assertEqual(self.staff_ask("get", f"posts/{two}/", self.teacher).status_code, 404)
        for user in (self.bursar, self.ada_mother):
            for path in ("", f"posts/{one}/", f"posts/?class_id={self.jss2a}"):
                self.assertEqual(self.staff_ask("get", path, user).status_code, 404)


class WhatIsPostedTests(base.HomeworkSetUp):
    def test_nursery_has_notes_and_home_activities_and_no_marks(self):
        nursery = {"class_id": self.nursery2, "subject_id": None}
        for kind in ("note", "activity"):
            self.posted(self.nursery_teacher, {**nursery, "kind": kind, "title": kind, "text": "Count to ten."})
        refused = self.post(self.nursery_teacher, **nursery)
        self.assertEqual((refused.status_code, refused.json()["detail"]),
                         (422, "A nursery class has notes and home activities, with no marks."))
        # And a home activity is nursery's alone, at both schools.
        self.assertEqual(self.post(kind="activity").status_code, 422)
        self.assertEqual(self.post(kind="activity", school=self.grace).status_code, 422)

        # Read only for the parents: nothing can be sent in.
        activity = self.rows(Post, kind="activity")[0]
        seen = self.ok(self.seen(self.gozie_mother, self.gozie, activity.pk))
        self.assertEqual((seen["state"], seen["can_send"], seen["max_mark"]), ("read", False, None))
        self.assertEqual(self.send_in(self.gozie_mother, self.gozie, activity.pk).status_code, 409)

    def test_what_is_missing_or_wrong_is_said_and_nothing_is_posted(self):
        for what, words in (
            ({"title": "  "}, "title"), ({"text": ""}, "Write something"), ({"due": ""}, "due date"),
            ({"due": "2020-01-01T10:00"}, "passed already"), ({"due": "tomorrow"}, "due date"),
            ({"due": self.due_in(days=800)}, "more than a year"), ({"max_mark": None}, "maximum mark"),
            ({"max_mark": 0}, "maximum mark"), ({"max_mark": 101}, "maximum mark"),
            ({"answer_by": "email"}, "how the class answers"), ({"subject_id": None}, "subject"),
            ({"kind": "exam"}, "what to post"), ({"text": "x" * 10_001}, "10,000"), ({"text": "a\x00b"}, "character"),
            ({"files": [{"key": "0" * 32, "name": "x"}]}, "not here any more"),
        ):
            with self.subTest(what=what):
                for school in (self.stmarys, self.grace):
                    answer = self.post(school=school, **what)
                    self.assertEqual(answer.status_code, 422, answer.content)
                    self.assertIn(words, answer.json()["detail"])
        self.assertEqual((self.rows(Post), self.rows(Post, self.grace)), ([], []))

    def test_a_teachers_files_are_read_by_the_class_and_by_no_other(self):
        key = self.ok(self.lesson_file(self.teacher), 201)["key"]
        post_id = self.posted(kind="note", files=[{"key": key, "name": "Notes on fractions.pdf"}])
        family, staff = f"files/{key}/", f"files/{key}/"
        self.assertEqual(self.ok(self.seen(self.ada_mother, self.ada, post_id))["files"][0]["url"], base.HOME + family)

        self.assertTrue(base.body(self.home_ask("get", family, self.ada_mother)).startswith(b"%PDF-"))
        for user in (self.teacher, self.principal, self.vice, self.admin):
            self.assertEqual(self.staff_ask("get", staff, user).status_code, 200)
        self.assertEqual(self.home_ask("get", family, self.chidi_mother).status_code, 404)
        for user in (self.other_teacher, self.bursar):
            self.assertEqual(self.staff_ask("get", staff, user).status_code, 404)
        # The exact address, at Grace.
        self.assertEqual(self.staff_ask("get", staff, self.their_principal, school=self.grace).status_code, 404)
        self.assertEqual(self.home_ask("get", family, self.their_parent, school=self.grace).status_code, 404)
        # Never on the generic route, even to the office.
        self.as_(self.principal)
        self.assertEqual(self.client.get(f"/files/{key}/document.pdf", HTTP_HOST=base.shares.HOST).status_code, 404)

    def test_types_and_numbers_of_files(self):
        self.assertEqual(self.lesson_file(self.teacher, base.HTML).status_code, 422)
        self.assertEqual(self.lesson_file(self.their_teacher, base.HTML, school=self.grace).status_code, 422)
        self.ok(self.lesson_file(self.teacher, base.shares.an_office_file()), 201)
        for user in (self.principal, self.other_primary_teacher):
            self.assertEqual(
                self.lesson_file(user).status_code, 403 if user == self.principal else 201)
        keys = [{"key": self.ok(self.lesson_file(self.teacher), 201)["key"], "name": "a.pdf"} for _ in range(6)]
        self.assertEqual(self.post(files=keys).status_code, 422)
        # Nobody posts another teacher's file.
        self.assertEqual(self.post(self.other_teacher, class_id=self.jss2b, files=keys[:1]).status_code, 422)
        self.posted(files=keys[:5])


class WhatMayChangeTests(base.HomeworkSetUp):
    def test_the_due_date_moves_and_every_move_is_kept(self):
        post_id, theirs = self.posted(), self.posted(school=self.grace)
        first = self.rows(Post)[0].due_at
        later = self.due_in(days=5)
        for user in (self.principal, self.vice, self.admin):
            self.assertEqual(self.staff_ask("post", f"posts/{post_id}/due/", user, {"due": later}).status_code, 403)
        self.assertEqual(
            self.staff_ask("post", f"posts/{post_id}/due/", self.other_teacher, {"due": later}).status_code, 404)
        moved = self.ok(self.staff_ask("post", f"posts/{post_id}/due/", self.teacher, {"due": later}))
        self.assertEqual(moved["due"]["field"], later)
        self.assertEqual(self.ok(self.seen(self.ada_mother, self.ada, post_id))["due"]["field"], later)
        for wrong in ("", "2020-01-01T10:00", later):
            self.assertEqual(
                self.staff_ask("post", f"posts/{post_id}/due/", self.teacher, {"due": wrong}).status_code, 422)

        change, = self.rows(DueChange)
        self.assertEqual((change.was, change.by_id, change.by_name), (first, self.teacher.pk, self.teacher.full_name))
        self.assertEqual(self.rows(Post)[0].due_at, first, "what was posted is as it was")
        self.assertEqual(self.rows(DueChange, self.grace), [])
        self.assertNotEqual(self.ok(self.seen(self.their_parent, self.ngozi, theirs, school=self.grace))["due"]["field"], later)
        # A note has none to move.
        note = self.posted(kind="note")
        self.assertEqual(self.staff_ask("post", f"posts/{note}/due/", self.teacher, {"due": later}).status_code, 422)

    def test_taking_it_down_hides_it_and_deletes_nothing(self):
        post_id, theirs = self.posted(), self.posted(school=self.grace)
        self.ok(self.send_in(self.ada_mother, self.ada, post_id), 201)
        self.assertEqual(self.staff_ask("post", f"posts/{post_id}/take-down/", self.principal).status_code, 403)
        for _ in range(2):
            down = self.ok(self.staff_ask("post", f"posts/{post_id}/take-down/", self.teacher))
        self.assertTrue(down["taken_down"])
        self.assertEqual(len(self.rows(PostRemoval)), 1)

        self.assertEqual(self.titles(self.ada_mother, self.ada), set())
        self.assertEqual(self.seen(self.ada_mother, self.ada, post_id).status_code, 404)
        self.assertEqual(self.send_in(self.ada_mother, self.ada, post_id).status_code, 404)
        self.assertEqual(len(self.versions(post_id, self.ada)), 1)
        self.ok(self.staff_ask("get", f"posts/{post_id}/", self.principal))
        self.ok(self.seen(self.their_parent, self.ngozi, theirs, school=self.grace))

    def test_nothing_posted_sent_or_marked_can_be_changed_even_in_postgres(self):
        post_id = self.posted(answer_by="upload", files=[
            {"key": self.ok(self.lesson_file(self.teacher), 201)["key"], "name": "a.pdf"}])
        self.ok(self.staff_ask("post", f"posts/{post_id}/due/", self.teacher, {"due": self.due_in(days=4)}))
        self.ok(self.send_in(self.ada_mother, self.ada, post_id, files=self.photos(self.ada_mother)), 201)
        self.ok(self.mark(self.teacher, post_id, self.ada, 7))
        self.ok(self.give_back(self.teacher, post_id))
        preview = self.ok(self.staff_ask(
            "post", f"posts/{post_id}/ca/preview/", self.teacher, {"part_id": self.ca[self.stmarys.pk]}))
        shown = {line["id"]: line for line in preview["lines"]}
        self.ok(self.staff_ask("post", f"posts/{post_id}/ca/send/", self.teacher,
                               {"part_id": self.ca[self.stmarys.pk], "shown": shown}))
        self.ok(self.staff_ask("post", f"posts/{post_id}/take-down/", self.teacher))

        with connected_to(self.stmarys):
            for model in APPEND_ONLY:
                table = model._meta.db_table
                with self.subTest(table=table):
                    row = model.objects.first()
                    self.assertIsNotNone(row, "nothing to try it on")
                    for act in (row.save, row.delete, model.objects.all().delete):
                        self.assertRaises(NeverRewritten, act)
                    for sql in (f"UPDATE {table} SET id = id", f"DELETE FROM {table}"):
                        with self.assertRaisesMessage(DatabaseError, "is append-only"), transaction.atomic():
                            with connection.cursor() as cursor:
                                cursor.execute(sql)

    def test_the_time_is_the_schools_own(self):
        due = (timezone.localtime() + timedelta(days=3)).replace(hour=16, minute=0, second=0, microsecond=0)
        self.posted(due=due.strftime("%Y-%m-%dT%H:%M"))
        kept = self.rows(Post)[0].due_at
        self.assertEqual((kept.hour, kept.minute), (15, 0), "16:00 in Lagos is 15:00 UTC")
        self.posted(school=self.grace)
