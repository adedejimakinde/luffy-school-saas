# Online admissions

A parent applies on the school's own site at `/apply/`. The office works
through the applications at `/applicants/`: a test, an offer, a letter. When
the family accepts, one press by the administrator makes the applicant a
student. Code: the `admissions` app. Pages: `admissions/templates/admissions/`
for the public form, `static/applicants/` for the staff page. Tests:
`admissions/tests/` and `tests/js/applicants.test.js`.

This is built from the plan in `docs/school-sites.md` §5 and replaces it where
the two differ (see "What changed from the plan" below).

## The rules in short

- Applications are **off** until the principal or the administrator has saved
  the school's privacy notice, chosen the classes that are open and switched
  "Accept online applications" on.
- An applicant is not a student. Applications have their own tables in the
  school's own schema, and nothing about them is on the roll, in a class, on a
  bill or in a report until the application is accepted.
- Only the **administrator** accepts, because accepting adds a student, only
  the administrator may add a student today, and each student adds to the
  school's bill from Classnode.
- One application can make **at most one** student, held by a row lock, the
  roll's own lock and a database constraint.
- The form fee is **a note on the application, not a payment**. It is not in
  the fee books, on no receipt and in no fee report.
- Uploads are private. They are sent only to staff who may see applicants, by
  this app's own route.

## Sections

A school runs nursery, primary, junior and senior secondary, or some of them
(`docs/sections.md`). Admissions follows what is on.

- **"Class applying for"** is one of `schools.sections.levels_offered()`: the levels of the
  sections switched on, by the school's own names (Nursery 1, Primary 3 or Basic 3, JSS 1). The
  settings page offers the same list to open from. A form sent for any other level is refused
  by the service, whatever the page showed.
- **An application belongs to one section**: the one of the level applied for, then of the
  level offered. A child who applied for Nursery 2 and is offered Primary 1 is listed under
  Primary; reopened, they are back under Nursery.
- **The section switcher** narrows the list, the counts, the class filter and the CSV file. A
  school with one section has no switcher. As everywhere, it is a filter for the eye and not
  a permission: a link to one applicant opens whatever is chosen. The settings are the whole
  school's, so they show every level.
- **Accepting** offers the classes of that section only, the offered level's own first, and
  refuses a class of any other.
- **"Pupil"** for a nursery or primary place, **"student"** for a secondary one, on the staff
  page and in what the server says.
- **Switching a section off** hides its applications: not in the list, the counts or the file,
  and a link to one is not found, so nothing can be done to it. Nothing is deleted. Switched on
  again they are back as they were, and so are the levels that were open.

## Who may do what

| | principal | vice principal (academic) | administrator | everybody else |
| --- | --- | --- | --- | --- |
| see applicants, their uploads, the counts, the CSV file | yes | yes | yes | no |
| invite to a test, type a score, offer, print the letter | yes | yes | yes | no |
| mark declined, withdrawn, not admitted, or reopen | yes | yes | yes | no |
| note the form fee | yes | yes | yes | no |
| change the admissions settings, and switch applications on or off | yes | yes | yes | no |
| save the school's privacy notice | yes | no | yes | no |
| **accept: turn the applicant into a student** | no | no | **yes** | no |

Teachers, bursars, exam officers, parents and students never see an applicant.
`admissions/access.py` holds the rules and every route asks them on the server,
of this school's roles only. Accepting asks
`accounts.services.can_grant_memberships`, the rule that already guards adding
a student on the roll, so the two cannot drift apart.

The applicant's parent has no login. They see the confirmation screen, and up
to two emails if they gave an address.

## What is collected, and why

Nothing is asked for beyond this list.

