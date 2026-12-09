# Guided onboarding

Everybody who signs in should know what to do next. The main case is a school
administrator whose school was just added to Classnode. The code is the
`onboarding` app; the Phase 1 mockups this was built from are in
`docs/mockups/` (screenshots in `docs/mockups/shots/`).

## The administrator's three steps

Since self sign-up (`docs/signup.md`) there is **one setup flow of three
steps**, secondary schools only (JSS 1 to SS 3). It replaced the eight steps
that were here before; the pages that do the work (`/setup/`, `/roll/import/`,
`/staff/`) are the same ones, reached from the steps.

| # | Step | Page | Done when (read from the data) | Who does it |
|---|---|---|---|---|
| 1 | Your school | `/start/school/` | a term is current, at least one class and at least one subject exist | principal, administrator |
| 2 | Your students | `/start/students/` | at least one student, **or** the office chose "Add students later" (`School.students_later_at`) | administrator |
| 3 | Your teachers | `/start/teachers/` | at least one teacher (invited or active) | administrator |

Setup is complete when all three are done, or when the administrator presses
**Finish setup** on Step 3 (`School.setup_completed_at`). `/start/ready/` then
says the school is ready, with what was made.

**Step 1** asks for the state, the school's address (its subdomain), how many
JSS and SS arms (steppers, 1 to 6 each), the session and the term.
**Continue** builds, in one transaction and idempotently
(`onboarding.build.build_as`):

- the term, made current only when no term is current yet;
- the classes that are missing, JSS 1A to SS 3x (an arm label only when there
  is more than one arm);
- the standard secondary subjects, only when the school has none;
- the report card for the state: Ogun gets the Ogun State template
  (`docs/ogun-template.md`); every other state gets 1st CA 20, 2nd CA 20,
  Exam 60;
- the new address, moving the school's `Domain` when it changed.

The answers are saved as they change (`School.setup_answers`, autosave from
`static/signup/setup-app.js` with a 400 ms pause) so closing the page and
coming back keeps them. `School.school_step_done_at` records the first
Continue, for the platform funnel (`signup.funnel`).

**Step 2** takes the Excel or CSV roll (`accounts.bulk`, the same reader as
`/roll/import/`). **Check file** reads it and keeps the rows in the session,
never the file; **Add N students** adds them. A row that needs a look stops the
whole file and names the row.

**Step 3** is the join link and staff invitations. One join link per school
(`signup.join`): the administrator makes it, copies it or shares it on
WhatsApp, and can turn it off; a turned-off code never works again and a new
link has a new code. A teacher who opens it asks to join (name, email, phone,
subjects, a password, kept only as a hash); **nobody gets in until the
administrator approves them**. Approving makes an active teacher who signs in
with the password they chose, and the kept hash is cleared; declining keeps
nothing. Invitations by email work as on `/staff/`. After setup the same page
is at `/staff/join/`, linked from Staff, and the dashboard says "N teachers
waiting for you to approve" for those who may let staff in.

Every page works without JavaScript: forms post back to themselves, the
steppers are submit buttons, and the script only saves as you type and
updates the stepper in place.

- **Nothing is ticked by hand.** `onboarding.progress.read()` is one
  `SELECT json_build_object(...)` over the school's own tables, in the school's
  own schema. Delete the last class and Step 1 is undone again.
- **Not cached.** A step must show done the moment it is. The cost is one
  statement per page for an administrator whose setup is unfinished, and none
  for anybody else (`for_request()` keeps it on the request, so the chip and
  the page share one read).
- **Finished is written down once.** `School.setup_completed_at` records the
  first time every step held (or Finish setup). After that the chip is gone and
  sign-in never sends the administrator to setup again, and no query is spent
  on it.
- **Resume.** `/start/` sends the administrator to the first step not done, or
  to `/start/ready/` once setup is complete.

### Asked when the job needs it

What Step 1 no longer asks for is asked where it is needed, once:

- **The crest**, before the first print. On `/results/`, the first press of
  "Print report cards" or "Release to parents" opens one dialog for the
  principal and the administrator (`onboarding.crest_ask`,
  `static/results/crest-app.js`): **Upload crest** goes to
  `/setup/#report-card`; **Print without a crest** is remembered (the same
  `crest_later_at` as Add later) and the press goes on. Not shown once a crest
  is given or put off, nor to a school that has already released cards.
- **The contact email**: the dashboard's "Add your school's contact email" card,
  until it is given.

## Pages and who sees them

| Page | Who | Notes |
|---|---|---|
| `/start/` | the administrator and the principal | resumes: redirects to the first step not done, or to `/start/ready/` |
| `/start/school/`, `/start/students/`, `/start/teachers/` | the administrator and the principal | "Step X of 3", the step's form; steps 2 and 3 say to the principal that the administrator does them |
| `/start/ready/` | the administrator and the principal | "Your school is ready", what was made, where to go next |
| `/staff/join/` | the administrator | the join link and the teachers waiting, after setup |
| `/join/<code>/` | anybody with the link, on the school's own address | the teacher's request to join (`docs/signup.md`) |
| `/start/again/` Start again | the principal | what will be cleared and what stays, and the typed confirmation |
| `/help/` Help and next steps | every member of staff | tips for the page you came from, your next step (administrator), Classnode support: hello@classnode.co, "We reply within two working days." |
| `/platform/handover/` | platform staff, on the portal | per school: created, administrator invited (or signed up by the school), signed in once, setup progress, pilot agreement; a welcome message to copy |
| `/platform/signups/` | platform staff, on the portal | the sign-up funnel (`docs/signup.md`) |

