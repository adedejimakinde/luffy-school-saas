# The demo school: Crestfield College, Abeokuta (Demo)

Classnode's own school for sales visits, on the **production** server beside the
real schools, at `https://crestfield.classnode.co/`. Made once with
`manage.py crestfield create` and put back to the same state with
`manage.py crestfield reset` before each visit. The code is `schools/crestfield/`;
its tests are `schools/tests/test_crestfield.py`.

This is not the demo server (`docs/demo-server.md`), which holds nothing real
and runs `load_demo`. Crestfield lives where real schools live, so everything
below is about keeping it apart from them.

## What is in it

A day secondary school, with a small nursery and primary beside it, in Abeokuta at the end of its first term. All of it is
made up; any match with a real person is chance.

| | |
|---|---|
| Classes | JSS 1A to SS 3B, two arms a year, 25 students each (300) |
| Nursery and primary | Nursery 1, Nursery 2, Primary 1, Primary 3 and Primary 6, six pupils each, each with a class teacher who enters every subject. Registers, fees and parents for all five. Primary 3's results are released on the Standard report card with no positions, Primary 6's wait for the principal, and Primary 1's are still with the class teacher. Nursery has no report card yet (`docs/sections.md`, `schools/crestfield/young.py`) |
| People | Yoruba, Igbo and Hausa names in plain spelling, as schools record them (no tone marks or under-dots); one guardian per family, some with two children here |
| Staff | principal, vice principal (academic), administrator, bursar, 15 secondary teachers and 5 nursery and primary class teachers; who teaches what is set per class, so marking is narrowed |
| Term | twelve weeks ending on the day of the reset, less two days of mid-term; a register for every school day |
| Results | the Ogun State sheet, every paper marked, both conduct sections rated, remarks written. Released: JSS 1A, JSS 2A, SS 1A (with result-checker slips printed). Waiting on the principal: six classes. Still open with the class teacher: JSS 2B, SS 3A, SS 3B |
| Timetable | eight periods of 40 minutes, and a Friday that ends after six; a Laboratory and an ICT Room; periods a week for every class and subject; double practicals, Biology practicals for both arms of a year together and one elective split (SS 3B, Government with Literature in English) placed by hand, the rest by "Fill the rest"; published by the vice principal, so `cfc.teacher` has My timetable and `cfc.parent` sees both children's classes |
| Fees | every class billed (tuition and two levies); about half paid in full, a third part-paid, the rest owing. Last session's third term is there too, paid but for six students whose balance came forward; one student (Tunde Oyelaran, SS 3B) left in the fourth week still owing |
| Money | two terms of expenses recorded by the bursar: salaries as one total a month, diesel, repairs and the rest, with one typed wrong, reversed and recorded again (`schools/crestfield/money.py`). `cfc.principal` opens the Money pages: the debtor list with a balance brought forward and a student who left, and "Income and expenses" beside last term's. Samples of each file, made from this school: `docs/samples/money-*` |
| Payroll | on, with "Principal can view payroll" on, because the principal is the login a visit uses (`schools/crestfield/payroll.py`). 27 staff with made-up pay, banks and pension funds; two months approved and this month's draft, with Mr Ibrahim Abdullahi's bank account changed since the last run, Mrs Omotola Akinwumi started on the 11th with the part month suggested, and an adjustment for holiday lessons. `cfc.principal` sees the pages and cannot change them; `cfc.teacher` has two payslips, with rent relief in the tax working. Every number is made up. A sample payslip from this school: `docs/samples/payslip-sample.pdf` |
| CBT | the vice principal named exam officer; JSS 3A's exam slips printed; thirty questions written for Crestfield (Mathematics, Basic Science, English; nothing from WAEC, NECO or JAMB, `schools/crestfield/questions.py`) in three JSS 2 banks, each by its subject's teacher; one test approved and **open to sit**, JSS 2 Mathematics for JSS 2A and JSS 2B, set by `cfc.teacher`, calculator on, open from a minute or two after the reset for twelve hours; JSS 2B has sat it and is closed; JSS 2A's sitting is open with five students part way and `cfc.teacher` named invigilator ("Showing the live screen" below); `reset` prints its test code and three JSS 2A students' admission numbers and exam PINs, to sit it at `crestfield.<domain>/sit/` |
| Applicants | online applications open for Nursery 1, Primary 3, JSS 1 and SS 1, form fee ₦5,000, references like CFC-APP-2027-0001 (the year is the year of the reset); ten made-up families at **Applicants** (`cfc.principal`), following the section switcher: three new (one for Nursery 1), two invited for a test, one scored, two offered a place with a letter to print (JSS 1 and Primary 3), one declined, one not admitted. None is accepted: only an administrator accepts, and the demo's administrator has no password, so show the offer and its letter. The form is `crestfield.<domain>/apply/`, and an application sent during a visit is gone at the next reset |
| Shared files | two (`schools/crestfield/shared_files.py`): a circular from the principal to all staff, opened by seven of them and not by `cfc.teacher`; and holiday practice from `cfc.teacher` to the parents of JSS 2A, opened by about two in three and not by `cfc.parent`, so both show New |
| Assignments | a note and two assignments from `cfc.teacher` to JSS 2A, Mathematics (`schools/crestfield/lessons.py`): Ratio word problems, typed, due yesterday with late work allowed, five sent in with one late, three marked and returned and two to mark; and Exercise 7, photos of written work, due in five days, three sent in. `cfc.parent`'s daughter has one returned and one still due |
| Transport | switched on (`schools/crestfield/transport.py`): Bus 1 with 18 seats, Kuto route (₦20,000 one way, ₦30,000 both ways) and Obantoko route (₦25,000 and ₦40,000), three stops each, sixteen riders with the fee on their bills and about half of those paid; one pupil moved between the routes after six weeks, with the suggested credit and the suggested charge. The boarding check is on and `cfc.teacher` is the bus's attendant, so **Transport** in their menu opens today's list to tick (the term ends on the day of the reset, or the Friday before a weekend one, so reset on the weekday of the visit); `cfc.principal` sees routes, buses and lists and no fee; `cfc.parent` sees both children's stop and times. A sample of the printed list, made from this school: `docs/samples/transport-bus-list-sample.pdf` |
| Website | Modern Campus: a slideshow of three stock photos of adult staff (a principal, a teacher and a bursar; no child is shown), the facts, the principal's message with her portrait, an album of the same three photos, the admissions band and Visit us; the motto on About. Published |
| Setup | finished, with the contact email and the crest in the setup log |