| field | needed | why |
| --- | --- | --- |
| first name, other names, surname | first name and surname | who the child is; the form asks for it as on the birth certificate, because it becomes `name_as_on_birth_certificate` |
| date of birth, sex | yes | the right class for the child's age, telling two children of one name apart, the student record |
| class applying for | yes | one of the levels the school has opened, in a section that is on |
| previous school | no | a nursery child has none |
| state and LGA of origin | yes | state report sheets print both; "Outside Nigeria" is a choice |
| parent or guardian's name, relationship, phone, address | yes | whom the school deals with; the phone is what links them to the child later |
| parent's email | no | the confirmation and the test date go to it |
| birth certificate, last report card, passport photo | no | the school checks them; the photo becomes the student's photo |
| consent, the time, and the exact notice agreed to | yes | see "Privacy" |

Kept as well, for the limits below and not shown to anybody: a keyed hash of
the network address the form came from. The address itself is not kept.

## The public form

`/apply/` is one of the website's own paths (`schools.paths.PUBLIC_SITE`): it
reads no login and sets no cookie, and works whether or not the school has
published a website. It is not indexed. It is a plain HTML form, so it works
with no script; a small script only makes photos smaller before they are sent
and stops a second press.

| path | what it is |
| --- | --- |
| `/apply/` | the form, or a sentence saying applications are closed |
| `/apply/privacy/` | the school's privacy notice as saved |
| `/apply/received/<token>/` | the reference, after sending |

**It is open** only while the switch is on, the closing date (if any) has not
passed (the closing date itself is the last day, Lagos time) and at least one
open level is in a section that is on. The answer is worked out on each request, for the page
and for what is sent to it: a form left open past the closing date is refused.

**Classes are offered by level, not by arm.** A parent applies for JSS 1, not
JSS 1B ("Sections" above). The settings and the application keep the level's
number, so renaming one loses nothing, and the application also keeps the name
as it was. The arm is chosen when the applicant is accepted.

**What stops abuse**, in the order it is asked:

1. The `Origin` header, when sent, must be this host.
2. A hidden field no person sees. If it is filled in, the page pretends to
   have worked and keeps nothing.
3. A signed token made with the page, for this host and this form, good for 12
   hours. It replaces the CSRF cookie, which would need a cookie on a public page.
4. Cloudflare Turnstile, as on the sign-up form (`signup.turnstile`).
5. At most **5** applications from one phone number and **20** from one network
   address in 24 hours, at each school (`ADMISSIONS_MAX_PER_PHONE`,
   `ADMISSIONS_MAX_PER_ADDRESS`). The address limit is higher because mobile
   networks in Nigeria put many families behind one address. Both are counted
   from the saved rows while a lock is held, so two at once cannot both be the
   last one allowed.

A form sent twice (a double press, or a retry on a bad line) makes one
application: the token is unique in the table, and the second is shown the
first one's reference.

**The reference** is `CFC-APP-2027-0042`: the school's letters, `APP`, the
year it was sent, and a number that starts again at 0001 each year. The letters
are a setting, and start as the initials of the school's name.

