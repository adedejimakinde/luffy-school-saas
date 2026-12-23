# National CA readiness

From the 2026/2027 session, public and approved private secondary schools upload
each term's continuous assessment (CA) to the exam bodies' portals, which are
linked to NEDI:

| Term   | Due          |
|--------|--------------|
| First  | January 2027 |
| Second | April 2027   |
| Third  | August 2027  |

The Federal Ministry's guideline
(education.gov.ng/wp-content/uploads/2026/11/FME-APPROVED-GUIDELINES.pdf) says
each record carries the learner's NLIN, the school's NSIN, the term and session,
the CA, the total CA score, the teacher's name and the date the record was
entered. **No file format or API has been published.** So this is a file the
school uploads by hand, plus a check before it does, and not a link to any
portal. When a format is published the export's columns are the one place to
change (`results/national_ca.py`, `LEADING` and `TRAILING`).

## Who

| Who                     | Uses the page | Marks as uploaded | Reopens | Adds prior-school CA | Reads a NIN |
|-------------------------|:-------------:|:-----------------:|:-------:|:--------------------:|:-----------:|
| Principal               | yes           | yes               | yes     | yes                  | yes         |
| Administrator           | yes           | no                | no      | no                   | yes         |
| EMIS officer (named)    | yes           | yes               | no      | yes                  | yes         |
| Anybody else            | no            | no                | no      | no                   | no          |

The EMIS officer is one member of staff, named under National numbers on the
National CA page (`#national`) by the principal or an administrator. It is a naming, not a role,
in the same way as `cbt`'s exam officer: a membership keeps one role per school.
Naming somebody else ends the first one's access at once. The setup log keeps
who named whom. The officer also gets the roll (read only, plus the national
numbers), so the readiness check's links to a child's record open for them.

## The numbers

- **School** (`academics.NationalSettings`, one row per school): NSIN, WAEC
  centre number, NECO centre number and the EMIS officer. All optional. Kept on
  the National CA page, under National numbers: the principal and an
  administrator change them (`PUT /api/academics/national/`), the EMIS officer
  reads them. They are not on the setup page, which is at its size budget. Each
  change goes to the setup log with what it was and what it became.
