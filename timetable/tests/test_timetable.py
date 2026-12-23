"""Lessons, the clash rules, warnings and who may do what. `docs/timetable.md`.

Two schools throughout: St Mary's is under test, and Grace Academy has its own classes,
teachers and rooms of the same names, so a lookup that forgot whose they are finds them.

`TimetableSetUp` is shared by the other modules here, which import this module and
never the class (`from . import test_timetable as t`), so it runs once.

The controls are in `docs/timetable.md`, "Controls".
"""

import contextlib
import json
from datetime import date

from django.db import connection, transaction
from django.test import TestCase

from academics.models import ClassGroup, Term, TermName
from accounts.models import Membership, MembershipStatus, Role, User
from accounts.services import grant_membership
from gradebook.models import Subject, SubjectTeacher
from schools.models import Domain, School
from schools.tests.tenants import connected_to, make_school
from tests.refusals import RefusalAssertions
from timetable import bell, services
from timetable.models import BellSlot, Lesson, LessonClass, PeriodTarget, Room, Weekday

PASSWORD = "correct-horse-battery"
HOST = "st-marys.testserver"
GRACE_HOST = "grace.testserver"
API = "/api/timetable/"
MON, TUE, WED, THU, FRI = Weekday.values
NOBODY = 10**9


class TimetableSetUp(RefusalAssertions, TestCase):
    """Two schools, a term each with the default bell, and nothing placed."""

    @classmethod
    def setUpTestData(cls):
        cls.stmarys = make_school("St Mary's", "st-marys", "st_marys")
        cls.grace = make_school("Grace Academy", "grace", "grace")
        Domain.objects.create(tenant=cls.stmarys, domain=HOST, is_primary=True)
        Domain.objects.create(tenant=cls.grace, domain=GRACE_HOST, is_primary=True)
        portal = School(name="Portal", slug="portal", schema_name="public")
        portal.auto_create_schema = False
        portal.save()
        Domain.objects.create(tenant=portal, domain="testserver", is_primary=True)

        cls.admin = cls.person("ade", "Ade Admin", Role.ADMIN)
        cls.vp = cls.person("vera", "Vera Vp", Role.VICE_PRINCIPAL_ACADEMIC)
        cls.principal = cls.person("ngozi", "Ngozi Head", Role.PRINCIPAL)
        cls.kemi = cls.person("kemi", "Kemi Maths", Role.TEACHER)
        cls.tunde = cls.person("tunde", "Tunde English", Role.TEACHER)
        cls.bursar = cls.person("bola", "Bola Bursar", Role.BURSAR)
        cls.parent = cls.person("uche", "Uche Parent", Role.PARENT)
        cls.student = cls.person("ada", "Ada Obi", Role.STUDENT)
        cls.their_teacher = cls.person("zara", "Zara Grace", Role.TEACHER, cls.grace)
        cls.their_admin = cls.person("gani", "Gani Admin", Role.ADMIN, cls.grace)

        for school in (cls.stmarys, cls.grace):
            with connected_to(school):
                first = Term.objects.create(
                    session="2026/2027", name=TermName.FIRST,
                    starts_on=date(2026, 9, 14), ends_on=date(2026, 12, 11), is_current=True,
                )
                second = Term.objects.create(
                    session="2026/2027", name=TermName.SECOND,
                    starts_on=date(2027, 1, 4), ends_on=date(2027, 4, 1),
                )
                rows = dict(
                    first=first, second=second,
                    a=ClassGroup.objects.create(name="SS 2A", level=5),
                    b=ClassGroup.objects.create(name="SS 2B", level=5),
                    maths=Subject.objects.create(name="Mathematics", code="MTH"),
                    english=Subject.objects.create(name="English", code="ENG"),
                    biology=Subject.objects.create(name="Biology", code="BIO"),
                    lab=Room.objects.create(name="Laboratory"),
                )
                bell.change(first, bell.default_week())
            if school is cls.stmarys:
                for name, row in rows.items():
                    setattr(cls, name, row)
            else:
                cls.theirs = rows

    def tearDown(self):
        connection.set_schema_to_public()

    # -- helpers --------------------------------------------------------------

    @contextlib.contextmanager
    def assertRefusedBy(self, name):
        """In a savepoint, so the test can go on after the refusal."""
        with super().assertRefusedBy(name), transaction.atomic():
            yield

    @classmethod
    def person(cls, username, name, role, school=None):
        user = User.objects.create_user(username, PASSWORD, full_name=name)
        return grant_membership(user, school or cls.stmarys, role)

    def place(self, *groups, subject=None, teacher=None, day=MON, period=1, term=None, **more):
        """A lesson through the service, in St Mary's schema."""
        with connected_to(self.stmarys):
            return services.place_lesson(
                term or self.first,
                services.Wanted(
                    weekday=day, first_period=period, class_groups=groups or (self.a,),
                    subject=subject or self.maths, teacher=teacher or self.kemi, **more,
                ),
                by=self.admin.user,
            )

    def raw(self, *groups, subject=None, teacher=None, day=MON, first=1, last=None, room=None, split=False):
        """Rows straight into the tables, past every service: what the database alone allows."""
        when = dict(weekday=day, first_period=first, last_period=last or first, is_split=split)
        lesson = Lesson.objects.create(
            term=self.first, subject=subject or self.maths, room=room,
            teacher_membership_id=(teacher or self.kemi).pk, **when,
        )
        for group in groups:
            LessonClass.objects.create(lesson=lesson, class_group=group, term=self.first, **when)
        return lesson

    def lessons(self, school=None):
        with connected_to(school or self.stmarys):
            return list(Lesson.objects.order_by("pk").values_list("pk", "weekday", "first_period", "last_period"))

    def assign(self, *rows):
        """Who teaches what: `(class, subject, teacher)` rows, straight in."""
        with connected_to(self.stmarys):
            for group, subject, teacher in rows:
                SubjectTeacher.objects.create(
                    term=self.first, class_group=group, subject=subject, teacher_membership_id=teacher.pk
                )

    def target(self, *rows):
        with connected_to(self.stmarys):
            for group, subject, periods in rows:
                PeriodTarget.objects.create(term=self.first, class_group=group, subject=subject, periods=periods)

    def call(self, method, member, path, body=None, host=HOST):
        self.client.force_login(member.user)
        send = getattr(self.client, method)
        if body is None:
            return send(f"{API}{path}", HTTP_HOST=host)
        return send(f"{API}{path}", data=json.dumps(body), content_type="application/json", HTTP_HOST=host)

    def assertNotAMember(self, answer):
        """The platform's own refusal of a login with no role at this school: the same page
        whatever was asked for, before any route here runs (`accounts.middleware`)."""
        self.assertEqual(answer.status_code, 403, answer.content[:200])
        self.assertIn(b"<title>Not allowed</title>", answer.content)

    def body(self, *groups, **changes):
        return {
            "term_id": self.first.pk, "weekday": MON, "first_period": 1, "double": False,
            "class_group_ids": [g.pk for g in groups or (self.a,)], "subject_id": self.maths.pk,
            "teacher_membership_id": self.kemi.pk, "room_id": None, "split": False, **changes,
        }

    def warnings(self):
        with connected_to(self.stmarys):
            views = services.draft_lessons(self.first, self.stmarys)
            return [(w.kind, w.text) for w in services.warnings_for(self.first, views)]