**Not in it, and why.** No score from the test: scores are marked and released in CBT
step 5, so a student who sits it sees what they answered and not a score. There are no
notices to families: the only notices Classnode has are messages, and this
school sends none. A shared file here emails nobody either.

## Showing the live screen

For the CBT visit: the test's live screen (`docs/cbt.md`, "Live invigilation"), with a
sitting that is running when `reset` finishes. Reset a few minutes before the visit.

- **Who to sign in as.** `cfc.principal` for the whole picture: **Tests**, the JSS 2
  Mathematics test, **Watch it live**, then JSS 2A. For the named invigilator, `cfc.teacher`
  (Mrs Temitope Alabi), whom the principal named invigilator of this one test: the menu has
  **Invigilate** beside Tests, it lists this test, and it opens the live screen and nothing
  else of the sitting. The sitting page's **Invigilators** section, signed in as the
  principal, shows who was named, by whom and when, and is where to name or remove anybody.
- **What is on it.** JSS 2A's sitting is open by hand. Five of its students (not the three
  whose PINs `reset` prints) have started and answered 2, 4, 5, 7 and 9 of the ten questions,
  and none has submitted; the rest of the class has not started. Each has an hour of extra
  time, given for a power cut, so they are still sitting an hour after the reset and not
  closed by the clock a few minutes in. For about a minute after the reset the last two
  show as **Writing, online now**; then all five show **Offline since** the time they were
  last heard from, because nothing here is a live computer. JSS 2B shows as submitted.
