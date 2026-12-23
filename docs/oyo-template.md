# The Oyo State template

A school chooses it in setup and gets the report sheet the Oyo State Ministry of
Education, Science and Technology asks for. CA is six parts of 10 marks each, the
60 marks are divided by 2 to give CA out of 30, and the exam is out of 70.

## What a school sets up

All of it is on the setup page, under **Report card**.

1. **Template: Oyo State.** A per-school setting, chosen the same way as the Ogun
   State template. Choosing it gives every subject, in every term from the current
   one on, the sheet's seven papers: Attendance, Notebook, Open Day, Textbook,
   School test and Teacher test (each out of 10), and Exam (out of 70). It switches
   on the affective and psychomotor sections and turns class position on.
   **A change applies only to terms with no scores entered yet.** A term that
   already has scores keeps the scheme they were entered under, and the setup page
   says so next to the setting. The database holds this too: a term's scheme is
   pinned (`TermScheme`) and a trigger refuses to move it while the term has marks.
2. **Ministry approval no.** Optional. Printed in the header of the sheet.
3. **Fill attendance mark from register.** Off by default. When it is on, the
   subject teacher's Attendance sheet has a button that fills every empty mark from
   the register (see below). A mark already there is kept.
4. **Open Day date.** Optional, per term, on the term's settings. Printed in the
   student details next to "Open Day attended".
5. **Days opened** is the term's own figure (the term settings), as on every card.
   Days present and absent come from the register.
6. **Grading key.** The school's own scale; the default is WAEC, A1 to F9, and the
   school can edit it.
7. **State of origin and LGA of origin.** Optional, on each student's record, the
   student form, the admin and the student import. A blank prints as a blank line.
8. **The school's motto** is the one on its published website (Crest and motto).

## The Oyo State calendar

A school on this template is offered **Load Oyo State 2026/2027 calendar** under
Terms on the setup page, with "Check these dates against the Ministry's circular."
The dates and their sources are data in one file, `academics/oyo_calendar.py`:
next session's calendar is a change to that file alone.

| Term | First day | Last day | Open Day | Mid-term break |
| --- | --- | --- | --- | --- |
| Second | Mon 4 January 2027 | Fri 2 April 2027 | Wed 17 February 2027 | Thu 18 and Fri 19 February 2027 |
| Third | Mon 26 April 2027 | Fri 30 July 2027 | Wed 9 June 2027 | none |

The button shows what it would fill, and writes nothing until the school
confirms (`academics.calendar_preset`).

- A term the school has not opened is opened with these dates and its Open Day.
  It is not made current.
- On a term it has opened, the first and last day are never changed. The Open Day
  is filled only when blank, and only when it falls inside the term.
- **Days opened** is suggested as the weekdays from the term's first day to its
  last, less the mid-term break. Public holidays are not in it: the school takes
  them off, checks the number and ticks to save it. A term that already has a
  number keeps it.
- The mid-term break is not stored; no field holds it.
- "Next term begins" is not filled.

## Who enters what

| part | entered by |
| --- | --- |
| Attendance | the subject teacher, or filled from the register |
| Notebook, Textbook, School test, Teacher test, Exam | the subject teacher |
| Open Day | the class teacher, once per student per term, on the class's comments page |
| Promotion status (third term) | the principal only |

**Open Day** is copied to every subject the term has for that student, and is
read-only on the subject teacher's sheet. An Open Day mark on its own never makes a
subject count: a subject counts for a child only once the child has another mark in
it. That rule holds on the report sheet, the number of subjects, the average, the
class position, the broadsheet, and the national CA export and its readiness check.
"Open Day attended" prints Yes when the mark is above 0, No when it is 0, and a blank
line when no mark was entered.

**The register fill**: days present / days opened x 10, rounded half up to a whole
mark. 57 of 60 days gives 9.5, so 10; 55 of 60 gives 9.17, so 9. The mark stays
editable until the class's results are approved.