class TheDatabaseHoldsTheRulesTests(TimetableSetUp):
    """Rows written straight into the tables: what stops a clash if every service is wrong."""

    def refused(self, name, **second):
        with connected_to(self.stmarys), self.assertRefusedBy(name):
            groups = second.pop("groups")
            self.raw(*groups, **second)

    def test_a_teacher_in_two_places_at_once(self):
        with connected_to(self.stmarys):
            self.raw(self.a)
        self.refused("a_teacher_has_one_lesson_at_a_time", groups=[self.b])
        self.refused("a_teacher_has_one_lesson_at_a_time", groups=[self.b], subject=self.english)

    def test_a_double_holds_its_second_period_too(self):
        with connected_to(self.stmarys):
            self.raw(self.a, first=1, last=2)
        self.refused("a_teacher_has_one_lesson_at_a_time", groups=[self.b], first=2)
        self.refused("a_class_has_one_lesson_at_a_time", groups=[self.a], first=2, teacher=self.tunde)

    def test_a_combined_lesson_is_one_booking(self):
        with connected_to(self.stmarys):
            self.raw(self.a, self.b)
            self.assertEqual(Lesson.objects.count(), 1)

    def test_a_class_in_two_lessons_at_once(self):
        with connected_to(self.stmarys):
            self.raw(self.a)
        self.refused("a_class_has_one_lesson_at_a_time", groups=[self.a], teacher=self.tunde)

    def test_a_class_divides_only_when_both_lessons_are_marked(self):
        with connected_to(self.stmarys):
            self.raw(self.a, split=True)
            self.raw(self.a, teacher=self.tunde, split=True)
        self.refused("a_class_has_one_lesson_at_a_time", groups=[self.a], teacher=self.vp, split=False)

    def test_a_room_with_two_lessons_at_once(self):
        with connected_to(self.stmarys):
            self.raw(self.a, room=self.lab)
        self.refused("a_room_has_one_lesson_at_a_time", groups=[self.b], teacher=self.tunde, room=self.lab)

    def test_no_room_is_not_a_room(self):
        with connected_to(self.stmarys):
            self.raw(self.a)
            self.raw(self.b, teacher=self.tunde)
            self.assertEqual(Lesson.objects.count(), 2)

    def test_the_rules_are_per_period_day_and_term(self):
        with connected_to(self.stmarys):
            self.raw(self.a, room=self.lab)
            self.raw(self.a, first=2, room=self.lab)
            self.raw(self.a, day=TUE, room=self.lab)
            self.assertEqual(Lesson.objects.count(), 3)
        self.place(self.a, period=5)
        with connected_to(self.stmarys):
            bell.change(self.second, bell.default_week())
        self.place(self.a, period=5, term=self.second)

    def test_a_lesson_is_in_a_period_the_day_has(self):
        with connected_to(self.stmarys), self.assertRefusedBy("a_lesson_starts_in_a_period_of_the_day"):
            self.raw(self.a, first=9)
            # The foreign keys are checked at commit; this is the commit, asked for now.
            with connection.cursor() as cursor:
                cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")

    def test_a_lesson_is_one_period_or_two(self):
        self.refused("a_lesson_is_one_period_or_two", groups=[self.a], first=1, last=3)

    def test_a_booking_cannot_disagree_with_its_lesson(self):
        with connected_to(self.stmarys):
            lesson = self.raw(self.a)
            with self.assertRefusedBy("a_class_booking_matches_its_lesson"):
                LessonClass.objects.filter(lesson=lesson).update(first_period=4, last_period=4)
            Lesson.objects.filter(pk=lesson.pk).update(first_period=4, last_period=4)
            self.assertEqual(LessonClass.objects.get(lesson=lesson).first_period, 4)

    def test_moving_a_lesson_asks_the_class_rule_again(self):
        with connected_to(self.stmarys):
            lesson = self.raw(self.a)
            self.raw(self.a, teacher=self.tunde, first=2)
            with self.assertRefusedBy("a_class_has_one_lesson_at_a_time"):
                Lesson.objects.filter(pk=lesson.pk).update(first_period=2, last_period=2)

    def test_two_slots_of_a_day_do_not_overlap(self):
        with connected_to(self.stmarys), self.assertRefusedBy("bell_slots_do_not_overlap"):
            BellSlot.objects.create(
                term=self.first, weekday=MON, kind="other", label="Prep", starts_at="08:10", ends_at="08:20"
            )


