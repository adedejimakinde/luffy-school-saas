# Sections: nursery, primary, junior secondary and senior secondary

One product, one school, one address. A school says which sections it runs, and
Classnode shows it those and nothing else. This page is the design, written before
the code, and kept up with it since. Where the two disagree, one of them is a bug.

## Words

| Word | Meaning |
| --- | --- |
| **Section** | One of four: `nursery`, `primary`, `junior`, `senior`. What a school switches on and off, and what a class belongs to. |
| **Section group** | One of three: Nursery, Primary, Secondary. What the switcher offers. Secondary is junior and senior together, because they share teachers, subjects and pages today. |
| **Level** | A year inside a section: Nursery 1, Primary 3, JSS 2. |
| **Class** | One arm of a level, as today: Primary 3A. |

On screen a child is a **pupil** in nursery and primary and a **student** in secondary.

## What is stored

**On the school** (`schools.School`, shared table), so a page that already holds the school
reads it with no extra query:

- `sections`: the sections switched on. Every school that existed before this has
  `["junior", "senior"]`.
- `section_setup`: per section, the settings below. Empty means the defaults.

| Setting | Default | What it does |
| --- | --- | --- |
| `class_teacher` | on for nursery and primary, off for junior and senior | "Class teacher enters every subject" |
| `basic` (primary) | off | Primary 1 to 6 are shown and offered as Basic 1 to 6 |
| `levels` (nursery) | Creche, Pre-nursery, Nursery 1, Nursery 2, all on | Each can be renamed or switched off, and more added (Kindergarten, Reception) |

**In the school's own schema:**

- `academics.ClassGroup.section`: which section the class is in. Existing classes become
  junior or senior from their name, and failing that their level. No existing class becomes
  nursery or primary, whatever it is called: nothing changes for a school until its
  administrator changes it. A later change can price fees by this column; this one does not.
- `academics.ClassGroup.hidden_by_section`: true while the class is hidden because its section
  is off. See "Switching off".
- `academics.SectionChoice`: each person's last choice in the switcher.
- `gradebook.Subject.section`: the section group a subject is taught in, `secondary` for every
  existing subject. Names and codes are unique within a group, so Primary has its own
  Mathematics.
- `gradebook.Subject.levels`: the levels that take it. Empty means every level of the group.
- `results.ReportCardSettings.show_position_primary`: positions for primary, off.

### Why a subject belongs to a section

The papers (the CA and exam split) hang off a subject and a term, for the whole school. A
primary split that differs from the secondary one therefore needs its own subject. Giving
subjects a section gives each section its own list and its own split with no change to a mark,
a total, a position or a released card. A mark is refused when the paper's subject and the
child's class are in different section groups.

### Level numbers

`ClassGroup.level` stays "where it sits in the school's order, smallest first", and every
list, promotion and question bank goes on sorting by it. Existing numbers are not touched.
Primary and nursery sit below them, under nought, so no school has to be renumbered:

| Section | Numbers |
| --- | --- |
| Nursery | -100 plus its place in the school's own list (Creche is -99) |
| Primary | -50 plus the year (Primary 1 is -49, Primary 6 is -44) |
| Junior and senior | as today: JSS 1 to SS 3 are 1 to 6 for a school set up here, and 0 and up for any school |

Nobody sees these numbers. A nursery or primary class is added by choosing its level by name.

## Switching sections on and off

- **Settings, then School sections** (`/setup/sections/`). The principal can read it. **Only the
  administrator can switch** (the administrator is the proprietor).
- At least one section stays on.
- **On**: the section's classes, menus and dashboard appear. Classes hidden by an earlier
  switch off come back exactly as they were. A class the school had itself closed stays closed.
  A section with no class yet says so on Home with one button ("Add Primary 1").
- **Off**: nothing is deleted. Its classes are marked closed and `hidden_by_section`, so every
  list that offers classes stops offering them. Pupils, placements, scores, cards, fees and
  records are not touched.
- **Off with pupils in current classes**: the page says how many and asks again. The confirm
  carries the number that was shown; if it has changed, it asks again.
- Its pupils stay on the roll and keep their class. While it is off they are left out of the
  dashboard's counts, of promotion and of the fee totals of a chosen section, and no list
  offers their class for a register or marks. What a family
  can already see stays: a released report card and a receipt are the family's.
- Each switch is one row in the audit trail (`audit.Change`): who, when, which section, on or off.

## Levels and classes

| Section | Levels |
| --- | --- |
| Nursery | Creche, Pre-nursery, Nursery 1, Nursery 2. Rename, switch off, or add more |
| Primary | Primary 1 to 6, or Basic 1 to 6 |
| Junior secondary | JSS 1 to JSS 3 |
| Senior secondary | SS 1 to SS 3 |

Arms work as today. `schools.sections.levels_offered(school)` is the one list of the levels a
school offers, for sign-up, setup and any page that asks for a "class applying for".

**Subjects.** "Add the usual subjects" on a section's page (and the setup steps, for a new
school) adds that section's usual list and, where the section has marks, its papers for this
term. Primary's list is thirteen, no longer than the Standard card prints on one page with
room for remarks. A school renames, removes and adds to it on Subjects and teachers.

**Signing up and setting up.** The sign-up form asks which sections the school runs, with at
least one ticked. The first setup step asks for the arms of each of them, and what it makes is
the classes, subjects and papers of those sections only.

## Promotion

The principal still decides for every child and nothing is computed. Only the class
**suggested** for each class knows about sections:

1. The next level up in the same section that has a class.
2. At the top of a section, the lowest level of the **next** section, if the school runs it:
   nursery to primary, primary to junior, junior to senior.
3. Otherwise the class graduates.

| From | School runs the next section | It does not |
| --- | --- | --- |
| Nursery 2, or the last nursery level | Primary 1 | graduates |
| Primary 6 | JSS 1 | graduates |
| JSS 3 | SS 1, as today | graduates, as today |
| SS 3 | graduates | graduates |

A section is never skipped: Primary 6 in a school with only primary and senior secondary
graduates; it is not suggested SS 1. If the next section is on but has no class yet, nothing is
suggested and the office is asked to choose, so no Primary 6 class is graduated by accident.

## Scores

`gradebook.assignments.may_mark()` stays the one answer to "may this teacher mark this subject
in this class", now per section:

- **Subject teachers enter their subjects** (junior and senior by default): exactly today's rule.
- **Class teacher enters every subject** (nursery and primary by default): the class teacher of
  the arm marks every subject for that arm and no other. A specialist given a subject in that
  arm (Who teaches what) marks that subject there too, and the class teacher still can. Any
  other teacher is refused, before the term's first assignment as after it.
- The principal and the administrator mark as today.

Submitting results was already the class teacher's, for every subject, and is unchanged.

**On the Marks page** a class teacher under this rule is sent one entry per paper of their own
class, as a teacher narrowed by assignments is. Somebody who may mark every class picks the
paper first and is then offered only the classes that take its subject, so a primary score
cannot be put against a secondary class by picking the wrong pair. The page's head names the
section, the class and the term.

## Primary report card

- Always the **Standard** report card. The Oyo and Ogun templates apply to secondary subjects,
  classes and cards only; choosing one leaves primary subjects, papers and cards alone.
- The subjects and split are the primary ones.
- **Positions**: the existing switch is secondary's. Primary has its own, off by default.

## Nursery in this change

Registers, fees, parents, the timetable and ID cards work. There are no papers, marks or report
cards. Where the report card would be, the page says **Nursery report coming soon**: on
Results, on the section's own page and on a family's list of cards. A nursery teacher's Home
asks for a register and not for marks.

## What each section shows

| Feature | Nursery | Primary | Junior | Senior |
| --- | --- | --- | --- | --- |
| Classes, roll, register, absences, fees, timetable, ID cards, parents | yes | yes | yes | yes |
| Marks, results, broadsheets, remarks, Standard card | soon | yes | yes | yes |
| Oyo and Ogun templates | no | no | yes | yes |
| National CA readiness and export, CA ledger (CASS, BECE) | no | no | yes | yes |
| Class tests | no | yes | yes | yes |
| WASSCE and UTME practice modes | no | no | yes | yes |

## Who sees what

No new roles.

- **Switcher** (Nursery, Primary, Secondary): at the top of each page, only when more than one
  group is on and the person works in more than one. A person's last choice is remembered.
- **All sections**: the administrator and the principal only. Home then shows three totals:
  pupils, fees received and attendance today.
- **Teachers** see the groups they teach in this term, as class teacher or by an assignment, and
  within nursery and primary only their own classes. A teacher with nothing on record yet sees
  secondary, as today, where the school runs it. Someone who teaches in one group sees its name
  and no switcher.
- The choice narrows Home, the menu and the class lists. It is a filter for the eye, not a
  permission: a principal who opens a link to a Primary class while looking at Secondary still
  gets it.
- **The pages kept on a phone for no signal** (Marks and Register) carry nothing personal in
  their frame, so they have no switcher there. Their class lists come with the section named.
- **The School sections pages** set up the whole school, so they carry no switcher.
- A school that runs only junior and senior secondary is sent the pages it always was. The one
  difference is a "School sections" link on Setup, which is how its administrator adds one.

## National CA, the CA ledger and the state templates

They read classes in the junior and senior sections only, whatever a class is called. A school
with neither section on is told the page is for secondary classes, and the menu does not offer it.

## Out of scope

- A nursery report card, and nursery developmental records.
- Pricing by section. The column is there; no price reads it.
- Moving an existing class from one section to another. A school that already keeps "Primary 3"
  as a class today keeps it as it is; add new classes in Primary and place pupils there.
- Grade bands per section. All sections use the school's own scale.
- New roles, such as a head of primary.
- Marketing pages.

## The demo schools

- **Crestfield** (`schools/crestfield/young.py`): Nursery 1 and 2, Primary 1, 3 and 6, six
  pupils each. Primary 3's results are released, Primary 6's wait for the principal, Primary 1's
  are with the class teacher. `docs/demo-school.md`.
- **Harbour** (`manage.py seed_ui`): one nursery and one primary class beside its secondary, and
  a teacher who teaches only Primary 3. Sunrise stays secondary only.
- `docs/samples/primary-standard-card-sample.pdf` is a Primary 3 card from Crestfield.

## Tests and controls

Two schools or three in every test: Hilltop runs every section, Stars primary only, Marys junior
and senior secondary (`academics/tests/test_sections.py`, whose `SectionsSetUp` the others
import by module). `gradebook/tests/test_class_teacher_enters.py` holds the scores,
`results/tests/test_primary_results.py` the cards and the secondary-only exports,
`tests/js/sections.test.js` what each page draws, `tests/ui/screens.test.js` the phone screens,
and `tests/test_budget.py` the page weights with every section on.

CONTROLS_HERE
