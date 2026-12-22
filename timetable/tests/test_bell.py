"""The bell schedule: its default, each day its own, and what a change would drop."""

from datetime import time

from schools.tests.tenants import connected_to
from timetable import bell, services
from timetable.models import BellSlot, Lesson

from . import test_timetable as t


def week_without(day, *numbers):
    """The default week, less these period numbers on one day."""
    week = bell.default_week()
    kept, number = [], 0
    for slot in week[day]:
        number += slot.kind == "period"
        if slot.kind != "period" or number not in numbers:
            kept.append(slot)
    return {**week, day: kept}


def as_payload(week):
    return [
        {"weekday": day, "slots": [
            {"kind": s.kind, "starts_at": f"{s.starts_at:%H:%M}", "ends_at": f"{s.ends_at:%H:%M}", "label": s.label}
            for s in slots
        ]}
        for day, slots in week.items()
    ]


class TheDefaultTests(t.TimetableSetUp):
    def test_eight_forty_minute_periods_an_assembly_and_two_breaks(self):
        with connected_to(self.stmarys):
            for day in range(1, 6):
                slots = list(BellSlot.objects.filter(term=self.first, weekday=day).order_by("starts_at"))
                self.assertEqual(
                    [s.number or s.kind for s in slots],
                    ["assembly", 1, 2, 3, "short_break", 4, 5, 6, "long_break", 7, 8],
                )
                for slot in slots:
                    if slot.number:
                        minutes = (slot.ends_at.hour - slot.starts_at.hour) * 60 + slot.ends_at.minute - slot.starts_at.minute
                        self.assertEqual(minutes, 40)

    def test_it_is_offered_and_not_saved_until_somebody_saves_it(self):
        answer = self.call("get", self.admin, f"bell/?term_id={self.second.pk}").json()

        self.assertFalse(answer["is_set"])
        self.assertEqual(len(answer["days"]), 5)
        with connected_to(self.stmarys):
            self.assertFalse(BellSlot.objects.filter(term=self.second).exists())


class ChangingItTests(t.TimetableSetUp):
    def change(self, week, **more):
        with connected_to(self.stmarys):
            return bell.change(self.first, week, **more)

    def everything(self):
        with connected_to(self.stmarys):
            return bell.week_of(self.first), list(Lesson.objects.order_by("pk").values()), services.revision_of(self.first)

    def test_a_friday_that_ends_early_is_fridays_alone(self):
        self.change(week_without(t.FRI, 7, 8))
        with connected_to(self.stmarys):
            self.assertEqual(
                [BellSlot.objects.filter(term=self.first, weekday=d, number__isnull=False).count() for d in range(1, 6)],
                [8, 8, 8, 8, 6],
            )

    def test_moving_the_times_drops_nothing(self):
        self.place(self.a, double=True)
        later = {
            day: [bell.Slot(s.kind, time(s.starts_at.hour + 1, s.starts_at.minute), time(s.ends_at.hour + 1, s.ends_at.minute), s.label) for s in slots]
            for day, slots in bell.default_week().items()
        }

        self.assertEqual(self.change(later), 0)
        self.assertEqual(len(self.lessons()), 1)

    def test_it_lists_what_would_go_and_changes_nothing_until_confirmed(self):
        kept = self.place(self.a, day=t.MON, period=8)
        lost = self.place(self.a, self.b, day=t.FRI, period=8, subject=self.biology)
        before = self.everything()
        body = {"term_id": self.first.pk, "days": as_payload(week_without(t.FRI, 7, 8))}

        asked = self.call("put", self.admin, "bell/", body)
        self.assertEqual(asked.status_code, 409)
        self.assertEqual(
            asked.json()["dropped"],
            [{"lesson_id": lost.pk, "says": "Friday, period 8: Biology, SS 2A and SS 2B, Kemi Maths"}],
        )
        self.assertEqual(self.everything(), before, "the question changed something")

        done = self.call("put", self.admin, "bell/", {**body, "confirmed": [lost.pk]})
        self.assertEqual((done.status_code, done.json()), (200, {"dropped": 1}))
        self.assertEqual([pk for pk, *_ in self.lessons()], [kept.pk])

    def test_agreeing_to_one_list_is_not_agreeing_to_a_longer_one(self):
        first = self.place(self.a, day=t.FRI, period=8)
        self.place(self.a, day=t.FRI, period=7)
        before = self.everything()

        with self.assertRaises(bell.WouldDrop):
            self.change(week_without(t.FRI, 7, 8), confirmed=[first.pk])
        self.assertEqual(self.everything(), before)

    def test_a_break_in_the_middle_of_a_double_drops_it(self):
        double = self.place(self.a, period=4, double=True)
        week = bell.default_week()
        week[t.MON] = [
            bell.Slot("period", time(8 + n, 0), time(8 + n, 40)) for n in range(4)
        ] + [bell.Slot("lunch", time(11, 40), time(12, 0))] + [bell.Slot("period", time(12, 0), time(12, 40))]

        with self.assertRaises(bell.WouldDrop) as caught:
            self.change(week)
        self.assertEqual([x.pk for x in caught.exception.lessons], [double.pk])

    def test_what_is_not_a_schedule_is_refused_in_words(self):
        period = lambda a, b: bell.Slot("period", time.fromisoformat(a), time.fromisoformat(b))  # noqa: E731
        for week, why in (
            ({1: [period("08:00", "08:40"), period("08:30", "09:10")]}, "08:00 to 08:40 and 08:30 to 09:10 overlap"),
            ({1: [period("08:40", "08:00")]}, "ends before it starts"),
            ({1: [bell.Slot("lunch", time(8), time(9))]}, "at least one teaching period"),
            ({6: [period("08:00", "08:40")]}, "Monday to Friday"),
            ({1: [bell.Slot("nap", time(8), time(9))]}, "Choose a period"),
        ):
            with self.subTest(why=why), self.assertRaisesMessage(services.NotUsable, why):
                self.change(week)

    def test_the_other_school_keeps_its_own(self):
        with connected_to(self.grace):
            before = bell.week_of(self.theirs["first"])
        self.change(week_without(t.MON, 8))
        with connected_to(self.grace):
            self.assertEqual(bell.week_of(self.theirs["first"]), before)