class ARefusalSaysWhatItClashedWithTests(TimetableSetUp):
    def refused(self, *groups, **more):
        before = self.lessons()
        with self.assertRaises(services.Clash) as caught:
            self.place(*groups, **more)
        self.assertEqual(self.lessons(), before, "a refused lesson left something behind")
        return str(caught.exception)

    def test_the_teacher(self):
        self.place(self.a, self.b, subject=self.biology)

        self.assertEqual(
            self.refused(self.b, is_split=True),
            "Kemi Maths is already teaching Biology to SS 2A and SS 2B on Monday, period 1.",
        )

    def test_the_class(self):
        self.place(self.a, double=True)

        self.assertEqual(
            self.refused(self.a, period=2, teacher=self.tunde, subject=self.english),
            "SS 2A already has Mathematics with Kemi Maths on Monday, periods 1 and 2. "
            "If the class divides between the two, mark this as an elective split.",
        )

    def test_the_room(self):
        self.place(self.a, room=self.lab)

        self.assertEqual(
            self.refused(self.b, teacher=self.tunde, room=self.lab),
            "Laboratory is already taken by SS 2A for Mathematics on Monday, period 1.",
        )

    def test_everything_at_once_is_said_at_once(self):
        self.place(self.a, room=self.lab)

        said = self.refused(self.a, subject=self.english, room=self.lab)
        for part in ("Kemi Maths is already", "Laboratory is already", "SS 2A already has"):
            self.assertIn(part, said)

    def test_a_double_does_not_cross_a_break_or_the_end_of_the_day(self):
        for period, why in ((3, "a break follows it"), (8, "the last period of the day"), (9, "has no period 9")):
            with self.subTest(period=period), self.assertRaisesMessage(services.NotUsable, why):
                self.place(self.a, period=period, double=True)

    def test_what_is_no_longer_in_use(self):
        with connected_to(self.stmarys):
            Room.objects.filter(pk=self.lab.pk).update(is_active=False)
            self.lab.refresh_from_db()
        with self.assertRaisesMessage(services.NotUsable, "Laboratory is no longer in use"):
            self.place(self.a, room=self.lab)

    def test_a_teacher_who_has_left_or_never_taught_here(self):
        Membership.objects.filter(pk=self.tunde.pk).update(status=MembershipStatus.ENDED)
        self.tunde.refresh_from_db()
        for who in (self.tunde, self.their_teacher, self.bursar):
            with self.subTest(who=who.name), self.assertRaises(services.NotThisSchoolsTeacher):
                self.place(self.a, teacher=who)


