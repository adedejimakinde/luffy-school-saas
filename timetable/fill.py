"""Placing the periods a school has not placed: plain Python over plain data.

No query and no model, so the search can be timed and tested on its own.
`timetable/filling.py` reads the draft into this and writes the answer back.

**What it is given**: the periods each day has, the lessons already placed (which it
never touches), and what is still wanted: so many single periods of one subject for
one class, with one teacher.

**How it works.** Each wanted period goes to the best slot where its class and its
teacher are both free. When there is none, it takes a slot from another period *this
fill* placed, which goes back in the queue, and may not return to that slot for a
while. That repair is what fills a week that is nearly full. The best state seen is the
answer. Then a second pass moves or swaps periods to part a subject from itself on one
day and to even out a teacher's days.

**The same input gives the same answer**: the random numbers are seeded, and the search
stops on a count of steps. The clock is only a backstop.
"""

import random
import time
from dataclasses import dataclass, field

#: Stop looking after this many seconds, whatever is left. The promise is ten.
TIME_LIMIT = 6.0
#: Stop repairing after this many steps in a row that leave no fewer unplaced.
PATIENCE = 6000

FREE, FIXED = -1, -2

# What a slot costs. A subject twice on one day is worse than moving one period this
# fill placed, so the search moves one first and settles for the double second.
EJECT, TWICE_A_DAY, OVER_THE_DAY, DAY_LOAD = 10, 14, 8, 1


@dataclass(frozen=True)
class Taken:
    """A lesson already in the draft. A combined one names several classes."""

    weekday: int
    periods: tuple
    class_ids: tuple
    subject_id: int
    teacher_id: int


@dataclass(frozen=True)
class Want:
    """`periods` more single periods of this subject, for this class, with this teacher."""

    class_id: int
    subject_id: int
    teacher_id: int
    periods: int


@dataclass(frozen=True)
class Placed:
    class_id: int
    subject_id: int
    teacher_id: int
    weekday: int
    period: int


@dataclass
class Missed:
    """What could not be placed, and what stood in the way at the end."""

    want: Want
    periods: int
    #: `[(weekday, period)]` the class still has free. The teacher is busy in all of them.
    class_free: list
    #: Of the days in `class_free`, those on which the teacher has no free period at all.
    teacher_full_days: list


@dataclass
class Answer:
    placed: list = field(default_factory=list)
    missed: list = field(default_factory=list)
    steps: int = 0
    seconds: float = 0.0


