"""Draft and published: who sees which, what a version keeps, and that it does not change."""

from datetime import date
from unittest import mock

from academics.models import ClassGroup, ClassPlacement, Term
from accounts.models import Guardianship, Membership, MembershipStatus, Role, User
from accounts.services import enroll_student, grant_membership
from gradebook.models import Subject
from schools.tests.tenants import connected_to
from timetable import bell, publish, services
from timetable.models import Lesson, Publication, PublishedLesson

from . import test_timetable as t


class PublishSetUp(t.TimetableSetUp):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        Guardianship.objects.create(guardian=cls.parent.user, student=cls.student)
        # Another family's child, in the class beside.
        other = enroll_student(User.objects.create_user("emeka", None, full_name="Emeka Eze"), cls.stmarys)
        with connected_to(cls.stmarys):
            ClassPlacement.objects.create(class_group=cls.a, term=cls.first, student_membership_id=cls.student.pk)
            ClassPlacement.objects.create(class_group=cls.b, term=cls.first, student_membership_id=other.pk)

    def publish(self, member=None):
        with connected_to(self.stmarys):
            revision = services.revision_of(self.first)
        return self.call("post", member or self.admin, f"terms/{self.first.pk}/publish/", {"revision": revision})

    def carried_over(self):
        """The staff-only version migration 0003 makes, by hand."""
        with connected_to(self.stmarys):
            version = Publication.objects.create(
                term=self.first, number=1, bell=bell.week_of(self.first), staff_only=True, lesson_count=1,
                classes=[{"id": self.a.pk, "name": "SS 2A"}], draft_revision=services.revision_of(self.first),
            )
            PublishedLesson.objects.create(
                publication=version, weekday=1, first_period=1, last_period=1, subject_name="Mathematics",
                subject_code="MTH", teacher_membership_id=self.kemi.pk, teacher_name="Kemi Maths",
                class_ids=[self.a.pk], class_names=["SS 2A"],
            )

    def seen(self, member, by="class", key=None, host=t.HOST):
        """`[(weekday, period, subject)]` on the staff page's published week, or the status."""
        answer = self.call(
            "get", member, f"week/?term_id={self.first.pk}&by={by}&key={key or self.a.pk}", host=host
        )
        return self.lessons_in(answer.json()) if answer.status_code == 200 else answer.status_code

    @staticmethod
    def lessons_in(week):
        return [
            (cell["weekday"], row["period"], lesson["subject"])
            for row in week["rows"] for cell in row["cells"] for lesson in cell["lessons"]
        ]


class PublishingTests(PublishSetUp):
    def test_it_records_who_and_when_and_numbers_the_versions(self):
        self.place(self.a)
        first = self.publish(self.principal)
        self.assertEqual(first.status_code, 201, first.content)
        self.place(self.a, period=2)
        self.publish(self.vp)

        listed = self.call("get", self.admin, f"versions/?term_id={self.first.pk}").json()
        self.assertEqual(
            [(v["number"], v["by"], v["lessons"], v["staff_only"]) for v in listed],
            [(2, "Vera Vp", 2, False), (1, "Ngozi Head", 1, False)],
        )
        older = self.call(
            "get", self.admin, f"week/?term_id={self.first.pk}&by=class&key={self.a.pk}&version=1"
        ).json()
        self.assertEqual(self.lessons_in(older), [(1, 1, "Mathematics")])

    def test_nothing_to_publish_is_a_sentence(self):
        self.assertEqual(self.publish().status_code, 422)
        self.place(self.a)
        self.assertEqual(self.publish().status_code, 201)
        self.assertEqual(self.publish().json()["detail"], "Nothing has changed since the last version was published.")

    def test_a_draft_somebody_else_moved_is_not_published_unseen(self):
        self.place(self.a)
        with connected_to(self.stmarys):
            seen = services.revision_of(self.first)
        self.place(self.b, period=2)

        answer = self.call("post", self.admin, f"terms/{self.first.pk}/publish/", {"revision": seen})
        self.assertEqual(answer.status_code, 409)

    def test_a_version_keeps_every_name_as_it_read(self):
        self.place(self.a, room=self.lab)
        self.publish()
        with connected_to(self.stmarys):
            Subject.objects.filter(pk=self.maths.pk).update(name="Maths renamed")
            ClassGroup.objects.filter(pk=self.a.pk).update(name="SS 2 Gold")
            bell.change(self.first, {1: bell.default_day()})
            row = PublishedLesson.objects.get()
            self.assertEqual(
                (row.subject_name, row.class_names, row.teacher_name, row.room_name),
                ("Mathematics", ["SS 2A"], "Kemi Maths", "Laboratory"),
            )
            self.assertEqual(sum(bool(d["slots"]) for d in Publication.objects.get().bell), 5)

    def test_the_database_refuses_a_change_to_a_version(self):
        self.place(self.a)
        self.publish()
        with connected_to(self.stmarys):
            for change in (
                lambda: Publication.objects.update(by_name="Somebody else"),
                lambda: PublishedLesson.objects.update(teacher_name="Somebody else"),
                lambda: PublishedLesson.objects.all().delete(),
                lambda: Publication.objects.all().delete(),
            ):
                with self.assertRefusedBy("does not change"):
                    change()