class ElectiveSplitTests(TimetableSetUp):
    def splits(self):
        with connected_to(self.stmarys):
            return list(Lesson.objects.order_by("pk").values_list("is_split", flat=True))

    def test_marking_one_marks_the_other(self):
        self.place(self.a, subject=self.biology)
        self.place(self.a, subject=self.english, teacher=self.tunde, is_split=True)

        self.assertEqual(self.splits(), [True, True])

    def test_a_third_subject_may_join(self):
        self.place(self.a, subject=self.biology, is_split=True)
        self.place(self.a, subject=self.english, teacher=self.tunde, is_split=True)
        third = self.person("ola", "Ola Third", Role.TEACHER)
        self.place(self.a, teacher=third, is_split=True)

        self.assertEqual(self.splits(), [True] * 3)

    def test_a_split_is_no_way_round_the_teacher_rule(self):
        self.place(self.a, is_split=True)
        with self.assertRaises(services.Clash):
            self.place(self.b, is_split=True)

    def test_a_refused_split_marks_nothing(self):
        self.place(self.a)
        with self.assertRaises(services.Clash):
            self.place(self.a, subject=self.english, is_split=True)

        self.assertEqual(self.splits(), [False])

    def test_the_one_left_alone_is_ordinary_again(self):
        self.place(self.a, subject=self.biology)
        other = self.place(self.a, subject=self.english, teacher=self.tunde, is_split=True)
        with connected_to(self.stmarys):
            services.clear_lesson(self.first, other.pk)

        self.assertEqual(self.splits(), [False])