**Uploads** go through the upload service (`files.service`) with its size and
type checks. The certificate and the report card may be a photo or a PDF. The
three kinds have no readers, so the general `/files/` route sends them to
nobody; `/api/applicants/<id>/papers/<paper>/` sends them after asking who is
asking. A file that cannot be kept (the school's space is full) does not lose
the application: the parent is told to bring it to the school.

## Statuses

| status | meaning | goes on to |
| --- | --- | --- |
| New | just sent | Invited for test, Test scored, Offered, Withdrawn, Not admitted |
| Invited for test | date, time and venue set | the same date changed, Test scored, Offered, Withdrawn, Not admitted |
| Test scored | the score typed in | score corrected, Offered, Withdrawn, Not admitted |
| Offered | class and resumption date set; the letter can be printed | offer corrected, **Accepted**, Declined, Withdrawn, Not admitted |
| Accepted | a student now; final | nothing |
| Declined | the family said no to an offer | New (reopened) |
| Withdrawn | the family stopped | New (reopened) |
| Not admitted | the school said no | New (reopened) |

A school that sets no entrance test goes from New to Offered. The score is
typed by staff; it is not linked to CBT.

Every change writes an `ApplicationEvent`: from, to, when, who (their id, name
and roles as they were), a sentence and an optional note. The first is the
application arriving, by "Online form". Fee notes and corrections write one
too. The table is **append-only**, held by a trigger in the database as the
fee ledger and the setup log are, so a mistake is corrected by another row.

## Tables

All in the school's own schema, so another school's applicants cannot be
reached by any address.

- **`AdmissionSettings`**: one row. The switch, open levels, closing date,
  letters for the reference, form fee amount, offer letter text.
- **`PrivacyNotice`**: each saved version, append-only. The newest is the one shown.
- **`ReferenceCounter`**: the last number used in each year. Its row lock is what
  makes one submission wait for another.
- **`Application`**: the fields above, the level and its section, the status, the test, the offer, the fee
  note, the notice agreed to, and the student it became.
- **`ApplicationEvent`**: above.

## The form fee

A school may set an amount, which the public form shows with the words "pay it
at the school office". Staff mark "Form fee received" with the method and a
reference. **That is a note on the application only.** It makes no charge, no
payment, no receipt and no ledger row, and no fee report counts it. A school
that wants the money in its books records it there as well.

## The offer letter

One A4 page, black on white: the crest (or the school's initials), name,
address and phone, the date, the reference, the child's name, the level
offered by its name, the resumption date, the school's own text and a line to sign on. The
words are copied to the application when the offer is made, so a letter printed
again next month says the same. Staff print it and hand it over; it is not
emailed. Sample: `docs/samples/offer-letter-sample.pdf`.

## Accepting

The administrator chooses the arm, out of the section's classes, and the term, types an admission number or
leaves it blank (as on the roll today: the app never makes one up), and
presses once. In **one transaction**:

1. the application's row is locked; if it already has a student, that student
   is the answer and nothing is written;
2. the roll is locked, with the import's own lock, so an import cannot add the
   same child in the same moment;
3. possible duplicates are looked for (below), and if there is one the
   administrator has not seen, nothing is written and the page asks;
4. the student is made with `admit_student_as`, with a handle in the import's
   form (`SLUG/number`);
5. the guardian is linked with `link_by_contact_as`;
6. the child is placed with `place_student_as`;
7. sex, date of birth, state, LGA and the name as on the birth certificate are
   copied to the student's details;
8. the application becomes Accepted and keeps the student's id, and the event
   and a setup log row are written.

The passport photo is copied to the student's photo afterwards. If it cannot
be, the student is still admitted and the page says so.

The database holds the last word: `an_accepted_application_has_its_student`
refuses an Accepted row with no student and a student on any other status.

**Possible duplicates.** The page warns, and accepting stops, when

- a child on this school's roll, or who has left it, has the same name (in any
  order and any case) and the same date of birth, or the same name and no date
  of birth on record; or
- the guardian's phone or email already belongs to a guardian of a child at
  this school.

The administrator then either says these are different children, naming each
one shown, or picks the existing student. A duplicate that appears between the
warning and the press is not among those named, so the press is refused and the
page shows it. Only this school's children are ever looked at or shown.

**Picking the existing student** links the application to them and makes
nobody. It fills in details that are blank, links the guardian, and places the
child if they are in no class that term. It never changes a detail, a class or
a number that is already there. A child who had left is enrolled again.

**The guardian** follows the existing rules. Somebody whose phone (then
email) already signs them in, or is a verified contact of theirs, is linked and
not made again. A new link waits until the guardian answers this school's own
code, as every link does. The school is not told that a contact belongs to a
parent at another school.

## Emails

Two, and only when an address was given: the confirmation with the
reference, and the test's date, time and venue (sent again when they
change). Both go after the change is saved, from Classnode's address with
replies to the school's. Both name the level applied for. The confirmation
repeats nothing else that was typed into the form, so that the form cannot
be used to send somebody else's words to a stranger. A demonstration school
(`schools.quiet`) sends none.

## Privacy

