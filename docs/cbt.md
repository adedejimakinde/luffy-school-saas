# CBT: computer-based tests

Status: **Phase 2, steps 0 to 6 built** (see "Built", at the end). The screens are in [`docs/mockups/cbt/`](mockups/cbt/index.html), each at
375 and 1280 px in `docs/mockups/cbt/shots/`. The owner's decisions of 20, 23 and 24
October 2026 are folded in below and summarised next. No question is open.

## Decisions

| topic | decided |
| --- | --- |
| Power cuts | A student whose computer switches off signs in again, on the same or another computer, and continues with the time left. See "Power cuts and resuming". |
| Extra time | A teacher of the test, an exam officer or the administrator can give one student extra minutes, with a reason. Logged. |
| Names | "UTME-style practice" and "WASSCE-style objectives". See "Names and claims". |
| Sign-in | Option B: test code, admission number, exam PIN. Option A only as a per-test switch, only for tests that cannot send scores to CA, enforced on the server. Option C later. |
| Cross-subject practice | UTME-style practice is set by the principal, who can name exam officers. Naming one is a permission, and it is logged. |
| Vice principal | Sees banks and results. Approves and sends back tests, like the principal (7 Nov, CBT step 4). |
| Administrator | Runs sittings, not content. Can print PIN slips, open and close sittings, change a test code, give extra time with a reason, and see the sitting log. Cannot see or edit banks, or see a test's questions before it opens. Sees scores only after release. See "The administrator". |
| Late window | Default 2 minutes, at most 5. |
| Release | Final, like results. Undoing it uses a restore action with a reason. |
| Marking sheet | Narrowed by subject-teacher assignments once a term has had one, and it stays narrowed when the last is taken away; only the principal's switch opens it again. A new term carries the last one's. Until a term's first, today's behaviour stands and the principal sees a prompt. Built in step 1 (`docs/subject-teachers.md`). |
| PIN slips | The principal, an exam officer or the administrator prints them per class as a PDF. Printing again cancels the old PINs. Logged. |
| Exam officers (24 Oct) | Built in step 2: append-only, the principal names and ends them, logged with who and when. The vice principal prints slips only if named. An exam officer prints for any class in the school. |
| Reprinting (24 Oct) | Reprinting a class cancels every live PIN this term of the students now placed in it, wherever their old slip was printed. At most one live PIN per student per term. **Since 24 Nov:** a class that already holds live PINs is only reprinted with an explicit yes (`replace`; the screen asks "This gives all N students new PINs. Slips already handed out will stop working.", Cancel the default, and the server answers 409 without it). "Only students who don't have one yet" (`only_missing`) prints for those with no live PIN and cancels nothing. Both modes are in `PinSlipPrint` (`only_missing`), and the slips page and the sitting page say "PINs last issued" per class. A single student's reissue is unchanged: a new PIN, the old one stops, no yes needed on the server. **Since 27 Nov:** the sitting page has "Print exam PIN slips" per class and "Reissue slip" per student (the same routes and the same confirmations as the slips page: Cancel is the default, and a reissue says "This gives [name] a new exam PIN. Their old slip will stop working."). They are drawn only when the sitting log says `may_print` (`access.can_print`: the principal, the administrator, a named exam officer); the print routes refuse everybody else on the server. There is no same-PIN reprint: a PIN is kept only as a digest, so a lost slip is always a new PIN. |
| PIN storage (24 Oct) | A PIN is kept only as an HMAC under a server secret (`settings.EXAM_PIN_KEY`), never in the database, so a copy of the database alone cannot be searched. A slip PDF is never stored or cached. |
| Slip address (24 Oct) | A slip prints the school's host and `/sit/`. The step 2 page is staff-only and never in a student's menu. |
| Throttle (24 Oct) | Step 4, with the door. Step 2 builds the check so a throttle can wrap it. |

### Phase 2 order

One PR per step, each cut from `main`.

0. Demo slug guard. **Built**, #279.
1. Subject-teacher assignment. **Built**, #292 and #293.
2. Student exam PIN and slips. **Built** (see "Built").
3. Question bank and tests. **Built** (see "Built").
4. Test screen, with offline and power-cut resume. **Built** (see "Built").
5. Marking, send to CA and release. **Built** (see "Built").
6. UTME-style and WASSCE-style modes. **Built** (see "Built").

Two layers on one engine:

1. **School CBT.** Teachers write multiple-choice questions into a bank per subject
   and class level, set timed tests for their classes, the computer marks them, and
   the teacher can send scores into a CA column. Scores reach report cards only
   through the existing results chain.
2. **Exam modes.** UTME-style practice and WASSCE-style objectives are the same test
   with a different format and screen. Every number in a format is a setting.

Questions are the school's. Nothing from JAMB, WAEC or NECO is seeded, scraped or
copied, and production holds no question a school did not write (or, later, one a
licensed provider supplies after the platform turns it on).

## What exists today that this leans on

Read on `main` at `9062dde`, and corrected at step 2 for what steps 0 and 1 changed.

