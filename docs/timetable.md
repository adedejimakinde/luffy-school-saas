# The timetable

Who teaches which subject to which class, where, and when: the bell schedule, the
lessons, the clash rules, the auto-fill, the draft and what was published, and the
printed sheets. T1 (24 September 2026) built one bell schedule per school and one
subject per slot. This is T2 (December 2026), which replaces both.

The API is `/api/timetable/` (`timetable/api.py`). The rules are in
`timetable/services.py`, `timetable/bell.py`, `timetable/fill.py` and
`timetable/publish.py`, so an import and a management command meet the same rules as
the screen.

## What was there already (Step 0)

- **T1 was on main and no pull request was open.** T1's `Period` (one school-wide list
  of times) and `TimetableSlot` (class, weekday, period, subject, teacher) could not say
  a shorter Friday, a break, a room, a double, an elective split, a draft or a published
  version. T2 keeps the app, the page address, the copy-last-term idea, the wording of
  its refusals and its rule that the database decides a clash.
- **Class arms** are `academics.ClassGroup`; `level` orders them. **Terms** are
  `academics.Term`. **Subjects** are `gradebook.Subject`, and `Subject.code` ("MTH") is
  the school's own short name, which the printed sheets use when a name will not fit.
- **Who teaches what** is `gradebook.SubjectTeacher`: term, class, subject, teacher, many
  to many (`docs/subject-teachers.md`). The principal alone changes it.
- **Academic settings** are kept by `academics.services.SETUP_ROLES`: the principal and
  the administrator. T1's timetable was edited by the administrator and the vice
  principal (academic). See "Who".
- **PDFs** are Django templates drawn by WeasyPrint. The school's name is `School.name`,
  its logo is the crest (`results.look.crest_png()`), and the motto is the one on its
  published website, as the Oyo State sheet reads it. A school with no motto there
  prints none.

## The models

All are in the school's own schema. A teacher is a bare membership id, as every tenant
table's reference into `accounts` is (`docs/tenancy.md`).

| model | what one row is |
| --- | --- |
| `BellSlot` | one stretch of one weekday in one term: a teaching period (numbered from 1) or an assembly, short break, long break, lunch or other slot (no number) |
| `Room` | a room the school names, for labs and the ICT room |
| `TimetableSettings` | one row: the school's daily maximum for a teacher (6) |
| `TimetableDraft` | one row per term: the row every write locks, and its revision number |
| `PeriodTarget` | how many periods a week one class should have of one subject |
| `Lesson` | term, weekday, first period, last period, subject, teacher, optional room, whether it is part of an elective split, and the auto-fill that placed it, if one did |
| `LessonClass` | one class arm taking a lesson. A combined lesson has several |
| `AutoFill` | one confirmed "Fill the rest": who, when, how many, and when it was undone |
| `Publication` | one published version: number, who, when, the bell schedule and classes as they stood |
| `PublishedLesson` | one lesson of a published version, with every name copied |

A **double period** is one lesson whose last period is the one after its first. The two
have to be next to each other: a double does not run across a break.

A **combined lesson** is one `Lesson` with several `LessonClass` rows, so it is one
booking for the teacher and for the room.

`Period` and `TimetableSlot` are T1's tables. Migration `0003` copies them and nothing
reads them afterwards. They stay for one release because a deploy migrates while the old
code is still serving (`docs/deployment.md`, "Migration order"); a later change drops
them. "Start again" clears the draft and T1's tables with the rest of the setup; a term whose
timetable the school published itself is kept, with that version.

## The hard rules, and where each holds

Refused by the database, whoever writes. The service turns the refusal into a sentence
naming the other lesson.

| rule | the constraint |
| --- | --- |
| A teacher is in one place at a time | `a_teacher_has_one_lesson_at_a_time`, an exclusion on `Lesson` over the term, weekday, teacher and the span of periods |
| A room holds one lesson at a time | `a_room_has_one_lesson_at_a_time`, the same over the room. A lesson with no room never conflicts |
| A class arm has one lesson at a time, unless both are marked as an elective split | `a_class_has_one_lesson_at_a_time`, an exclusion on `LessonClass` |
| A lesson is in periods the day really has | `a_lesson_starts_in_a_period_of_the_day` and `a_lesson_ends_in_a_period_of_the_day`, foreign keys on (term, weekday, number), checked at commit |
| A lesson is one period or two | `a_lesson_is_one_period_or_two` |
| Two slots of one day do not overlap | `bell_slots_do_not_overlap` |