Everybody else gets one sentence ("This page is not yours", 403), signed out
gets "Please sign in", and the portal answers the school pages with the
"lives on your school's own address" state. A school's host has no handover
page (404).

## Add later: the contact email and the crest

Neither is needed for security. The contact email is the school's `Reply-To`
on mail Classnode sends for it and the address on its public page; nobody signs
in with it, and there is no account recovery that uses it. The crest heads the
report card, which prints the school's initials without one. Neither is a
setup step any more. `onboarding.later.put_off_as()` (the principal or the
administrator, logged) records "later" in `School.contact_email_later_at` and
`crest_later_at`; today the crest is put off by "Print without a crest" on
`/results/` (above). The dashboard's to-do list keeps "Add your school's
contact email" until it is given, and "Add your school's crest" once the crest
was put off, until it is given.

## Start again

`/start/again/`, `onboarding.again`. For a school that tried things out and
wants a clean page.

- **The principal only**, by active membership. Not the administrator, not
  platform staff.
- **Only while there are no real records**: no marks (nor report card comments
  or ratings), no register, no fees charged, paid, excused or given an account
  number, and no released results. The page says which one stops it, and
  nothing is cleared.
- **Clears** terms, classes, students on the roll (their membership ended as a
  transfer ends it, their details here removed), subjects and papers, fee
  items, class and subject teachers, class places and the timetable.
- **Never touches** the school or its details, any member of staff or their
  account, staff invitations, the report card's choices, or the setup log. A
  term or class a permanent record names (who taught what, printed exam PINs)
  stays, and the page says why.
- **Typed confirmation**: the school's name. The page carries a fingerprint of
  the plan it listed; if anything changed before the button was pressed,
  nothing is cleared and the page asks to check the list again.
- One transaction, logged inside it with who and when.

## The setup log

`audit.models.Change`, one table in each school's own schema: who (id, name
and roles, copied at the time), when, what kind of item, which one, a sentence,
and what it was and became. Written inside the transaction of the change it
records (`audit.log.record()`). **Append-only twice**: the model refuses a
second save and any delete, and a trigger refuses UPDATE and DELETE from
anywhere (`audit/migrations/0002_a_change_is_never_rewritten`). Today it
records the contact email, the crest, "Add later" and Start again; classes,
terms, students and staff follow in the next two pull requests. Start here
shows the last five.

## Where people land

- **Only the sign-in landing redirects.** `api._schools_of()` answers
  `start_here: true` for a school where this login is the administrator
  (`progress.LEAD_ROLES`) and setup has never been finished. The principal may
  open every step but is not sent there. The staff sign-in page then goes straight to
  `/start/` when that is the one school; with several it lists "Start here"
  first. Everybody else keeps the normal landing.
- **`/home/` never redirects.** An unfinished administrator gets the
  next-step card at the top of the dashboard. A principal at a school with no
  students yet sees how far the administrator has got, with a link to the
  setup steps.

## The setup chip

"Setup N of 3" in the top bar, linking to `/start/`: for the administrator
only, only until setup is first finished, and never on `/marking/` or
`/register/`, the pages the offline worker keeps on a shared phone, which name
nobody (`menu.shell_open`).

## First days for everybody else

- **Teacher** (dashboard): take a register, enter marks. Nothing about fees.
- **Bursar** (dashboard): set up fees, record a payment.
- **Parent** (`/cards/`): a welcome naming each of their own children
  (`card_api._children_of()`), "See the report card" only for a card released
  to families and not being held, and fees only as the page already shows them
  (where to pay, never a balance).

A card goes when that person has done what it asks (a register they took, a
mark they recorded, a payment they recorded; for the bursar, fee items this
term) or fourteen days after their first sign-in, whichever comes first.
`User.first_signed_in_at` is written once, on the first sign-in
(`onboarding.signals`). There is no hide button.

The invitation email and the accepted-invitation page end with what happens
next, by role; the administrator's names the three setup steps.

## Empty states

Classes (`/setup/`), students (`/roll/`), teachers (`/staff/`), fees
(`/fees/`), the register and marks each have an empty state with one button,
or, for somebody who cannot do it, a sentence saying who does
(`emptyState()` in `static/web/html.js`). **An empty state is only drawn from
a successful answer with no rows.** A failed, refused or offline fetch has its
own states, and the register and marks never call a copy kept on the phone
"empty" (`tests/js/empty_states.test.js`). The roll before any class exists
says "Add your classes first" and links that step.

The service worker's `CACHE_GENERATION` was bumped (2) so a phone drops the
old register and marking modules.

## The pilot agreement

The one handover check no table can know. Platform staff record the date the
signed copy came back; who recorded it and when are kept with it. A future
date is refused by `record_pilot_agreement()` and again by the
`pilot_agreement_is_not_signed_after_it_was_recorded` constraint (the date may
not be after the Lagos day it was recorded), and
`pilot_agreement_is_recorded_whole` keeps the three fields together.

## The welcome message

"Hello" and the administrator's name, then three numbered lines ending at
"Step 1 of 3 is your school", and support. Never "Good morning", and **never an invitation link**: the
message is copied and forwarded, and an invitation link is a credential.
