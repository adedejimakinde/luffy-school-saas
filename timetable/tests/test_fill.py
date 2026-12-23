"""The auto-fill's search, on plain data: no school, no database."""

from collections import Counter

from django.test import SimpleTestCase

from timetable.fill import Taken, Want, solve

from . import generated

DAYS = {1: [1, 2, 3], 2: [1, 2, 3]}


def clashes(taken, placed):
    """Every (class or teacher, day, period) held twice."""
    held = Counter()
    for lesson in taken:
        for period in lesson.periods:
            held.update(("class", c, lesson.weekday, period) for c in lesson.class_ids)
            held[("teacher", lesson.teacher_id, lesson.weekday, period)] += 1
    for p in placed:
        held[("class", p.class_id, p.weekday, p.period)] += 1
        held[("teacher", p.teacher_id, p.weekday, p.period)] += 1
    return [key for key, count in held.items() if count > 1]


class SolveTests(SimpleTestCase):
    def test_a_school_of_thirty_arms_and_forty_teachers(self):
        """1,140 periods in a week of 40, every one placed, nothing clashing."""
        wants = generated.wants()
        self.assertEqual(len(generated.class_names()), 30)
        self.assertEqual(len({w.teacher_id for w in wants}), 40)

        answer = solve(generated.DAYS, [], wants)

        self.assertEqual(clashes([], answer.placed), [])
        self.assertEqual((len(answer.placed), answer.missed), (sum(w.periods for w in wants), []))
        self.assertLess(answer.seconds, 10)

    def test_the_same_question_has_the_same_answer(self):
        wants = generated.wants()

        self.assertEqual(solve(generated.DAYS, [], wants).placed, solve(generated.DAYS, [], wants).placed)

    def test_what_is_placed_already_is_worked_round(self):
        """Doubles, a combined lesson and a split, all by hand, before the rest."""
        taken = [
            Taken(1, (1, 2), (0,), 0, 1000), Taken(1, (1,), (1, 2), 13, 1001),
            Taken(2, (4,), (3,), 2, 1002), Taken(2, (4,), (3,), 6, 1003),
        ]
        wants = generated.wants()
        answer = solve(generated.DAYS, taken, wants)

        # The split holds its class twice by design; nothing else may be held twice.
        self.assertEqual(clashes(taken, answer.placed), [("class", 3, 2, 4)])

    def test_a_subject_is_kept_off_the_same_day_twice(self):
        answer = solve({d: [1, 2, 3, 4] for d in range(1, 6)}, [], [Want(1, 1, 9, 5)])

        self.assertEqual(sorted(p.weekday for p in answer.placed), [1, 2, 3, 4, 5])

    def test_a_teachers_load_is_spread_over_the_week(self):
        answer = solve({d: list(range(1, 9)) for d in range(1, 6)}, [], [Want(c, 1, 9, 2) for c in range(5)])

        self.assertEqual(Counter(p.weekday for p in answer.placed), Counter({d: 2 for d in range(1, 6)}))

    def test_it_moves_its_own_to_make_room(self):
        """Class 1 can meet teacher 8 only in one period, which the first lesson placed takes."""
        taken = [Taken(1, (1, 2), (5,), 5, 8), Taken(2, (1, 2, 3), (5,), 5, 8)]
        answer = solve(DAYS, taken, [Want(1, 1, 7, 5), Want(1, 2, 8, 1)])

        self.assertEqual(answer.missed, [])
        self.assertIn((1, 3), [(p.weekday, p.period) for p in answer.placed if p.teacher_id == 8])

    def test_what_cannot_be_placed_says_what_stood_in_the_way(self):
        full = solve(DAYS, [], [Want(1, 1, 7, 7)])
        self.assertEqual((full.missed[0].periods, full.missed[0].class_free), (1, []))

        busy = solve(DAYS, [Taken(2, (1, 2, 3), (5,), 5, 7)], [Want(1, 1, 7, 4)])
        self.assertEqual((busy.missed[0].periods, busy.missed[0].teacher_full_days), (1, [2]))
        self.assertEqual({day for day, _ in busy.missed[0].class_free}, {2})