`LessonClass` repeats its lesson's term, day, periods and split mark, because an exclusion
constraint reads one table. They cannot drift: `a_class_booking_matches_its_lesson` is a
foreign key over all of them with `ON UPDATE CASCADE`, so moving a lesson moves its
bookings and asks the exclusion again.

**How the split is written.** Each booking carries a range: everything, for an ordinary
lesson, and just its own lesson id for one marked as a split. Two ranges overlap unless
both are splits, which is the rule.

Every write also locks the term's `TimetableDraft` row first. The constraints are what
stop a clash; the lock is what makes the second of two people saving together wait and
then read a sentence, and what keeps a save and a change to the bell schedule apart.

## Warnings, which never block

A teacher over the school's daily maximum; a subject placed twice on one day in one class
(a double is once); a class over or under its periods-per-week target; a teacher placed in
a subject and class not on "Who teaches what". If nobody has filled in "Who teaches what"
for the term, that is said once rather than on every lesson.

An elective split shows the note: "Elective groups are not tracked yet, so Classnode does
not know which students take which subject." A split may hold more than two subjects, for
a class arm divided three ways.

## The bell schedule

Per term, per weekday, Monday to Friday. The default is eight periods of 40 minutes from
08:00 after a 20-minute assembly, a short break after period 3 and a long break after
period 6. Period numbers follow the clock and are never typed.

Saving replaces the week's schedule. A lesson keeps its period number, so moving a bell
by ten minutes drops nothing. What does drop a lesson: its period no longer exists that
day, or its double now has a break in the middle. The save is refused (409) with the list
of those lessons, and nothing is changed, until it is sent again with that same list
confirmed. If the list has changed in between, it is asked again.

"Copy Monday to all days" fills the form; it is the save that is checked.

## Auto-fill

"Fill the rest" places what is missing from the targets. `timetable/fill.py` is plain
Python over plain data: no query, no clock but its own time limit, and the same answer
for the same input.

- **Who teaches**: "Who teaches what". A pair with two teachers uses the one already
  placed for it, else the one with the lighter load. A pair with no live teacher is
  reported, not guessed.
- **What it never does**: move, change or remove a lesson already in the draft; break a
  hard rule; make a combined lesson, a double or a split. Those are placed by hand, and
  count towards the target.
- **What it tries to do**: a subject once a day, a teacher within the daily maximum, and
  each teacher's load spread over the week. When it cannot do both it places the lesson,
  and the preview shows the warning.
- **What it could not place**, each with the reason, naming the days.
- **Preview first.** `POST fill/preview/` saves nothing. Confirming sends the same lessons
  back with the draft's revision; if anybody has changed the draft since, it is refused and
  the preview is asked for again. Every lesson goes through the same constraints.
- **Undo** removes what the last auto-fill placed, in one step. A lesson somebody has since
  changed by hand is theirs, and stays.

## Draft and publish

Every edit is to the term's draft, which only editors see. "Publish" copies the draft, the
bell schedule and every name into a new numbered version, with who and when. The newest
version is the live one. Later edits stay in the draft until it is published again. A
database trigger refuses any change to a published version, and its removal; only the
staff-only version below, which no school published, can be cleared. Editors can open the
older ones. Changing a target does not count as changing the draft: nobody outside the
editors sees one.

**Lessons saved under T1** became the draft of their term and also version 1, **shown to
staff only** (`Publication.staff_only`): teachers keep what they could read, and no family
is shown a timetable the school never chose to publish to them. The first version the
school publishes itself is the first a parent sees. Decided 22 December 2026.

## Who

| | draft | published |
| --- | --- | --- |
| principal, vice principal (academic), administrator | edit, fill, publish, print | read, print |
| teacher, bursar | never sees it: told so in a sentence (403) | read, print |
| parent | flat 404 | their own children's classes, never a staff-only version |
| anybody else | flat 404 | flat 404 |

`services.EDITING_ROLES`, decided 22 December 2026: everybody who had it keeps it, and the
principal gains it, because many schools have no vice principal (academic) and the
principal builds the timetable. Reading is every staff role. Access-scoped, like every
authority question here: an invited or suspended login reads nothing.

A teacher is looked up with `school=` in the query, so another school's teacher is not
found and not named.

## The pages

| page | who | what |
| --- | --- | --- |
| `/timetable/` | staff | the week for a class, a teacher or a room; for an editor, the draft, with tap to add or change |
| `/timetable/setup/` | editors | the bell schedule, periods per week, rooms, the daily maximum, copy last term |
| `/timetable/mine/` | teachers | "Today" and "My week", published only |
| `/timetable/family/` | parents | each child's class week, published only, linked from Report cards |

