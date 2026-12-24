"""Sending work in: whose it is, when it is taken, and what replacing it keeps."""

from datetime import timedelta

from homework import access, work
from homework.models import DueChange, Post, PostRemoval, Submission
from schools.tests.tenants import connected_to

from . import base


class WhoSeesWhatTests(base.HomeworkSetUp):
    def test_a_parent_has_only_their_own_childrens_arms(self):
        a = self.posted(title="For 2A")
        self.posted(self.other_teacher, class_id=self.jss2b, title="For 2B")
        self.posted(self.primary_teacher, class_id=self.primary3a, subject_id=self.primary_maths[self.stmarys.pk], title="For 3A")
        theirs = self.posted(school=self.grace, title="At Grace")

        # Mrs Obi has two children, each with their own arm's work.
        home = self.ok(self.home_ask("get", "", self.ada_mother))
        self.assertEqual({(c["name"], c["class_name"]) for c in home["children"]},
                         {("Ada Obi", "JSS 2A"), ("Emeka Obi", "Primary 3A")})
        self.assertEqual(self.titles(self.ada_mother, self.ada), {"For 2A"})
        self.assertEqual(self.titles(self.ada_mother, self.emeka), {"For 3A"})
        self.assertEqual(self.titles(self.chidi_mother, self.chidi), {"For 2B"})
        self.assertEqual(self.titles(self.their_parent, self.ngozi, school=self.grace), {"At Grace"})

        for what, answer in (
            ("another family's child", self.home_ask("get", f"children/{self.bola.pk}/", self.ada_mother)),
            ("their work", self.seen(self.ada_mother, self.bola, a)),
            ("sending for them", self.send_in(self.ada_mother, self.bola, a)),
            ("her child, another arm's post", self.seen(self.ada_mother, self.emeka, a)),
            ("sending to another arm", self.send_in(self.chidi_mother, self.chidi, a)),
            ("another school's child", self.home_ask("get", f"children/{self.ngozi.pk}/", self.ada_mother)),
            ("another school's post", self.seen(self.their_parent, self.ngozi, a if a != theirs else a + 1000, school=self.grace)),
            ("a parent at the other school", self.home_ask("get", f"children/{self.ada.pk}/", self.ada_mother, school=self.grace)),
        ):
            with self.subTest(what=what):
                self.assertIn(answer.status_code, (401, 403, 404), answer.content)
        self.assertEqual(self.rows(Submission), [])
        for user in (self.teacher, self.principal, self.bursar, None):
            self.assertEqual(self.staff_ask_home(user).status_code, 401, "staff have no child here")

    def staff_ask_home(self, user):
        self.as_(user)
        return self.home_ask("get", "")

    def test_a_pupil_has_only_their_own_arm_and_their_own_work(self):
        a = self.posted(title="For 2A", answer_by="upload")
        self.posted(self.other_teacher, class_id=self.jss2b, title="For 2B")
        self.ok(self.send_in(self.bola_father, self.bola, a, files=self.photos(self.bola_father)), 201)
        bolas = self.rows(Submission)[0]
        key = self.file_key(bolas)

        self.signed_in(self.ada, self.jss2a)
        home = self.ok(self.home_ask("get", ""))
        self.assertEqual((home["kind"], [c["id"] for c in home["children"]]), ("pupil", [self.ada.pk]))
        self.assertEqual(self.titles(None, self.ada), {"For 2A"})
        self.assertIsNone(self.ok(self.seen(None, self.ada, a))["work"], "Bola's work is not hers to see")
        for child in (self.bola, self.chidi, self.emeka, self.ngozi):
            self.assertEqual(self.home_ask("get", f"children/{child.pk}/").status_code, 404)
            self.assertEqual(self.send_in(None, child, a).status_code, 404)
        self.assertEqual(self.home_ask("get", f"files/{key}/").status_code, 404)

        self.ok(self.send_in(None, self.ada, a, files=self.photos()), 201)
        mine = self.versions(a, self.ada)[0]
        self.assertEqual((mine.submitted_by, mine.by_id), ("pupil", self.ada.user_id))
        self.assertEqual(self.home_ask("get", f"files/{self.file_key(mine)}/").status_code, 200)
        # Bola's father sees his son's photo and not Ada's.
        self.assertEqual(self.home_ask("get", f"files/{key}/", self.bola_father).status_code, 200)
        self.assertEqual(self.home_ask("get", f"files/{self.file_key(mine)}/", self.bola_father).status_code, 404)
        # And the pupil's cookie is no use anywhere else.
        self.client.logout()
        self.signed_in(self.ada, self.jss2a)
        for path in ("/api/assignments/", f"/api/assignments/posts/{a}/", "/api/shared/"):
            self.assertEqual(self.client.get(path, HTTP_HOST=base.shares.HOST).status_code, 401)

        self.signed_in(self.ngozi, self.their_class, school=self.grace)
        self.assertEqual(self.home_ask("get", f"files/{key}/", school=self.grace).status_code, 404)

    def file_key(self, submission):
        from homework.models import SubmissionFile

        return self.rows(SubmissionFile, submission_id=submission.pk)[0].file_key

    def test_a_child_who_moves_arm_has_the_new_arms_work_and_not_the_old(self):
        a = self.posted(title="For 2A")
        self.posted(self.other_teacher, class_id=self.jss2b, title="For 2B")
        self.ok(self.send_in(self.ada_mother, self.ada, a), 201)
        self.move(self.ada, self.jss2b)
        self.assertEqual(self.titles(self.ada_mother, self.ada), {"For 2B"})
        self.assertEqual(self.seen(self.ada_mother, self.ada, a).status_code, 404)
        # Her work is still on the old arm's list, to be marked.
        ada = next(p for p in self.ok(self.staff_ask("get", f"posts/{a}/", self.teacher))["pupils"] if p["name"] == "Ada Obi")
        self.assertTrue(ada["moved"])
        self.posted(school=self.grace)

    def test_a_shared_photo_of_work_is_seen_by_its_teacher_and_the_office_alone(self):
        a = self.posted(answer_by="upload")
        self.ok(self.send_in(self.ada_mother, self.ada, a, files=self.photos(self.ada_mother)), 201)
        path = f"files/{self.file_key(self.rows(Submission)[0])}/"
        for user in (self.teacher, self.principal, self.vice, self.admin):
            self.assertEqual(self.staff_ask("get", path, user).status_code, 200)
        for user in (self.other_teacher, self.bursar, self.primary_teacher):
            self.assertEqual(self.staff_ask("get", path, user).status_code, 404)
        for user in (self.their_teacher, self.their_principal):
            self.assertEqual(self.staff_ask("get", path, user, school=self.grace).status_code, 404)

    def test_another_schools_people_open_nothing_here_even_with_the_exact_link(self):
        """On St Mary's own address, with St Mary's own ids, as people who have all this at Grace.

        Two layers, and both are asked: `SchoolAccessMiddleware` refuses the address itself, the
        same for an id nobody has, and this app's own check says no without it."""
        self.posted(school=self.grace)
        lesson = self.ok(self.lesson_file(self.teacher), 201)["key"]
        a = self.posted(answer_by="upload", files=[{"key": lesson, "name": "Notes.pdf"}])
        self.ok(self.send_in(self.ada_mother, self.ada, a, files=self.photos(self.ada_mother)), 201)
        photo = self.file_key(self.rows(Submission)[0])

        for user in (self.their_teacher, self.their_principal):
            for path in ("", f"posts/?class_id={self.jss2a}", f"posts/{a}/", f"posts/{a}/pupils/{self.ada.pk}/",
                         f"posts/{a}/ca/", f"files/{lesson}/", f"files/{photo}/"):
                with self.subTest(user=user.username, path=path):
                    self.assertEqual(self.staff_ask("get", path, user).status_code, 403)
            for path, payload in ((f"posts/{a}/take-down/", None), (f"posts/{a}/return/", {"pupils": None}),
                                  (f"posts/{a}/due/", {"due": self.due_in(days=9)})):
                with self.subTest(user=user.username, path=path):
                    self.assertEqual(self.staff_ask("post", path, user, payload).status_code, 403)
            self.assertEqual(self.staff_ask("get", "posts/999999/", user).status_code, 403)
            with connected_to(self.stmarys):
                self.assertIsNone(access.post_for_staff(user, self.stmarys, a))
                self.assertIsNotNone(access.post_for_staff(self.teacher, self.stmarys, a))
        for path in ("", f"children/{self.ada.pk}/", f"children/{self.ada.pk}/posts/{a}/",
                     f"files/{lesson}/", f"files/{photo}/"):
            with self.subTest(parent=path):
                self.assertEqual(self.home_ask("get", path, self.their_parent).status_code, 403)
        self.assertEqual(self.rows(PostRemoval), [])


