# Notes and assignments (`/assignments/`)

Teachers post notes and assignments to a class. Pupils, or their parents, send in work
from a phone (a photo of written work is enough). Teachers mark it and return it, and
the marks can go into CA. The app is `homework`, a school's own (in `TENANT_APPS`), so
everything here lives in the schema of the school it belongs to. It is not called
`assignments` because `gradebook/assignments.py` already means "who teaches what".

## What was here before

Checked on 24 December 2026 against `main` (after #416) and the open pull requests.

1. **Nothing did this already.** There was no notes, homework, assignment or submission
   feature on `main`. The one pull request open that day, #417, is the public website.
2. **What this reuses**

| | What it is | What this takes from it |
| --- | --- | --- |
| `files`, `fileshare` (#416) | The upload service, the type check from a file's own bytes, private serving, the quota, upload as you choose, photo shrinking on the phone | All of it. The desk that takes a file in is now `files/desk.py`, shared by both. Two new kinds: `Kind.LESSON_FILE` and `Kind.SUBMISSION_FILE` |
| `cbt.ca` | Send to CA: the parts a school may fill, half up rounding, the old and new preview, a locked class refused | The parts (`_sendable_parts`), the lock, `round_half_up`, and `gradebook.services.set_score_as`, which is the only way a mark is written |
| `gradebook.assignments` (#414) | Subject teachers in secondary, the class teacher in nursery and primary | `given_pairs()`, `class_teacher_sections()` and `scope_of()` |
| `academics.sections` | The section a person is looking at | `view_for()` narrows the teacher's list |
| `cbt.pins`, `cbt.sitting` | The exam credential: admission number and the term's PIN, and the limits on wrong tries | `pins.check()` and `sitting.guarded()`, under separate counters |
| `timetable.publish` | How a parent reaches a child | `children_of()` |

3. **How a pupil signs in.** A pupil has no password. Their credential is the admission
   number and an 8 digit PIN from the exam slips the school prints each term. It was
   only ever used with a test code, for one test at a time; this adds a door for home.
4. **How a parent reaches a child.** Their own account, a guardian link to the child and
   an active parent role at the school.

## Who does what

| | Post, change a due date, take down | Mark, return | Send to CA | Read |
| --- | --- | --- | --- | --- |
| Teacher | arms and subjects they teach this term | the same | the same | the same |
| Class teacher, nursery and primary | their own arm, every subject, while "Class teacher enters every subject" is on for that section | the same | the same | the same |
| Principal | no | no | yes, as in CBT | everything |
| Vice principal (academic), administrator | no | no | no | everything |
| Bursar | no | no | no | nothing |
| Pupil | no | no | no | their own arm's, and only their own work and returned marks |
| Parent | no | no | no | the same, for each of their children and nobody else's |

- "Teaches" is asked again on every request. A teacher taken off a subject loses it at
  once, and the teacher who takes over sees and marks what the last one posted.
- A secondary class teacher who teaches no subject to the arm has nothing here, even
  where the school lets class teachers enter every secondary subject: that is about marks.
- A pupil's arm is the one they are placed in for the term of the post.
- Every "no" about somebody else's post, work or file is the same **404**, which does not
  say whether it exists. Another school's rows and files are in another schema, so the
  exact link finds nothing; and somebody from another school on this one's address is
  refused there (403) before any of this is asked.

## Notes, assignments, home activities

A post goes to one class arm and one subject, for the current term.

- **Note**: title, text, up to five files. Read only.
- **Assignment**: title, instructions, up to five files, a due date and time (Lagos), a
  maximum mark (1 to 100, a whole number), whether late work is allowed (off by default),
  and how pupils answer: **upload** (photos or a PDF), **typed answer**, or **marked in
  class** (nothing is sent in; the teacher enters a mark for each pupil).
- **Home activity**: nursery only. Title, text, files and an optional date. Parents read
  it. Nothing is sent in, and there are no marks and no CA. In a nursery arm these and
  notes are all that is offered, and the subject may be left out.
- Files are the types and sizes of the file share: PDF, Word, Excel, PowerPoint, JPG and
  PNG, 20 MB each.
- **What a post says never changes after it is posted**: title, text, files, how to answer
  and the maximum mark. A pupil's work always matches what was asked. Two things can be
  done, and both are kept as rows with who and when:
  - **Move the due date** (`DueChange`). The latest is the one in force.
  - **Take down** (`PostRemoval`). Families stop seeing it, no work is accepted, and
    nothing is deleted. Teachers still see it, marked as taken down.

## Submitting

- A pupil signs in with their own credential, or a parent submits for their child. Who
  submitted is written on every version.
- **Late work off** (the default): work is taken up to and including the due time, and
  refused after. **Late work on**: work is taken until it is marked, and what comes after
  the due time is marked late. Whether it is late is decided by the server's clock when
  the work arrives and is written on the row. If the teacher later moves the due date past
  it, it stops counting as late: they gave the class that time.
- A pupil can replace their work while it would still be taken. Every version is kept
  as its own row and none is changed. The latest is the one the teacher marks.
- With late work off, a version already marked can still be replaced before the due time.
  The new version then needs a mark of its own.
- An upload answer is one to five photos (JPG, PNG) or PDFs. A typed answer is up to
  20,000 characters.
- Photos are shrunk on the phone to 1,600 px on the long side before they are sent (about
  300 to 400 KB each). They go up as they are chosen, one at a time.
- **Nothing says "submitted" until the server has answered that it has it.** If the
  network drops, the page says so in words and keeps the typed answer and the photos for
  another try. After a lost answer it looks at what the server has before sending again,
  so one press never makes two versions.
- What was typed, and which photos are up already, live through a reload of the page: a
  phone short of memory reloads it when the camera opens. Signing out forgets both.
- The lists at home are the current term's.

## Marking and returning

- One list for each assignment: every pupil in the arm, who has submitted, who is late,
  who has not.
- A mark is a whole number from 0 to the maximum, with an optional comment. It names the
  version it is for: if the pupil has replaced the work since the page was opened, the
  mark is refused and the teacher is shown the new one.
- A mark is seen by nobody at home until the teacher presses **Return**. Changing a mark
  adds a row; the family goes on seeing the last one returned until the new one is.

## Send to CA

The same rules as a test's marks (`docs/cbt.md`): one CA part of the subject, for the
class. For an Oyo school only **School test** or **Teacher test**.

- Marks are scaled to the part and rounded half up.
- The preview lists every pupil with the mark in CA now and the mark that would go there.
  A mark that would be replaced needs its own yes.
- A pupil with no mark gets no mark. It is never a zero.
- Nothing is written until it is confirmed. What is confirmed is what was shown: if a
  mark or a CA score has changed since, nothing is written and the preview is shown again.
- It goes through `set_score_as()`, so a class whose results are submitted or approved is
  refused, and the marks then follow the normal approval chain.

## How a pupil signs in at home

`/assignments/mine/`, on the school's own address, linked from its sign-in pages. The
admission number and the PIN on this term's exam slip.

- **They stay signed in for 30 days** on that phone (`HOMEWORK_SIGNED_IN_DAYS`). It ends
  sooner if they sign out, the school prints them a new PIN, the term changes or they
  leave the school. The cookie is sent to `/api/assignments/home/` and nowhere else, is unreadable
  to scripts, and only a digest of it is kept.
- **Wrong PINs, per pupil**: after 5 wrong tries that pupil's home sign-in pauses for 15
  minutes, and after 20 in 24 hours it stays locked until the school prints a new PIN.
  This is counted for the pupil, whichever phone or network the tries came from.
- **Wrong PINs, per phone and per network** too, as at `/sit/`.
- **None of this touches `/sit/`.** The counters are separate, so nobody can lock a pupil
  out of an exam from home. A phone already signed in stays signed in.
- Every refusal is the same sentence, for a number nobody has, a wrong PIN, a pause and a
  lock, so the page tells a guesser nothing.

## The pages

- `/assignments/` for staff, the one new menu entry: a class at a time, with counts of
  submitted, late and not submitted; the form; one assignment with its pupils; one pupil's
  work with its mark; Send to CA. It follows the section switcher.
- `/assignments/mine/` for pupils and parents, with Due, Submitted, Returned and Notes.
  Linked from the school's own sign-in pages once a teacher there has posted this term, and
  from a parent's Report cards page once their own child's arm has something.
- Both are inside the 170 KB every page is held to (`tests/test_budget.py`).

## Storage

- A teacher's files count in the school's own 2 GB, like any shared file.
- **Pupils' work has an allowance of its own** (`FILES_SUBMISSIONS_QUOTA_BYTES`, 2 GB for
  each school), so full submissions never block shared files and photos, nor the other way
  about. At 80% the principal is told on `/assignments/` and on Home. When it is full, new
  photos are refused in plain words and typed answers are still taken.
- **Photos and PDFs a pupil sent are deleted 30 days after the work was returned**, every
  version of them. Work not yet marked and returned is never deleted. The rows stay for
  good: who sent what and when, the typed answers, marks and comments.
- An upload that was never submitted, or never posted, is removed after a day.
- The hourly `check_storage` does this.

## Tables

Every table but the two marked is append-only, held by a trigger as well as the model.

| | |
| --- | --- |
| `Post`, `PostFile` | What was posted, and its files |
| `DueChange`, `PostRemoval` | The due date moved; the post taken down |
| `Submission`, `SubmissionFile` | One version of one pupil's work, and its files |
| `Mark`, `MarkReturn` | One mark on one version; that mark shown to the family |
| `SentToCA`, `SentToCALine` | Marks sent to a CA part, and each pupil's old and new mark |
| `PupilSession` (changes) | A phone signed in at home |
| `HomeSignIn` (changes) | One pupil's wrong tries against one PIN |

People are bare ids with the name they had copied beside them, as in `fileshare`.

## Tests, and the controls run on them

`homework/tests/` for the rules, with two schools in every test; `tests/js/assignments.test.js`
for the pages; `tests/ui/assignments.test.js`, which walks it in a real browser at 360px: a
teacher sets an assignment, a pupil adds two photos through a reload and a dropped connection
and submits, the teacher marks and returns, the parent sees the mark.

Each rule below was broken on purpose, its test seen to fail, and the rule put back.

| Rule | What was broken | The test that went red |
| --- | --- | --- |
| A teacher posts only to subjects and arms they teach | the subject looked up without asking who teaches it; then the arm | `test_a_teacher_posts_only_to_the_arms_and_subjects_they_teach` |
| A primary class teacher posts to their own arm, and no other | primary left out of "class teacher enters"; then every arm of the section allowed | `test_a_primary_class_teacher_posts_every_subject_to_their_own_arm_and_no_other` |
| Nursery has no marks | the refusal removed (the table's own constraint still stopped it) | `test_nursery_has_notes_and_home_activities_and_no_marks` |
| A pupil sees their own arm only, a parent their own children's | posts not narrowed by arm | `test_a_pupil_has_only_their_own_arm_and_their_own_work`, `test_a_parent_has_only_their_own_childrens_arms` |
| A parent has only their own children | any child's id accepted | `test_a_parent_has_only_their_own_childrens_arms` |
| A photo of work is its own pupil's, its teacher's and the office's | whose work it is not asked at home; the class not asked for staff | `WhoSeesWhatTests` |
| Another school's people open nothing, with the exact link | this app's own check reads a role at any school | `test_another_schools_people_open_nothing_here_even_with_the_exact_link` |
| Late work refused when off, marked late when on | the due time not asked; then nothing marked late | `test_after_the_due_time_work_is_refused_when_late_is_off_and_marked_late_when_on` |
| Every version kept, the latest marked | only the last version read; then a mark taken for any version | `test_every_version_is_kept_and_the_teacher_marks_the_latest` |
| No replacing once marked, where late work is allowed | the check removed | `test_until_the_due_time_or_until_marked_where_late_work_is_allowed` |
| A mark is unseen until it is returned | every mark shown | `test_nobody_at_home_sees_a_mark_until_it_is_returned` |
| Send to CA scales, and rounds a half up | the raw mark sent; then Python's `round()` | `test_marks_are_scaled_rounded_half_up_and_written_only_when_sent`, `test_a_half_goes_up` |
| Oyo: School test or Teacher test only | the part not asked | `test_an_oyo_school_sends_to_the_school_test_or_the_teacher_test_and_no_other_part` |
| Old and new shown, a replace needs its yes, what is sent is what was shown | the yes not asked; then a stale preview accepted | `test_the_old_and_the_new_are_shown_and_a_replace_needs_its_own_yes`, `test_what_is_sent_is_what_was_shown` |
| Nothing goes into CA until it is sent | the preview writes | `test_marks_are_scaled_rounded_half_up_and_written_only_when_sent` |
| File size and type | each check removed | `test_a_file_too_big_is_refused_before_it_is_read`, `test_photos_and_pdfs_by_their_own_bytes_and_nothing_else` |
| The submissions allowance, apart from the school's 2 GB | the check removed; then one sum for both | `test_full_submissions_refuse_photos_and_block_nothing_else` |
| Work not marked and returned is never deleted | age alone decides | `WhenItGoesTests` |
| A pupil's home sign-in pauses and locks | the pause and lock not asked | `GuessingAtOnePupilTests` |
| A pupil's writes need this page's own token (CSRF) | the check switched off | `test_another_website_cannot_send_work_in_with_the_pupils_cookie` |
| Tries at home never touch the exam door | one counter for both | `GuessingFromOnePlaceTests` |
| The 80% notice is the principal's | shown to everybody | `test_home_tells_the_principal_alone_from_eighty_percent` |

Measured on 24 December 2026 in a browser held to 400 kbit/s with 400 ms of delay and nothing
cached: open the page, sign in, open an assignment, send two photos (about 2 MB each from the
camera) and submit took **25 seconds**, not counting the time to take them.

## Out of scope

- Editing a post's words, files or maximum mark (take it down and post again).
- Pupils' or parents' replies to nursery activities: photos of very young children wait
  for the lawyer's check.
- Messages to families about new work, reminders, group work, comments between pupils,
  plagiarism checks, marking on the picture itself, and working offline.
- Decimal marks, and assignments across terms or to several arms at once.

## Decided by the owner, 24 December 2026

Files go 30 days after return, with a separate allowance; 30 days signed in, with a limit
on wrong PINs for each pupil; nursery read only; the due date can move and a post can be
taken down, nothing else.

Assumed, because it was not said: the submissions allowance is 2 GB for each school, and
"20 in a day" is counted over the last 24 hours.