class ChangingALessonTests(TimetableSetUp):
    def change(self, lesson, *groups, **more):
        wanted = dict(weekday=MON, first_period=1, subject=self.maths, teacher=self.kemi)
        wanted.update(more)
        with connected_to(self.stmarys):
            return services.change_lesson(
                self.first, lesson.pk, services.Wanted(class_groups=groups or (self.a,), **wanted), by=self.vp.user
            )

    def test_it_moves_with_its_classes(self):
        lesson = self.place(self.a)
        self.change(lesson, self.a, self.b, weekday=FRI, first_period=4, double=True)

        with connected_to(self.stmarys):
            views = services.draft_lessons(self.first, self.stmarys)
        self.assertEqual(
            [(v.weekday, v.first_period, v.last_period, v.classes) for v in views], [(FRI, 4, 5, ("SS 2A", "SS 2B"))]
        )

    def test_it_does_not_clash_with_itself(self):
        lesson = self.place(self.a, room=self.lab)
        self.change(lesson, double=True, room=self.lab)

        self.assertEqual(self.lessons(), [(lesson.pk, MON, 1, 2)])

    def test_a_refused_move_leaves_it_where_it_was(self):
        self.place(self.b, period=2)
        lesson = self.place(self.a)
        before = self.lessons()
        with self.assertRaises(services.Clash):
            self.change(lesson, first_period=2)

        self.assertEqual(self.lessons(), before)
        with connected_to(self.stmarys):
            self.assertEqual(LessonClass.objects.count(), 2, "its class booking went with the refusal")


class WarningsDoNotBlockTests(TimetableSetUp):
    def test_a_teacher_over_the_daily_maximum(self):
        with connected_to(self.stmarys):
            services.set_daily_maximum(2)
        self.place(self.a, period=1, double=True)
        self.assertNotIn("daily-maximum", dict(self.warnings()))
        self.place(self.a, self.b, period=4)

        self.assertEqual(
            dict(self.warnings())["daily-maximum"],
            "Kemi Maths has 3 periods on Monday. The school's daily maximum is 2.",
        )

    def test_the_default_maximum_is_six(self):
        with connected_to(self.stmarys):
            self.assertEqual(services.settings_here().daily_maximum, 6)

    def test_a_subject_twice_on_a_day_but_not_a_double(self):
        self.place(self.a, double=True)
        self.assertNotIn("twice-a-day", dict(self.warnings()))
        self.place(self.a, period=5)

        self.assertEqual(dict(self.warnings())["twice-a-day"], "SS 2A has Mathematics 2 times on Monday.")

    def test_over_and_under_target(self):
        self.target((self.a, self.maths, 1), (self.a, self.english, 3))
        self.place(self.a, double=True)

        found = dict(self.warnings())
        self.assertEqual(found["over-target"], "SS 2A has 2 periods of Mathematics. The target is 1.")
        self.assertEqual(found["under-target"], "SS 2A has 0 periods of English. The target is 3.")

    def test_a_teacher_not_on_who_teaches_what(self):
        self.assign((self.a, self.maths, self.kemi))
        self.place(self.a, self.b)

        self.assertEqual(
            dict(self.warnings())["not-assigned"],
            "Kemi Maths is not down to teach Mathematics to SS 2B on Who teaches what.",
        )

    def test_a_term_with_nobody_assigned_says_so_once(self):
        self.place(self.a)
        self.place(self.b, period=2)

        self.assertEqual([kind for kind, _ in self.warnings()], ["nobody-assigned"])