| fact | where | what it means for CBT |
| --- | --- | --- |
| A CA column is an `Assessment` (term, subject, `max_score`); a mark is a `Score`, written through `set_score_as()` with the version the writer was shown | `gradebook/models.py`, `docs/gradebook.md` | Send to CA is a caller of `set_score_as()`, never a second write path. A submitted or released class already refuses. |
| "Not marked yet" and "scored zero" are different facts: no row means not marked | `docs/gradebook.md` | A student who did not sit gets **no** CA mark, never a zero. |
| **Teachers are assigned to subjects** (step 1). `gradebook.SubjectTeacher` says who teaches which subject to which class, per term, many to many. Once a term has had one, a narrowed teacher marks only their own pairs, on the server | `gradebook/assignments.py`, `docs/subject-teachers.md` | "Teachers see only their own subjects and classes" reads these pairs (`assignments.pairs_of()`), from step 3. |
| **Students cannot sign in.** A student account is made with `create_user(username, None)`: no usable password, and no flow sets one. There is no password reset for anyone | `accounts/services.py:559`, `docs/membership.md` | Students need a door. See "Student sign-in". |
| The student credential is an exam credential; exam surfaces never render for a guardian | `docs/parent-access.md` D1, D2, D4 | A parent's session never reaches a test screen. |
| The result checker opens a card with an admission number and a PIN from a paper slip: PINs stored as digests, one refusal for every failure, counted and never locked | `results/checker.py` | The recommended student door is the same pattern. |
| The teacher outbox and `SyncReceipt` idempotency keys; the service worker is deferred for teachers | `docs/offline.md` S3, S4, S5 | The test page reuses the outbox idea and needs its own small service worker from day one. |
| `seed_demo` runs only with `DEBUG`; `load_demo` only with `DEMO_SERVER=1` and refuses if a real school exists | `schools/management/commands/` | Demo questions go only through these. **Closed by Phase 2 step 0 (#279):** a demo slug cannot be created on, or exist on, a server holding real schools. |

## Names and claims

The two modes are called **UTME-style practice** and **WASSCE-style objectives**.
Where the app says where a default came from, it says **"Defaults based on the
published UTME format"**, and does not name a body's manual or paper.

- No JAMB or WAEC logo, name in a heading, or wording that suggests the app is an
  official, approved or endorsed practice. A practice score is shown as a practice
  score and never as a result or a prediction.
- Nothing written or copied from any exam body's questions.
- The mockups follow this: the test screen's top band is Classnode's, and nothing
  on it imitates a centre's branding.

## Formats: every number is a setting

| | default | where it came from (for maintainers, not shown in the app) |
| --- | --- | --- |
| UTME-style | Use of English 60 questions (everyone), three other subjects 40 each, 180 in all, options A to D, **2 hours** on one timer | The 2026 UTME format as the exam body published it for its officials, read in October 2026. Re-read each year. |
| WASSCE-style | One subject per paper, its own timer, A to D. Mathematics: 50 questions, 90 minutes. Other subjects: 50 questions, 60 minutes, as **school defaults to check** | Mathematics from widely copied syllabus text, not confirmed against the exam body. The printed paper decides the time in a real exam. |

Defaults live in one constants module with their source and date, and are copied
into an `ExamFormat` row per school and subject that the school edits (screens 4b,
4c). Nothing in code reads a count or a duration from anywhere else.

## Data model

A new tenant app, `cbt` (created in step 2), plus the subject-teacher tables in
`gradebook` (step 1). Each "never changes" is a trigger named for its rule (operating
rule 3); each act that produces nothing when it says no writes a row (rule 8).

### Who teaches what

**Built in step 1** (#292, #293); `docs/subject-teachers.md` is the full account, and
it wins where the two differ.

`gradebook.SubjectTeacher(term, class_group, subject, teacher_membership_id)`, in
`gradebook` rather than `academics` because it names a `Subject`. **Many to many**
(decided 23 October 2026): one teacher teaches many pairs and one pair can have more
than one teacher, so it is unique on all four columns, not on the first three as this
note first drew it. Only the principal changes it; the vice principal and the
administrator read it. Every add, removal, copy and turn of the switch writes an
append-only `SubjectTeacherChange`. A teacher's banks will be the (subject, level)
pairs they hold this term, and their classes the class groups (step 3).

**It narrows the marking sheet once a term has had an assignment, and it stays
narrowed.** From a term's first `SubjectTeacher` row a teacher marks only the pairs
they hold that term, refused on the server (sheet, save, clear); the principal, the
vice principal and the administrator are never narrowed. Taking the last one away
opens nothing: only the principal's switch on `/subject-teachers/` ("Open marking to
all teachers", and back) opens or restricts it, and each turn is logged. Where a term
stands is a fold over that log (`assignments.marking_in()`). **A new term carries the
last one's assignments** (`assignments.carry_forward()`), copied by the system as the
term is made current, leaving out a teacher who has gone, a subject no longer taught
and a closed class, each logged as not copied; the principal's Home asks them to
review the copy. Until a term's first assignment nothing changes and the principal's
Home shows "Say who teaches what".

### Exam officers

**Built in step 2.** `cbt.ExamOfficerGrant(membership_id, kind, membership_name, role,
by_id, by_name, note, at)`, where kind is `named` or `ended`, append-only (trigger
`cbt_exam_officer_grants_are_append_only`): the principal names a teacher, the vice
principal or **the administrator** of this school with a `named` row, and ends it with
an `ended` row; the latest row decides (`cbt.access.officer_memberships()`). Both are
logged with who and when. A membership that is suspended or ended is no officer while
it is so. An exam officer can: print PIN slips for any class in the school (step 2),
give extra time and allow a retake (step 4), and set cross-subject UTME-style practice
(step 6). Nothing else: not release, not send to CA, not see another teacher's bank.

**An administrator named exam officer has exactly these exam officer rights, on top of
what the role has.** Being named does not open banks to them: an exam officer's
banks are "their own, as a teacher", and an administrator has none.

### The administrator

The administrator runs the school's sittings and does not touch their content
(decided 20 October 2026).

| | |
| --- | --- |
| **Can** | print PIN slips (below); open and close sittings; change a test's code; give one student extra time with a reason, logged; see the sitting log: who started, dropped off and submitted, and when |
| **Cannot** | see or edit question banks; see a test's questions before the test opens |
| **Scores** | sees CBT scores only after release, the same moment a student does |
| **Not included** | anything done with a score, such as send to CA and release, which stay with the teacher and the principal as above |

How the can-do items work:

- **Open and close a sitting.** A sitting is a test being open to a class. The test
  has its own window (`opens_at`, `closes_at`); opening or closing a sitting early by
  hand writes `SittingControl(test, class_group, kind, by, at, reason)`, append-only,
  where kind is `opened` or `closed`, and the latest row decides whether students of
  that class can start. Closing never discards answers: an attempt in progress goes
  on to its own deadline unless the close says to end it, and that is logged too.
  The test window is not rewritten, so the record of what was planned survives.
- **Change a test code.** Replaces the digest and writes `TestCodeChange(test, by,
  at)`, never the code itself. A student already inside an attempt is not signed out
  (the code is a gate to start and to resume, not to continue); a student who must
  sign in again after a power cut needs the new one.
- **The sitting log** is the log on screen 7 without the answers: events and times
  per student, `extra_time` and `replaced` included, but no score, no item, no chosen
  option. A teacher's or the principal's view is screen 7 as drawn; the
  administrator's is its Students table alone.
- **Questions before the test opens.** The administrator never sees a bank, and never
  sees the questions of a test that has not opened: not in the preview, not in a
  results page, not in a PIN slip. Draft and published-but-not-yet-open tests show
  the administrator their title, class, window, size and code state only.

### Banks and questions

| table | key columns | rules |
| --- | --- | --- |
| `QuestionBank` | subject, level | unique (subject, level). Seen by its subject's teachers at that level and the principal. |
| `Question` | bank, stem, image, image_alt, explanation, topic, option_count (4 or 5), correct_index, version, retired_at, source (`school` / `provider`), provider_slug, provider_ref, derived_from (provider, ref) | CHECK `correct_index < option_count`. A provider question refuses UPDATE (trigger); only the platform's removal deletes it. Used questions are retired, not deleted. |
| `QuestionOption` | question, position, text, image_key, image_alt | `position < option_count`. Words, a picture, or both (`an_option_has_text_or_a_picture`); a picture is always described (`an_option_picture_is_described`). "Pictures in options", under Built. |

### Tests

| table | key columns | rules |
| --- | --- | --- |
| `Test` | title, kind (`class` / `utme_style` / `wassce_style`), term, state (`draft` / `published` / `closed`), opens_at, closes_at, duration, late_window, shuffle_questions, shuffle_options, can_go_back, grid, calculator, require_pin, code_digest, created_by | The test code is stored as a digest, like a checker PIN. |
| `TestSection` | test, subject, question_count, position, selection (`random` / `topics` / `hand`), rest_from (`bank` / `topics`) | One for a class test or a WASSCE-style paper; English plus the subjects offered for UTME-style practice. How its questions are chosen ("Choosing a test's questions", step 3) is the draft's, and fixed once it leaves draft (trigger `a_set_tests_section_is_fixed`). |
| `TestPick` | section, question, version | A question ticked by hand: always on the paper. Only a question of the section's bank (trigger `a_ticked_question_is_from_its_tests_bank`); the version ticked, so an edit since is refused at the send, never copied quietly. Changes only while the test is a draft (trigger `a_set_tests_choice_is_fixed`). |
| `TestTopicCount` | section, topic, count | How many come at random from one topic; `""` is "No topic". Changes only while the test is a draft (trigger `a_set_tests_choice_is_fixed`). |
| `TestAudience` | test, class_group | Who may see and sit it. Every change after publishing writes `TestAudienceChange` (who, when, added/removed): access is the area this guards. |
| `UtmeSubjects` | test, student, three subjects | A student with none cannot start (screen 4b). **Not built in step 6** ("Left for later"): the sitting's subjects are the test's. |
| `TestItem` | test, section, position, stem, image_key, image_alt, options (each option's words), option_images (each option's picture and its description, or `[]` when none has one), correct_index, explanation, attribution, origin question and version | **Copied at publish** (rule 2): a bank edit never reaches a published test. Trigger `a_published_item_is_frozen`. A wrong key is fixed by a `KeyCorrection` row (item, old, new, by, reason), never by an edit, and only before release. |
| `ExamFormat` | kind, subject, question_count, duration, by, at | The settings above, a row only where the school kept its own numbers; the defaults and their source are `cbt/formats.py` (step 6). |

### Sitting

| table | key columns | rules |
| --- | --- | --- |
| `Attempt` | test, student_membership_id, number, started_at, deadline, submitted_at, ended_by (`student` / `clock` / `teacher`), item_order, option_orders | Times are the **server's**. `deadline = min(started_at + duration + extra, closes_at + extra)`, where `extra` is the sum of the attempt's `TimeExtension` rows. Unique (test, student, number); a second number needs a `RetakeGrant`. |
| `AttemptSession` | attempt, device_token_digest, signed_in_at, ended_at, ended_by (`student` / `replaced` / `submit` / `clock`), sync_offset | One row per computer that holds the attempt. At most one row per attempt with `ended_at` null (partial unique index). |
| `TimeExtension` | attempt (or test and student before they start), minutes, reason, granted_by, at | Append-only. Reason is required. |
| `RetakeGrant` | test, student, granted_by, reason, at | Append-only. |
| `AnswerEvent` | attempt, session, item, chosen (original option index, or none for cleared), client_seq, chosen_at (server time as the device estimated it), received_at, accepted, refusal, superseded_by | Append-only. Unique (session, client_seq) is the idempotency key. The answer for an item is the accepted event with the latest `chosen_at`. An event that loses is kept, with `superseded_by` set by a new row, never an update. |
| `AttemptEvent` | attempt, kind (`start`, `not_me`, `disconnect`, `reconnect`, `resume`, `replaced`, `submit`, `clock_submit`, `late_refused`, `extra_time`), at, said_by (`server` / `device`), detail | Append-only. The log on screen 7. |

**No score is stored** while a test is live: it is computed from answers and keys on
read, as `total_for()` does for marks. It is frozen at release.

### Release and CA

| table | key columns | rules |
| --- | --- | --- |
| `TestRelease` | test, class_group, released_by, at | **Final, like a results release.** The frozen scores never change. |
| `TestReleaseRestore` | release, restored_by, reason, at | Append-only. **Undoing a release is a restore with a reason**, by the principal only. It hides the scores from students and parents again and shows the teacher why. The frozen rows are not deleted or edited; a later release serves them again, or a key correction (before a re-release) makes new frozen rows at the next version. A restore never touches a CA mark already sent. |
| `ReleasedTestScore` | release, student_membership_id, student_name, test_title, subject_name, score, out_of, section scores | Append-only, names copied (rules 1, 2). The only thing a student or parent score page reads. |

**Answers wait for every class** (audit finding G-03). A test is one paper and may be
set for several classes, and scores are released a class at a time. A release shows
that class **its scores only** while any class has still to finish the paper: the
student's page gets the score, an empty `corrections` and `answers_held: true`. The
corrections are frozen at release as before and are handed out once
`cbt.release.classes_still_to_finish(test)` is empty. A class has finished when the
test is closed for good; or its window has closed and its sitting has not been opened
again by hand; or its sitting was closed by hand after somebody in it sat. A sitting
closed by hand before anybody sat, with the window still running, has not finished. An
attempt still running holds the answers until its own time and late window are over. It
is asked on every read and never stored, so a sitting opened again by hand (which is
also the only way a retake can start) holds the answers again for everybody. The
teacher's results page names the classes still to finish (`answers_held_for`). A test
has no setting for whether corrections are shown: once nothing holds them, they show,
as they did before.
| `CaTransfer` | test, assessment, rule (scale, rounding), existing (`keep` / `replace`), by, at | One per send. |
| `CaTransferLine` | transfer, student, test score, mark, outcome (`written`, `kept`, `not_sat`, `locked`, `changed_meanwhile`), previous value | Append-only. Four of five outcomes write nothing to the gradebook, so the line is their only record (rule 8). |

## How scores reach CA

1. The teacher picks a CA column: an `Assessment` of the test's subject and term,
   for classes the teacher teaches (screen 8a).
2. Each mark is `round_half_up(score / out_of x max_score)`, a whole number because
   `Score.value` is one.
3. A preview reads every affected `Score` and its version. Nothing is written.
4. On confirm (8b), for each student who sat, `set_score_as()` with the version from
   the preview:
   - **did not sit:** no call, line `not_sat`. No zero.
   - **has a mark, keep:** no call, line `kept`.
   - **has a mark, replace:** written with the preview's version; a mark typed since
     the preview raises `ScoreChangedMeanwhile` and the line says so. Nothing is
     overwritten that the teacher was not shown.
   - **class submitted or released:** the gradebook's own refusal, line `locked`,
     and the screen says who to ask.
5. From there the marks are ordinary marks. They reach a report card only when the
   class's sheet is submitted, checked, approved and released, and the card is frozen
   by `results`. CBT never writes a `results` table.

Sending again with "keep" writes only the new ones, so a teacher who sends before
SS 2B's sheet is sent back can send again after.

## Student sign-in

Decided: **option B**, test code plus admission number plus exam PIN. The options
considered, kept so the reasoning can be checked:

| | how | for | against |
| --- | --- | --- | --- |
| **A. Test code + admission number** | The teacher reads out a six-letter code when the sitting starts; the student types it and their admission number | Simplest. Nothing to print or remember. | Admission numbers are written on exercise books (`checker.py` says as much). Anyone in the room who hears the code can start another student's attempt, use up their one attempt, or sit as them. Only the invigilator stands in the way. |
| **B. A + exam PIN from a slip (chosen)** | As A, plus an 8-digit PIN printed once a term on a slip per student, like the checker's | Knowing a number is no longer enough. Reuses `checker.py`: digests, one refusal, counted never locked. No password, no reset flow: a lost slip is reprinted and the old PIN stops working. | A slip to print and hand out each term. A student who shares their slip shares their tests. |
| **C. Student passwords** (`parent-access.md` D4) | A password the student sets | The durable answer, and what home practice needs. | Nothing exists: no first-password flow for students, no password reset for anybody, young students have no email or phone to reset through. |
| **D. Teacher admits each seat** | The teacher signs in on each computer and picks the student | Strongest in the room. | Forty sign-ins per sitting, and a teacher's session left on a lab computer. |

- **Option A is a per-test switch, and only for tests that cannot send scores to
  CA.** Turning the exam PIN off sets `Test.require_pin = false` and
  `Test.may_send_to_ca = false` together, and a check constraint refuses the
  combination `require_pin = false` with `may_send_to_ca = true`. The send-to-CA
  service checks the flag itself, so a hand-edited request or a later code path
  cannot get round the screen. Turning the PIN back on is allowed until the first
  attempt starts; after that the test's sign-in cannot change. A released score from
  a test without a PIN can be seen by the student and the parent but never reaches a
  CA column. (Screen 4a shows the switch and says so.)
- **Option C later**, when home practice is wanted.
- The door is `/sit/` on the school's own host, like the checker, because it makes no
  account session. What it makes is a cookie scoped to `/sit/` and to one attempt; no
  other route accepts it, and it ends at submit.
- The test code is the first gate: wrong code, wrong number and wrong PIN all get one
  sentence (the checker's oracle rule). Throttled per admission number and per
  address.
- Eight digits, not the checker's twelve, because a PIN only works behind a test
  code that is live for one sitting. If that does not survive review, twelve costs
  only typing.
- "Is this you?" (5b) comes before the clock. "This is not me" ends it and logs
  `not_me`.
- A guardian session never reaches `/sit/` (D2).

**"Take a test" (`cbt.door_link`).** A school's website (every Sign in list of the Modern
Campus theme, the bar's and the phone menu's) and its staff and parent sign-in pages carry one
plain link, "Take a test", to `/sit/` on the school's own address and never a portal path.
There is no per-school CBT switch, so a school has CBT on for this link when it has a test
approved or closed in the current term (any approved or closed test while no term is current);
a school that stops setting tests loses the link when its next term becomes current. The portal's
own doors never carry it. One statement; the website's page is cached for ten minutes
(`schoolsite.views.CACHE_SECONDS`), so the link follows within that. Tests:
`cbt/tests/test_take_a_test_link.py`, at two schools.

### Exam PINs and slips

**Built in step 2.** `cbt.ExamPin(student_membership_id, term, class_group, digest,
issued_by_print, issued_by_id, issued_at, cancelled_at, cancelled_by_print)`. **The
principal, an exam officer or the administrator prints slips per class, as a PDF**,
the same way as checker slips (WeasyPrint from a template, in the request,
`cbt/pdf.py`). Printing for a class again **cancels every live PIN this term of the
students now placed in it**, wherever their old slip was printed (decided 24 October
2026), in the same transaction, and writes `PinSlipPrint(term, class_group, kind,
count, cancelled_count, without_a_number, printed_by, at)`. Reprinting for one student
(a lost slip) cancels only that student's. At most one live PIN per student per term
(partial unique index `one_live_exam_pin_per_student_per_term`). PINs are shown once,
on the PDF, and kept only as **keyed digests**: HMAC-SHA256 under
`settings.EXAM_PIN_KEY`, a server secret outside the database, over the PIN bound to
the school, the student and the term. This matches today's checker slips, which the
principal and the administrator both print.

## Offline

The test keeps going without a network; the server stays the timekeeper.

- **At start** the server writes the `Attempt` and returns the whole paper in this
  student's order, options shuffled, images included (each option's picture moves with
  its option). **No keys and no
  explanations** ever reach the device. With it come `deadline` and the server's
  `now`; the device counts down from the difference on its monotonic clock, never
  its wall clock.
- **Each choice** goes to IndexedDB first, then to the server with a `client_seq`.
  The outbox resends until acknowledged; the unique key makes a resend harmless
  (`docs/offline.md` S3, S4).
- **Every picture in the paper**, the questions' and the options', is fetched as the
  paper arrives and before the first question is drawn, into the cache the worker answers
  `/sit/pictures/` from, so a network that drops later loses no picture. It is never
  waited for: a picture that could not be kept is shown as its description, and its
  option is chosen all the same.
- **A small service worker** keeps the `/sit/` page itself, so a reload with no
  network reopens the attempt from IndexedDB. Teachers' pages deferred theirs (S5);
  this page needs one from the start, and only this page.
- **Disconnects** are logged twice: the server notes a gap in the page's 20-second
  heartbeat, and the device reports its offline spans when it is back. Each event says
  who said it.
- **At zero** the device stops taking answers and sends what it holds. The server
  accepts an answer only if it arrives by `deadline + late_window` **and** the device
  says it was saved before time. Later than that it is refused and logged
  (`late_refused`), shown to the teacher (screen 7) and never counted. The server
  closes the attempt at `deadline + late_window` whatever the device does.
- **The honest limit:** inside the window the server trusts the device's word that
  an answer was chosen in time. A student who pulls the cable gains at most the
  window. It defaults to **2 minutes, goes up to 5**, and 0 turns it off.
- **Shared computers:** the local copy is deleted once the server acknowledges the
  submit, and on "This is not me". Copy on screen 6e says so. A copy that cannot be
  sent stays until it can; the server refuses it if it is late.
- Chrome on Android and desktop Chrome are in scope; Safari gets the warning
  `docs/offline.md` OPEN-6 already decided.
- **The portal's worker (`/sw.js`, scope `/`, `docs/pwa.md`) and this one coexist.** The portal
  worker answers, keeps and fetches nothing under `/sit/`, deletes only caches named `luffy-`
  (this worker's are `sit-`), and never unregisters anything; a sign-out empties the portal's
  caches and leaves this worker's page and pictures. `tests/ui/pwa.test.js` holds it in a
  browser, with the `/sit/` outbox saving offline beside the portal worker.

## Power cuts and resuming

A school computer will switch off in the middle of a test. The student must not lose
the attempt, and must not gain time or a second copy of it.

- **Signing in again continues the same attempt.** The student goes through `/sit/`
  with the same test code, admission number and PIN, on the same computer or another.
  The server finds the open attempt, writes `resume`, and sends back the whole paper
  in the same order, the answers it holds, and the time left. The clock never
  stopped: `deadline` is unchanged, so the power cut costs the student the minutes it
  lasted. A teacher can give those back with extra time (below).
- **Only one computer holds the attempt at a time** (`AttemptSession`, one open row
  per attempt). Signing in on a second computer ends the first, writes `replaced`
  with both computers' tokens, and the first, if it comes back, is told it has been
  replaced and shows a plain screen saying so. The log says which seat and when. No
  question is asked of the student: whoever has the PIN holds the attempt.
- **Answers still on the first computer** are sent if it comes back on, in the
  ordinary way, with their `chosen_at`. The server keeps **every** answer event and
  decides which one counts: **an answer replaces another only if it was chosen
  later.** `chosen_at` is the device's estimate of server time: its sync offset taken
  at sign-in plus its own monotonic clock, never its wall clock. Both events stay in
  the log, the loser marked `superseded_by` the winner, so a teacher reading screen 7
  can see "Q12: B at 08:21 on seat 4, then C at 08:26 on seat 9 (counted)".
- **Honest limits.** Two computers' estimates can differ by the error in their
  syncs, in practice a second or two over a school's network. For two answers that
  close the later `received_at` decides, and the log says the tie was settled that
  way. A replaced computer's answers are still refused after `deadline +
  late_window`, like any other.
- **After submit** the attempt is closed: signing in again opens nothing.
- **A student who is replaced does not lose their place**; a student who is
  impersonated has their attempt held by someone else, which is why the PIN is part
  of sign-in.

## Extra time

A teacher of the test, an exam officer or the administrator can give one student extra
minutes with a reason (screen 7, per student). It is a `TimeExtension` row and an `extra_time`
event, visible in the log with who gave it and why. It moves that student's
`deadline` and, if needed, their close time; nobody else's. It can be given before the
student starts, while they are sitting (their timer grows on the next sync) or after
a power cut. A student cannot be given time after their attempt is submitted or closed
by the clock: that is a retake.

## Integrity

- Question order and option order are shuffled per student, from a seed stored on
  the attempt. Marking compares original option indexes, never letters.
- One attempt. A retake is a `RetakeGrant` for a named student with a reason.
- Start, disconnect, reconnect and submit times, by the server's clock.
- **No browser lockdown is claimed**, anywhere. Screen 4a says to supervise the room.

## Who sees what

| | banks and questions | tests | answers and scores |
| --- | --- | --- | --- |
| Teacher | Banks for subjects and levels they teach | Tests for their subjects and classes | Their classes' attempts; send to CA; release |
| Student | Never a bank | Only a test their class is in, while open, through `/sit/` | Their own score after release; their corrections once every class has finished the paper |
| Parent | Never | Never | Their own child's released scores; no questions, no answers, no class average |
| Vice principal | All banks (read) | All tests (read); approves and sends back (7 Nov 2026) | All attempts and results (read); not release, not send to CA |
| Principal | All | All | All; release and restore; sets cross-subject practice; names exam officers |
| Exam officer (a teacher, the vice principal or the administrator, named by the principal) | Their own, as a teacher | Cross-subject practice and, for extra time, PIN slips and retakes, any test in the school | No scores beyond what their role already shows |
| Administrator | **None** | Title, class, window, size and code state; never the questions before the test opens. Opens and closes sittings, changes the code | The sitting log from the start; **scores only after release**. Prints PIN slips; gives extra time |
| Invigilator (any member of staff, named for **one test** by the principal or an exam officer) | Nothing beyond their own role | The **live view of that test** alone: no other test, no question, no event history, no PIN printing, no extra time, no retake, no code | None: per student a **count** of questions answered, never which, and no score |
| Bursar, parent, student (not named) | Never | **404** on every staff CBT route and on the live view | A parent's and a student's own released scores, on `/test-scores/` |
| Platform staff | None of a school's content (as `gradebook` excludes them) | None | None; they run provider removal |

**The live view** (`/tests/live/`, "Live invigilation" below) is read by everybody who reads
the sitting log (the test's teachers, the principal, the vice principal, an exam officer
and the administrator) and by that test's named invigilators. Nothing anybody could do
before it changes: being named invigilator adds the one live view and takes nothing away.

Tenant isolation as everywhere else: every table above lives in the school's schema;
the provider tables below are the only shared ones, and they hold no school data.

## External question banks (designed, off)

A licensed provider (for example ALOC or a similar API) could be plugged in later.
**Nothing is built and nothing calls out in this feature**; screen 10 and 1b are the
design. School-written questions work without any of it.

### Shared tables (public schema)

| table | key columns |
| --- | --- |
| `QuestionProvider` | slug, name, base_url, status (`off` by default, `on`, `ended`), licence_ref, licence_ends, licence_confirmed_by (platform staff), licence_confirmed_at, storage (`live_only` / `test_copy` / `cache`), test_copy_days, copies_survive_licence, attribution_text, rate_per_minute, terms_url |
| `ProviderStatusChange` | provider, from, to, by, at, reason. Append-only. |
| `ProviderSchool` | provider, school, granted_by, at, ended_at. Which schools the licence covers. |
| `ProviderQuestionCache` | provider, external_id, normalised payload, fetched_at. Rows only while `storage = cache`. |
| `ProviderRemovalRun`, `ProviderRemovalLine` | when a licence ends: per school, how many bank rows, cached rows and test item texts were removed. Deletion is an absence; this is its record. |

### Rules

- **Only platform staff turn a provider on**, per provider, for chosen schools, and
  only with a licence reference and the "I have seen the signed licence" box, which
  stamps name and date. No route on a school's host writes any of these tables.
- **Storage follows the licence:**
  - `live_only`: nothing kept. Teachers can preview; a question cannot go in a test or
    be copied, because a test must work when the provider is down.
  - `test_copy`: nothing in banks; the text is copied into `TestItem` at publish, as
    any question is, and removed `test_copy_days` after the test closes. Scores stay.
  - `cache`: fetched once into the shared cache and shown read-only in the bank tab.
- **Read-only for schools.** "Copy to my bank" makes a school `Question` the school
  can edit, with `derived_from` kept for attribution and for removal.
- **Attribution** text shows under the question for teachers and students.
- **When a licence ends:** one platform action removes the provider's rows from every
  school, empties the cache, removes item text from closed tests, and removes or lists
  derived copies according to `copies_survive_licence`. Scores stay.
- **Outages:** five-second timeout, a rate bucket in Postgres (as
  `accounts.throttling`), and after repeated failures the provider is treated as down
  for a few minutes. Teachers see the plain message on screen 1b. A published test
  never calls a provider: its questions were fixed at publish.
- **Connector shape:** one interface, `search(subject, level, topic, page)` and
  `get(ids)`, returning the same shape as a school question (stem, 4 or 5 options,
  correct index, explanation, images, attribution). Each provider is an adapter.

### Never seeded

No migration and no production command writes a question. A test will assert that
`cbt` migrations contain no question data and that the provider table is empty after
migrating. For local development only, `seed_demo` can write a provider called
"Local sample (fake)" with ten questions we wrote, labelled as such, into the demo
schools.

## Demo data

- Demo questions are written by us, labelled as demo, and loaded only by `seed_demo`
  and `load_demo`, into `sunrise-demo` and `harbour-demo` only. The loader refuses
  any other slug.
- **The guard is Phase 2 step 0** and has its own PR: a demo slug (`sunrise-demo`,
  `harbour-demo`, `showcase-demo`, and any slug ending `-demo` or starting `demo-`)
  cannot be created unless `DEBUG` is on or `DEMO_SERVER=1`, and a production server
  refuses to start while one exists. The demo server runs with `DEBUG` off and
  `DEMO_SERVER=1`, which `deploy/init-env.sh` already refuses on a production
  `secrets.env`.

- **Crestfield** (`docs/demo-school.md`, "Showing the live screen") shows the live screen: the
  test's second class, JSS 2A, is open by hand with five students part way and `cfc.teacher` is
  named invigilator, all through the services a school uses (`cbt.demo.sit_part_way`).

## Controls owed in Phase 2

Operating rule 5: break it, watch the named test go red, restore. Every row runs with
two schools, at least two tests each, sharing ids where they can. A row marked
**(step 1)** or **(step 2)** has been run; its results are in `docs/subject-teachers.md`
or under "Built" below.

| area | claim | the break |
| --- | --- | --- |
| results | Send to CA writes only through `set_score_as()`, so a submitted or released class refuses | write `Score` directly |
| results | A student who did not sit gets no mark | write a zero |
| results | "Keep" never overwrites; "replace" never overwrites a mark typed after the preview | ignore the policy; pass `ANY_VERSION` |
| results | An answer arriving after `deadline + late_window` is not counted | drop the deadline check |
| results | A key correction re-marks every attempt, and none after release | skip the re-mark; allow it after release |
| release | No score or correction reaches a student before release | drop the release check on the student page |
| release | No right answer reaches any student while another class has still to finish the paper | set `held = False` in `student_scores()` (`cbt/tests/test_answers_wait.py`: 8 red) |
| release | A parent sees only their own child's released scores | drop the guardianship filter |
| release | A released score never changes | drop the trigger on `ReleasedTestScore` |
| release | The paper sent to a device carries no keys or explanations | add `correct_index` to the payload |
| access | A teacher sees only their own banks, tests and classes | drop the `SubjectTeacher` filter |
| access | Removing a class from a test stops its students starting it, and is logged | skip the audience check |
| access | Wrong code, wrong number, wrong PIN and someone else's PIN get one refusal, throttled | return different sentences; skip the throttle |
| access | The `/sit/` cookie opens one attempt and no other route | accept it on a staff route |
| access | Only platform staff turn a provider on; a provider question is read-only | drop the staff check; drop the trigger |
| access | A second computer's sign-in ends the first, and only one holds the attempt | drop the single-holder index; skip ending the first |
| access | Of two answers, the one chosen later counts, and both are kept | take the later-received; delete the loser |
| access | Extra time is given only by a teacher of the test, an exam officer or the administrator, with a reason, and logged | allow any teacher; allow an empty reason |
| access | The administrator cannot read or write a bank, nor read a test's questions before it opens | drop the role check on the bank routes; serve the paper to the administrator's preview |
| access | The administrator sees a score only after release, and the sitting log carries no answers | serve the results page to the administrator; add the chosen option to the log view |
| access | Opening or closing a sitting, and changing a code, are logged; a close does not discard an attempt in progress | skip the `SittingControl` row; delete answers on close |
| access | A test with the PIN off cannot send to CA, checked by the server | drop the check in the send service |
| access | Only the principal names exam officers **(step 2)**; an exam officer cannot release or send to CA (step 5) | let the administrator name one; let an exam officer release |
| access | Printing slips again cancels the old PINs; the old PIN then fails **(step 2)** | skip the cancel |
| access | Once a school has subject assignments, a teacher cannot enter marks outside theirs; before that, they can **(step 1)** | drop the narrowing; narrow with none |
| release | A restore needs a reason and the principal, and hides scores from students and parents | allow an empty reason; skip the hide |
| tenant isolation | An attempt, answer or score at one school is never readable at the other, with equal ids | drop the schema scoping in a query |
| tenant isolation | A test code at one school opens nothing at the other | look the code up across schools |
| tenant isolation | Send to CA cannot name another school's assessment | look the assessment up by id alone |

Everything else (layout, wording, the calculator, timers on screen) gets ordinary
tests.

## The staff attempt log

Built after a report from the demo school: a test approved for 24 Nov 08:00 and opened by
hand for one class the evening before, and a student of that class, with the test code,
their admission number and the PIN from their latest slip, was told "That test code,
admission number and PIN do not open a test here."

**What the door does.** That sentence is the door's one refusal for the code, the number
and the PIN (`cbt.sitting`, "The door"). The window is not one of its checks: a class
opened by hand signs in, starts, answers and submits before the plan, and
`cbt/tests/test_signin_log.py` (`HandOpenedBeforeItsPlannedStartTests`) holds that, with
the latest slip of a class added after approval. A proved door that finds the sitting
closed says so in its own words (409), and a wait in its own (429). What the sentence can
stand for is the test's code, the test being approved, the number, the PIN (live, this
test's term, this student's) and the student being placed, in the test's term, in a class
that sits it. The student is never told which, by design, so until now nobody could say
which refused a given student.

**What staff read now.** On the sitting page, per student, **Failed sign-ins**, each with
the time, the real reason and a six-character tag that says "the same computer again":

| reason | the door's check that failed |
|---|---|
| Wrong test code | no test has the code typed (written against the tests open to the student's class now) |
| Wrong exam PIN | not this student's live PIN, or cancelled, or somebody else's |
| PIN is from another term's slip | a live PIN of theirs, printed for a term other than this test's |
| Not in a class sitting this test | code and PIN right, and they are in none of its classes this term: they get a line of their own, with their class |
| Test not open to their class | proved, and neither the plan nor a hand control has it open |
| Has sat it already | proved, and an attempt is closed with no retake |
| Locked out for too many wrong tries, until HH:MM | the device or its address is waiting; nothing was checked |

It is read by exactly who reads the sitting log (`access.reads_sitting_log`), and it is in
no `/sit/` answer. **Never kept: the PIN typed, the code typed, an address.** A number
nobody here has writes nothing, so guessing numbers leaves no trace to fill the table.
Wrong tries are bounded by the throttle that already counts them; a lockout is one line
for its whole wait, and a proved door pressed again and again before the test opens is one
line in two minutes. `cbt.SignInRefusal` is append-only (migration 0005).

**What is not here.** A student who types the right code for the wrong class is told
nothing new; a wrong code is written only when a test is open to the student's class,
because no sitting was waiting on them otherwise; and the throttle's own counts are
unchanged.

## Live invigilation

Built so that whoever stands in a computer room during a test can see, on the room's own
desktop or on a phone, who is writing, who has dropped off and how long each has left,
without the full sitting log and without anything a student must not see over their
shoulder.

**The page.** `/tests/live/#<test id>` for all of a test's classes, `#<test id>/<class id>`
for one; the sitting page links to it ("Watch it live"), and a named invigilator reaches it
from **Invigilate** in the menu, which lists their tests. A summary line, then one line per
student, offline and not started first:

| status, in the page's words | when |
| --- | --- |
| Not started | placed in the class, no attempt |
| Writing, online now | an open attempt whose computer was heard from within the heartbeat gap (`sitting.GAP_SECONDS`, 60 s; a heartbeat comes every 20 s) |
| Offline since HH:MM | an open attempt whose computer has been quiet longer than that; the time is the last contact (`AttemptSession.last_seen_at`) |
| Submitted at HH:MM | the student submitted |
| Closed by the clock at HH:MM | the deadline and its late window have passed; the live view only says so, and the server closes it the next time anything touches it |
| Ended by staff at HH:MM | the sitting was closed by hand with "end every attempt" |

Beside each: **Answered N of M**, where N is the questions with a current choice (the
counted answers, `sitting.counted_answers()`'s rule, less any cleared) and M the paper's
size; **time left**, from the server's deadline with extra time, counted down on the
device each second against the school's clock (set from `now` on every answer) and
corrected on every refresh; and the flags the log already counts: **Left the page N
times**, **Computer replaced**, **Late answers refused**. The summary counts started,
writing, offline, submitted (closed by the clock and ended by staff included: their answers
are in) and not started.

**Refreshing.** Every 15 seconds while the sitting runs; **paused while the tab is hidden**
and asked again as soon as it is shown; **stopped** once nobody is writing and nobody else
can start (no open attempt, and no class open with somebody not started). If the school
cannot be reached the page keeps what it last showed and says when it tried.

**The endpoint** is `GET /api/cbt/tests/{id}/live/?class_id=`, separate from the sitting
log and light: those fields and nothing else, no events, no sign-ins, no actions. **Two
statements for the rows whatever the class**: the roster with names and admission numbers,
and each student's latest attempt with its extra minutes, last contact, answers counted and
flags worked out by the database in correlated subqueries. With the test, its classes, the
access check, the session and the counter, a request is a fixed number of statements:
`cbt.tests.test_live` pins it at 40 students and at 300. **Nothing is written** but the
counter. **Counted per account**: `CBT_LIVE_MAX_PER_ACCOUNT` (20) requests per
`CBT_LIVE_WINDOW` (60 s), five screens open under one account, in the sign-in throttle's
table (`SignInScope.CBT_LIVE`) by one upsert (`throttling.take()`); past it a 429 with
`retry_after` and `Retry-After`, and the page waits exactly that long.

**No item, option, choice or score** is in the answer, as a key or a value: the test walks
every key of the JSON against a list decided in it.

**Invigilators.** `cbt.InvigilatorGrant(test, membership_id, kind, membership_name, role,
by_id, by_name, by_role, at)`, kind `named` or `removed`, append-only (trigger
`cbt_invigilator_grants_are_append_only`); the latest row for a (test, membership) decides
(`access.invigilated_tests()`). **The principal or an exam officer** names any member of
staff of this school who can act here, on the sitting page's Invigilators section, and
removes them there; both are logged with who and when, and the section shows the history.
**A removal takes effect on the invigilator's very next request**: nothing is cached. A
suspended or ended membership invigilates nothing while it is so. Routes:
`GET /api/cbt/tests/{id}/invigilators/`, `POST` to it with `membership_id`, and
`POST .../invigilators/{membership_id}/remove/`; `GET /api/cbt/live/` lists the login's own
(404 when there are none), and is offered, as the menu link is, to a teacher, the vice
principal or a bursar, never the principal or the administrator, who reach every sitting
from the Tests page.

**What an invigilator sees** is the live view of that test, and nothing else: not another
test's, not the sitting log (no event history, no failed sign-ins), no question, no score,
no PIN printing, no extra time, no retake, no code, no opening or closing. A teacher named
invigilator keeps what their teaching already gives them and gains only the live view.

**Every staff CBT route answers 404 to a login with no CBT role here** (`cbt.gate`): a
bursar, a parent or a student, a bursar named invigilator included, is told the route is
not there before any route is asked, where before some routes answered 403 with a sentence.
The 404 is the same on every route behind the door: `{"code": "not_cbt_staff", "detail": "Tests
are run by teachers, the principal and the vice principal."}`, so the CBT pages say "This
page is not yours" and not "This is not a school's address", which a bare 404 means to
them. The principal, the vice principal, a teacher and the administrator are asked by each route
as before. The two kinds of route outside the gate ask their own question: the live view
and the invigilator routes, and a family's released scores (`GET /api/cbt/scores/`, which
answers anybody with their own children here, so staff an empty list).

### Controls

`cbt/tests/test_live.py`, on two schools whose first test, class and student share ids:

- each status, the answered count (a change of mind is one question, a cleared answer
  none), the deadline with extra time, the flags, the order and the summary; closed by the
  clock without a write; one class at a time, and a class that does not sit it is 404;
- the refresh stops once nobody is writing and nobody else can start;
- **no key of the answer** names an item, an option, a choice, a score, a mark, an event or
  a key, and no stem or option text is in it, read as the administrator;
- **40 and 300 students cost the same**, pinned, with the counted answers read in one
  statement, as the principal, a teacher of the test and an invigilator;
- the counter: past the limit a 429 with the wait, another account not held up, a new
  window open again;
- everybody who reads the log reads the live view and the log as before; a bursar, a
  parent, a student and a teacher who teaches none of it get 404, and the same id at a
  school with no such test is 404;
- naming and removing by the principal and an exam officer, logged, refused to a teacher,
  the vice principal and the administrator (403) and a bursar or parent (404), refused for
  a student or another school's staff; the rows cannot be edited or deleted;
- an invigilator sees that test's live view, gets 404 on another test, on **every other
  route under `/api/cbt/`** (each one enumerated from the URL configuration), and at the
  other school, sees the test in their list and Invigilate in their menu, and loses all of
  it on the next request once removed; a teacher named gains the view and nothing they
  lacked; a suspended one sees nothing.

`tests/js/tests_live.test.js` holds the page: the words, the countdown against the school's
clock, pausing while hidden, stopping, and waiting on a 429. `tests/test_budget.py` holds
its weight, and `tests/test_menu.py` that Invigilate is linked exactly where `/api/cbt/live/`
answers.

## Left for later

- Student passwords, and practice at home (option C).
- Letting a student see their attempt on a second screen to compare seats.
- A live sitting screen for the invigilator: who is in, who dropped, reset a seat.
- Theory and essay questions, more than one correct answer, part marks.
- Audio for listening questions. A maths editor: maths is typed (`docs/maths.md`).
- Importing a school's own questions from Word or a spreadsheet.
- A NECO-style mode: one more `ExamFormat`, same engine as WASSCE-style objectives.
- Each student choosing their own UTME subjects (`UtmeSubjects`, screen 4b). As built in
  step 6, a UTME-style sitting's subjects are set on the test, and every student of its
  classes sits all of them.
- Choosing a UTME-style sitting's questions by hand or by topic for each subject. As
  built, the choose page works on the first subject; the others are drawn at random from
  their banks.
- A to E questions in the exam modes. As built, both exam modes draw A to D questions
  only.
- Difficulty and discrimination statistics across terms.
- The live provider connector.
- Proctoring or lockdown: not planned, and never claimed.

## Open questions

None. The administrator's CBT access was decided on 20 October 2026 (see "The
administrator").

## Settled in interpretation, to check

- "Restore control" for a release is read as a principal-only **restore action with a
  reason** (`TestReleaseRestore`), not as the build's break-and-restore test
  procedure. Say if it meant something else.
- An exam officer is a permission held by a teacher, the vice principal or the
  administrator, not a new role, so a membership keeps one role per school. Built so
  in step 2.
- Retakes: the test's teacher or an exam officer, with a reason, as extra time. The
  administrator gives extra time but is not listed for retakes unless named an exam
  officer.
- "Open and close sittings" is read as opening or closing a test to a class by hand,
  inside or beyond its planned window, logged, and never discarding an attempt in
  progress. Say if it meant something narrower.
- "Cannot see a test's questions before the test opens" is read literally: after a
  test has opened the administrator may see its questions, read-only, as published.
  If it meant never, that is one more route to close.

## Notes on the mockups

- They link the real `static/web/design.css`; `cbt.css` uses its tokens and the
  dashboard's scale and declares no colour.
- The sign-in door reuses the staff sign-in's One Blue fading into the grey: no new
  gradient.
- The test screen's top band is solid One Blue, and nothing on it imitates a centre's
  branding. The flagged mark on the number grid
  is a small amber corner, always beside the legend and in the cell's label.
  **As built (step 4)** the screen follows the design approved with the step 4 request
  instead: a white top bar with the school's crest, the test and the school's name, a
  navy countdown and the student; the flag a gold dot on the tile's corner; and the
  school's own brand colour where the mockups have One Blue. Nothing on it imitates an
  exam centre's branding, which is the rule this note was keeping. The mockups are left
  as they were drawn.
- Screen 7 is a teacher's view. The administrator's is its Students table without
  scores or answers, until release. The mockups do not draw it separately.
- Every question shown was written for the mockups. Names and numbers are invented.
- Built at 375 and 1280 px; the test screen moves Previous, Flag and Next to a bar at
  the foot of a phone.

## Built

### Step 0, demo slug guard (#279)

A demo slug cannot be created unless `DEBUG` is on or `DEMO_SERVER=1`, and a production
server refuses to start while one exists. `docs/demo-server.md`.

### Step 1, subject-teacher assignment (#292, #293)

`docs/subject-teachers.md`, with its controls. Summarised under "Who teaches what" above.

### Step 2, exam officers, exam PINs and slips

Nothing from step 3 onward: no bank, question, test, `/sit/` door, throttle or sitting.
No question bank connector and no question is seeded; `cbt` has no question table, and
its migration writes no rows (a test says so).

**Where it lives.** A new tenant app, `cbt`:

| | |
| --- | --- |
| `cbt/models.py` | `ExamOfficerGrant`, `PinSlipPrint`, `ExamPin` |
| `cbt/migrations/0001_exam_officers_exam_pins_and_every_slip_print_are_kept.py` | the tables, and three triggers: `cbt_exam_officer_grants_are_append_only`, `cbt_slip_prints_are_append_only`, `cbt_an_exam_pin_is_only_ever_cancelled` |
| `cbt/access.py` | every role set and question: `can_print()`, `can_name()`, `is_exam_officer()`, `can_read_banks()`, `menu_keys()` |
| `cbt/officers.py` | `name_as()`, `end_as()` |
| `cbt/pins.py` | `print_class_as()`, `print_student_as()`, `check()`, `digest()` |
| `cbt/pdf.py`, `cbt/templates/cbt/exam_slips.html` | the slips, by WeasyPrint, as the checker's are |
| `cbt/api.py` | `/api/cbt/`: `GET slips/`, `GET slips/classes/{id}/`, `POST slips/classes/{id}/print/`, `POST slips/classes/{id}/students/{id}/print/`, `POST officers/`, `POST officers/{id}/end/` |
| `cbt/views.py`, `static/exam-slips/` | the `/exam-slips/` page |

**Who does what, on the server.** Every route asks who is asking before it looks
anything up, and the services ask again.

| | print slips | name or end exam officers | see the page |
| --- | --- | --- | --- |
| Principal | any class | yes | yes |
| Administrator | any class | no | yes; sees who the officers are |
| Exam officer (teacher, vice principal or administrator, named) | any class | no | yes |
| Vice principal, teacher, not named | no, whatever subjects and classes they are assigned | no | no (403) |
| Bursar, parent, student | no | no | no (403) |

A teacher's subject-teacher assignments give no slip rights: printing slips is not a
teacher's job in this note, and an exam officer prints for any class (decided 24
October 2026). Step 3 is where the assignments start to decide what a teacher sees
(`assignments.pairs_of()`).

**The administrator and banks.** `access.can_read_banks()` holds the rule step 3 will
ask: never a login holding the administrator role, named exam officer or not. Step 2
serves no bank, question or test to anybody, and a test asserts both, and that no route
the administrator can open says anything about a question, a bank or an answer.

**Exam officers.** The principal names a teacher, the vice principal or the
administrator of this school (a membership with access, looked up in this school's
memberships only, row-locked so two taps cannot both name), with an optional note, and
ends it the same way. Naming somebody already named, or ending somebody not named, is
refused with a sentence. The latest `ExamOfficerGrant` row decides; a membership that
is suspended or ended is no officer while it is so. The page lists the officers, and
the principal gets the form and an End button that asks twice.

**Printing.** Per class, for the current term: every student placed in the class this
term who can act here gets a slip with a new eight-digit PIN, and every live PIN this
term of those students is cancelled, wherever it was printed, in the same transaction
(the class row is locked first). A student with no admission number gets no PIN and is
named at the end of the PDF. A lost slip is one student's, and cancels only theirs.
Each press writes one `PinSlipPrint`: class, term, kind, how many slips, how many PINs
it cancelled, how many students had no number, who and when; each cancelled PIN names
it. The page asks twice before printing, saying how many slips already given out will
stop working. A slip prints the school's host and `/sit/`.

**Storage.** A PIN is kept only as `digest()`: HMAC-SHA256 under
`settings.EXAM_PIN_KEY` over the PIN bound to the school, the student and the term.
`EXAM_PIN_KEY` comes from the server's environment (`deploy/env/secrets.env.example`
makes one); a server whose `secrets.env` predates it derives one from `SECRET_KEY`.
Neither is in the database. Changing it stops every printed slip from working, and the
remedy is printing again. The PDF is rendered in the request, inside the transaction
that mints its PINs (a render that fails mints and cancels nothing), sent with
`Cache-Control: no-store, private` and `Pragma: no-cache`, and written nowhere. The page
hands it to the browser to save and keeps no copy.

