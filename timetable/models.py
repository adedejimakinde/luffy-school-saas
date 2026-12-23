"""The bell schedule, the lessons, and what was published. `docs/timetable.md`.

Everything here is in the school's own schema. A teacher is a bare membership id,
as every tenant table's reference into `accounts` is (docs/tenancy.md); terms,
classes, subjects, rooms and periods are tenant tables in the same schema, so they
are real foreign keys.

**The hard rules are constraints.** A teacher, a room and a class arm each have one
lesson at a time, and a lesson sits in periods the day really has. The service turns
a refusal into a sentence; it is never what holds the rule.

`Period` and `TimetableSlot`, at the foot, are T1's. Migration 0003 copied them and
nothing reads them now. They stay for one release, because a deploy migrates while
the old code is still serving, and a later change drops them.
"""

from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import ArrayField, RangeOperators
from django.db import models
from django.db.models import Case, DateTimeField, F, Func, IntegerField, Q, Value, When
from django.db.models.functions import Upper

from academics.models import ClassGroup, Term
from gradebook.models import Subject


class Weekday(models.IntegerChoices):
    """Monday to Friday. Saturday is out of scope (`docs/timetable.md`)."""

    MONDAY = 1, "Monday"
    TUESDAY = 2, "Tuesday"
    WEDNESDAY = 3, "Wednesday"
    THURSDAY = 4, "Thursday"
    FRIDAY = 5, "Friday"


class SlotKind(models.TextChoices):
    """What happens in one stretch of the day. Only a period holds lessons."""

    PERIOD = "period", "Period"
    ASSEMBLY = "assembly", "Assembly"
    SHORT_BREAK = "short_break", "Short break"
    LONG_BREAK = "long_break", "Long break"
    LUNCH = "lunch", "Lunch"
    OTHER = "other", "Other"


# -- the ranges the constraints compare ----------------------------------------
#
# Subclasses with class attributes, never a `Func(...)` built with `template=`: as
# `**extra` a template enters the expression's identity, and `makemigrations` would
# propose rebuilding the constraint on every run (`academics.models.DaysBetween`).


class ClockSpan(Func):
    """`[starts_at, ends_at)` as a `tsrange` on one fixed day.

    Postgres has no range type over `time`. Half-open, so 08:00 to 08:40 and 08:40
    to 09:20 share an instant and no time.
    """

    template = "tsrange(DATE '2000-01-03' + %(expressions)s, '[)')"
    arg_joiner = ", DATE '2000-01-03' + "
    output_field = DateTimeField()


class PeriodSpan(Func):
    """The periods a lesson covers, both ends included, as an `int4range`."""

    template = "int4range(%(expressions)s, '[]')"
    output_field = IntegerField()


class SplitSpan(Func):
    """Everything for an ordinary lesson; only its own id for an elective split.

    A range with no ends overlaps every range, and two of one id each overlap only
    when it is the same id. So two bookings conflict unless both are splits, which
    an equality or a condition on one row cannot say.
    """

    template = "int8range(%(expressions)s, '[]')"
    output_field = IntegerField()


def _own_id_if_split():
    return Case(When(is_split=True, then=F("lesson_id")), default=Value(None))


# -- the school's settings, and a term's draft -----------------------------------


class TimetableSettings(models.Model):
    """One row (pk 1). Read through `services.settings_here()`."""

    #: Teaching periods in a day past which a teacher is warned about, never refused.
    daily_maximum = models.PositiveSmallIntegerField(default=6)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(pk=1), name="one_row_of_timetable_settings"),
            models.CheckConstraint(
                condition=Q(daily_maximum__gte=1), name="a_daily_maximum_is_at_least_one"
            ),
        ]


class TimetableDraft(models.Model):
    """One term's draft: the row every write locks, and how far it has moved on.

    `revision` rises with every change, so a preview or a publish can tell that
    somebody else has edited since it was drawn.
    """

    term = models.OneToOneField(Term, on_delete=models.PROTECT, related_name="+")
    revision = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)