On a phone a week is one day at a time, with day buttons and a swipe; on a desk, periods
down and days across.

## Printing

`GET /api/timetable/print/`, A4 landscape, one page per class or teacher: the crest, name
and motto, the class (or teacher) and term, then the grid with break rows across. Black on
white, thin rules, no fills. "Print all classes" and "Print all teachers" are one PDF each.
A sheet printed from the draft says "Draft, not published" at the top.

## Out of scope

- Which student is in which elective group.
- A page for a student's own login: the brief names parents, and `/timetable/family/` is theirs.
- Auto-fill of doubles, combined lessons, splits and rooms.
- Saturday lessons, and a timetable that alternates between two weeks.
- Exam timetables, and cover for an absent teacher.
- Limiting marks entry to the timetabled teacher
  ([issue #142](https://github.com/adedejimakinde/luffy-school-saas/issues/142)); "Who
  teaches what" does that.
- Telling teachers or parents by message that a new version is out.

## Controls

Each rule was broken on purpose, its tests seen to go red, and the rule restored
(22 December 2026). With nothing broken all of them are green.

| what was broken | went red |
| --- | --- |
| Dropped `a_teacher_has_one_lesson_at_a_time` | 10 tests, among them `test_a_teacher_in_two_places_at_once` (database), `test_each_hard_clash_is_a_409_with_a_sentence` (API), `test_two_saves_at_once_cannot_clash` and `test_the_constraints_hold_with_no_lock_at_all` (races) |
| Dropped `a_class_has_one_lesson_at_a_time` | 8 tests: the same API and race tests, `test_a_class_in_two_lessons_at_once` and `test_a_class_divides_only_when_both_lessons_are_marked` |
| Dropped `a_room_has_one_lesson_at_a_time` | 5 tests: the same API and race tests and `test_a_room_with_two_lessons_at_once` |
| Dropped the period keys, the booking key and the triggers on published versions | `test_a_lesson_is_in_a_period_the_day_has`, `test_a_booking_cannot_disagree_with_its_lesson`, `test_moving_a_lesson_asks_the_class_rule_again`, `test_the_database_refuses_a_change_to_a_version` |
| Saved without locking the draft | `test_a_save_and_a_shorter_day_cannot_both_win_unseen` (the key still refused it, with no sentence) |
| Counted a combined lesson once for each class | `test_a_teacher_over_the_daily_maximum` |
| Marked one side of a split only | `test_marking_one_marks_the_other`, `test_the_one_left_alone_is_ordinary_again`, `test_a_combined_lesson_and_a_marked_split_are_allowed` |
| Saved a bell schedule without asking | `test_it_lists_what_would_go_and_changes_nothing_until_confirmed`, `test_agreeing_to_one_list_is_not_agreeing_to_a_longer_one`, `test_a_break_in_the_middle_of_a_double_drops_it`, `test_a_save_and_a_shorter_day_cannot_both_win_unseen` |
| Auto-fill not told what was placed by hand | `test_confirming_places_exactly_what_was_shown_and_moves_nothing_placed_by_hand` |
| Auto-fill not told when a teacher is busy | `test_what_is_placed_already_is_worked_round`, `test_what_cannot_be_placed_says_what_stood_in_the_way`, `test_it_moves_its_own_to_make_room` |
| Undo took every lesson | `test_it_is_undone_in_one_step_and_leaves_what_a_person_did` |
| Confirmed a preview of an older draft | `test_a_draft_that_moved_on_is_refused_whole` |
| Gave a reader the draft, on the page and then in print | `test_a_teacher_and_the_bursar_read_and_are_told_they_may_not_edit`, both times |
| Gave a family the staff-only version | `test_a_carried_over_version_is_for_staff_only` |
| Gave a parent every child in the school | 5 tests, among them `test_a_parent_sees_their_childs_class_and_no_other` (which stayed green until the test school had a second family in it) |
| Asked for a role at any school, not this one | `test_everybody_else_gets_a_flat_404`, `test_a_suspended_or_invited_login_reads_and_edits_nothing` |
| Looked teachers up at every school | `test_what_is_sent_back_still_meets_the_rules` |
| Printed in the largest size only | `test_a_three_way_split_all_week_still_fits_one_page` |

## Samples

`docs/samples/timetable-class-sample.pdf` (SS 1A), `timetable-teacher-sample.pdf` (the
Biology teacher, whose practicals are combined), `timetable-all-classes-sample.pdf` and
`timetable-all-teachers-sample.pdf` are Crestfield's, the demo school (`docs/demo-school.md`), printed from its published
timetable.