**The check, for step 4.** `pins.check(school, term, admission_number, pin)` answers
with the student or `None`, for every failure alike (unknown number, wrong PIN,
cancelled PIN, another student's, another term's, another school's, a student who has
left), and writes nothing, so step 4 can wrap it in its throttle and one sentence. It
reads only the schema the connection is on and refuses to answer for any other school.
No route calls it yet.

**The menu.** "Exam slips" sits under Office for the principal and the administrator,
by role, and for an exam officer by permission (`menu_for(also=...)`,
`cbt.access.menu_keys()`). That costs a teacher or a vice principal one statement per
page (two with its search path, `tests/test_budget.py`); nobody else is asked. Students
and parents have no staff menu and never see it.

**The page.** Phone first, on the design system's tokens, reusing `setup/setup.css`,
with a few wrapping rows in `exam-slips.css`. Checked in a real browser at 360, 768 and
1280 px, at 320 px, with text at 200%, and for keyboard focus clear of the bars
(`tests/ui/screens.test.js`); every frame is under the 150 KB budget
(`tests/test_budget.py`).

**Tests.** `cbt/tests/test_exam_slips.py` (two schools on their own hosts, whose first
class, term and child share ids and whose first children share an admission number),
`tests/js/exam_slips.test.js`, the officer cases in `tests/test_menu.py`, and the page in
`tests/test_pages.py`, `tests/test_budget.py` and `tests/ui/screens.test.js`.

