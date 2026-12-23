# The CA ledger

Each student's CA across JSS 1 to JSS 3 and SS 1 to SS 3, for WAEC CASS and NECO BECE
entry, worked out from records the school has already approved. The page is
`/results/ca-ledger/`, opened from the National CA page. The code is
`results/ca_ledger.py` (the ledger, the check, the locks), `results/ca_sheets.py`
(the files) and `results/ca_ledger_api.py`.

## What was there before (checked 23 December 2026)

- No yearly or multi-session CA view, CASS sheet or BECE sheet, on main or in an open
  pull request. `docs/national-ca.md` said so in as many words.
- **The termly export** (`results/national_ca.py`, #393) reads the stored marks of
  classes whose `ResultSheet` is approved or released. CA is every paper not named
  Exam. A subject's CA total is blank if any CA paper is unmarked.
- **NLIN** is `academics.StudentDetails.nlin`. **NSIN and the centre numbers** are the one
  `academics.NationalSettings` row.
- **"Mark as uploaded"** writes an append-only row naming what it covered. The gradebook
  service and a trigger on `gradebook_score` refuse a change until the principal reopens
  it with a reason.
- **Transfer-in CA** is `results.PriorSchoolCa`: session, term, subject, a whole-number
  total and maximum, the previous school and its NSIN. Append-only. It did not say which
  class the student was in.
- **By template**: Standard and Ogun add up the CA papers (often 40 for Standard, 30 for
  Ogun). Oyo is six parts out of 10; CA /30 is their sum divided by 2, an exact Decimal
  (`results.oyo.split()`). The figure out of 200 is internal (the exam has weight 2).
- **A student's class** is `academics.ClassPlacement`, one row per term. A move rewrites
  that term's row. Repeating is a placement in a class of the same year in the next
  session; no field says "repeated".

## Sources

One row per student, subject, session and term.

| Term | Where the CA is read |
| --- | --- |
| A card went home for it | the papers and marks frozen on that card (`ReleasedCard`, the one `cards.cards_for()` names) |
| The class is approved and not yet released | the stored marks, exactly as the termly export reads them |
| The class is a draft, submitted or checked | not read. The term is missing |
| Earned at a previous school | `PriorSchoolCa`, the latest row for that session, term and subject |

- **Keyed on the student and the session.** A term's class is the one on its card, else
  the placement for that term, never the student's class today. So a student who changed
  arm keeps every term, including one whose card went home before they moved.
- **A draft score never appears**, including for a student placed into a class after it
  was released: with no card of their own, their marks were never approved.
- The same arithmetic as the termly export (`national_ca.ca_figures()`), so Oyo terms are
  CA /30 with half marks exact, and never a figure out of 200. A copied Open Day mark on
  its own is not CA in a subject.
- The school's own approved CA comes before a transfer-in row for the same term.
- Nothing in the ledger can be edited. A wrong mark is corrected where it was entered.

### Which year a class is

From its name: JSS 1 to 3 (also JS, Junior Secondary, Basic 7 to 9), SS 1 to 3 (also SSS,
Senior Secondary), and Year or Grade 7 to 12. A class named any other way cannot be
placed and is not offered. The one place is `YEAR_PATTERNS`.

### Which year transfer-in CA is

The form that adds it now asks "Class that year" (`PriorSchoolCa.class_year`). A row saved
before that, or left blank, is counted from the nearest session the student has a class
here, one year per session, and the readiness check says so for the school to confirm. A
wrong one is corrected as before: add a newer row, which replaces it.

## Percentages

Every term counts equally, whatever it was marked out of.

- A term's percentage is its score over its own maximum.
- A year's percentage is the average of that year's term percentages.
- The overall percentage is the average of every term percentage (not of the years).
- All exact until shown, then 2 decimal places, rounded half up
  (`positions.round_percentage()`). Scores and maximums are Decimals. A percentage such
  as 52 / 60 never ends as a decimal, so it is kept as an exact fraction until it is
  rounded.
- Each year also shows its raw total over its real maximum, for example 52 / 80, so it can
  be checked by hand.
- Under every sheet: "Each term counts equally, whatever it was marked out of."

**A missing term is blank, never zero.** The averages and totals are of the terms there
are, the last column says how many ("7 of 9"), and the check lists each gap. The same rule
as the Oyo cumulative average.

## A repeated year

Both sessions are in the ledger. A sheet uses the latest session at that level and never
mixes terms from two. The note beside the student gives the other session's CA in that
subject, so both can be read on the sheet. The check lists every repeat with the session used. The principal
or the EMIS officer can choose the other session, with a reason; the choice is
append-only (`CaYearChoice`) and goes to the setup log. It cannot change while a sheet
that uses it is marked as submitted.

## Who

Exactly as #393 (`national_ca.may_use()` and its neighbours).

| | Principal | Administrator | EMIS officer | Anybody else |
| --- | :-: | :-: | :-: | :-: |
| Open, check, download | yes | yes | yes | no |
| Choose the session of a repeated year | yes | no | yes | no |
| Mark as submitted | yes | no | yes | no |
| Reopen, with a reason | yes | no | no | no |

The sheets carry each student's NLIN, which is linked to their NIN, so the vice principal
and the exam officer are not admitted by role. A school whose exam officer does the CASS
entry names that person as its EMIS officer. No sheet carries a NIN.

## The sheets

Excel, CSV and PDF. One subject per sheet, one class per file: a worksheet per subject in
Excel, a page per subject in the PDF, and one block after another in the CSV.

- **WAEC CASS**: SS 1, SS 2 and SS 3, three terms each. "Prepared for entry on the WAEC
  CASS portal".
- **NECO BECE**: JSS 1 and JSS 2, and the JSS 3 terms before the exam if the school asks
  for them (none, first, or first and second). "Prepared for NECO BECE CA entry".

No official format has been published, and the sheets do not claim to be official forms.
**The column order is `LAYOUT` and `YEAR_LAYOUT` in `results/ca_sheets.py`, and nowhere
else.** Today: student name, NLIN, admission no., then for each year its terms, its total
and its percentage, then the overall percentage, how many terms it is of, and notes. In
Excel and CSV a score and what it is out of are two columns; the PDF prints 25.5/30.

The header has the school, NSIN, WAEC or NECO centre number, subject, class, session, and
who made it and when. Notes name transfer-in CA with its school, and a repeated year with
the session used.

**Who is on a class's sheets**: the students whose last class in that session was this
one, so a student who changed arm is on one class's sheet, with all their terms. A
student taken off the roll during the session is not on it, and the page names them.
**Which subjects**: every subject a student on the list has approved or transfer-in CA in.
A student with none in a subject is not on that subject's sheet (they do not offer it),
and the page says how many of the class are on it. Only sessions up to the one chosen
are read.

## The readiness check

In this order, in plain words, each with where to fix it: NSIN and centre number not set;
missing NLIN; missing terms (a term not yet reached is not listed); students with
transfer-in CA; repeated years; the same CA for a whole class; scores out of range. It
never blocks a download.

## Marked as submitted

Per class, session and subject, on each of the two sheets. It writes `CaSheetSubmission`
(who, when) and one `CaSheetTerm` per student per term with the score and maximum that
went. From then on, for those students, that subject and those terms:

- a CA mark cannot be added, changed or removed;
- transfer-in CA in that subject cannot be added or replaced;
- the session chosen for a repeated year on it cannot change.

Each is refused by the service with a sentence and by a trigger in the database. The exam,
other subjects and terms not on the sheet stay open. When another term is approved, the
sheet can be marked again; the new record covers it and the earlier ones stay in force.

Only the principal reopens it, with a reason, which goes to the setup log
(`CaSheetReopen`). Reopening releases every record in force for that sheet. A mark also
covered by a termly "Mark as uploaded" stays locked until that is reopened too.

## Samples

`docs/samples/waec-cass-sample` (SS 3A) and `docs/samples/neco-bece-sample` (JSS 3A, with the
JSS 3 first term), each as `.xlsx`, `.csv` and `.pdf`, are made from Crestfield, the demo
school (`docs/demo-school.md`): its roll, subjects and first term, with made-up CA for the
earlier sessions. Each has a student who came from another school, one who repeated a
year and one away for a term. The NSIN, NLINs and centre numbers are placeholders.

## Out of scope

- No link to a WAEC or NECO portal, and no official form.
- No change to the termly export, the approval chain, report cards or marking.
- Classes named outside the patterns above, and primary classes.
- Transfer-in CA in a subject this school does not have. The check names it.