- **Child** (`academics.StudentDetails`): `nin` and `nlin`, both optional.
  - NIN: exactly 11 digits (`a_nin_is_eleven_digits`), one child per NIN per
    school (`one_child_per_nin_per_school`).
  - NLIN: free text, trimmed, one child per NLIN per school ignoring case
    (`one_child_per_nlin_per_school`). Its format is not yet published.
  - The state learner ID (`learner_id`, Ogun's LIN) is a separate field and is
    left alone.

### A NIN is private

A child's NIN is read in full by the principal, an administrator and the EMIS
officer (`academics.national.may_see_nin`). Everybody else gets nothing: not a
mask, because a mask says that one exists. It is never in a URL (writes are
JSON or file bodies), a log line, an error message (a refusal says "that NIN",
never the number), an email, a report card, the roll list, the details panel,
the audit log (which records that a NIN changed, never its value) or any file
but the national CA export. The template for filling in NINs has an empty NIN
column, and the import's check and report say only whether a NIN was given.

**Not done:** the request said to include both numbers in "the school's own
data export". There is no whole-school data export in this codebase yet, so
there was nothing to add them to. When one is built, it should carry `nin` and
`nlin` and be readable only by the three people above.

## Filling them in

- One child: the roll, Details, "National numbers"
  (`PUT /api/enrolment/roll/{id}/national/`).
- Many: the roll import page, "Fill in NIN and NLIN"
  (`/roll/import/#national-ids`). Download the list of children (admission
  number, name, class, an empty NIN column and the NLIN), fill it in and choose
  it. Rows are matched by admission number only. **No child is created.** The
  same all-or-nothing check as the roll import: one bad row and nothing is
  written. A blank cell leaves that number as it is. Administrators only, as
  for the roll import. The ordinary roll import refuses a file with a NIN or
  NLIN column, so the numbers are never silently dropped.

## The page: `/results/national-ca/`

Choose a term and a class, or all classes. The readiness check comes first, in
this order, each with a link to where it is fixed:

1. The school's NSIN is not recorded (National numbers, on the same page).
2. Children with no NIN (each child links to their record; the fix is the list).
3. Children with no NLIN (the same).
4. Classes whose results are not yet approved, with the subjects and where the
   class is in the chain. These are left out of the file.
5. CA scores not entered, by subject and child, or a subject with no CA paper.
6. Marks above the paper's maximum (a maximum lowered after marking).
7. A subject where every child in the class has the same CA total.
8. A subject with no teacher assigned (who teaches what).

CA is every assessment of the term not named "Exam"
(`results.broadsheet._is_exam`, the same rule the broadsheet uses).

### The file

From **approved** (or released) classes only, read from the stored marks. One
row per child per subject. CSV (UTF-8 with a byte-order mark, so Excel opens
accented names correctly) or Excel.

| Column              | From                                                              |
|---------------------|-------------------------------------------------------------------|
| NLIN                | the child                                                         |
| NIN                 | the child                                                         |
| NSIN                | the school (a prior-school row: the previous school's)            |
| Session             | the term                                                          |
| Term                | the term                                                          |
| Class               | the child's class that term                                       |
| Admission number    | the child                                                         |
| Student name        | the child                                                         |
| Subject             | the subject                                                       |
| one per CA paper    | each CA assessment's mark, by name (for example First CA)         |
| CA total            | the sum, blank if any paper is unmarked                           |
| CA maximum          | the sum of the papers' maximums                                   |
| Subject teacher     | who teaches it (several joined with "and")                        |
| Date last entered   | the latest date any of the child's CA marks in it was entered     |
| Previous school     | blank, or the school a prior-school row came from                 |

A cell that starts like a spreadsheet formula is written with a leading `'` in
the CSV. Every export goes to the setup log (`kind="national-ca"`,
`action="exported"`): who, when, which term, which class, the format and the
row count. Never the NINs. The file is made by a POST, because making it writes
that line.

### Marked as uploaded

Once a class's file is on the portal, the principal or the EMIS officer presses
"Mark as uploaded" for that class and term. It records the date and the person
(`results.NationalCaUpload`) and the exact marks it covered
(`NationalCaUploadCell`). The page shows "Uploaded on [date] by [name]".

From then on, any change to those CA marks is refused:

- by `gradebook.services` (`MarksLocked`, state `uploaded`, a 423 over HTTP),
  with a sentence saying when and by whom it was uploaded and that the
  principal can reopen it; and
- by the trigger `gradebook_scores_stop_at_national_upload`, for a write that
  goes around the service.

The exam and every other term are not covered. Only the principal reopens it,
with a written reason (`NationalCaReopen`, logged with the reason). A reopened
class can be marked as uploaded again.

Uploads, cells and reopens are append-only (model and trigger).

## CA from a previous school

On a child's record (the roll, Details), the principal or the EMIS officer adds
CA the child brought from a previous school: session, term, the class they were in
that year (for the CA ledger, `docs/ca-ledger.md`), subject, CA total and maximum, the previous school's name and NSIN, and the subject teacher there.
It is history: shown, added to, never changed or deleted
(`results.PriorSchoolCa`, append-only by model and trigger). A later row for the
same session, term and subject is the one the file carries; the earlier stays,
marked as replaced. Such rows are added to the file for that term, under the
child's class that term (or their class now), with the previous school's NSIN.

**Not done:** prior-school CA is a total and a maximum, not one mark per CA
paper, because papers differ between schools.

## Not changed

Report cards, marking and the approval chain work as before. The WAEC CASS and
NECO BECE sheets are the CA ledger's (`docs/ca-ledger.md`).
