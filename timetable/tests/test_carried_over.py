"""Migration 0003: T1's lessons as the draft and a version 1 only staff see."""

import importlib
from datetime import time
from unittest import mock

from django.apps import apps
from django.db import connection

from schools.tests.tenants import connected_to
from timetable import bell, services
from timetable.models import (
    BellSlot,
    Lesson,
    Period,
    Publication,
    PublishedLesson,
    TimetableDraft,
    TimetableSlot,
)

from . import test_timetable as t

carry = importlib.import_module("timetable.migrations.0003_t1s_timetable_is_carried_over")


class CarriedOverTests(t.TimetableSetUp):
    def setUp(self):
        for school in (self.stmarys, self.grace):
            with connected_to(school):
                BellSlot.objects.all().delete()
                TimetableDraft.objects.all().delete()
        with connected_to(self.stmarys):
            clock = lambda text: time.fromisoformat(text)  # noqa: E731
            Period.objects.create(starts_at=clock("07:40"), ends_at=clock("08:00"), label="Assembly")
            self.p = [
                Period.objects.create(starts_at=clock(a), ends_at=clock(b), label=label)
                for a, b, label in (
                    ("08:00", "08:40", "Period 1"), ("08:45", "09:25", ""), ("09:45", "10:25", "Period 3"),
                )
            ]

    def slot(self, group, period, day=t.MON, subject=None, teacher=None):
        TimetableSlot.objects.create(
            term=self.first, class_group=group, weekday=day, period=period, subject=subject or self.maths,
            teacher_membership_id=(teacher or self.kemi).pk,
        )

    def run_it(self, school=None):
        with connected_to(school or self.stmarys):
            carry.carry_over(apps, mock.Mock(connection=connection))

    def test_the_bell_the_doubles_and_the_combined_lessons(self):
        with connected_to(self.stmarys):
            self.slot(self.a, self.p[0])
            self.slot(self.a, self.p[1])
            self.slot(self.a, self.p[2])  # after the gap, so not part of the double
            self.slot(self.a, self.p[0], t.TUE, self.biology)
            self.slot(self.b, self.p[0], t.TUE, self.biology)
        self.run_it()
        with connected_to(self.stmarys):
            monday = bell.week_of(self.first)[0]["slots"]
            self.assertEqual(
                [(s["kind"], s["number"], s["starts_at"]) for s in monday],
                [("assembly", None, "07:40"), ("period", 1, "08:00"), ("period", 2, "08:45"),
                 ("short_break", None, "09:25"), ("period", 3, "09:45")],
            )
            self.assertEqual(
                [(v.weekday, v.first_period, v.last_period, v.subject, v.classes)
                 for v in services.draft_lessons(self.first, self.stmarys)],
                [(1, 1, 2, "Mathematics", ("SS 2A",)), (1, 3, 3, "Mathematics", ("SS 2A",)),
                 (2, 1, 1, "Biology", ("SS 2A", "SS 2B"))],
            )
            # A term still to come gets the bell, and no lessons and no version.
            self.assertTrue(BellSlot.objects.filter(term=self.second).exists())
            self.assertFalse(Lesson.objects.filter(term=self.second).exists())

    def test_version_one_is_for_staff_and_says_the_same(self):
        with connected_to(self.stmarys):
            self.slot(self.a, self.p[0])
        self.run_it()
        with connected_to(self.stmarys):
            version = Publication.objects.get()
            self.assertEqual((version.number, version.staff_only, version.lesson_count, version.by_name), (1, True, 1, ""))
            row = PublishedLesson.objects.get()
            self.assertEqual((row.teacher_name, row.class_names, row.subject_name), ("Kemi Maths", ["SS 2A"], "Mathematics"))
            self.assertTrue(services.has_unpublished_changes(self.first), "the school could not publish it itself")

    def test_a_school_with_no_timetable_gets_nothing(self):
        self.run_it(self.grace)
        with connected_to(self.grace):
            self.assertFalse(BellSlot.objects.exists() or Publication.objects.exists())

    def test_the_way_back_removes_the_copies_and_keeps_t1s_rows(self):
        with connected_to(self.stmarys):
            self.slot(self.a, self.p[0])
        self.run_it()
        with connected_to(self.stmarys):
            carry.take_back(apps, None)
            self.assertFalse(Lesson.objects.exists() or Publication.objects.exists() or BellSlot.objects.exists())
            self.assertEqual(TimetableSlot.objects.count(), 1)