class ThroughTheApiTests(TimetableSetUp):
    def test_each_hard_clash_is_a_409_with_a_sentence(self):
        self.assertEqual(self.call("post", self.admin, "lessons/", self.body(room_id=self.lab.pk)).status_code, 201)
        for name, body in {
            "teacher": self.body(self.b, subject_id=self.english.pk),
            "class": self.body(teacher_membership_id=self.tunde.pk),
            "room": self.body(self.b, teacher_membership_id=self.tunde.pk, room_id=self.lab.pk),
        }.items():
            with self.subTest(clash=name):
                answer = self.call("post", self.admin, "lessons/", body)
                self.assertEqual(answer.status_code, 409, answer.content)
                self.assertIn("already", answer.json()["detail"])
        self.assertEqual(len(self.lessons()), 1)

    def test_a_combined_lesson_and_a_marked_split_are_allowed(self):
        both = self.call("post", self.admin, "lessons/", self.body(self.a, self.b))
        split = self.call(
            "post", self.admin, "lessons/", self.body(teacher_membership_id=self.tunde.pk, split=True)
        )

        self.assertEqual((both.status_code, split.status_code), (201, 201))
        week = self.call("get", self.admin, f"week/?term_id={self.first.pk}&by=class&key={self.a.pk}&draft=true")
        self.assertEqual(week.json()["elective_note"], services.ELECTIVE_NOTE)

    def test_changing_and_removing(self):
        made = self.call("post", self.admin, "lessons/", self.body()).json()["lesson_id"]
        moved = self.call("put", self.admin, f"lessons/{made}/", self.body(weekday=TUE, first_period=4, double=True))
        self.assertEqual(moved.status_code, 200, moved.content)
        self.assertEqual(self.lessons(), [(made, TUE, 4, 5)])

        for _ in range(2):
            gone = self.call("delete", self.admin, f"lessons/{made}/?term_id={self.first.pk}")
            self.assertEqual(gone.status_code, 204)
        self.assertEqual(self.lessons(), [])
        self.assertEqual(self.call("put", self.admin, f"lessons/{made}/", self.body()).status_code, 409)

    def test_bad_input_is_a_sentence(self):
        for changes in (
            {"subject_id": NOBODY}, {"teacher_membership_id": NOBODY}, {"room_id": NOBODY},
            {"class_group_ids": []}, {"class_group_ids": [NOBODY]}, {"weekday": 6}, {"first_period": 9},
        ):
            with self.subTest(changes=changes):
                answer = self.call("post", self.admin, "lessons/", self.body(**changes))
                self.assertEqual(answer.status_code, 422, answer.content)
                self.assertTrue(answer.json()["detail"].endswith("."))

    def test_another_schools_teacher_is_not_found_and_not_named(self):
        answer = self.call("post", self.admin, "lessons/", self.body(teacher_membership_id=self.their_teacher.pk))

        self.assertEqual(answer.status_code, 422)
        self.assertNotIn("Zara", answer.content.decode())

    def test_the_week_by_class_teacher_and_room(self):
        self.place(self.a, self.b, subject=self.biology, room=self.lab)
        for by, key, title in (
            ("class", self.b.pk, "SS 2B"), ("teacher", self.kemi.pk, "Kemi Maths"), ("room", "Laboratory", "Laboratory"),
        ):
            with self.subTest(by=by):
                body = self.call("get", self.vp, f"week/?term_id={self.first.pk}&by={by}&key={key}&draft=true").json()
                self.assertEqual(body["title"], title)
                row = next(r for r in body["rows"] if r["period"] == 1)
                self.assertEqual(row["cells"][0]["lessons"][0]["classes"], ["SS 2A", "SS 2B"])

    def test_rooms_and_the_daily_maximum(self):
        made = self.call("post", self.admin, "rooms/", {"name": " ICT  room "})
        self.assertEqual((made.status_code, made.json()["name"]), (201, "ICT room"))
        again = self.call("post", self.admin, "rooms/", {"name": "ict ROOM"})
        self.assertEqual((again.status_code, again.json()["detail"]), (422, "There is already a room called ict ROOM."))
        self.assertEqual(self.call("put", self.admin, "settings/", {"daily_maximum": 0}).status_code, 422)
        self.assertEqual(self.call("put", self.admin, "settings/", {"daily_maximum": 5}).status_code, 200)
        self.assertEqual(self.call("get", self.admin, "").json()["daily_maximum"], 5)

    def test_targets_for_several_classes_show_placed_against_target(self):
        self.place(self.a, double=True)
        saved = self.call("put", self.admin, "targets/", {
            "term_id": self.first.pk, "class_group_ids": [self.a.pk, self.b.pk],
            "targets": [{"subject_id": self.maths.pk, "periods": 5}, {"subject_id": self.english.pk, "periods": 0}],
        })
        self.assertEqual((saved.status_code, saved.json()["count"]), (200, 2))

        rows = self.call(
            "get", self.admin, f"targets/?term_id={self.first.pk}&class_group_id={self.a.pk}"
        ).json()["rows"]
        self.assertEqual(
            {r["subject"]: (r["placed"], r["target"]) for r in rows},
            {"Biology": (0, 0), "English": (0, 0), "Mathematics": (2, 5)},
        )