class _Search:
    def __init__(self, days, taken, wants, daily_maximum):
        self.slots = [(day, number) for day in sorted(days) for number in sorted(days[day])]
        self.day_of = [day for day, _ in self.slots]
        index = {slot: k for k, slot in enumerate(self.slots)}
        size = len(self.slots)
        self.wants = wants
        self.daily_maximum = daily_maximum
        self.units = [w for w, want in enumerate(wants) for _ in range(want.periods)]
        self.at = [FREE] * len(self.units)

        self.class_at, self.teacher_at = {}, {}
        self.subject_days, self.teacher_days = {}, {}
        for want in wants:
            self.class_at.setdefault(want.class_id, [FREE] * size)
            self.teacher_at.setdefault(want.teacher_id, [FREE] * size)
        for lesson in taken:
            held = [index[(lesson.weekday, p)] for p in lesson.periods if (lesson.weekday, p) in index]
            for class_id in lesson.class_ids:
                row = self.class_at.get(class_id)
                if row is not None:
                    for k in held:
                        row[k] = FIXED
                self._count(self.subject_days, (class_id, lesson.subject_id, lesson.weekday), 1)
            row = self.teacher_at.get(lesson.teacher_id)
            if row is not None:
                for k in held:
                    row[k] = FIXED
            self._count(self.teacher_days, (lesson.teacher_id, lesson.weekday), len(lesson.periods))

    @staticmethod
    def _count(counts, key, by):
        counts[key] = counts.get(key, 0) + by

    def put(self, u, k):
        want = self.wants[self.units[u]]
        day = self.day_of[k]
        self.at[u] = k
        self.class_at[want.class_id][k] = u
        self.teacher_at[want.teacher_id][k] = u
        self._count(self.subject_days, (want.class_id, want.subject_id, day), 1)
        self._count(self.teacher_days, (want.teacher_id, day), 1)

    def lift(self, u):
        k = self.at[u]
        want = self.wants[self.units[u]]
        day = self.day_of[k]
        self.at[u] = FREE
        self.class_at[want.class_id][k] = FREE
        self.teacher_at[want.teacher_id][k] = FREE
        self._count(self.subject_days, (want.class_id, want.subject_id, day), -1)
        self._count(self.teacher_days, (want.teacher_id, day), -1)
        return k

    def soft(self, want, k):
        """What this slot costs before anybody is moved out of it."""
        day = self.day_of[k]
        load = self.teacher_days.get((want.teacher_id, day), 0)
        cost = DAY_LOAD * load
        if self.subject_days.get((want.class_id, want.subject_id, day), 0) > 0:
            cost += TWICE_A_DAY
        if load >= self.daily_maximum:
            cost += OVER_THE_DAY * (load - self.daily_maximum + 1)
        return cost

    # -- the first pass, and the repair -----------------------------------------

    def fill(self, rng, deadline):
        room = self._room()
        queue = sorted(range(len(self.units)), key=lambda u: room[self.units[u]])
        barred, moved = {}, [0] * len(self.units)
        best, best_left = list(self.at), len(queue) + 1
        step = since = 0
        while queue:
            if len(queue) < best_left:
                best, best_left, since = list(self.at), len(queue), 0
            step += 1
            since += 1
            if since > PATIENCE or (step % 64 == 0 and time.monotonic() > deadline):
                break
            u = queue.pop(0)
            want = self.wants[self.units[u]]
            of_class, of_teacher = self.class_at[want.class_id], self.teacher_at[want.teacher_id]
            chosen, chosen_cost = None, None
            for k in range(len(self.slots)):
                a, b = of_class[k], of_teacher[k]
                if a == FIXED or b == FIXED or barred.get((u, k), 0) > step:
                    continue
                cost = self.soft(want, k) + rng.random()
                if a >= 0:
                    cost += EJECT + moved[a]
                if b >= 0 and b != a:
                    cost += EJECT + moved[b]
                if chosen is None or cost < chosen_cost:
                    chosen, chosen_cost = k, cost
            if chosen is None:
                queue.append(u)
                continue
            for other in {of_class[chosen], of_teacher[chosen]}:
                if other >= 0:
                    k = self.lift(other)
                    moved[other] += 1
                    barred[(other, k)] = step + 20 + rng.randrange(20)
                    queue.append(other)
            self.put(u, chosen)
        if len(queue) >= best_left:
            self._restore(best)
        return step

    def _room(self):
        """How many slots each want could use, less what it needs: least room first."""
        room = []
        for want in self.wants:
            of_class, of_teacher = self.class_at[want.class_id], self.teacher_at[want.teacher_id]
            open_slots = sum(1 for a, b in zip(of_class, of_teacher) if a != FIXED and b != FIXED)
            room.append(open_slots - want.periods)
        return room

    def _restore(self, at):
        for u in range(len(self.units)):
            if self.at[u] >= 0:
                self.lift(u)
        for u, k in enumerate(at):
            if k >= 0:
                self.put(u, k)

    def place_what_is_plainly_free(self):
        """After a repair was cut short: nothing is left out that has a free slot."""
        for u, at in enumerate(self.at):
            if at >= 0:
                continue
            want = self.wants[self.units[u]]
            of_class, of_teacher = self.class_at[want.class_id], self.teacher_at[want.teacher_id]
            free = [k for k in range(len(self.slots)) if of_class[k] == FREE and of_teacher[k] == FREE]
            if free:
                self.put(u, min(free, key=lambda k: self.soft(want, k)))

    # -- the second pass ----------------------------------------------------------

    def tidy(self, deadline):
        """Move or swap within a class while that makes the week better."""
        for _ in range(12):
            better = False
            for u in range(len(self.units)):
                if self.at[u] < 0:
                    continue
                if time.monotonic() > deadline:
                    return
                better = self._improve(u) or better
            if not better:
                return

    def _improve(self, u):
        want = self.wants[self.units[u]]
        k = self.lift(u)
        now = self.soft(want, k)
        if now <= 2:
            self.put(u, k)
            return False
        of_class, of_teacher = self.class_at[want.class_id], self.teacher_at[want.teacher_id]
        best, best_gain, best_with = k, 1, None
        for j in range(len(self.slots)):
            if j == k or of_teacher[j] != FREE or of_class[j] == FIXED:
                continue
            here = now - self.soft(want, j)
            if here <= best_gain:
                continue  # a swap can only cost more than the move alone
            other = of_class[j]
            if other == FREE:
                best, best_gain, best_with = j, here, None
                continue
            theirs = self.wants[self.units[other]]
            if self.teacher_at[theirs.teacher_id][k] != FREE or self.at[other] != j:
                continue
            self.lift(other)
            gain = here + self.soft(theirs, j) - self.soft(theirs, k)
            self.put(other, j)
            if gain > best_gain:
                best, best_gain, best_with = j, gain, other
        if best_with is not None:
            self.lift(best_with)
            self.put(best_with, k)
        self.put(u, best)
        return best != k

    # -- the answer -----------------------------------------------------------------

    def answer(self):
        done = Answer()
        left = [0] * len(self.wants)
        for u, k in enumerate(self.at):
            want = self.wants[self.units[u]]
            if k < 0:
                left[self.units[u]] += 1
                continue
            day, number = self.slots[k]
            done.placed.append(Placed(want.class_id, want.subject_id, want.teacher_id, day, number))
        done.placed.sort(key=lambda p: (p.class_id, p.weekday, p.period))
        for w, count in enumerate(left):
            if count:
                done.missed.append(self._why(self.wants[w], count))
        return done

    def _why(self, want, count):
        of_class, of_teacher = self.class_at[want.class_id], self.teacher_at[want.teacher_id]
        class_free = [self.slots[k] for k in range(len(self.slots)) if of_class[k] == FREE]
        with_a_gap = {self.day_of[k] for k in range(len(self.slots)) if of_teacher[k] == FREE}
        full = sorted({day for day, _ in class_free} - with_a_gap)
        return Missed(want=want, periods=count, class_free=class_free, teacher_full_days=full)


def solve(days, taken, wants, *, daily_maximum=6, time_limit=TIME_LIMIT, seed=1) -> Answer:
    """`days` is `{weekday: [period numbers]}`. See the module's docstring."""
    started = time.monotonic()
    deadline = started + time_limit
    search = _Search(days, taken, [w for w in wants if w.periods > 0], daily_maximum)
    steps = search.fill(random.Random(seed), started + time_limit * 0.75)
    search.place_what_is_plainly_free()
    search.tidy(deadline)
    done = search.answer()
    done.steps, done.seconds = steps, time.monotonic() - started
    return done


__all__ = ["Answer", "Missed", "Placed", "TIME_LIMIT", "Taken", "Want", "solve"]