class OnlyWhatIsPublishedTests(PublishSetUp):
    def test_staff_read_the_published_version_and_never_the_draft(self):
        self.place(self.a)
        for member in (self.kemi, self.bursar):
            self.assertEqual(self.seen(member), 404)
            self.assertIsNone(self.call("get", member, "").json()["published"])
        self.publish()
        self.place(self.a, period=5, subject=self.biology)
        for member in (self.kemi, self.bursar):
            with self.subTest(role=member.role):
                self.assertEqual(self.seen(member), [(1, 1, "Mathematics")])
        self.assertNotIn("Biology", self.call("get", self.kemi, f"week/?term_id={self.first.pk}&by=teacher&key={self.kemi.pk}").content.decode())

    def test_a_teachers_own_week_and_today(self):
        self.place(self.a, double=True)
        self.place(self.b, day=t.TUE, period=4)
        self.place(self.b, period=3, teacher=self.tunde, subject=self.english)
        self.publish()
        self.place(self.b, period=6)
        for day, today in ((date(2026, 10, 5), ["Period 1", "Period 2"]), (date(2026, 10, 7), []), (date(2026, 10, 10), None)):
            with self.subTest(day=day), mock.patch("timetable.api.timezone.localdate", return_value=day):
                body = self.call("get", self.kemi, "mine/").json()
                self.assertEqual(self.lessons_in(body["week"]), [(1, 1, "Mathematics"), (1, 2, "Mathematics"), (2, 4, "Mathematics")])
                if today is None:
                    self.assertIsNone(body["today"])
                else:
                    self.assertEqual([row["label"] for row in body["lessons_today"]], today)

    def test_mine_is_a_teachers_page(self):
        grant_membership(self.their_teacher.user, self.stmarys, Role.PARENT)
        for member in (self.admin, self.bursar, self.parent, self.their_teacher):
            with self.subTest(who=member.name):
                self.assertEqual(self.call("get", member, "mine/").status_code, 404)
        self.assertIsNone(self.call("get", self.kemi, "mine/").json()["week"])

    def test_a_parent_sees_their_childs_class_and_no_other(self):
        self.place(self.a)
        self.place(self.b, period=2, subject=self.english, teacher=self.tunde)
        self.assertIsNone(self.call("get", self.parent, "family/").json()["children"][0]["week"])
        self.publish()
        self.place(self.a, period=3, subject=self.biology)

        child, = self.call("get", self.parent, "family/").json()["children"]
        self.assertEqual((child["name"], child["class_group"]), ("Ada Obi", "SS 2A"))
        self.assertEqual(self.lessons_in(child["week"]), [(1, 1, "Mathematics")])

    def test_a_carried_over_version_is_for_staff_only(self):
        self.carried_over()

        self.assertEqual(self.seen(self.kemi), [(1, 1, "Mathematics")])
        self.assertIsNotNone(self.call("get", self.kemi, "mine/").json()["week"])
        self.assertIsNone(self.call("get", self.parent, "family/").json()["children"][0]["week"])
        self.assertFalse(self.cards()["has_timetable"])

        self.place(self.a, period=4)
        self.assertEqual(self.publish().status_code, 201)
        self.assertEqual(
            self.lessons_in(self.call("get", self.parent, "family/").json()["children"][0]["week"]), [(1, 4, "Mathematics")]
        )
        self.assertTrue(self.cards()["has_timetable"])

    def test_the_carried_over_draft_can_be_published_as_it_stands(self):
        self.place(self.a)
        self.carried_over()

        self.assertEqual(self.publish().status_code, 201)

    def cards(self):
        self.client.force_login(self.parent.user)
        return self.client.get("/api/results/cards/", HTTP_HOST=t.HOST).json()

    def test_a_family_page_is_a_familys(self):
        self.place(self.a)
        self.publish()
        grant_membership(self.parent.user, self.grace, Role.PARENT)
        for member, host in ((self.kemi, t.HOST), (self.student, t.HOST), (self.admin, t.HOST), (self.parent, t.GRACE_HOST)):
            with self.subTest(who=member.name, host=host):
                self.assertEqual(self.call("get", member, "family/", host=host).status_code, 404)
        self.assertNotAMember(self.call("get", self.their_admin, "family/"))

    def test_a_child_who_has_left_shows_nothing(self):
        self.place(self.a)
        self.publish()
        Membership.objects.filter(pk=self.student.pk).update(status=MembershipStatus.ENDED)

        self.assertEqual(self.call("get", self.parent, "family/").status_code, 404)

    def test_the_other_schools_timetable_is_never_visible(self):
        """Grace has the same class names and, very likely, the same ids."""
        self.place(self.a)
        self.publish()
        with connected_to(self.grace):
            services.place_lesson(self.theirs["first"], services.Wanted(
                weekday=2, first_period=2, class_groups=(self.theirs["a"],), subject=self.theirs["biology"],
                teacher=self.their_teacher,
            ))
            publish.publish(self.theirs["first"], self.grace, services.revision_of(self.theirs["first"]))
            self.assertEqual(Lesson.objects.count(), 1)

        self.assertEqual(self.seen(self.kemi), [(1, 1, "Mathematics")])
        path = f"week/?term_id={self.first.pk}&by=class&key={self.a.pk}"
        self.assertNotAMember(self.call("get", self.kemi, path, host=t.GRACE_HOST))
        self.assertNotAMember(self.call("get", self.their_teacher, path))
        # A parent with a child at each school sees each child at their own school only.
        grant_membership(self.parent.user, self.grace, Role.PARENT)
        theirs = self.person("bayo", "Bayo Grace", Role.STUDENT, self.grace)
        Guardianship.objects.create(guardian=self.parent.user, student=theirs)
        with connected_to(self.grace):
            ClassPlacement.objects.create(
                class_group=self.theirs["a"], term=self.theirs["first"], student_membership_id=theirs.pk
            )
        for host, name, lesson in ((t.HOST, "Ada Obi", (1, 1, "Mathematics")), (t.GRACE_HOST, "Bayo Grace", (2, 2, "Biology"))):
            with self.subTest(host=host):
                child, = self.call("get", self.parent, "family/", host=host).json()["children"]
                self.assertEqual((child["name"], self.lessons_in(child["week"])), (name, [lesson]))

    def test_only_the_current_term_reaches_a_family(self):
        self.place(self.a)
        self.publish()
        with connected_to(self.stmarys):
            Term.objects.filter(pk=self.first.pk).update(is_current=False)
            Term.objects.filter(pk=self.second.pk).update(is_current=True)

        self.assertEqual(self.call("get", self.parent, "family/").json()["children"], [
            {"name": "Ada Obi", "class_group": "", "week": None}
        ])