class LateTests(base.HomeworkSetUp):
    def test_after_the_due_time_work_is_refused_when_late_is_off_and_marked_late_when_on(self):
        for school, parent, child in ((self.stmarys, self.ada_mother, self.ada), (self.grace, self.their_parent, self.ngozi)):
            with self.subTest(school=school.name):
                strict, kind = self.posted(school=school), self.posted(school=school, late_allowed=True)
                due = self.rows(Post, school, pk=strict)[0].due_at
                for post_id in (strict, kind):
                    with self.at(due):
                        self.ok(self.send_in(parent, child, post_id, school=school), 201)
                with self.at(due + timedelta(seconds=1)):
                    refused = self.send_in(parent, child, strict, school=school, text="Again")
                    late = self.ok(self.send_in(parent, child, kind, school=school, text="Again"), 201)
                    seen = self.ok(self.seen(parent, child, strict, school=school))
                self.assertEqual((refused.status_code, refused.json()["detail"]), (409, work.LATE))
                self.assertEqual((seen["can_send"], seen["why_not"]), (False, work.LATE))
                self.assertEqual([v.late for v in self.versions(strict, child, school)], [False])
                self.assertEqual([v.late for v in self.versions(kind, child, school)], [False, True])
                self.assertTrue(late["work"]["late"])
                teacher = self.teacher if school == self.stmarys else self.their_teacher
                with self.at(due + timedelta(minutes=5)):
                    lists = {p["id"]: p["counts"] for p in self.ok(self.staff_ask(
                        "get", f"posts/?class_id={self.jss2a if school == self.stmarys else self.their_class}",
                        teacher, school=school))["posts"]}
                self.assertEqual((lists[kind]["submitted"], lists[kind]["late"]), (1, 1))
                self.assertEqual((lists[strict]["submitted"], lists[strict]["late"]), (1, 0))

    def test_a_moved_due_date_decides_from_then_on(self):
        post_id = self.posted()
        due = self.rows(Post)[0].due_at
        self.posted(school=self.grace)
        with self.at(due + timedelta(hours=1)):
            self.assertEqual(self.send_in(self.ada_mother, self.ada, post_id).status_code, 409)
            self.ok(self.staff_ask("post", f"posts/{post_id}/due/", self.teacher, {"due": self.due_in(days=1)}))
            self.ok(self.send_in(self.ada_mother, self.ada, post_id), 201)
        self.assertFalse(self.versions(post_id, self.ada)[0].late)
        with self.at(self.rows(DueChange)[0].due_at + timedelta(seconds=1)):
            self.assertEqual(self.send_in(self.ada_mother, self.ada, post_id).status_code, 409)

    def test_late_work_is_not_late_once_the_due_date_is_moved_past_it(self):
        post_id = self.posted(late_allowed=True)
        self.posted(school=self.grace)
        due = self.rows(Post)[0].due_at
        with self.at(due + timedelta(hours=1)):
            self.assertTrue(self.ok(self.send_in(self.ada_mother, self.ada, post_id), 201)["work"]["late"])
            self.ok(self.staff_ask("post", f"posts/{post_id}/due/", self.teacher, {"due": self.due_in(days=1)}))
            self.assertFalse(self.ok(self.seen(self.ada_mother, self.ada, post_id))["work"]["late"])

    def test_what_is_marked_in_class_takes_no_work(self):
        for school, parent, child in ((self.stmarys, self.ada_mother, self.ada), (self.grace, self.their_parent, self.ngozi)):
            post_id = self.posted(school=school, answer_by="in_class")
            self.assertEqual(self.send_in(parent, child, post_id, school=school).status_code, 409)
            note = self.posted(school=school, kind="note")
            self.assertEqual(self.send_in(parent, child, note, school=school).status_code, 409)