class WhoMayDoWhatTests(TimetableSetUp):
    def writes(self):
        term = self.first.pk
        return (
            ("post", "lessons/", self.body()), ("put", f"lessons/{NOBODY}/", self.body()),
            ("delete", f"lessons/{NOBODY}/?term_id={term}", None),
            ("put", "bell/", {"term_id": term, "days": []}), ("post", "rooms/", {"name": "Hall"}),
            ("put", f"rooms/{self.lab.pk}/", {"name": "Hall"}), ("put", "settings/", {"daily_maximum": 3}),
            ("put", "targets/", {"term_id": term, "class_group_ids": [self.a.pk], "targets": []}),
            ("post", f"terms/{term}/copy/", {}), ("post", f"terms/{term}/fill/preview/", {}),
            ("post", f"terms/{term}/fill/confirm/", {"revision": 0, "lessons": []}),
            ("post", f"terms/{term}/fill/undo/", {}), ("post", f"terms/{term}/publish/", {"revision": 0}),
        )

    def drafts(self):
        term = self.first.pk
        return (
            f"week/?term_id={term}&by=class&key={self.a.pk}&draft=true",
            f"week/?term_id={term}&by=class&key={self.a.pk}&version=1",
            f"print/?term_id={term}&by=class&draft=true", f"versions/?term_id={term}", f"bell/?term_id={term}",
            f"targets/?term_id={term}&class_group_id={self.a.pk}",
        )

    def test_the_three_roles_edit(self):
        for period, member in enumerate((self.admin, self.vp, self.principal), start=1):
            with self.subTest(role=member.role):
                self.assertEqual(
                    self.call("post", member, "lessons/", self.body(first_period=period)).status_code, 201
                )
                self.assertTrue(self.call("get", member, "").json()["may_edit"])

    def test_a_teacher_and_the_bursar_read_and_are_told_they_may_not_edit(self):
        for member in (self.kemi, self.bursar):
            self.assertFalse(self.call("get", member, "").json()["may_edit"])
            for method, path, body in (*self.writes(), *(("get", p, None) for p in self.drafts())):
                with self.subTest(role=member.role, path=path):
                    answer = self.call(method, member, path, body)
                    self.assertEqual(answer.status_code, 403, answer.content)
                    self.assertIn("principal, the vice principal (academic) or an administrator", answer.json()["detail"])
        self.assertEqual(self.lessons(), [])

    def test_everybody_else_gets_a_flat_404(self):
        missing = self.call("get", self.admin, f"week/?term_id={NOBODY}&by=class&key=1&draft=true")
        self.assertEqual(missing.status_code, 404)
        # An administrator at the other school who is a parent here is a parent here.
        grant_membership(self.their_admin.user, self.stmarys, Role.PARENT)
        for member in (self.parent, self.student, self.their_admin):
            for method, path, body in (("get", "", None), *self.writes(), *(("get", p, None) for p in self.drafts())):
                with self.subTest(who=member.name, path=path):
                    answer = self.call(method, member, path, body)
                    self.assertEqual(answer.status_code, 404, answer.content)
                    self.assertEqual(answer.content, missing.content, "the refusal tells the two apart")
        for method, path, body in (("get", "", None), *self.writes()):
            self.assertNotAMember(self.call(method, self.admin, path, body, host=GRACE_HOST))
        for school in (self.stmarys, self.grace):
            self.assertEqual(self.lessons(school), [])

    def test_a_suspended_or_invited_login_reads_and_edits_nothing(self):
        # A parent here too, or the platform would refuse the login before this is asked.
        grant_membership(self.admin.user, self.stmarys, Role.PARENT)
        for status in (MembershipStatus.SUSPENDED, MembershipStatus.INVITED):
            Membership.objects.filter(pk=self.admin.pk).update(status=status)
            with self.subTest(status=status):
                self.assertEqual(self.call("get", self.admin, "").status_code, 404)
                self.assertEqual(self.call("post", self.admin, "lessons/", self.body()).status_code, 404)

    def test_nobody_signed_in_is_a_401(self):
        self.assertEqual(self.client.get(API, HTTP_HOST=HOST).status_code, 401)

    def test_a_write_at_one_school_is_not_at_the_other(self):
        self.call("post", self.admin, "lessons/", self.body())

        self.assertEqual(len(self.lessons()), 1)
        self.assertEqual(self.lessons(self.grace), [])