#### Controls

Broken, seen red, restored (`docs/operating-rules.md` rule 5). Each break was applied
in a separate worktree and run over the whole of `cbt` (43 tests), and over
`tests/test_menu.py` as well where the menu is involved (74). Each was restored with
`git checkout` and the tree checked clean. Counts are Django's, subtests included.

| the claim | the break | what failed |
| --- | --- | --- |
| Only the principal, the administrator and an exam officer print | `can_print()` lets every teacher and vice principal through | 11: everybody else refused (7 subtests), the assigned teacher, the officer whose naming ended, the officer at the other school, and the menu for a teacher (four "exam-slips opens for this login and the menu hides it") |
| Every route asks who is asking | the `can_print()` check removed from every route | 7: `test_nobody_else_reads_or_prints...` (the overview and the class list answered 200), the ended officer, the suspended officer. The print routes still refused, because the service asks again (next row) |
| (both layers) | also skip `_require_printing_authority()` in `pins` | 9: the same, plus the prints themselves, the assigned teacher and the other school's officer |
| Only the principal names and ends exam officers | add the administrator to `NAMING_ROLES` | 3: the administrator's naming and ending (`200 != 403`), the log grew (`2 != 1`), and `may_name` shown to the office |
| Only this school's staff can be named | look the membership up by id alone | **green, 0.** The schema check (`membership.school.schema_name`) refused. Rerun with both dropped (below) |
| (both) | also drop the schema check | 4: the other school's teacher and administrator were named (`200 != 422`), `test_a_principal_cannot_name_the_other_schools_staff_even_by_id` |
| Only a teacher, the vice principal or the administrator can be named | drop the role check | 4: the bursar, a student and the principal were named |
| The officer log cannot be edited or deleted | never create `cbt_exam_officer_grants_are_append_only` | 1: `test_the_record_cannot_be_edited_or_deleted` |
| The print log cannot be edited or deleted | never create `cbt_slip_prints_are_append_only` | 1: `test_the_print_log_cannot_be_edited_or_deleted` |
| A PIN is only ever cancelled, once, never deleted or rewritten | never create `cbt_an_exam_pin_is_only_ever_cancelled` | 1: `test_a_pin_is_only_ever_cancelled_once_and_never_deleted_or_rewritten` |
| Printing again cancels the old PINs | skip the cancel | 3 errors: the class reprint, the lost slip and the moved student, each refused by `one_live_exam_pin_per_student_per_term` |
| (and the old PIN then fails) | skip the cancel and widen that index so it no longer holds | 4: the old PIN opened (`82 is not None`) in the reprint, the lost slip and the moved student, and `test_at_most_one_live_pin_per_student_per_term` |
| A lost slip cancels only that student's; a reprint reaches a student who moved in | cancel the class's PINs instead of the students' | 2: the lost slip stopped the rest of the class (`None != 81`), and the moved student's old PIN was left live (the index refused the new one) |
| A PIN is kept only as a keyed digest | a plain unkeyed SHA-256 of the PIN | 5: the digest equalled `sha256(pin)` (three subtests), the digest is not bound to school, student and term (`1 != 4`), and another server's key still opened a PIN |
| The digest is bound to the school | drop the school from the HMAC message | 1: `test_the_digest_is_bound_to_the_school_the_student_and_the_term` (`3 != 4`) |
| One school's PIN opens nothing at the other | `check()` without its schema guard | **green, 0.** The school filter on the admission number held. Rerun with more dropped (below) |
| (two layers) | also drop the school filter | **green, 0.** The school bound into the digest held: the other school's PIN does not match a digest made for this school |
| (all three) | also drop the school from the digest | 2: Grace's student opened at St Mary's while the connection was on Grace (`Chidi Eze ... is not None`), and the binding test |
| A render that fails mints and cancels nothing | render outside the transaction | 1: `test_a_render_that_fails_mints_and_cancels_nothing` (a second print row was kept, `2 != 1`) |
| The PDF is not cached | drop `Cache-Control: no-store` | 1 error: `test_the_pdf_is_sent_once_and_stored_nowhere` (`KeyError: 'cache-control'`) |
| The administrator never reads banks, named exam officer or not | let the administrator into `BANK_ROLES` and drop the exclusion | 1: `test_the_administrator_never_reads_banks_even_as_an_exam_officer` |
| An officer at one school is nothing at the other | read the officer's memberships at every school, and drop the same-school check | **green, 0.** The grants live in each school's own schema, so the other school has no grant naming them. Rerun reading every school's grants (below) |
| (and the grants) | also read the grants from every school's schema | 1: `test_an_officer_at_one_school_is_nothing_at_the_other` (`200 != 403`) |
| The menu shows Exam slips only to who can open it | `menu_keys()` offers it to every teacher and vice principal | 7: "the menu links exam-slips, and it refuses this login", for the teacher, the vice principal, the two-schools teacher and the officer whose naming ended |
| A suspended officer prints nothing | count officer memberships without `with_access()` | 1: `test_an_exam_officer_whose_teaching_place_is_suspended_cannot_print` |
| An ended officer prints nothing | count any grant, named or ended | 2: the ended officer still printed (`200 != 403`), and kept the menu link |