class ReplacingTests(base.HomeworkSetUp):
    def test_every_version_is_kept_and_the_teacher_marks_the_latest(self):
        for school, user, parent, child in (
            (self.stmarys, self.teacher, self.ada_mother, self.ada),
            (self.grace, self.their_teacher, self.their_parent, self.ngozi),
        ):
            with self.subTest(school=school.name):
                post_id = self.posted(school=school, answer_by="upload")
                for n in (1, 2):
                    self.ok(self.send_in(parent, child, post_id, school=school,
                                         files=self.photos(parent, n, school=school)), 201)
                first, second = self.versions(post_id, child, school)
                screen = self.ok(self.pupil(user, post_id, child, school=school))
                self.assertEqual([(v["id"], len(v["files"])) for v in screen["versions"]], [(second.pk, 2), (first.pk, 1)])

                old = self.mark(user, post_id, child, 5, school=school, submission_id=first.pk, seen_mark_id=None)
                self.assertEqual(old.status_code, 409)
                self.assertIn("replaced after you opened it", old.json()["detail"])
                self.assertIsNone(self.standing(post_id, child, school).mark)
                self.ok(self.mark(user, post_id, child, 8, school=school))
                self.assertEqual(self.standing(post_id, child, school).mark.submission_id, second.pk)
                # The first version's photo is still there to open.
                key = screen["versions"][1]["files"][0]["url"].split("/")[-2]
                self.assertEqual(self.staff_ask("get", f"files/{key}/", user, school=school).status_code, 200)

    def test_until_the_due_time_or_until_marked_where_late_work_is_allowed(self):
        strict, kind = self.posted(), self.posted(late_allowed=True)
        self.posted(school=self.grace)
        for post_id in (strict, kind):
            self.ok(self.send_in(self.ada_mother, self.ada, post_id), 201)
            self.ok(self.mark(self.teacher, post_id, self.ada, 6))
        # Late work on: closed by the mark. Late work off: open to the due time, and the
        # new version waits for a mark of its own.
        marked = self.send_in(self.ada_mother, self.ada, kind, text="Again")
        self.assertEqual((marked.status_code, marked.json()["detail"]), (409, work.MARKED))
        self.ok(self.send_in(self.ada_mother, self.ada, strict, text="Again"), 201)
        self.assertIsNone(self.standing(strict, self.ada).mark)
        self.assertEqual(self.standing(kind, self.ada).mark.mark, 6)

    def test_who_submitted_is_on_every_version(self):
        post_id = self.posted()
        self.posted(school=self.grace)
        self.signed_in(self.ada, self.jss2a)
        self.ok(self.send_in(None, self.ada, post_id), 201)
        self.ok(self.send_in(self.ada_mother, self.ada, post_id, text="Tidier"), 201)
        self.assertEqual([(v.version, v.submitted_by, v.by_name) for v in self.versions(post_id, self.ada)],
                         [(1, "pupil", "Ada Obi"), (2, "parent", "Mrs Obi")])

    def test_what_is_wrong_with_it_is_said_and_nothing_is_kept(self):
        typed, upload = self.posted(), self.posted(answer_by="upload")
        self.posted(school=self.grace)
        bolas = self.photos(self.bola_father)
        for post_id, sent, words in (
            (typed, {"text": "  \n "}, "Type your answer"), (typed, {"text": "x" * 20_001}, "20,000"),
            (typed, {"text": "ok", "files": self.photos(self.ada_mother)}, "typed answer"),
            (upload, {"files": []}, "one to 5"), (upload, {"text": "typed instead"}, "one to 5"),
            (upload, {"files": bolas}, "not here any more"), (upload, {"files": self.photos(self.ada_mother, 6)}, "one to 5"),
        ):
            with self.subTest(sent=str(sent)[:60]):
                answer = self.send_in(self.ada_mother, self.ada, post_id, **sent)
                self.assertEqual(answer.status_code, 422, answer.content)
                self.assertIn(words, answer.json()["detail"])
        self.assertEqual(self.rows(Submission), [])
        # A photo goes in one piece of work once.
        photo = self.photos(self.bola_father)
        self.ok(self.send_in(self.bola_father, self.bola, upload, files=photo), 201)
        self.assertEqual(self.send_in(self.bola_father, self.bola, upload, files=photo).status_code, 422)