class CopyLastTermTests(TimetableSetUp):
    def copy(self, term=None):
        with connected_to(self.stmarys):
            return services.copy_last_term(term or self.second, by=self.admin.user)

    def test_it_brings_the_bell_the_targets_and_the_lessons(self):
        self.target((self.a, self.maths, 5))
        self.place(self.a, self.b, double=True, room=self.lab)
        done = self.copy()

        self.assertEqual(done.copied, 1)
        with connected_to(self.stmarys):
            view, = services.draft_lessons(self.second, self.stmarys)
            self.assertEqual((view.length, view.classes, view.room), (2, ("SS 2A", "SS 2B"), "Laboratory"))
            self.assertEqual(bell.week_of(self.second), bell.week_of(self.first))
            self.assertEqual(services.targets_of(self.second), {(self.a.pk, self.maths.pk): 5})

    def test_it_never_writes_over_a_lesson(self):
        self.place(self.a)
        self.copy()
        with self.assertRaises(services.TimetableNotEmpty):
            self.copy()

    def test_what_no_longer_exists_is_left_behind_and_counted(self):
        self.place(self.a)
        self.place(self.b, period=2, subject=self.english)
        self.place(self.b, period=3, teacher=self.tunde)
        self.place(self.b, period=8)
        with connected_to(self.stmarys):
            ClassGroup.objects.filter(pk=self.a.pk).update(is_active=False)
            Subject.objects.filter(pk=self.english.pk).update(is_active=False)
            short = {day: slots[:-1] for day, slots in bell.default_week().items()}
            bell.change(self.second, short)
        Membership.objects.filter(pk=self.tunde.pk).update(status=MembershipStatus.ENDED)
        done = self.copy()

        self.assertEqual(
            (done.copied, done.skipped_class, done.skipped_subject, done.skipped_teacher, done.skipped_period),
            (0, 1, 1, 1, 1),
        )

    def test_the_first_term_of_all_has_nothing_to_copy(self):
        with self.assertRaises(services.NoEarlierTerm):
            self.copy(self.first)


class TheRevisionTests(TimetableSetUp):
    def test_a_refused_change_does_not_move_it_and_a_saved_one_does(self):
        with connected_to(self.stmarys):
            start = services.revision_of(self.first)
        self.place(self.a)
        with self.assertRaises(services.Clash):
            self.place(self.b)
        with connected_to(self.stmarys), transaction.atomic():
            self.assertEqual(services.revision_of(self.first), start + 1)