The three green runs are layered guards, each rerun with the next layer broken until it
went red. The module passes again after every restore (43 tests, and 74 with the menu).

### Step 3, question banks and tests

Nothing from step 4 onward: no `/sit/` door, test code, sitting, attempt, answer, score,
throttle or service worker. No student is sent anything. `paper.for_device()` exists, so
the paper step 4 sends is the one a reviewer previews today.

**Where it lives.**

| | |
| --- | --- |
| `cbt/models.py` | `QuestionBank`, `Question`, `QuestionOption`, `Test`, `TestSection`, `TestAudience`, `TestAudienceChange`, `TestStateChange`, `TestItem` |
| `cbt/migrations/0002_question_banks_and_tests_and_a_set_test_keeps_its_paper.py` | the tables, their constraints, and five triggers: `cbt_a_set_test_keeps_its_paper`, `cbt_a_published_item_is_frozen`, `cbt_a_set_tests_section_is_fixed`, `cbt_test_state_changes_are_append_only`, `cbt_test_audience_changes_are_append_only`, and `cbt_a_provider_question_is_read_only` (no provider exists) |
| `cbt/access.py` | `reach()`: what one login reaches in banks and tests for a term; `TEST_ROLES`, `WRITING_ROLES`, `APPROVING_ROLES` |
| `cbt/banks.py` | `add_as()`, `edit_as()` (a new version, refused over somebody else's newer one), `retire_as()`, `delete_as()` (only a question no test used) |
| `cbt/setting.py` | `create_as()`, `update_as()`, `submit_as()` (draws and copies the paper), `withdraw_as()`, `send_back_as()`, `approve_as()`, `change_classes_as()`, `delete_as()` (a draft never sent) |
| `cbt/choosing.py` | how a draft's questions are chosen: `choice_as()`, `choose_as()`, `bank_page_as()` (the bank to tick from, a page at a time), `paper_for()` (resolves the choice inside `submit_as()`), `problem()` (the one sentence a send is refused with) |
| `cbt/migrations/0008_a_draft_keeps_how_its_questions_are_chosen.py` | `TestSection.selection` and `rest_from`, `TestPick`, `TestTopicCount`, and the triggers `cbt_a_set_tests_choice_is_fixed` and `cbt_a_ticked_question_is_from_its_tests_bank` (with `cbt_a_ticked_question_keeps_its_tests_bank` on the section) |
| `cbt/paper.py` | `for_device()`: the paper in one student's order, with no key |
| `cbt/bank_api.py` | `/api/cbt/`: `banks/`, `banks/{subject}/{level}/`, `.../questions/`, `.../pictures/`, `pictures/{key}/{variant}`, `questions/{id}/` (read, edit), `.../retire/`, `.../delete/`, `tests/` (list, create), `tests/{id}/` (read, edit), `.../submit/`, `.../withdraw/`, `.../send-back/`, `.../approve/`, `.../classes/`, `.../delete/`, `.../preview/`, `.../choice/` (read, save), `.../choice/questions/` (`?text=`, `?topic=`, `?page=`) |
| `cbt/views.py`, `static/tests/` | the `/tests/` page: the tests list, the banks, a bank, the question form, Set a test, a test with its paper and its chain, and "Try it as a student" |
| `cbt/views.py`, `static/test-choose/` | `/tests/choose/#<test id>`, "Choose the questions": its own page beside the Tests page, as the sitting and the results are, so the Tests page stays within its budget; linked from a draft's own page |
| `files/kinds.py` | `Kind.QUESTION_IMAGE`: private, at most 5 MB in, a WebP 960 px wide at most out, never on `/files/` |
| `schools/crestfield/__init__.py` | `_cbt()`: the thirty questions of `questions.py` in three JSS 2 banks, and one approved test |

**Banks.** One per subject and class level (`ClassGroup.level`, which the arms of a year
share), made the first time a question is written into it. A teacher's banks are the
subjects they teach this term (`gradebook.SubjectTeacher`) at those classes' levels; a
teacher with no assignment this term has none, whatever the marking switch says (it
opens marking, not banks). The level is named from its classes ("JSS 2A" and "JSS 2B"
make "JSS 2").

**Questions.** Plain text: trimmed, control characters other than a line break taken
out, never parsed as markup, escaped wherever drawn; maths and chemistry are typed between
`\( \)` or `\[ \]` and drawn on every page that shows the question (`docs/maths.md`).
Four or five options, each different, one correct (a constraint), 1 to 10
marks, an optional topic, explanation and picture, and a description of the picture
whenever there is one. Saving makes a new version; a save over a version somebody else
saved since is refused with their name. A used question is retired, not deleted (its
test items protect it), and a retired one is never drawn.

**Pictures.** Through the upload service (`files.service.accept()`), as kind
`question_image`, with no slot, so a replaced picture is never retired while a test's
copy still names it. Sent only by `pictures/`, to a login that reads a bank or a test
whose questions name it (or, before it is saved with a question, its uploader), with
`Cache-Control: private, no-store`; the generic `/files/` route sends it to nobody. An
option's picture is the same kind, through the same route, under the same rules
("Pictures in options", under Built).

**Tests.** A teacher sets one from one bank for classes at its level that they teach
the subject to; the principal for any. It says how many questions, when it opens and
closes, the minutes each student has (no longer than it is open), the late window (0, 2
or 5 minutes), whether questions and options are shuffled per student, going back, the
grid, the calculator, and the exam PIN. The PIN off sets `may_send_to_ca` off too, and a
constraint refuses the other combination. **No CA column is named on the test**: this
note picks the column when scores are sent (step 5, "How scores reach CA"), so step 3
stores only that flag, and no score at all.

**Choosing a test's questions.** A draft's own page says how its questions are chosen,
and why it cannot be sent as it is if it cannot, and its "Choose the questions" button
opens `/tests/choose/#<test id>`, which offers three ways to fill the paper. The choice is kept on the draft and nothing is drawn until
it is sent for approval.

1. **At random from the whole bank** (the default, and the only way before this): the
   number of questions, drawn afresh at each send from the bank's questions in use.
2. **By topic:** the bank's topics are listed with how many questions each has in use,
   the questions with no topic counting as one topic, "No topic". The teacher says how
   many from each, and the counts must add up to the test's number of questions. Each
   topic's are drawn at random at the send.
3. **By hand:** the teacher ticks questions from the bank, a page of 20 at a time,
   searched by text and filtered by topic, and sees the running count. Ticked questions
   are always on the paper. The rest are filled at random from the whole bank or, if the
   teacher chooses, from topics they count, and then the ticked and the counted add up to
   the number of questions. A ticked question is never drawn twice.

By topic or by hand, the paper is shuffled once at the send, so the ticked questions are
not all at the start (shuffling per student is the test's own setting, as before).

The choice is resolved only in `submit_as()`, inside its transaction and under its lock on
the test, with the ticked questions locked too (`choosing.paper_for()`). **Nothing is
swapped quietly:** if a ticked question has been retired or edited since it was ticked, a
topic no longer has enough questions in use, or the counts no longer add up (the test's
number of questions was changed), the send is refused with one sentence naming the
problem, nothing is copied, and the test stays a draft. The draft's page shows the same
sentence before the teacher sends, and the choose screen marks the ticked question with
"Untick" and, for an edited one, "Keep the new version". A question a draft has ticked is
retired, not deleted, as a used one is. Moving a draft to another bank (Change) clears its
choice back to the whole bank at random, and the form says so first.

Sending back and withdrawing return the test to draft and keep the teacher's choice, so
they adjust it and send again; once it has left draft, the database refuses any change to
it (`a_set_tests_choice_is_fixed`). Only who writes the test sees or makes the choice: its
teacher (a teacher of its subject to one of its classes) and the principal. The vice
principal, who reads the paper once it is sent, is answered 404 by the choice routes and
is sent no choice on the test's page; the administrator is refused 403 before anything is
read, named exam officer or not, and never sees a question. Every question a choice names
is looked up in the test's own bank on the school's own connection, and the database
refuses a ticked question from any other bank (`a_ticked_question_is_from_its_tests_bank`),
so a choice never names another bank's question or another school's.

**The chain.** `draft`, then **sent for approval** (`submitted`): its questions are drawn
from the bank's questions in use as the teacher chose (above) and copied into `TestItem`, so the principal
approves exactly the paper they review. **Approved** (`published`) only by the
principal, and only before it opens. Sent back by the principal with a reason, or
withdrawn by its teacher, it is a draft again and its copy is discarded, its choice kept; the next send
draws afresh. Each move is a `TestStateChange` row; after a test leaves draft each change
of its classes is a `TestAudienceChange`. The database refuses any other move, any edit
to what a set test is, any change to its section, and any edit to its copy.

**Who does what, on the server.** Every route asks who is asking before it reads a row.

| | banks and questions | tests | approve |
| --- | --- | --- | --- |
| Principal | reads and writes all | sets any; reads all, with their questions | yes |
| Vice principal | reads all | reads all, with their questions and the preview | no |
| Teacher | reads and writes their subjects at their levels, this term | sets and reads their subjects for their classes | no |
| Teacher with no assignment this term | none (an empty list that says why) | none | no |
| Administrator, named exam officer or not | **none: 403 on every bank, question and picture route** | the list: title, subject, classes, window, size, state, code set or not; **403 on a test's own page and its preview** | no |
| Exam officer | as their role (steps 4 and 6 add their rights) | as their role | no |
| Bursar, parent, student | none (403) | none (403) | no |

**Answers.** `correct_index` and `explanation` are in a bank's and a test's own page,
for staff who read them, and nowhere else. The preview is `paper.for_device()`, which
reads only `paper.SENT` (no key, no explanation, no topic) and keeps each option's
original index, so marking will follow the option, not the letter. One seed gives one
order.

**Where this differs from the request that built it** (said in the PR): approving is
the principal's alone, because this note gives the vice principal "All tests (read)";
the vice principal reviews every test and its paper. There is no CA mapping on a test,
because this note maps a score into CA when it is sent (step 5). Crestfield's thirty
questions are in three banks, not one, because a bank is one subject at one level.

**Left for step 4 and later.** The test code (`code_digest` is empty, and the list says
so), sittings opened and closed by hand, the door, attempts and answers, extra time and
retakes, the throttle; marking, key corrections, send to CA and release (step 5); the
exam modes (step 6). Also left: the administrator seeing a test's questions after it has
opened (allowed by "Settled in interpretation", served to nobody yet).

**Tests.** `cbt/tests/test_banks_and_tests.py` (two schools on their own hosts whose
first subject, class, term, bank, question and test share ids), `cbt/tests/test_choosing_questions.py`
(the three ways, on the same two schools), `tests/js/tests_page.test.js`, `tests/js/tests_choose.test.js`,
the Crestfield build in `schools/tests/test_crestfield.py`, the page in
`tests/test_pages.py`, `tests/test_budget.py` and `tests/test_menu.py`.

#### Controls

Broken, seen red, restored (`docs/operating-rules.md` rule 5). Each break was applied to
a clean committed tree, run over the whole of `cbt/tests/test_banks_and_tests.py` (45
tests), restored with `git checkout`, and the tree checked clean before the next. Counts
are Django's, subtests included. Every one went red; none was layered.

| the claim | the break | what failed |
| --- | --- | --- |
| The administrator never reads a bank or a question, named exam officer or not | let the administrator role into `can_read_banks()` and `reach()` | 23: every bank, question, picture and test route answered the administrator, before and after being named (21 subtests), and the list stopped being summaries only |
| A teacher reaches only their own subjects and levels | a teacher's reach reads every bank | 7: another subject and another level opened, a teacher with no subject got banks, a test for a class not theirs was set, the principal-elsewhere case, and a picture reached a teacher of nothing |
| Only the principal approves | add the vice principal to `APPROVING_ROLES` | 1: `test_the_vice_principal_reads_every_bank_and_test_and_writes_nothing` |
| The paper sent to a device carries no key | add `correct_index` to `paper.SENT` and the payload | 2: the preview's keys, and `for_device()` itself |
| A copied question cannot be edited | never create `cbt_a_published_item_is_frozen` | 1: `test_the_database_refuses_an_edit_to_a_copied_question` |
| A test keeps its own copy, not the bank's | a test's page reads the stem from the bank question | 1: `test_editing_retiring_and_re_answering_the_bank_changes_nothing_in_the_test` |
| A role at one school is nothing at another (isolation) | `_roles()` reads the login's roles at every school | 1: `test_a_principal_elsewhere_is_only_what_they_are_here` |
| The reach is read only on the school's own connection (isolation) | drop the schema check in `_here()` | 1: `test_the_reach_is_read_only_on_the_schools_own_connection` |
| A picture goes only to who reads it, at its own school (isolation, access) | `_reads_picture()` answers yes | 1: `test_a_picture_is_sent_only_at_its_own_school_and_to_who_reads_it` (another teacher and Grace's staff got it) |
| A change of classes after draft is logged | `change_classes_as()` writes no log | 1: `test_changing_a_published_tests_classes_is_logged` |
| The state log cannot be edited | never create `cbt_test_state_changes_are_append_only` | 1: `test_the_chain_and_its_record` |
| A send-back needs a reason | the reason is optional | 1: `test_a_draft_cannot_be_edited_once_sent_and_a_send_back_draws_again` |
| Bursars, parents and students get nothing | add them to `TEST_ROLES` | 4: `tests/` answered the bursar, the parent and the student |
| A teacher sets tests only for classes they teach | `teaches()` answers yes for any teacher with a pair | 2: a class not theirs was set, and a class not theirs was added to a published test |

Choosing a test's questions had its own controls, done the same way, each run over
`cbt/tests/test_choosing_questions.py` (and, for the administrator, the administrator's
tests in `cbt/tests/test_banks_and_tests.py`). Every one went red; none was layered.

| the claim | the break | what failed |
| --- | --- | --- |
| Only who writes the test chooses (access) | `choice_as()` and `choose_as()` find the test without `write=True` | 1: `test_the_vice_principal_and_another_teacher_do_not` |
| The administrator is refused before anything is read, named exam officer or not (access) | drop `_test_reader()` from the three choice routes | 18, among them `test_nor_once_named_exam_officer` and `test_the_administrator_never_sees_a_question_named_exam_officer_or_not` |
| The vice principal is sent no choice on a test's page (access) | send `choice` to whoever reads the test | 1: `test_the_vice_principal_and_another_teacher_do_not` |
| A choice names only this test's bank's questions, in the service (isolation) | look up ticked questions without the bank | 1 error: `test_a_choice_names_only_this_tests_banks_questions` (the trigger below still refused) |
| A ticked question is from its test's bank, in the database (isolation) | never create `cbt_a_ticked_question_is_from_its_tests_bank` | 1: `test_a_choice_names_only_this_tests_banks_questions` |
| A sent test's choice is fixed | never create `cbt_a_set_tests_choice_is_fixed` | 1: `test_a_send_back_and_a_withdrawal_keep_the_choice_and_a_sent_one_is_fixed` |
| A ticked question edited since is refused, not copied | skip the version check in `problem()` | 1: `test_a_ticked_question_edited_since_is_named_until_it_is_ticked_again` |
| A ticked question retired since is refused, not swapped | skip the retired check in `problem()` | 1: `test_a_ticked_question_retired_since_is_named_and_nothing_is_copied` |
| A topic without enough questions is refused, not filled from elsewhere | skip the topic count check in `problem()` | 2: the topic refusal, and the mix of ticked and topics |
| Withdrawing keeps the choice | `withdraw_as()` deletes the ticked questions | 3 (subtests counted): `test_a_send_back_and_a_withdrawal_keep_the_choice_and_a_sent_one_is_fixed` and `test_every_ticked_question_is_on_the_paper_and_the_rest_come_from_the_bank` |

### Step 4, students sit the test

Nothing from step 5 onward: no score is computed for anybody, nothing is marked, sent to
CA or released, and no screen shows a score. The answers are kept so step 5 can mark
them.

**Where it lives.**

| | |
| --- | --- |
| `cbt/models.py` | `TestCodeChange`, `SittingControl`, `Attempt`, `AttemptSession`, `TimeExtension`, `RetakeGrant`, `AnswerEvent`, `AttemptEvent` |
| `cbt/migrations/0003_a_sitting_keeps_every_answer_and_an_attempt_closes_once.py` | the tables, their constraints (`one_computer_holds_an_attempt`, `one_answer_event_per_device_sequence`, `one_attempt_per_student_per_number`, `extra_time_says_why`, ...), and the triggers: `cbt_answer_events_are_append_only`, `cbt_attempt_events_are_append_only`, `cbt_time_extensions_are_append_only`, `cbt_retake_grants_are_append_only`, `cbt_sitting_controls_are_append_only`, `cbt_test_code_changes_are_append_only`, `cbt_an_attempt_is_closed_once`, `cbt_a_session_is_ended_once` |
| `accounts/migrations/0019_exam_door_throttle_scopes.py` | `SignInScope.SIT_NUMBER` and `SIT_ADDRESS`, the door's own throttle buckets (`settings.SIT_MAX_FAILURES_*`: 10 per admission number, 100 per address, a quarter hour) |
| `cbt/access.py` | `teaches_test()`, `runs_sitting()`, `gives_extra_time()`, `grants_retake()`, `reads_sitting_log()`; `APPROVING_ROLES` now holds the vice principal |
| `cbt/sitting.py` | the student's side: `door()`, `not_me()`, `start()`, `sync()`, `submit()`, `settle()`, `counted_answers()`, `deadline_of()` |
| `cbt/sittings.py` | the staff's side: `set_code_as()`, `control_as()`, `extend_as()`, `retake_as()`, `sitting_log_as()` |
| `cbt/sit_views.py`, `cbt/templates/cbt/sit_page.html` | `/sit/` on the school's own host: the page, `/sit/sw.js`, `/sit/api/door/`, `not-me/`, `start/`, `attempt/`, `sync/`, `submit/`, and `/sit/pictures/` |
| `cbt/sit_worker.js` | the exam page's own service worker, scope `/sit/` |
| `cbt/sitting_api.py` | `/api/cbt/tests/{id}/sitting/`, `.../code/`, `.../classes/{id}/open/` and `close/`, `.../students/{id}/extra-time/` and `retake/` |
| `static/sit/` | the door, "Is this you?", the exam screen, the calculator, the finished screen (`states.js`, `app.js`), the outbox (`outbox.js`, IndexedDB), the clock (`clock.js`) |
| `static/tests/` | the Sitting view on the Tests page, `#sitting/<id>` |

**The door.** `/sit/` takes the test code, the admission number and the exam PIN
(`pins.check()`), behind the throttle. A wrong code, another school's code, a test not
approved, an unknown number, a wrong PIN, somebody else's PIN, a cancelled PIN and a
student not in the test's classes all get one sentence, and each is counted per number
(as typed) and per address; while a wait lasts the right answer is refused too. Once the
three are proved, and only then, the door may say that the sitting is not open to their
class now, or that they have sat it already. A proved door shows "Is this you?" (name,
class, admission number) and the clock has not started; "This is not me" writes
`not_me` and starts nothing. A guardian's account session gets a refusal, page and API
(D2). The test code is six letters with no I, L, O or U, kept as an HMAC under
`EXAM_PIN_KEY` bound to the school, and shown once to whoever sets it.

**The attempt.** `start()` writes the `Attempt` with the server's time and
`base_deadline = min(started + duration, closes_at)` (or `started + duration` for a
sitting opened by hand after the window), and an `AttemptSession` for the computer,
whose random token is the `sit` cookie: `Path=/sit/`, `HttpOnly`, `SameSite=Strict`,
`Secure` on HTTPS. It is the only credential under `/sit/`, and no staff route reads it.
Extra time is never written onto the attempt: the deadline is the base plus that
student's `TimeExtension` minutes, read each time. Signing in again (a power cut, another
seat) resumes the open attempt with its deadline unchanged, ends the other computer's
session as `replaced` and logs both seats; the first computer, when it next syncs, shows
"This test is open on another computer". The paper is `paper.for_device()` from the
seed stored on the attempt, so the order survives a change of seat, with no key and no
explanation.

**Answers.** Kept on the computer first (IndexedDB), then sent with a sequence number;
`(session, seq)` is unique, so a resend is the same row. Accepted only if received by
`deadline + late_window` and chosen by the deadline (as the device estimates server
time: its sync plus its monotonic clock, never its wall clock, and never later than the
server received it); otherwise kept, refused (`late`, `after_time`, `after_submit`) and
logged `late_refused`. Of two accepted answers to one item, one computer's later sequence
counts, and between two computers the later choice, or, within two seconds, the later
arrival (marked `tie`). No row is updated: a winner names whom it replaced
(`supersedes`), a loser whom it lost to (`superseded_by`). The server closes an attempt at
`deadline + late_window` whatever the device does (`settle()`, asked by every read and
write that touches it; there is no background job, so a log read or a sync is what
writes the close, stamped at the time it was due).

**Every answer is answered by number** (audit part 3, H-03). Each sync and submit says,
per sequence number, `applied`, `duplicate` or `refused` with a reason (`results`), and
the computer drops from its outbox only what was answered. An answer the school cannot
read (no such item on the paper, an option the item does not have, a value that is not a
number) is refused `unreadable`: there is no row to keep it in, so the refusal is
counted on the attempt's log as an `unreadable` event. A sync reads at most `MAX_BATCH`
(500) answers and names the rest `unread`, and the computer sends no more than that per
sync. A submit reads every answer it carries, up to `MAX_SUBMIT`; one carrying more is
refused with a 413 before anything is recorded or closed, and the computer sends a batch
by sync and submits again. The finished screen says if anything the school did not
answer is still on the computer.

**The screen.** To the approved design (see "Notes on the mockups"): on a computer or a
tablet a white top bar with the school's crest, the test and the school on the left, a
large countdown in the middle, the student, number and class on the right; the question
card (Question 7 of 20, Flag for review, the options as rows with a letter tile,
Previous, "Answer saved", Next); and on the right the number grid six to a row (answered
navy, not answered white, flagged a gold dot, this question a gold outline) with its
legend, the summary (answered, flagged, Calculator, Submit test) and the keyboard hints.
On a phone: a compact top bar, a strip of numbers, the question, and Prev, Calculator and
Next fixed at the foot. The timer turns amber under five minutes and says the answers
submit by themselves at 00:00, which they do, by the server's deadline. A to D choose,
N and P move, F flags. The calculator (+ − × ÷, decimals) is drawn only when the test
allows it. Submit asks "You have 3 unanswered and 2 flagged questions. Submit anyway?".
The finished screen says what was answered and received, and that the score shows when
the teacher releases it: **no score is shown**. Leaving the exam's tab or window is told
to the student ("This has been recorded") and sent as `left_page`; offline, a banner says
the answers are kept on the device. Safari and every browser on an iPhone get the
OPEN-6 warning at the door.

**The worker.** `/sit/sw.js`, scope `/sit/`: the `/sit/` page (network first), the
static files the page itself names (kept first), and a paper's pictures from
`/sit/pictures/`, in caches named `sit-*`; never an answer from `/sit/api/`, never
another page, and never the root worker's caches. The page deletes its pictures' cache
and every kept answer once the school confirms the submit, and on "This is not me".

**Running a sitting.** On the Tests page, a published test's Sitting view: the code
(set or changed, shown once), each class open or closed with whether by hand, and the
students with their state, times, extra time, computers, disconnects, times they left
the page, late answers refused and answers received, each event with who said it.
**No answer, item, option or score is in it**, for anybody: it is the administrator's
sitting log as `docs/cbt.md` gives it, and a teacher's screen 7 with answers is step 5.

| | code, open and close by hand | extra time | retake | sitting log |
| --- | --- | --- | --- | --- |
| Teacher of the test | yes | yes | yes | yes |
| Principal (a teacher of every test) | yes | yes | yes | yes |
| Administrator | yes | yes | no, unless named exam officer | yes |
| Exam officer | no | yes, any test | yes, any test | yes |
| Vice principal | no | no, unless named | no, unless named | yes |
| Another teacher, bursar, parent, student | no | no | no | no |

Every act needs a reason except the code; each writes a row naming who, as which role,
and when. Extra time is refused once the attempt is closed ("that is a retake"); a
retake only once it is. Closing a class's sitting stops new starts and leaves attempts in
progress to run to their own deadline, unless the close says to end them, each then
logged `teacher_submit`.

**Where this differs from the request that built it** (said in the PR): the vice
principal approves and sends back (step 0 of the request, an owner's decision of 7
November 2026, which replaces step 3's reading of "All tests (read)"); test codes and
opening or closing a sitting are the test's teachers', the principal's and the
administrator's, not an exam officer's (this note gives an exam officer "nothing
else"); the finished screen shows no score, and the Crestfield test shows none at the
end (this note releases scores, step 5); after a proved door, a closed sitting and an
attempt already sat have their own sentences; the keys are A to D, N, P and F (no S).

**Crestfield.** `crestfield reset` now leaves the JSS 2 Mathematics test sittable: it
opens a minute or two after the reset for twelve hours, with the calculator on, a test
code, and three JSS 2A students' exam slips printed as lost slips, whose admission
numbers and PINs the command prints with the code. `seed_ui` gives `tests/ui/sit.test.js`
a class, **UI Sit**, with a test opened by hand and known PINs (DEBUG only).

**Left for step 5.** Marking the answers into a score (from `counted_answers()` and the
test's keys, on read), key corrections, closing a test, sending scores into a CA column
(`CaTransfer`), release and its restore, the student's and the parent's score pages, a
teacher's results screen with the answers and the item analysis (screen 7), and a score
shown at the end where a test allows it once released. Also left: the live invigilator
screen ("Left for later"), and a job that closes attempts whose time is over without
anybody reading them (today a read or a sync closes them, stamped when they were due).

**Tests.** `cbt/tests/test_sitting.py` (two schools on their own hosts, whose first
test, item, class and student share ids and whose first students share an admission
number), the vice principal's approval in `cbt/tests/test_banks_and_tests.py`,
`tests/js/sit.test.js` (the screens, the clock, the calculator, the outbox, and the page
against a fake school: offline, reload, the clock at zero, a replaced computer),
`tests/js/tests_page.test.js` (the Sitting view), `tests/ui/sit.test.js` (the exam
screen at 320, 390 and 1280 and at 200% text, keys, the calculator, offline with a
reload through the worker, leaving the page counted in the log, a second computer, the
finished screen, and the door on Slow 4G), the door and the Sitting view in
`tests/ui/screens.test.js`, `/sit/` in `tests/test_budget.py` and `tests/test_pages.py`,
and the Crestfield build in `schools/tests/test_crestfield.py`.

#### Controls

Broken, seen red, restored (`docs/operating-rules.md` rule 5). Each break was applied in a
separate git worktree at the committed tree, run over the whole of
`cbt/tests/test_sitting.py` (54 tests) or, for step 0, `cbt/tests/test_banks_and_tests.py`
(47), restored with `git checkout`, and the tree checked clean before the next. Counts are
Django's, subtests included. Every one went red. The first four runs also carried one
error unrelated to the break (the worktree had no collected static files, so the
guardian test could not draw `/sit/`); it is left out of their rows, and the guardian
control was run with them collected.

| the claim | the break | what failed |
| --- | --- | --- |
| Wrong code, number, PIN and somebody else's PIN get one refusal | a wrong PIN with a right code says "Wrong PIN." | 9: `test_every_wrong_answer_is_one_refusal` (409 for every PIN case), the proved-door test, and both throttle tests (the new refusal was not counted the same) |
| The door is throttled, and the right answer waits too | skip the wait | 2: per number and per address (`200 != 429`) |
| No key reaches a student's device | `correct_index` in `paper.SENT` and the payload | 1: `test_no_response_a_students_device_receives_carries_a_key`, on every `/sit/` response |
| An answer after `deadline + late_window`, or chosen after the deadline, is not counted | drop both deadline checks | 1: the late-window test (late answers accepted) |
| The server closes the attempt at `deadline + late_window` whatever the device does | `settle()` never closes | 2: the late-window test and `test_the_server_closes_the_attempt_on_any_read...` |
| A second computer's sign-in ends the first, and one holds the attempt | skip ending the first | 3 errors: the database's `one_computer_holds_an_attempt` refused the second session in the takeover, the later-chosen and the tie tests (the index is the second layer) |
| Of two answers the one chosen later counts, both kept | take the later-received | 2: the two-computers test and the tie test |
| Every answer is kept | no `cbt_answer_events_are_append_only` | 1: `test_every_answer_and_the_log_are_kept` |
| An attempt is closed once and never rewritten | no `cbt_an_attempt_is_closed_once` | 1: `test_an_attempt_is_closed_once_and_never_rewritten` |
| Extra time only by a teacher of the test, an exam officer, the administrator (and the principal) | `gives_extra_time()` answers yes | 2: the extra-time test (another teacher, the vice principal, the bursar, another school's principal gave time) |
| Extra time, retakes and sittings by hand need a reason | the reason optional | 3 errors: the database's `extra_time_says_why`, `a_retake_says_why` and `a_sitting_opened_or_closed_by_hand_says_why` refused the rows (the constraint is the second layer) |
| The administrator gives extra time but allows no retake unless named | the administrator in `grants_retake()` | 2: the retake test (`200 != 403`) |
| The code and the sitting are the test's teachers', the principal's and the administrator's, not an exam officer's | an exam officer in `runs_sitting()` | 2: the code-and-sitting test |
| A teacher of the test is one who teaches its subject to its classes | `teaches_test()` answers yes | 11: extra time, retake, code and sitting, and the log's readers (another teacher in each) |
| Closing a sitting never ends an attempt in progress unless it says so | a close always ends them | 1: `test_closing_keeps_an_attempt_in_progress_unless_it_says_to_end_them` |
| The sitting log carries no answer | serve each attempt's counted answers in it | 1: `test_the_administrator_reads_it_and_it_carries_no_answer` (`"chosen"` in the log) |
| A guardian's session never reaches `/sit/` | drop the check | 1: `test_a_guardian_session_never_reaches_the_door` (`200 != 403`) |
| A student starts only while their class's sitting is open | the window and the controls ignored | 2 errors: the proved-door test and the by-hand test (the tests themselves broke on a start they did not expect) |
| A test code at one school opens nothing at the other (isolation) | look the code up at every school | 1: `test_another_schools_code_opens_nothing_here` (St Mary's code opened Grace's test) |
| The `/sit/` cookie opens one attempt at one school (isolation) | no schema check, and the session looked up at every school | 1 error: `test_the_cookie_is_refused_at_the_other_school...` (Grace's host answered with St Mary's attempt) |
| Step 0: the vice principal approves and sends back | the principal alone in `APPROVING_ROLES` | 1: `test_the_vice_principal_approves_and_sends_back_like_the_principal` |
| Step 0: nobody else does | a teacher in `APPROVING_ROLES` | 4: `test_nobody_else_approves_or_sends_back` (the teacher approved), and `test_the_chain_and_its_record` |

### Step 5, marking, send to CA and release

Nothing from step 6: no UTME-style or WASSCE-style mode. The live invigilator screen stays
in "Left for later".

**Where it lives.**

| | |
| --- | --- |
| `cbt/models.py` | `KeyCorrection`, `TestRelease`, `TestReleaseRestore`, `ReleasedTestScore`, `CaTransfer`, `CaTransferLine` |
| `cbt/migrations/0004_marking_ca_and_release_are_kept_and_a_release_is_final.py` | the tables, their constraints (`a_key_correction_says_why`, `a_restore_says_why`, `one_released_score_per_student`, `a_student_who_did_not_sit_gets_no_mark`, ...) and the triggers: `cbt_key_corrections_are_append_only`, `cbt_test_releases_are_append_only`, `cbt_release_restores_are_append_only`, `cbt_released_test_scores_are_append_only`, `cbt_ca_transfers_are_append_only`, `cbt_ca_transfer_lines_are_append_only`, `cbt_a_key_is_corrected_only_before_release` |
| `cbt/access.py` | `marks_test()`, `reads_results()`, `reads_released_only()`, `restores()`, `classes_of()` |
| `cbt/marking.py` | `keys_of()`, `answers_of()`, `mark()`, `scores_of()`, `round_half_up()`, `results_as()` (screen 7 and the item analysis), `correct_key_as()`, `close_test_as()` |
| `cbt/ca.py` | `columns_as()`, `preview_as()`, `send_as()`, `lock_of()` |
| `cbt/release.py` | `release_as()`, `restore_as()`, `student_scores()` (the student's door), `family_scores_as()` |
| `cbt/jobs.py`, `cbt/management/commands/close_overdue_attempts.py` | the job that closes attempts nobody read |
| `cbt/results_api.py` | `/api/cbt/`: `GET tests/{id}/results/`, `POST tests/{id}/items/{item}/key/`, `POST tests/{id}/close/`, `GET` and `POST tests/{id}/ca/`, `POST tests/{id}/classes/{class}/release/`, `POST releases/{id}/restore/`, `GET scores/` |
| `cbt/views.py`, `static/test-sitting/` | `/tests/sitting/#<id>`: a test's code, classes, sitting log, extra time, retakes, and (for staff who may print) "Print exam PIN slips" and "Reissue slip". Its own page, as the results are, because the Tests page was at the 170 KB budget. An old `/tests/#sitting/<id>` link is sent on by the Tests page's script (a hash never reaches the server, so it cannot be a server redirect). |
| `cbt/views.py`, `static/test-results/` | `/tests/results/#<id>` (screen 7) and `#ca/<id>` (screens 8a, 8b), linked from each approved test on the Tests page |
| `cbt/score_views.py`, `static/test-scores/` | `/test-scores/`: a parent's children's released scores (09b), and a student's own behind the door (09a); `POST /test-scores/api/open/` |
| `cbt/demo.py` | finished attempts for `crestfield reset` and `seed_ui`, sat through `sitting.start()`, `sync()` and `submit()` |

**Marking.** No score is stored while a test is live. A score is the marks of every item
whose counted answer (the same rule as `sitting.counted_answers()`, read for the whole
test in two queries) is its key; the key is the item's own or its latest
`KeyCorrection`'s. The attempt that counts is a student's latest; one still open has no
score. A blank is no answer and earns nothing.

**Key corrections.** A teacher of the test or the principal picks the right option, with
a reason. The item is never edited (it is frozen); the correction is a row, so every
attempt is marked again the moment it exists, and the row keeps whose scores moved, from
what to what, which the page lists. Refused while any class of the test has a release
that is not restored, by the service and by the trigger.

**Item analysis** (screen 7), over the closed attempts of the classes this login reads:
per question, how many chose each option and how many left it blank, the facility
(percent right), the wrong option chosen most (a tie goes to the earlier letter), and
"Check the key" where the strongest third of students mostly chose a wrong option. The
questions are listed hardest first, with the right answer marked; it is shown to staff
who read results, and never to the administrator.

**Scores into CA.** As "How scores reach CA" above. The teacher picks one of the
subject's CA columns for the test's term (looked up in this school's schema, by term and
subject as well as id) and keep or replace; the preview (8a) lists every student of their
classes, with the test score, the scaled mark (`round_half_up()`, integers only), the mark
in the column now, and what the send will do: new, replace, kept, already this mark, no
mark (did not sit, or still sitting), or locked (the class's results are submitted or
released, read as the gradebook reads them). A mark that this test's own earlier send did
not write is marked **typed by hand**. The confirm (8b) sends back what the preview showed,
student by student (score, mark, mark in the column, its version), and the send:

- refuses the whole send if any test score has moved since the preview (a key
  corrected, an attempt closed), so **what is written is what was previewed**;
- refuses a replace that would overwrite a mark typed by hand unless the confirm ticks
  "Replace the N marks typed on the marking sheet", which the screen asks for by name;
- writes through `gradebook.services.set_score_as()` with the version shown, so a mark
  typed since the preview raises `ScoreChangedMeanwhile` (line `changed_meanwhile`) and a
  submitted or released class raises `MarksLocked` (line `locked`); a student who has
  moved to a class the sender does not teach is refused by the gradebook's narrowing, and
  that line says so as `locked`;
- writes nothing for a student who did not sit (line `not_sat`, never a zero), and keeps
  a mark under "keep" (line `kept`);
- refuses a test without the exam PIN in the service (`Test.may_send_to_ca`), whatever
  the request says.

Each send is one `CaTransfer` (numbered per test) and one line per student. Sending again
with "keep" writes only the new ones.

**Release and restore.** A class is released when nobody in it is still sitting and its
sitting is not open (closed by hand, or the window over), by a teacher of the test for a
class they teach it to, or the principal. It freezes, in one transaction, each student's
score, out of, questions right, and their corrections: their own paper in their own
order and letters (from the attempt's seed, as `paper.for_device()` orders it), what they
chose, the right answer and its explanation. Released is final. The principal alone
restores, with a reason: the scores stop showing to the student and the parent, the
frozen rows stay, a CA mark already sent is untouched, and the teacher sees who restored
it and why. A later release is a new row with scores frozen afresh, after a key
correction if one was needed.

**The student's and the parent's pages** (`/test-scores/`). A student has no account, so
their page is a door, like `/sit/`: the test code (the "review code" of 09a: the teacher
reads it out, or sets a new one), their admission number and their exam PIN, behind the
exam door's throttle and with its one sentence for every failure (and the student must
have sat that test). Proved, it shows their own released score for that test with the
questions they did not get right (all of them on request), and their other released
scores; before release, or after a restore, it says the score has not been released. It
sets no cookie and keeps nothing; "Done" or closing the page forgets it. It is not under
`/sit/`, so the exam page's worker never sees it. A signed-in parent is shown each of
their own children's released scores (title, subject, score, percent, when) and how many
tests are waiting for release: no question, no answer, no class average, and never the
student's door. The report cards page links to it, and it back.

**Closing a test** (published to closed): a teacher of the test or the principal, once
nobody is sitting it. Nobody starts it again, by window or by hand; its answers, scores
and releases are kept, and it can still be released and sent to CA.

**The job.** `manage.py close_overdue_attempts` walks every school and settles every
approved test's attempts whose time and late window are over, each **stamped when it was
due** (`settle()` closes at `closes_for_good_at()`), so a late run writes what a timely one
would. Twice is harmless: an attempt is closed once. It runs from the server's cron
(`deploy/cron/classnode`) every 5 minutes, all day, under `flock -n` so two runs never
overlap, logging to `/var/log/classnode-cbt.log`. A read or a sync still closes an
attempt too, as in step 4; the job is for the ones nobody reads.

**Who does what, on the server.**

| | results, item analysis | correct a key, close the test | send to CA | release | restore |
| --- | --- | --- | --- | --- | --- |
| Teacher of the test | their classes | yes | their classes | their classes | no |
| Principal | all | yes | all | all | **yes, alone** |
| Vice principal | all, read | no | no | no | no |
| Administrator | **released scores only**, no answer and no item | no | no | no | no |
| Exam officer | nothing beyond their role | no | no | no | no |
| Another teacher | no (403) | no | no | no | no |
| Bursar, parent, student | no (404) | no | no | no | no |

A student sees their own released score, a parent their own child's, on `/test-scores/`.

**Where this differs from the request that built it** (said in the PR; this note wins):

- **The vice principal** reads every test's results and item analysis, and does not
  correct keys, send to CA, release or restore: "Who sees what" gives them "All attempts
  and results (read); not release, not send to CA" (the request gave them everything the
  principal has, release and restore included). `set_score_as()` refuses them too.
- **Restore is the principal's alone** ("TestReleaseRestore": "by the principal only").
- **A teacher of the test releases** their own classes ("Who sees what": "Their classes'
  attempts; send to CA; release"); the request gave release to the principal and the vice
  principal only.
- **The administrator sees released scores**, with no question, option or key ("The
  administrator": "sees CBT scores only after release"); the request said no scores.
- **The results are their own page**, `/tests/results/`, beside the Tests page rather
  than inside it: the Tests page had under half a kilobyte left of its 150 KB budget.
- **A re-release freezes afresh** rather than serving the earlier frozen rows again: the
  rows are the same when nothing changed, and new rows when a key was corrected.

**Crestfield.** `crestfield reset` now has eight of JSS 2B sit the JSS 2 Mathematics test
before the visit, in a sitting opened and closed by hand, so its results, item analysis
and Send to CA show real numbers; JSS 2A's sitting stays as step 4 left it, for the visit,
and nothing is released. `seed_ui` gives `tests/ui/screens.test.js` a class of its own,
**UI Results**: six children who sat a test of their own and had it released, a fixed
code (`RSWKTB`), the first child's exam PIN and a parent of her own, and two Mathematics
marks typed by hand for Send to CA to keep or replace (DEBUG only). Not JSS 1A, and not
`sit_pin()`'s PINs, so nothing `sit.test.js` or `pwa.test.js` sits beside it moves under
it.

**Tests.** `cbt/tests/test_marking.py` (two schools on their own hosts whose first class,
term, subject, assessment, test and student share ids), `tests/js/tests_results.test.js`,
`tests/js/test_scores.test.js`, the Crestfield build in `schools/tests/test_crestfield.py`,
`seed_ui` in `schools/tests/test_seed_demo.py`, the pages in `tests/test_pages.py` and
`tests/test_budget.py`, and `tests/ui/screens.test.js`: screen 7 as the principal and as
the administrator, Send to CA's preview and confirm, the parent's page and the student's
door and score, at 320, 390 and 1280 as well as the usual widths.

#### Controls

Broken, seen red, restored (`docs/operating-rules.md` rule 5). Each break was applied in a
separate git worktree at a committed tree, run over the whole of
`cbt/tests/test_marking.py` against a test database of its own, restored with
`git checkout`, and the tree checked clean before the next. Rows 1 to 18, 20 and 21 ran at
`5f3a163` (45 tests); rows 19 and 22 first stayed **green** there, because no test held
them, so a test was added for each and they were run again at `d6c574e` and `3335113` (47
tests). The code under test is the same at all three commits: only tests were added.
Counts are Django's, subtests included.

| the claim | the break | what failed |
| --- | --- | --- |
| Send to CA writes only through `set_score_as()`, so a submitted class refuses | write `Score` directly | 2: `test_a_submitted_class_is_locked_and_untouched`, `test_replace_never_overwrites_a_mark_typed_after_the_preview` |
| A student who did not sit gets no mark | write a zero for them | 2: the preview-is-what-is-written test (Tunde got a 0) and the submitted-class test |
| "Keep" never overwrites | replace whatever the send said | 1: `test_keep_never_overwrites_a_mark_already_there` |
| "Replace" never overwrites a mark typed after the preview | pass `ANY_VERSION` | 1: `test_replace_never_overwrites_a_mark_typed_after_the_preview` |
| A mark typed by hand is replaced only when the send confirms it | skip the confirm | 1: `test_replacing_a_mark_typed_by_hand_is_shown_and_needs_confirming` |
| A key correction re-marks every attempt | mark against the item's own key | 3: the re-mark test, the restore-then-re-release test, and the send refused after a score moved |
| None after release (service) | drop the service's check | 1 error: `test_none_after_release_by_the_service_or_the_database`, refused by the trigger `a_key_is_corrected_only_before_release` (the second layer) |
| (both layers) | also never create that trigger | 1: the same test, the correction accepted |
| A released score never changes | never create `cbt_released_test_scores_are_append_only` | 2: the update and the delete of a released score (two subtests) |
| No score reaches a student or a parent before release, or after a restore | drop the release check on the score pages | 1: `test_restore_needs_the_principal_and_a_reason_hides_the_scores_and_is_kept` |
| A parent sees only their own child's released scores | drop the guardianship filter | 2: `test_after_release_each_sees_only_their_own`, `test_nothing_reaches_a_student_or_a_parent_before_release` |
| A restore needs the principal | let a teacher restore | 2: the restore test (Kemi restored, a subtest) |
| A restore needs a reason | the reason optional | 1 error: the restore test, refused by the constraint `a_restore_says_why` (the second layer) |
| A test without the exam PIN never sends to CA | drop the check in the send service | 3: the preview and the send over HTTP, and `send_as()` called directly |
| The administrator sees a score only after release, and no answer | serve the results page to the administrator | 1: `test_the_office_sees_scores_only_after_release_and_no_answer` |
| An exam officer cannot release or send to CA | let an exam officer mark the test | 1: `test_every_role` (Tayo, named exam officer, read the results) |
| The vice principal reads, and does not correct, send, release or close | let the vice principal mark the test | 7: the key, send, release and close tests for the vice principal, and `test_every_role` |
| A teacher's results, sends and releases reach only their own classes | every class of the test | 1: `test_a_teacher_reads_only_their_own_classes` |
| Only the test's subject and term columns take its scores | look the assessment up by id alone | **green at `5f3a163`**: another school's id resolves to nothing here (the schema is the guard). With `test_only_the_tests_subject_and_term_columns_can_be_named` added, at `d6c574e`: 2, the English column and the second-term column were accepted |
| A class is released only once its sitting is over | skip the check | 1: `test_a_class_is_released_once_its_sitting_is_over` |
| The job closes an attempt stamped when it was due | stamp the run's own time | 1: `test_the_job_closes_what_nobody_read_stamped_when_it_was_due` |
| Item analysis counts the answers that count | count every answer received, the last winning | **green at `5f3a163`**: no attempt there changed an answer. With `test_only_the_answer_that_counts_is_counted` (a changed answer, then one refused after time arriving last), at `3335113`: 1 |

**Isolation** is held by the schema as everywhere else, and asserted in
`TwoSchoolsTests` (results, released scores, the student's door and a parent's page at the
other school, with equal test ids) and `test_another_schools_assessment_cannot_be_named`.

### Pictures in options

Each option, A to E, can carry a picture as well as, or instead of, its words. The
upload, compression and serving are the question picture's own: the same
`pictures/` upload (`full.webp` and `small.webp`, the same kind, size and width limits),
and the same two routes that send one, `bank_api.picture` for staff and
`sit_views.picture` for a student in their attempt. There is no second path.

**The rules.** An option has words, a picture, or both, and a picture is always
described for a student who cannot see it. These are constraints on `QuestionOption`
(`an_option_has_text_or_a_picture`, which replaces `an_option_has_text`, and
`an_option_picture_is_described`), and the editor says each in a sentence before the
database is asked. Two options with the same words and the same picture are refused, as
two with the same words were. Adding, replacing or removing an option's picture is an
edit like any other: the question's version goes up, and a test already set keeps the
picture it was set with.

**How a test keeps them.** `TestItem` gains `option_images`, a list beside `options`:
one `{"key", "alt"}` per option when any option has a picture, and `[]` when none does.
Chosen over turning `options` into a list of objects because every paper already set
stays readable as it is: the column is added with a database default of `[]`, so
Postgres fills old rows without an UPDATE (which `a_published_item_is_frozen` would
refuse) and without rewriting any paper, and an old item reads "no option has a
picture" exactly as it was set. Every reader of `options` (marking, the corrections, the
CSV, item analysis) goes on reading a list of strings, untouched; only the places that
show options also read `option_images`, through `option_pictures_of()`. The trigger is
replaced by the same function with three checks more: the list is empty or has one
entry per option, every option has words or a picture, and every picture is described.
`submit_as()` freezes them with the rest of the copy.

**A cap per question.** The pictures of one question, the question's and its five
options', come to at most 600 KB (`MAX_QUESTION_PICTURE_BYTES`), counted from the
compressed `full.webp` each sends: about 100 KB a picture, which a phone on a slow line
fetches before the test starts. Checked when the question is saved and again when the
test is sent; a picture still being compressed has no size at the save, and counts at
the size it was uploaded at when the test is sent. Refused in one sentence, for
example "The pictures in this question come to 712 KB, and one question may carry at
most 600 KB, so use smaller ones." The per-picture limits are unchanged.

**Where they show.** The sitting page (the picture inside the option's button, so
tapping it chooses the option), the preview, the test's question list, item analysis
and the key correction on the results page; the bank list counts them. Shuffling moves
the picture with its option: the paper sends each option with its own picture, never a
separate list. The released review is opened by the student's door, which sends no
picture, so an option's picture there is said by its description, as the question's
already was; a paper without option pictures is frozen exactly as before. Marking reads
`correct_index` only and is unchanged: `WithOptionPicturesTests` and
`WithoutOptionPicturesTests` mark, send to CA and release the same answers to the same
scores, counts, CA marks and corrections.

**Offline.** When the paper arrives the sitting page fetches every picture in it, the
questions' and the options', into the `sit-pictures` cache the worker answers
`/sit/pictures/` from, before the first question is drawn. Nothing waits for it: a
picture that cannot be shown becomes its description, in the same place, and the option
is chosen all the same.

**Who sees them.** Exactly who sees a question's picture: staff who read a bank or a
test whose questions (or whose options) name it, or its uploader before it is saved; a
student only during their own open attempt at a test whose paper names it. The
administrator never sees one. Another school's key, guessed, is a 404: the lookup runs
in this school's schema. The free practice tool reads only the platform's practice
questions (`practice/`), never a school's banks, so it is not changed.

**Tests.** `cbt/tests/test_option_pictures.py` (two schools on their own hosts with the
same ids, shared setups imported by module), `tests/js/option_pictures.test.js`, and two
tests in `tests/js/sit.test.js` (pictures kept before anything waits; a missing picture
becomes its description and the option is still chosen). The sitting page, the question
form and item analysis were checked at 320 and 390 px with text at 100% and 130%, with
no sideways scroll.

#### Controls

Broken, seen red, restored (`docs/operating-rules.md` rule 5). Each break ran over the
whole of `cbt/tests/test_option_pictures.py` (30 tests), or of
`tests/js/option_pictures.test.js` with `tests/js/sit.test.js` (42), and was restored
before the next.

| the claim | the break | what failed |
| --- | --- | --- |
| Every picture of the paper is kept, the options' too | `pictureUrls()` skips options | 3: the picture list, keeping pictures, and the sitting test that every picture is kept before the first question |
| A picture that fails becomes its description | never record a missing picture | 1: `a picture that cannot be fetched is said by its description, and its option is chosen all the same` |
| Pictures are kept when the paper arrives | never call `keepPictures()` | 1: `every picture in the paper, the options' too, is kept before the first question is drawn` |
| A missing picture is never drawn as a broken image | draw the image whatever is missing | 2: the state test and the sitting test for a missing picture |
| Staff and students reach an option's picture by the routes that send question pictures | `banks_naming()` and `items_naming()` match the question's picture only | 4: every test in `AnOptionsPictureFollowsTheQuestionPicturesRulesTests` |
| A picture stays with its option | pair each option with the next option's picture | 1: `test_every_shuffle_keeps_each_picture_with_its_option` |
| The copy keeps the options' pictures | `submit_as()` leaves `option_images` out | refused by the trigger at `submit_as()` (the second layer: "each option of a test question has words, a picture, or both"); the setup failing left the schema switched, so all 30 errored |
| (both layers) | also turn that trigger check off | 9 failures and 1 error: the copy (four items), the sitting page and preview, the trigger test, a student's and the other school's picture, marking the same, and the version test |
| A question's pictures have a cap | no check at save or at send | 3: every test in `AQuestionsPicturesHaveACapTests` |
| Only those who read the bank or the test read its pictures | drop the bank check and read any test | 2: `test_staff_who_read_the_bank_or_the_test_and_nobody_else`, `test_a_picture_only_a_test_still_names_is_read_by_who_reads_the_test` |

**Isolation** is held by the schema, and asserted in
`test_two_schools_with_the_same_ids_and_a_key_guessed_from_the_other` (a 404 for the
other school's key, with equal question, test and attempt ids) and
`test_another_schools_picture_cannot_be_named_in_an_option`.

### Step 6, UTME-style and WASSCE-style modes

A test is a **class test** (as steps 3 to 5 built it), **UTME-style practice** or
**WASSCE-style objectives**: one engine with a different format, screen and score ("Two
layers on one engine"). Every test made before this step is a class test: `Test.kind`
already existed with `class` as its default, and migration 0010 adds tables, columns and
constraints and writes no row (a test reads its SQL and refuses an `INSERT`, `UPDATE` or
`DELETE`).

**Where it lives.**

| | |
| --- | --- |
| `cbt/formats.py` | the defaults and where they came from: UTME-style Use of English 60, other subjects 40, 2 hours, at most 4 subjects, each out of 100; WASSCE-style 50 questions, Mathematics 90 minutes, others 60. `defaults_for()` reads the school's `ExamFormat` rows over them. |
| `cbt/modes.py` | `view_as()` (the mode page), `set_as()` (set a draft's mode, its subjects and numbers), `sections_of()`, `describe()` |
| `cbt/models.py`, `cbt/migrations/0010_exam_modes_keep_scores_per_subject.py` | `ExamFormat` (a school's own numbers for a mode and subject, kept when the setter ticks "Keep these numbers"), `ReleasedTestScore.sections` (each subject's frozen score), `CaTransfer.section` and `subject_name` (which subject a send carried), and the constraint `a_test_draws_from_each_bank_once` |
| `cbt/setting.py` | a test of several subjects: `writes_every_bank()`, `reads_every_bank()`; the copy at submit runs over every section, numbering positions on |
| `cbt/choosing.py` | `pool_of()`: in an exam mode only questions with four options are drawn, offered or ticked |
| `cbt/paper.py` | `ordered()`: a paper is its subjects one after another, each shuffled by its own seed (`section_seed()`; the first subject's is the attempt's own, so a class test's order is what it always was) and numbered from 1 |
| `cbt/marking.py` | `score()`: a class test and a WASSCE-style paper are their marks; a UTME-style sitting is each subject scaled to 100 (`round_half_up()`) and their total, 100 for each subject. Item analysis numbers and names each subject. |
| `cbt/ca.py` | a send names its subject (`section_of()`, refused without one when there are several); its marks are that subject's alone, into that subject's columns; only from who teaches that subject to the class, or the principal |
| `cbt/release.py` | a release freezes each subject's score; corrections name their subject |
| `cbt/bank_api.py` | `GET` and `POST /api/cbt/tests/{id}/mode/`; the tests list says each test's mode |
| `cbt/views.py`, `static/test-mode/` | `/tests/mode/#<id>`, the mode page, linked as "Exam mode" from a draft the login may edit. Its own page because the Tests page is at its budget. |
| `static/sit/modes.js` | the exam screen's mode parts: subject tabs, the subject's grid, the count line, the S key, the submit question per subject, and the WASSCE-style hall header |
| `static/test-results/`, `static/test-scores/` | each subject's score under the total; WASSCE-style marks with a percentage; Send to CA asks which subject first |

**Who sets a mode.** The test's teacher or the principal, while it is a draft (the same
`setting._test_for(write=True)` as every edit of a draft). Once the test is sent for
approval its mode is fixed: the service refuses, and the database already refused any
change of `kind` (`a_set_test_keeps_its_paper`) and of a section
(`a_set_tests_section_is_fixed`). The vice principal reads tests and does not set a mode;
the administrator reaches no mode page (as no bank).

**A UTME-style sitting of more than one subject** is set by the principal or by a named
exam officer ("Decisions", Cross-subject practice), and only from banks the setter may set
tests from: an added subject whose bank at the test's level they do not write is refused,
in the same words whether the bank exists or not, and nothing changes. A teacher who is
no exam officer sets a UTME-style paper of their own subject only. The first subject is
always the test's own, so whose test it is (who runs its sitting, marks it, releases it)
is what it was. Editing a test of several subjects needs a login that writes every one of
its banks; reading its questions, one that reads every one.

**At most four subjects**, each from its own bank once (`a_test_draws_from_each_bank_once`),
each with its own count, on **one timer** for the whole sitting (default 2 hours). There
is one attempt, one deadline and one submit: the answers kept on the device are kept per
question, so per subject, and every one is counted at the one submit, and
`close_overdue_attempts` closes the whole sitting at its one deadline.

**The exam modes draw A to D only.** A UTME-style or WASSCE-style paper is drawn from the
bank's questions with four options; A to E ones are left out, and the mode page says how
many. A ticked A to E question is refused in an exam mode.

**The screen.** UTME-style: a tab per subject with its answered count, in a strip that
scrolls sideways on a phone and keeps the subject shown in view; the number grid of the
subject shown; "Mathematics, question 13 of 40"; the calculator if allowed (on by
default); Previous and Next; one submit for the whole sitting, whose question names each
subject's unanswered. Keys: A to D choose, N next, P previous, F flag, S submit (which asks
first), said in the key help on screen and at the door. WASSCE-style: the exam hall
header, labelled Candidate, Admission number, Subject, Paper, with the time left; the
calculator is off unless the teacher allows it; A to D, the grid and the flag as a class
test. The header is the school's crest and colour and plain labels: no exam body's name
or branding. Checked at 320 px with text at 130%: nothing wider than the screen; the
subject tabs scroll inside their strip.

**Scores.** UTME-style: each subject out of 100 and the total out of 100 for each subject
(400 for four), with the per-question marking under it. WASSCE-style: the marks and a
percentage. A class test: as step 5.

**CA.** A UTME-style score goes to CA one subject at a time: the teacher chooses the
subject and one of that subject's columns this term; the marks sent are that subject's
alone, scaled to the column; the total is never sent. A sender reaches only the classes
they teach that subject to (the principal, every class).

**Page weights** (`tests/test_budget.py`, a 174,080 byte budget, HTML and its assets,
uncompressed): `/sit/` 150,448 bytes, one frame for every mode because the mode is known
only after the door (139,776 before this step); `/tests/` 167,429; `/tests/mode/` 119,957;
`/tests/results/` 137,648; `/test-scores/` 80,045.

**Differences from the request**, where `docs/cbt.md` was followed instead:

- The names are "Class test", "UTME-style practice" and "WASSCE-style objectives" ("Names
  and claims"), not "Standard" and "WAEC-style".
- A sitting of several subjects needs the principal or a named exam officer, as well as
  the setter's own banks (the request said the test's teacher or principal).
- WASSCE-style draws A to D only ("Formats": options A to D), not A to E where the bank
  has five.
- Each school may keep its own counts and minutes per mode and subject (`ExamFormat`).

**Not built**, in "Left for later": each student choosing their own UTME subjects
(screen 4b), and choosing the other subjects' questions by hand or by topic.

**Tests.** `cbt/tests/test_exam_modes.py` (two schools on their own hosts, whose first
class, term, subject, assessment, test and student share ids), `tests/js/exam_modes.test.js`,
the UTME-style keyboard, tabs and one submit in `tests/js/sit.test.js`, the mode page in
`tests/test_pages.py` and `tests/test_budget.py`.

#### Controls

Broken, seen red, restored (`docs/operating-rules.md` rule 5). Each break was applied to the
working tree, run over the whole of `cbt/tests/test_exam_modes.py` (29 tests) against a
test database of its own, and the file put back byte for byte, checked, before the next.

| the claim | the break | what failed |
| --- | --- | --- |
| A mode is set only while the test is a draft (service) | drop the draft check in `set_as()` | 1 error: `test_a_mode_is_fixed_once_the_test_is_sent_for_approval`, the change stopped by the database (the copied questions hold their subject, `PROTECT`), the second layer behind the triggers the same test asserts |
| A sitting of several subjects needs the principal or an exam officer | drop the `may_span_subjects()` check | 1: `test_a_teacher_who_is_no_exam_officer_cannot_add_a_subject` |
| A sitting uses only banks the setter may set tests from | drop the `writes_bank()` check | 1: `test_an_exam_officer_adds_only_banks_they_may_set_tests_from` |
| The exam modes draw A to D only | `pool_of()` keeps A to E questions | 1: `test_the_exam_modes_draw_only_a_to_d_questions` |
| Each subject is scored out of 100 and the total is their sum | use the raw marks | 4: the scoring test, the offline answers test, the one timer test and the release test |
| CA never takes the total | a send with no subject takes the first | 1: `test_ca_takes_one_subjects_score_into_its_own_column_never_the_total` |
| Only who teaches a subject sends its scores | every class of the test for every subject | 1: the same CA test (Kemi reached English) |
| A release freezes each subject's score | freeze none | 1: `test_a_release_freezes_each_subjects_score_and_a_restore_hides_them` |
| Each subject is numbered from 1 | number the whole paper on | 2: the paper test and the release's corrections |
| A class test is ordered as before | shuffle the first subject by a seed of its own | 1: `test_a_class_test_has_one_subject_the_same_order_and_the_same_numbers` |

The keyboard, the tabs, the hall header and the one submit are ordinary tests in
`tests/js/exam_modes.test.js` and `tests/js/sit.test.js`.

**Isolation** is held by the schema, and asserted in
`test_another_schools_test_of_the_same_id_is_not_reached` (a mode set at one school
leaves the other's test of the same id as it was, and a login of one school sets nothing
at the other's host) and `test_a_utme_sitting_here_reaches_nothing_at_the_other_school`.