class BellSlot(models.Model):
    """One stretch of one weekday, in one term: a numbered period, or a break."""

    term = models.ForeignKey(Term, on_delete=models.PROTECT, related_name="+")
    weekday = models.PositiveSmallIntegerField(choices=Weekday)
    kind = models.CharField(max_length=16, choices=SlotKind, default=SlotKind.PERIOD)
    #: 1 for the day's first teaching period, and so on by the clock. Null for a
    #: break or an assembly. A lesson names this number.
    number = models.PositiveSmallIntegerField(null=True, blank=True)
    label = models.CharField(max_length=32, blank=True)
    starts_at = models.TimeField()
    ends_at = models.TimeField()

    class Meta:
        ordering = ["term_id", "weekday", "starts_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(ends_at__gt=F("starts_at")), name="a_bell_slot_ends_after_it_starts"
            ),
            models.CheckConstraint(
                condition=Q(weekday__gte=1) & Q(weekday__lte=5), name="a_bell_slot_is_on_a_school_day"
            ),
            models.CheckConstraint(
                condition=(Q(kind="period") & Q(number__isnull=False) & Q(number__gte=1))
                | (~Q(kind="period") & Q(number__isnull=True)),
                name="only_a_period_has_a_number",
            ),
            # What a lesson's two foreign keys point at (migration 0002).
            models.UniqueConstraint(
                fields=["term", "weekday", "number"], name="one_period_of_each_number_a_day"
            ),
            ExclusionConstraint(
                name="bell_slots_do_not_overlap",
                expressions=[
                    ("term", RangeOperators.EQUAL),
                    ("weekday", RangeOperators.EQUAL),
                    (ClockSpan("starts_at", "ends_at"), RangeOperators.OVERLAPS),
                ],
            ),
        ]

    def __str__(self):
        return f"{self.get_weekday_display()} {self.label} {self.starts_at:%H:%M}"


class Room(models.Model):
    """A room the school names: a laboratory, the ICT room."""

    name = models.CharField(max_length=40)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(Upper("name"), name="one_room_of_each_name")]

    def __str__(self):
        return self.name


class PeriodTarget(models.Model):
    """How many periods a week one class should have of one subject, this term."""

    term = models.ForeignKey(Term, on_delete=models.PROTECT, related_name="+")
    class_group = models.ForeignKey(ClassGroup, on_delete=models.PROTECT, related_name="+")
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, related_name="+")
    periods = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["term_id", "class_group_id", "subject_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["term", "class_group", "subject"], name="one_target_per_class_and_subject"
            ),
            models.CheckConstraint(
                condition=Q(periods__gte=1) & Q(periods__lte=20), name="a_target_is_one_to_twenty_periods"
            ),
        ]


class AutoFill(models.Model):
    """One confirmed "Fill the rest". Its lessons name it, which is what undo reads."""

    term = models.ForeignKey(Term, on_delete=models.PROTECT, related_name="+")
    by_id = models.PositiveBigIntegerField(null=True, blank=True)
    by_name = models.CharField(max_length=255, blank=True)
    placed = models.PositiveIntegerField()
    at = models.DateTimeField(auto_now_add=True)
    undone_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-id"]


# -- the lessons -----------------------------------------------------------------


