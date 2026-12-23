""""Fill the rest" on a school: preview, confirm, undo, and what it could not place."""

import time
from datetime import date

from academics.models import ClassGroup, Term
from accounts.models import Membership, MembershipStatus, Role, User
from gradebook.models import Subject, SubjectTeacher
from schools.tests.tenants import connected_to
from timetable import bell, filling, services
from timetable.models import Lesson, LessonClass, PeriodTarget

from . import generated
from . import test_timetable as t


class FillSetUp(t.TimetableSetUp):
    def setUp(self):
        self.assign(
            (self.a, self.maths, self.kemi), (self.b, self.maths, self.kemi),
            (self.a, self.english, self.tunde), (self.b, self.english, self.tunde),
        )
        self.target(
            (self.a, self.maths, 5), (self.b, self.maths, 5), (self.a, self.english, 5), (self.b, self.english, 5),
        )

    def path(self, what):
        return f"terms/{self.first.pk}/fill/{what}/"

    def preview(self):
        answer = self.call("post", self.admin, self.path("preview"), {})
        self.assertEqual(answer.status_code, 200, answer.content)
        return answer.json()

    def confirm(self, preview, member=None):
        lessons = [{k: v for k, v in row.items() if k != "says"} for row in preview["lessons"]]
        return self.call(
            "post", member or self.admin, self.path("confirm"), {"revision": preview["revision"], "lessons": lessons}
        )

    def rows(self):
        with connected_to(self.stmarys):
            return list(Lesson.objects.order_by("pk").values())


class PreviewConfirmUndoTests(FillSetUp):
    def test_a_preview_saves_nothing(self):
        self.place(self.a)
        before = self.rows()
        preview = self.preview()

        self.assertEqual(len(preview["lessons"]), 19)
        self.assertEqual(self.rows(), before)

    def test_confirming_places_exactly_what_was_shown_and_moves_nothing_placed_by_hand(self):
        self.place(self.a, double=True)
        self.place(self.b, self.a, period=5, subject=self.english, teacher=self.tunde)
        by_hand = self.rows()
        preview = self.preview()
        done = self.confirm(preview)

        self.assertEqual((done.status_code, done.json()["count"]), (201, len(preview["lessons"])))
        self.assertEqual(self.rows()[:2], by_hand)
        with connected_to(self.stmarys):
            placed = services.placed_periods(services.draft_lessons(self.first, self.stmarys))
            self.assertEqual({placed[pair] for pair in services.targets_of(self.first)}, {5})

    def test_it_is_undone_in_one_step_and_leaves_what_a_person_did(self):
        by_hand = self.place(self.a)
        self.confirm(self.preview())
        filled = self.rows()[-1]
        with connected_to(self.stmarys):
            # Somebody makes one of the filled lessons their own.
            lesson = Lesson.objects.get(pk=filled["id"])
            services.change_lesson(self.first, lesson.pk, services.Wanted(
                weekday=lesson.weekday, first_period=lesson.first_period, subject=lesson.subject, room=self.lab,
                class_groups=tuple(b.class_group for b in lesson.bookings.all()),
                teacher=Membership.objects.get(pk=lesson.teacher_membership_id),
            ))
        undone = self.call("post", self.vp, self.path("undo"), {})

        self.assertEqual((undone.status_code, undone.json()["count"]), (200, 18))
        self.assertEqual([r["id"] for r in self.rows()], [by_hand.pk, filled["id"]])
        again = self.call("post", self.vp, self.path("undo"), {})
        self.assertEqual((again.status_code, again.json()["detail"]), (422, "There is no auto-fill to undo."))

    def test_a_draft_that_moved_on_is_refused_whole(self):
        preview = self.preview()
        self.place(self.a, teacher=self.tunde, subject=self.english)
        before = self.rows()
        answer = self.confirm(preview)

        self.assertEqual((answer.status_code, answer.json()["detail"]), (409, filling.MOVED))
        self.assertEqual(self.rows(), before)

    def test_what_is_sent_back_still_meets_the_rules(self):
        """The page sends the lessons, so nothing about them is taken on trust."""
        with connected_to(self.stmarys):
            revision = services.revision_of(self.first)
        good = {"weekday": 1, "period": 1, "class_group_id": self.a.pk, "subject_id": self.maths.pk,
                "teacher_membership_id": self.kemi.pk}
        for bad in (
            [good, {**good, "class_group_id": self.b.pk}], [good, {**good, "teacher_membership_id": self.tunde.pk}],
            [{**good, "teacher_membership_id": self.their_teacher.pk}], [{**good, "period": 9}],
            [{**good, "class_group_id": t.NOBODY}],
        ):
            with self.subTest(bad=bad):
                answer = self.confirm({"revision": revision, "lessons": bad})
                self.assertEqual(answer.status_code, 409, answer.content)
                self.assertEqual(self.rows(), [])