- **The school writes its privacy notice** in the admissions settings. The box
  starts with a short starter notice (what is collected, why, who sees it, how
  long it is kept, how to ask for it to be deleted, whom to contact), marked
  "Starter text: have your school check it before you switch on online
  applications". Online applications cannot be switched on until the principal
  or the administrator has saved it once.
- Every saved version is kept and none is ever changed. Each application
  names the version its parent was shown when they ticked the box, and the
  time, so the exact wording can be read years later.
- Uploads are never public and never linked from a public page.
- The CSV file holds what the list holds and the contact details, for the same
  three roles. Each download is written in the setup log with how many rows.

## The controls

`admissions/tests/`, two schools in every test. For each guard below, the guard was
taken out, the test was seen to fail, and the guard was put back.

| guard taken out | test that failed |
| --- | --- |
| the switch; the closing date; a class that is not open, on the form and in the service; a saved notice | `test_apply.WhenItIsOpenTests` |
| the limit per phone; the limit per network address | `test_apply.LimitTests` |
| Turnstile | `test_apply.TurnstileTests` |
| the lock on the year's counter; the check for a form sent twice | `test_races` |
| no readers on the applicants' file kinds | `test_apply.UploadTests` |
| the event written with each status change; the append-only trigger | `test_office.StatusTests` |
| the role check; "at this school"; the check on the papers route; accepting is the administrator's | `test_office.WhoSeesApplicantsTests` |
| the notice before the switch; who saves the notice | `test_office.SettingsTests` |
| formulas made harmless in the CSV file | `test_office.ListTests` |
| no email from a demonstration school | `test_office.EmailTests` |
| the smaller type that keeps the letter to one page | `test_office.LetterTests` |
| the lock on the application (two people accepting at once) | `test_races` |
| the student already made (pressed twice); one transaction; the database constraint | `test_accept.AcceptingTests` |
| stopping on a possible duplicate; "a student of this school" | `test_accept.DuplicateChildTests` |
| "one of the levels offered" on the form and in the service, at a primary-only school | `test_sections.TheClassesOnTheFormTests` |
| a level kept open while its section is off | `test_sections.TheClassesOnTheFormTests` |
| "a class of the section offered"; the section following the offer; "pupil" and "student" | `test_sections.AcceptingIntoASectionTests` |
| the switcher on the list and the file; no applications of a section that is off, in the list and by link | `test_sections.TheSwitcherTests` |
| the guardian as a reason to warn; looking for a guardian already known | `test_accept.ExistingGuardianTests` |

Another school's applicants cannot be reached because each school's are in its own
schema, which has no line to take out: `test_office` asks for another school's applicant,
papers and letter by their exact links, on both hosts.

## Out of scope in this version

- A login or a status page for applicants.
- Paying the form fee online, or putting it in the fee books.
- An entrance test taken in CBT, or its score brought in from there.
- Emailing the offer letter, and SMS or WhatsApp messages.
- An enquiry form, and an email to the school for each application.
- Correcting what the parent typed. Correct it on the student after accepting.
- Automatic deletion (below).

## Open

- **Retention.** Applications that end as Declined, Withdrawn or Not admitted
  are kept until a rule is set. Nothing deletes them. The lawyer is reviewing
  how long they may be kept; until then the starter notice says the school
  keeps them "until the school deletes them", and the school must check that.
- **The starter notice's wording** is for the lawyer too.
- **Deleting one family's application on request** has no button yet.

## What changed from the plan in `docs/school-sites.md` §5

| the plan | now |
| --- | --- |
| `/admissions/enquire/` and `/admissions/apply/` | `/apply/` only |
| no uploads | three optional uploads |
| no captcha at first | Turnstile, which sign-up already uses |
| nothing emailed to the address typed | the confirmation and the test date |
| principal and administrator | the vice principal (academic) too, except accepting and saving the privacy notice |
| "Admitted" only marks the row | accepting makes the student |
| deleted 12 months later | kept until a rule is set |

