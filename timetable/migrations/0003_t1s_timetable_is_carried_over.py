"""T1's lessons become the draft, and a first version only staff see.

Decided 22 December 2026 (`docs/timetable.md`, "Draft and publish"): a teacher keeps
the timetable they can read today, and no family is shown one the school never chose
to publish to them. The first version the school publishes itself is the first a
parent sees.

What is copied, per school:

- **The bell.** T1 had one list of periods for every day and term. Each term that has
  lessons, and each term not yet over, gets that list on all five weekdays. T1's break
  was the gap between two periods, so a gap of ten minutes or more becomes a break. A
  period called an assembly, a break or lunch, with no lesson in it, becomes that.
- **The lessons.** One teacher with several classes at once was one combined lesson,
  and becomes one. Two periods running of the same lesson were how T1 wrote a double,
  and become one, unless a break is between them.

T1's tables are left as they are. Reversing this removes the copies, and is refused by the
database once a school has published a version of its own.
"""

from collections import defaultdict
from datetime import date, datetime

from django.db import migrations

WEEKDAYS = (1, 2, 3, 4, 5)
#: A gap this long, in minutes, was a break and not the walk between two rooms.
A_BREAK = 10


def _minutes(earlier, later):
    day = date(2000, 1, 3)
    return (datetime.combine(day, later) - datetime.combine(day, earlier)).seconds // 60


def _kind_of(period, used):
    """T1 kept an assembly as a period with a name. One with a lesson in it stays a period."""
    label = period.label.lower()
    if period.pk in used:
        return "period"
    if "assembly" in label:
        return "assembly"
    if "lunch" in label:
        return "lunch"
    if "break" in label or "recess" in label:
        return "long_break" if "long" in label else "short_break"
    return "period"


def plan_the_day(periods, used):
    """`(slots, number_of)`: one weekday's slots, and T1 period id -> its number."""
    slots, number_of, number, last = [], {}, 0, None
    for period in periods:
        if last is not None and _minutes(last.ends_at, period.starts_at) >= A_BREAK:
            slots.append(dict(kind="short_break", number=None, label="Break",
                              starts_at=last.ends_at, ends_at=period.starts_at))
        kind = _kind_of(period, used)
        if kind == "period":
            number += 1
            number_of[period.pk] = number
        slots.append(dict(kind=kind, number=number if kind == "period" else None,
                          label=period.label or (f"Period {number}" if kind == "period" else ""),
                          starts_at=period.starts_at, ends_at=period.ends_at))
        last = period
    return slots, number_of


def _runs_on(slots):
    """The period numbers whose next period follows with no break between."""
    return {
        a["number"] for a, b in zip(slots, slots[1:])
        if a["number"] is not None and b["number"] is not None
    }


def group_lessons(rows, number_of, runs_on):
    """T1's rows for one term as lessons: combined classes joined, then doubles."""
    combined = defaultdict(list)
    for row in rows:
        combined[(row.weekday, number_of[row.period_id], row.teacher_membership_id, row.subject_id)].append(row)
    lessons, taken = [], set()
    for key in sorted(combined):
        if key in taken:
            continue
        weekday, number, teacher, subject = key
        classes = sorted({r.class_group_id for r in combined[key]})
        last, after = number, (weekday, number + 1, teacher, subject)
        if number in runs_on and after in combined and sorted({r.class_group_id for r in combined[after]}) == classes:
            last = number + 1
            taken.add(after)
        lessons.append(dict(weekday=weekday, first_period=number, last_period=last,
                            teacher_membership_id=teacher, subject_id=subject, classes=classes,
                            set_by_id=combined[key][0].set_by_id))
    return lessons


def _teacher_names(schema_editor, ids):
    """The names, from the shared tables. No teacher there is an empty name."""
    if not ids:
        return {}
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            "SELECT m.id, COALESCE(NULLIF(m.display_name, ''), u.full_name, '') "
            "FROM public.accounts_membership m JOIN public.accounts_user u ON u.id = m.user_id "
            "WHERE m.id = ANY(%s)",
            [list(ids)],
        )
        return dict(cursor.fetchall())


def carry_over(apps, schema_editor):
    get = lambda name: apps.get_model("timetable", name)  # noqa: E731
    Term = apps.get_model("academics", "Term")
    ClassGroup = apps.get_model("academics", "ClassGroup")
    Subject = apps.get_model("gradebook", "Subject")

    periods = list(get("Period").objects.order_by("starts_at"))
    if not periods:
        return
    rows = defaultdict(list)
    for row in get("TimetableSlot").objects.order_by("pk"):
        rows[row.term_id].append(row)
    used = {row.period_id for some in rows.values() for row in some}
    slots, number_of = plan_the_day(periods, used)
    runs_on = _runs_on(slots)
    classes = {g.pk: g for g in ClassGroup.objects.order_by("level", "name")}
    subjects = {s.pk: s for s in Subject.objects.all()}
    names = _teacher_names(schema_editor, {r.teacher_membership_id for some in rows.values() for r in some})
    bell = [
        {"weekday": day, "slots": [
            {**slot, "starts_at": slot["starts_at"].strftime("%H:%M"), "ends_at": slot["ends_at"].strftime("%H:%M")}
            for slot in slots
        ]}
        for day in WEEKDAYS
    ]

    for term in Term.objects.order_by("pk"):
        if term.pk not in rows and term.ends_on < date.today():
            continue
        get("BellSlot").objects.bulk_create(
            get("BellSlot")(term_id=term.pk, weekday=day, **slot) for day in WEEKDAYS for slot in slots
        )
        if term.pk not in rows:
            continue
        get("TimetableDraft").objects.create(term_id=term.pk, revision=1)
        lessons = group_lessons(rows[term.pk], number_of, runs_on)
        publication = get("Publication").objects.create(
            term_id=term.pk, number=1, bell=bell, staff_only=True, draft_revision=1, lesson_count=len(lessons),
            classes=[{"id": g.pk, "name": g.name} for g in classes.values() if g.is_active],
        )
        for lesson in lessons:
            when = {k: lesson[k] for k in ("weekday", "first_period", "last_period")}
            row = get("Lesson").objects.create(
                term_id=term.pk, subject_id=lesson["subject_id"], set_by_id=lesson["set_by_id"],
                teacher_membership_id=lesson["teacher_membership_id"], **when,
            )
            get("LessonClass").objects.bulk_create(
                get("LessonClass")(lesson_id=row.pk, class_group_id=pk, term_id=term.pk, **when)
                for pk in lesson["classes"]
            )
            subject = subjects[lesson["subject_id"]]
            ordered = [pk for pk in classes if pk in lesson["classes"]]
            get("PublishedLesson").objects.create(
                publication_id=publication.pk, subject_name=subject.name, subject_code=subject.code,
                teacher_membership_id=lesson["teacher_membership_id"],
                teacher_name=names.get(lesson["teacher_membership_id"], ""),
                class_ids=ordered, class_names=[classes[pk].name for pk in ordered], **when,
            )


def take_back(apps, schema_editor):
    for name in ("PublishedLesson", "Publication", "LessonClass", "Lesson", "TimetableDraft", "BellSlot"):
        apps.get_model("timetable", name).objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [("timetable", "0002_the_bell_by_day_and_the_lessons")]

    operations = [migrations.RunPython(carry_over, take_back)]