A **CBT test** sent to CA lands in School test or Teacher test only; every other part
is refused. If the part already has a score for a student, the preview shows the old
and new score and the teacher must confirm before it is replaced.

All of these marks go through the same approval chain as every score (draft,
submitted, checked, approved, released), are frozen onto the card at release, and are
guarded by the same database triggers.

## How CA /30 and the total are worked out

Everything is a `Decimal`, never a float, and nothing is rounded until it is shown.

- **CA /60** = Attendance + Notebook + Open Day + Textbook + School test + Teacher test.
  Present only when all six are marked.
- **CA /30** = CA /60 / 2, stored and shown exactly. 51 / 60 gives 25.5, never 26.
- **Total /100** = CA /30 + Exam.
- **Grade** is from the exact total. On the default scale 74.5 is B2 and 75 is A1.

The sheet prints a note under the table: "CA /30 is the CA /60 divided by 2, as
directed by the Oyo State Ministry of Education, Science and Technology."

How it is stored: the exam paper has weight 2, so the sum the class is ranked on,
CA /60 + 2 x Exam out of 200, is exactly twice the total out of 100. That sum is the
machine's and is never shown. For an Oyo school no figure out of 200 appears on the
report sheet, the family page, the result checker, the broadsheet (page, PDF and
Excel), or the national CA export (CSV and Excel) and its readiness check. The
national CA export carries CA /30 out of 30.

## The third-term cumulative average

`results.cumulative` is one shared function, so other templates can use it later.
Only the Oyo State sheet prints it today.

- **Per subject**: the average of the student's approved term totals out of 100 for
  that session. A term's total is the one on the card that went home for it. If a
  term is missing, the average is of the terms that exist, the missing term shows
  "-", and the sheet prints "Average of 2 terms" (or 1 term) under the table.
- **Overall**: the average of the subject cumulative averages. The exact `Decimal` is
  stored; it is shown to 2 decimal places, rounded half up; the grade is from the
  exact value.
- **Position**: when position is on, the third-term class position ranks by the
  overall cumulative average, by the school's tie rule (1, 2, 2, 3 unless it chose
  1, 2, 2, 4). The overall grade and the grade key use the bands the class was approved
  under.

**Promotion status** prints on the third-term sheet: Promoted, Promoted on trial,
Repeat, or Not stated. Only the principal sets it, it is never computed, and every
decision is written to the audit trail. The latest decision is frozen onto the sheet
at release ("Not stated" if there is none). A later decision that differs from the
frozen status warns the principal, needs a reason, and records both. The released
sheet never changes.

## The report sheet

WeasyPrint, A4 portrait, one page for up to 17 subjects. One font at one size, black
text on white, thin black rules, no coloured fills.

- **Header**: logo, school name, address, motto, Ministry approval no., student photo.
- **Student details**: name, admission no., class, sex, date of birth, state and LGA
  of origin, no. in class, position, days opened, present, absent, Open Day attended,
  term ended, next term begins; on the third term, promotion status.
- **Table**: Subject, Att, NB, OD, TB, ST, TT, CA /60, CA /30, Exam /70, Total /100,
  Grade, Remark, then a totals row. The third term adds T1, T2, T3, Cum. and C.Gr.
  The short labels are spelled out in a key under the table.
- Affective and psychomotor domains 1 to 5, the grading key, class teacher and
  principal comments, and a signature and stamp area.

## The broadsheet

Page, PDF and Excel. Per subject: the six CA parts, CA /60, CA /30, Exam, Total and
Grade. The third term adds T1, T2, the subject's cumulative average, and a cumulative
average per student. The row Total is the subjects' totals out of 100, added up.

## Samples

`docs/samples/oyo-first-term-sample.pdf` and `docs/samples/oyo-third-term-sample.pdf`
are rendered from Crestfield's demo data (its name, address, crest, staff, JSS 1A
roll, JSS subjects and remark bank) on the Oyo State template, with made-up marks for
the three terms of 2025/2026. The approval number is a placeholder.