- **To see somebody writing.** Open `/sit/` on a phone, sign in as one of the three printed
  students (the test code, admission number and PIN `reset` printed) and answer a question.
  Their line moves to **Writing, online now**, their answered count goes up and the screen
  refreshes by itself every 15 seconds. It shows counts and times only, never an answer.
- **Running it twice** changes nothing: reset rebuilds the school's schema, so one
  invigilator, one open sitting and five attempts are all there are.

## Sign-ins

Three logins can sign in, all at `https://app.classnode.co/staff-sign-in/` with a
password: `cfc.principal` (Dr Funmilayo Adeyemi), `cfc.teacher` (Mrs Temitope
Alabi: JSS mathematics, class teacher of JSS 2B, whose sheet is still open) and
`cfc.parent` (Mrs Adeola Bamidele: Ifeoluwa in JSS 2A and Olamide in SS 1A, both
released). Nobody else at the school has a password.

The passwords are in one file on the server and nowhere else: not in this
repository, not in a chat, not in the command's output. The command reads them
from its environment and never prints them.

## Keeping it apart from the real schools

- **The demo-name guard is not loosened.** `schools/demo_slugs.py` refuses
  `*-demo` names on production, so the slug is `crestfield`, which is not one.
  What marks the school is `School.sales_demo`, and a database constraint lets
  only the slug `crestfield` carry it.
- **Nothing is sent** (`schools/quiet.py`). Inviting staff is refused before
  anything is written; the Notices page will not switch anything on; a notice,
  receipt or alert that got written anyway is recorded as "switched off" and
  never handed to the provider; the daily money summary is skipped; a guardian's
  code is not sent when this school asked for it, or when this school is all the
  guardian belongs to. And the addresses are reserved for fiction: staff at
  `example.com`, guardians on North American 555-01xx numbers, which the SMS
  provider refuses outright (`messaging/reserved.py`).
- **Never listed or indexed.** Its published pages go out `noindex`, its
  `robots.txt` disallows everything and it has no sitemap. Classnode's own
  sitemap lists no schools. (Platform staff still see it on `/platform/`.)
- **It cannot see or touch another school**: the same membership checks as any
  school, shown by the tests in both directions.
- **Reset touches Crestfield and nothing else.** It refuses unless the school
  called `crestfield` carries the flag and names the schema `crestfield`; it drops
  that one schema and builds it again; in the shared tables it changes only rows
  of this school or of the `cfc.` logins. Memberships are never deleted: anyone
  a visit added is ended, as a school would end them.

## On the server

From `/opt/classnode/deploy`, with the running release's tag in the shell, as
every `docker compose` command there needs (`docs/deployment.md`):

```bash
cd /opt/classnode/deploy && export CLASSNODE_TAG=$(cat deployed-sha)
```

**Once: the passwords.** Choose three, at least twelve characters each, and
keep them in your password manager too. The file is root's, mode 600:

```bash
umask 077
cat > /etc/classnode/crestfield.env <<'EOF'
CRESTFIELD_PRINCIPAL_PASSWORD=<choose one>
CRESTFIELD_TEACHER_PASSWORD=<choose one>
CRESTFIELD_PARENT_PASSWORD=<choose one>
EOF
chmod 600 /etc/classnode/crestfield.env
```

**Once: make the school** (a few minutes):

```bash
set -a; . /etc/classnode/crestfield.env; set +a
docker compose run --rm -e CRESTFIELD_PRINCIPAL_PASSWORD -e CRESTFIELD_TEACHER_PASSWORD \
  -e CRESTFIELD_PARENT_PASSWORD web python manage.py crestfield create
unset CRESTFIELD_PRINCIPAL_PASSWORD CRESTFIELD_TEACHER_PASSWORD CRESTFIELD_PARENT_PASSWORD
```

**Before each visit: reset it** (a few minutes; the school's pages fail while
it runs, other schools are not affected):