class Lesson(models.Model):
    """One lesson in a term's draft: one booking of its teacher and of its room.

    `first_period` and `last_period` are the day's own period numbers, held to
    `BellSlot` by two foreign keys migration 0002 writes (Django has no composite
    key to declare them with), checked at commit so a day can be replaced in one go.
    """

    term = models.ForeignKey(Term, on_delete=models.PROTECT, related_name="+")
    weekday = models.PositiveSmallIntegerField(choices=Weekday)
    first_period = models.PositiveSmallIntegerField()
    #: The same as `first_period`, or the one after it for a double.
    last_period = models.PositiveSmallIntegerField()
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, related_name="+")
    #: The teacher's TEACHER membership here, checked by `services` before it is written.
    teacher_membership_id = models.PositiveBigIntegerField(db_index=True)
    room = models.ForeignKey(Room, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    #: Marked by the person editing: this class may have another subject at the same time.
    is_split = models.BooleanField(default=False)
    #: The auto-fill that placed it. Empty once a person places or changes it.
    fill = models.ForeignKey(AutoFill, on_delete=models.SET_NULL, null=True, blank=True, related_name="lessons")
    set_by_id = models.PositiveBigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["term_id", "weekday", "first_period", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(last_period=F("first_period")) | Q(last_period=F("first_period") + 1),
                name="a_lesson_is_one_period_or_two",
            ),
            ExclusionConstraint(
                name="a_teacher_has_one_lesson_at_a_time",
                expressions=[
                    ("term", RangeOperators.EQUAL),
                    ("weekday", RangeOperators.EQUAL),
                    ("teacher_membership_id", RangeOperators.EQUAL),
                    (PeriodSpan("first_period", "last_period"), RangeOperators.OVERLAPS),
                ],
            ),
            # A lesson with no room conflicts with nothing: null equals nothing.
            ExclusionConstraint(
                name="a_room_has_one_lesson_at_a_time",
                expressions=[
                    ("term", RangeOperators.EQUAL),
                    ("weekday", RangeOperators.EQUAL),
                    ("room", RangeOperators.EQUAL),
                    (PeriodSpan("first_period", "last_period"), RangeOperators.OVERLAPS),
                ],
            ),
        ]

    @property
    def length(self) -> int:
        return self.last_period - self.first_period + 1

    def __str__(self):
        return f"{self.get_weekday_display()} period {self.first_period}: {self.subject}"


class LessonClass(models.Model):
    """One class arm taking a lesson. A combined lesson has one row per class.

    It repeats the lesson's term, day, periods and split mark because an exclusion
    constraint reads one table. `a_class_booking_matches_its_lesson` (migration 0002)
    is a foreign key over all of them, `ON UPDATE CASCADE`: they cannot disagree with
    the lesson, and moving it asks this exclusion again.
    """

    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="bookings")
    class_group = models.ForeignKey(ClassGroup, on_delete=models.PROTECT, related_name="+")
    term = models.ForeignKey(Term, on_delete=models.PROTECT, related_name="+")
    weekday = models.PositiveSmallIntegerField()
    first_period = models.PositiveSmallIntegerField()
    last_period = models.PositiveSmallIntegerField()
    is_split = models.BooleanField(default=False)

    class Meta:
        ordering = ["lesson_id", "class_group_id"]
        constraints = [
            models.UniqueConstraint(fields=["lesson", "class_group"], name="a_class_is_in_a_lesson_once"),
            ExclusionConstraint(
                name="a_class_has_one_lesson_at_a_time",
                expressions=[
                    ("term", RangeOperators.EQUAL),
                    ("weekday", RangeOperators.EQUAL),
                    ("class_group", RangeOperators.EQUAL),
                    (PeriodSpan("first_period", "last_period"), RangeOperators.OVERLAPS),
                    (SplitSpan(_own_id_if_split(), _own_id_if_split()), RangeOperators.OVERLAPS),
                ],
            ),
        ]


# -- what was published ------------------------------------------------------------