class WhatItCouldNotPlaceTests(FillSetUp):
    def said(self):
        return [row["says"] for row in self.preview()["missed"]]

    def test_no_teacher_is_down_for_it(self):
        self.target((self.a, self.biology, 2))

        self.assertEqual(self.said(), ["Biology SS 2A: no teacher is down for it on Who teaches what."])

    def test_a_teacher_who_has_left_is_not_given_lessons(self):
        Membership.objects.filter(pk=self.kemi.pk).update(status=MembershipStatus.ENDED)

        self.assertEqual(len(self.said()), 2)

    def test_the_teacher_has_no_free_period_on_the_days_the_class_has(self):
        """Two classes of ten periods share one teacher in a week of ten: somebody goes short."""
        with connected_to(self.stmarys):
            two = {d: [s for s in bell.default_day() if s.kind == "period"][:2] for d in range(1, 6)}
            bell.change(self.first, two)
            PeriodTarget.objects.filter(subject=self.english).delete()
            PeriodTarget.objects.update(periods=6)

        self.assertEqual(len(self.said()), 1)
        self.assertRegex(self.said()[0], r"^Mathematics SS 2[AB]: 2 of 6 periods not placed\. Kemi Maths has no free period left on ")

    def test_the_class_is_full(self):
        with connected_to(self.stmarys):
            bell.change(self.first, {1: [s for s in bell.default_day() if s.kind == "period"]})

        self.assertIn("SS 2A has no free period left in the week.", " ".join(self.said()))

    def test_without_targets_or_a_bell_it_says_what_to_do_first(self):
        with connected_to(self.stmarys):
            PeriodTarget.objects.all().delete()
        answer = self.call("post", self.admin, self.path("preview"), {})
        self.assertEqual(answer.status_code, 422)
        self.assertIn("Set the periods per week", answer.json()["detail"])


class AWholeSchoolTests(t.TimetableSetUp):
    """The generated school of 30 arms and 40 teachers, through the database and back."""

    def test_filled_and_saved_in_under_ten_seconds(self):
        teaches = generated.deal_teachers()
        users = User.objects.bulk_create(
            User(username=f"gen{n}", full_name=f"Teacher {n}") for n in range(generated.TEACHERS)
        )
        staff = Membership.objects.bulk_create(
            Membership(user=u, school=self.stmarys, role=Role.TEACHER, status=MembershipStatus.ACTIVE) for u in users
        )
        with connected_to(self.stmarys):
            term = Term.objects.create(session="2027/2028", name="first", starts_on=date(2027, 9, 6), ends_on=date(2027, 12, 3))
            bell.change(term, bell.default_week())
            groups = ClassGroup.objects.bulk_create(
                ClassGroup(name=f"{name} new", level=n // 5) for n, name in enumerate(generated.class_names())
            )
            subjects = Subject.objects.bulk_create(
                Subject(name=f"{name} new", code=f"G{n}") for n, (name, *_) in enumerate(generated.LOADS)
            )
            SubjectTeacher.objects.bulk_create(
                SubjectTeacher(term=term, class_group=groups[c], subject=subjects[s], teacher_membership_id=staff[n].pk)
                for (c, s), n in teaches.items()
            )
            PeriodTarget.objects.bulk_create(
                PeriodTarget(term=term, class_group=groups[c], subject=subjects[s], periods=p)
                for c, name in enumerate(generated.class_names()) for s, p in generated.loads_of(name)
            )
            started = time.monotonic()
            shown = filling.preview(term, self.stmarys)
            previewed = time.monotonic() - started
            filling.confirm(term, shown.revision, [
                filling.Proposed(v.weekday, v.first_period, v.class_ids[0], v.subject_id, v.teacher_id) for v in shown.placed
            ])
            whole = time.monotonic() - started
            print(f"\n30 arms, 40 teachers: {len(shown.placed)} periods, preview {previewed:.2f}s, saved in {whole:.2f}s")

            self.assertEqual(shown.missed, [])
            self.assertEqual(Lesson.objects.filter(term=term).count(), 1140)
            self.assertEqual(LessonClass.objects.filter(term=term).count(), 1140)
        self.assertLess(whole, 10)
