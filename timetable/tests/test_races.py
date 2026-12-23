"""Two people saving at the same moment, on two connections, at two schools.

`TransactionTestCase`, because a race needs two real transactions. Each race is run
twice: through the service, where the second save waits and reads a sentence; and straight
into the tables with no lock at all, where the constraint alone refuses it.
"""

import threading
from datetime import date

from django.db import IntegrityError, connection, connections, transaction
from django.test import TransactionTestCase
from psycopg2.errors import DeadlockDetected

from academics.models import ClassGroup, Term, TermName
from accounts.models import Role, User
from accounts.services import grant_membership
from gradebook.models import Subject
from schools.models import School
from schools.tests.tenants import connected_to
from timetable import bell, services
from timetable.models import Lesson, LessonClass, Room

SCHOOLS = (("St Mary's", "st-marys", "st_marys"), ("Grace Academy", "grace", "grace"))


class RacesTests(TransactionTestCase):
    def setUp(self):
        self.at = {}
        for name, slug, schema in SCHOOLS:
            school = School(name=name, slug=slug, schema_name=schema)
            school.save()
            staff = [
                grant_membership(User.objects.create_user(f"{slug}{n}", None, full_name=f"Teacher {n}"), school, Role.TEACHER)
                for n in range(2)
            ]
            with connected_to(school):
                term = Term.objects.create(
                    session="2026/2027", name=TermName.FIRST, starts_on=date(2026, 9, 14), ends_on=date(2026, 12, 11)
                )
                bell.change(term, bell.default_week())
                self.at[slug] = dict(
                    school=school, term=term, staff=staff, room=Room.objects.create(name="Laboratory"),
                    groups=[ClassGroup.objects.create(name=f"SS 1{arm}", level=4) for arm in "AB"],
                    subject=Subject.objects.create(name="Biology", code="BIO"),
                )

    def tearDown(self):
        connection.set_schema_to_public()
        with connection.cursor() as cursor:
            for _, _, schema in SCHOOLS:
                cursor.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')

    def together(self, *jobs):
        """Each job on its own connection, released at once. What each raised, or None."""
        gate, raised = threading.Barrier(len(jobs)), [None] * len(jobs)

        def run(n, school, job):
            try:
                with connected_to(school):
                    gate.wait(timeout=20)
                    job()
            except Exception as exc:  # noqa: BLE001 - the test reads what it was
                raised[n] = exc
            finally:
                connections.close_all()

        threads = [threading.Thread(target=run, args=(n, *job)) for n, job in enumerate(jobs)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)
        return raised

    def pairs(self, here):
        """The two lessons of each hard clash: `(name, [(class, teacher, room), ...])`."""
        (a, b), (x, y), room = here["groups"], here["staff"], here["room"]
        return (
            ("teacher", (a, x, None), (b, x, None)), ("class", (a, x, None), (a, y, None)),
            ("room", (a, x, room), (b, y, room)),
        )

    def test_two_saves_at_once_cannot_clash(self):
        for slug, here in self.at.items():
            for day, (name, *both) in enumerate(self.pairs(here), start=1):
                with self.subTest(school=slug, clash=name):
                    def save(group, teacher, room, here=here, day=day):
                        return lambda: services.place_lesson(here["term"], services.Wanted(
                            weekday=day, first_period=1, class_groups=(group,), subject=here["subject"],
                            teacher=teacher, room=room,
                        ))
                    raised = self.together(*((here["school"], save(*one)) for one in both))
                    self.assertEqual(sorted(type(e).__name__ for e in raised), ["Clash", "NoneType"])
                    said, = (str(e) for e in raised if e)
                    self.assertIn("already", said)
                    with connected_to(here["school"]):
                        self.assertEqual(Lesson.objects.filter(weekday=day).count(), 1)

    def test_the_constraints_hold_with_no_lock_at_all(self):
        for slug, here in self.at.items():
            for day, (name, *both) in enumerate(self.pairs(here), start=1):
                with self.subTest(school=slug, clash=name):
                    def write(group, teacher, room, here=here, day=day):
                        def job():
                            when = dict(term=here["term"], weekday=day, first_period=1, last_period=1)
                            with transaction.atomic():
                                lesson = Lesson.objects.create(
                                    subject=here["subject"], teacher_membership_id=teacher.pk, room=room, **when
                                )
                                LessonClass.objects.create(lesson=lesson, class_group=group, **when)
                        return job
                    raised = self.together(*((here["school"], write(*one)) for one in both))
                    failed = [e for e in raised if e]
                    self.assertEqual(len(failed), 1, raised)
                    # Each may be waiting for the other's row when the constraint is checked:
                    # then Postgres ends one of them as a deadlock, which refuses it too.
                    if not isinstance(failed[0].__cause__, DeadlockDetected):
                        self.assertIsInstance(failed[0], IntegrityError)
                        self.assertEqual(services.constraint_of(failed[0]), f"a_{name}_has_one_lesson_at_a_time")
                    with connected_to(here["school"]):
                        self.assertEqual(Lesson.objects.filter(weekday=day).count(), 1)

    def test_a_save_and_a_shorter_day_cannot_both_win_unseen(self):
        """Either the lesson is in and the bell asks about it, or the period has gone."""
        for slug, here in self.at.items():
            with self.subTest(school=slug):
                short = {day: slots[:-1] for day, slots in bell.default_week().items()}
                raised = self.together(
                    (here["school"], lambda: services.place_lesson(here["term"], services.Wanted(
                        weekday=5, first_period=8, class_groups=(here["groups"][0],), subject=here["subject"],
                        teacher=here["staff"][0],
                    ))),
                    (here["school"], lambda: bell.change(here["term"], short)),
                )
                self.assertIn(
                    sorted(type(e).__name__ for e in raised), (["NoneType", "NotUsable"], ["NoneType", "WouldDrop"])
                )
                with connected_to(here["school"]):
                    self.assertEqual(Lesson.objects.filter(weekday=5).exists(), raised[0] is None)

    def test_one_school_never_waits_for_or_clashes_with_the_other(self):
        jobs = []
        for here in self.at.values():
            jobs.append((here["school"], lambda here=here: services.place_lesson(here["term"], services.Wanted(
                weekday=4, first_period=1, class_groups=(here["groups"][0],), subject=here["subject"], teacher=here["staff"][0],
            ))))

        self.assertEqual(self.together(*jobs), [None, None])