```bash
docker compose run --rm web python manage.py crestfield reset
```

Reset keeps the passwords. To change them, edit the file and run the reset with
the variables passed, as `create` takes them.

The website's photos are loaded and processed inside the command itself, so it
needs no media worker; they add a few seconds to it. A Crestfield made before
Modern Campus keeps working in the new look as it is: its hero had no photo, so
it shows its words alone until a reset gives it the slideshow and the album. One
made before the stock photos (1 November 2026) shows drawn scenes of buildings
until its next reset replaces them.

### The website's photos

They are **licensed stock photos of adult staff, used for the demo only**: the
three Classnode's own public site uses (`static/website/photos/`, recorded under
"Photo sources and licences" in `docs/website.md`). They are not photographs of
anyone at a real school, and the people in them are not the staff named in the
demo: the principal's name beside her portrait is made up, like the school.
Do not use them for a real school's site, and do not move them out of the demo.
No photo shows a child.

`manage.py crestfield create` and `reset` load them again every time, from the
repository, through the upload service (`schools/crestfield/site.py`): each is
checked, stripped of metadata and drawn again in sizes for phones, exactly as a
principal's upload is, so a reset (which deletes the school's files with its
schema) never leaves the site without them. Nothing is uploaded by hand.

| where | which | focal point (across, down) |
|---|---|---|
| hero slideshow, first | the principal at her desk | 0.56, 0.15 |
| hero slideshow, second | the teacher with a phone | 0.55, 0.10 |
| hero slideshow, third | the bursar at a laptop | 0.70, 0.10 |
| the principal's message | the principal, cropped 4:5 | 0.56, 0.15 |
| the album "Around the school" | the same three | as above |

The slideshow takes up to five photos; Classnode's site has three, so it shows
three. The focal points keep each head inside every crop the theme makes (the 4:3
phone slide, the near-square desk slide, the square gallery tile and the 4:5
portrait); `schools/tests/test_crestfield.py` checks it. The largest copy
Classnode's site keeps is 880 px wide (600 for the principal), so on a wide screen the
slideshow shows them a little soft: a larger original would sharpen it, and is
not in the repository.

A reset that stops half way (a deploy, a lost connection) leaves the school
broken but alone; run it again.

## Brochure screenshots

`docs/brochure/`, taken by `scripts/brochure_shots.mjs` from a **local** copy,
never production: it prints a lost result-checker slip and reprints JSS 3A's
exam slips, which mint PINs. Phone screens are 390 CSS pixels wide at 2x (780
by 1688); the report card is also taken at desk width, and the printed slips are an A4 page at 300 dpi.

```bash
export PLATFORM_DOMAIN=classnode.co DJANGO_DEBUG=1 CRESTFIELD_PRINCIPAL_PASSWORD=... \
  CRESTFIELD_TEACHER_PASSWORD=... CRESTFIELD_PARENT_PASSWORD=...
python manage.py migrate_schemas --shared && python manage.py setup_portal
python manage.py crestfield create && python manage.py collectstatic --noinput
python manage.py runserver 0.0.0.0:80 &          # the browser maps *.classnode.co here
node scripts/brochure_shots.mjs
```

| file | screen |
|---|---|
| `01-home.png` | the principal's home |
| `02-marking-sheet.png` | JSS 2B mathematics exam, as its teacher marks it |
| `03-report-card-ogun.png` | the Ogun State sheet, the parent's view, at the subjects |
| `04-result-check.png`, `04b-result-check-card.png` | the result checker: admission number and PIN, then the card |
| `05-fees.png` | JSS 2A's fees, each child's account |
| `06-attendance-register.png` | JSS 2B's register |
| `07-school-website.png` | the school's website home |
| `08-exam-slips-page.png`, `09-exam-slip.png` | the exam slips page, and a printed sheet of slips |
| `10-report-card-desktop.png` | the whole report card at desk width |

There is no question bank screenshot yet: the brochure's shots were taken before CBT step 3.