class Publication(models.Model):
    """One published version of a term's timetable. The newest is the live one.

    Everything it shows was copied when it was published (`docs/operating-rules.md`
    rule 2), and a trigger refuses any change to it afterwards (rule 3).
    """

    term = models.ForeignKey(Term, on_delete=models.PROTECT, related_name="+")
    number = models.PositiveIntegerField()
    #: `[{"weekday": 1, "slots": [{kind, number, label, starts_at, ends_at}]}]`
    bell = models.JSONField()
    #: `[{"id": 3, "name": "JSS 1A"}]`, in the school's own order.
    classes = models.JSONField()
    lesson_count = models.PositiveIntegerField()
    #: The draft it was made from, so "unpublished changes" is a comparison.
    draft_revision = models.PositiveIntegerField()
    #: Carried over from T1, whose lessons no school chose to show a family.
    staff_only = models.BooleanField(default=False)
    by_id = models.PositiveBigIntegerField(null=True, blank=True)
    by_name = models.CharField(max_length=255, blank=True)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-number"]
        constraints = [
            models.UniqueConstraint(fields=["term", "number"], name="one_version_of_each_number_a_term"),
        ]


class PublishedLesson(models.Model):
    """One lesson of a published version, with every name as it read that day."""

    publication = models.ForeignKey(Publication, on_delete=models.CASCADE, related_name="lessons")
    weekday = models.PositiveSmallIntegerField()
    first_period = models.PositiveSmallIntegerField()
    last_period = models.PositiveSmallIntegerField()
    subject_name = models.CharField(max_length=100)
    subject_code = models.CharField(max_length=16)
    teacher_membership_id = models.PositiveBigIntegerField()
    teacher_name = models.CharField(max_length=255)
    room_name = models.CharField(max_length=40, blank=True)
    is_split = models.BooleanField(default=False)
    class_ids = ArrayField(models.PositiveBigIntegerField())
    class_names = ArrayField(models.CharField(max_length=64))

    class Meta:
        ordering = ["weekday", "first_period", "id"]


# -- T1's tables, copied by migration 0003 and read by nothing ------------------------


class Period(models.Model):
    """T1's school-wide period. Retired: see the module's docstring."""

    starts_at = models.TimeField()
    ends_at = models.TimeField()
    label = models.CharField(max_length=32, blank=True)

    class Meta:
        ordering = ["starts_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(ends_at__gt=F("starts_at")), name="a_period_ends_after_it_starts"
            ),
            ExclusionConstraint(
                name="periods_do_not_overlap",
                expressions=[(ClockSpan("starts_at", "ends_at"), RangeOperators.OVERLAPS)],
            ),
        ]


class TimetableSlot(models.Model):
    """T1's lesson. Retired: see the module's docstring."""

    term = models.ForeignKey(Term, on_delete=models.PROTECT, related_name="+")
    class_group = models.ForeignKey(ClassGroup, on_delete=models.PROTECT, related_name="+")
    weekday = models.PositiveSmallIntegerField(choices=Weekday)
    period = models.ForeignKey(Period, on_delete=models.PROTECT, related_name="slots")
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, related_name="+")
    teacher_membership_id = models.PositiveBigIntegerField(db_index=True)
    set_by_id = models.PositiveBigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["term", "class_group", "weekday", "period__starts_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["term", "class_group", "weekday", "period"], name="one_lesson_per_class_per_slot"
            ),
            models.CheckConstraint(
                condition=Q(weekday__gte=Weekday.MONDAY) & Q(weekday__lte=Weekday.FRIDAY),
                name="a_weekday_is_a_school_day",
            ),
            ExclusionConstraint(
                name="a_teacher_teaches_one_subject_at_a_time",
                expressions=[
                    ("term", RangeOperators.EQUAL),
                    ("weekday", RangeOperators.EQUAL),
                    ("period", RangeOperators.EQUAL),
                    ("teacher_membership_id", RangeOperators.EQUAL),
                    ("subject", RangeOperators.NOT_EQUAL),
                ],
            ),
        ]


__all__ = [
    "AutoFill",
    "BellSlot",
    "ClockSpan",
    "Lesson",
    "LessonClass",
    "Period",
    "PeriodSpan",
    "PeriodTarget",
    "Publication",
    "PublishedLesson",
    "Room",
    "SlotKind",
    "SplitSpan",
    "TimetableDraft",
    "TimetableSettings",
    "TimetableSlot",
    "Weekday",
]
