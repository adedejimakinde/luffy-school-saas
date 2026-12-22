# Free CBT practice on www.classnode.co

Free JAMB-style practice for SSS 3 students at `/tools/cbt-practice/`, on the public
site only. No school, no account, no sign in. Every page says, word for word:
"JAMB-style practice. Classnode is not affiliated with JAMB."

| page | what it is |
|---|---|
| `/tools/cbt-practice/` | choose: the full mock, or one of 14 subjects |
| `/tools/cbt-practice/<subject>/` | one subject at UTME pace: 40 questions in 26 minutes 40 seconds, or 60 in 40 minutes for Use of English |
| `/tools/cbt-practice/mock/` | Use of English and three chosen subjects: 180 questions in 2 hours |
| `/tools/cbt-practice/paper/` | GET: a fresh paper (JSON), never cached, never indexed |
| `/tools/cbt-practice/count/` | POST: one test started or finished (JSON), nothing else |
| `/tools/cbt-practice/pictures/<key>.webp` | GET: a live question's picture (`-small.webp`, half as wide), never a draft's |

The subjects, their titles, intros and questions and answers are `practice/subjects.py`.
The pace is the UTME's: 180 questions in 2 hours is 40 seconds a question, and a
one-subject test keeps it. A subject with fewer live questions than its count gives what
it has, at the same pace; a subject with none says so at Start.

## Separation: the platform's, never a school's

- `practice` is in `SHARED_APPS` and not in `TENANT_APPS`, so its two tables
  (`PracticeQuestion`, `PracticeCount`) exist in the public schema and in no school's.
- The pages are routed on the site host only (`urls_site.py`), where the connection stays
  on the public schema and there is no `request.tenant` (`schools/middleware.py`).
- No module of `practice/` imports a tenant app, and the pages need no session.
- `practice/tests/test_separation.py` holds all of it, and runs every kind of practice
  request with a school on the platform: no query names the school's schema or any
  tenant table, the connection is never switched off public, and the only tables read
  are the practice's own and the host lookup's (`schools_domain`, `schools_school`).

## Questions: the admin

Staff superusers only (platform staff who are also superusers; everyone else is refused
every view), on the portal's `/admin/practice/practicequestion/`:

- **Add and edit**: subject, topic, stem, options A to D, answer, explanation,
  reviewer, reviewed on, status (draft, live, retired). The four options must differ.
- **A question goes live only with a reviewer and a review date.** The form refuses it,
  "Put live" leaves an unreviewed one as it was, and a database constraint refuses it too.
- **Only live questions are ever served.** Draft and retired ones are never sent, not even
  their ids.
- **Retire, not delete.** A question that was live is retired (the action) and kept; a
  draft may be deleted.
- **Import** (`practice/importing.py`, `practice/staging.py`): a header row naming the columns
  `subject, topic, stem, option_a, option_b, option_c, option_d, answer, explanation,
  reviewer, reviewed_on, status`, in any order. Subject is the name or the slug, answer
  A to D, date `2026-12-02` or `02/12/2026`, blank status is draft. A row whose subject
  and stem are already in the bank is skipped, so a file can be imported twice. A question
  may carry pictures, imported with a zip beside the CSV, or in one zip with it: see "Pictures".
  See "The staged import" below for how the page sends, checks and saves the files.
- **Maths and chemistry** are written between `\( \)` or `\[ \]` and drawn on every page that
  shows the question (`docs/maths.md`).
- **Export** (`practice/exporting.py`): "Export selected as CSV" on the list, and "Export
  all for a subject as CSV" above it. See "Correcting questions in bulk" below.
- **Pictures in the admin**: the question's page shows a small preview of each picture,
  sent by the admin's own route to staff superusers only. Under each, **Replace picture**
  and, where there is one, **Remove picture**; see "Changing pictures" below.

### Changing pictures

Two ways, both with the import's own checks (types, 500 KB, SVG drawn as a PNG, a
description of at most 200 characters) and staff superusers only.

**On the question's page.** A replaced picture keeps its description, which stays
editable. A removed one takes its description with it. An option left with no words and
no picture is refused. A new picture can be added the same way where there is none, with
its description. `static/practice-change/` reads each chosen file into memory at once, as
the import page does, so a phone cannot break the save.

**By an import that updates.** See "Correcting questions in bulk" below.

## Correcting questions in bulk

On the import page choose "Update questions already in the bank" (the default is "Add new
questions").

- The CSV needs `subject`, `current_stem` and any of `stem`, `option_a` to `option_d`,
  `explanation`, `topic`, and the picture columns. Other columns are ignored.
- **The answer is never changed this way.** A file with an `answer` column is refused
  whole. An `answer_in_bank` column (the export writes one) changes nothing, but a letter
  in it that is not the question's answer is a problem on that row, so a file that expects
  an answer to change cannot go through unnoticed. Change an answer on the question's page.
- Each row is matched by subject and exact `current_stem`, capital letters and all; spaces
  before and after, and Windows line endings, are set aside. A row that matches no
  question, or more than one, or the same question as an earlier row, is a problem listed
  by row number and column, and Update stays off. So is a new `stem` that another question
  in the subject already has.
- Only the cells filled in are changed. A blank cell changes nothing, so a replaced
  picture keeps its description unless the row gives a new one. Removing a picture is done
  on the question's page.
- The preview shows every matched question with each changed field now beside the new
  one, maths drawn, the right answer marked. "Update N questions" saves them in one
  transaction, all or none, and is refused if a question changed after it was checked.
- The history records the update. "Undo this import" puts back what it changed, served
  questions included, since no answer moved. It is refused if one of those fields was
  changed again since (undo the later update first), so later work is never lost.
- The replaced pictures are kept for as long as the update can be undone. Any other
  picture no question names is removed.

**The export** gives a subject's questions, or the selected ones, as CSV (UTF-8 with a
byte order mark): `subject, current_stem`, the import's columns with the answer written as
`answer_in_bank`, and the picture columns (`_image` blank, `_alt` filled). Correct the
file and send it back through Update; unchanged rows change nothing. A cell that begins
`=`, `+`, `-` or `@` is written with a leading `'` so a spreadsheet does not run it, and
the update takes it off again. A file over 2 MB must be split before it is sent back.

### The staged import

The import page (`/admin/practice/practicequestion/import/`, `static/practice-import/`) is
three steps on one page, built so a phone cannot break it:

1. **Add files.** One drop area and a Choose files button, for a CSV, a zip of pictures, or
   one zip with both. The page checks each file's kind and size (CSV 2 MB, zip 20 MB, each
   picture 500 KB, read from the zip's own directory), reads it into memory the moment it
   is chosen, and sends that copy in 512 KB pieces with a bar per file. Nothing is read from
   the device again, so a file moved or changed on the phone afterwards cannot fail the
   import (Android Chrome's `ERR_UPLOAD_FILE_CHANGED`, which the old form met on submit).
   A piece the network or the server drops is sent again by itself up to three times, then
   Retry carries on from it. A SHA-256 sent with the last piece (on https) proves the file
   arrived as it was chosen. A new file replaces the one it stands in for; the rest stay.
2. **Check.** The files wait for their uploader in `StagedImport` for 24 hours after the
   last file, then go (`manage.py clear_staged_imports`, nightly in `deploy/cron/classnode`,
   and at every visit). The import's own checks run on them, unchanged: new questions,
   skipped ones, subjects and topics, pictures, every row as it will show (20 at a time,
   the first 20 with thumbnails), and each
   problem by row and column with how to fix it (`Row 24, stem_image_alt: 218 characters,
   the limit is 200`), downloadable as a CSV. Nothing is changed or cut. Import is off while
   any problem is listed or nothing is new. A formula that will not draw is a problem like
   any other, found by the page as it draws the rows (`docs/maths.md`).
3. **Import.** The check runs once more and every row, its pictures and the import's record
   (`QuestionImport`) are saved in one transaction, or nothing is. The screen then says what
   was made and links to it (`?source_import=` on the list).

**Undo** (of an import that added questions; an update's is above). The page lists the last 20 imports: who, when, the files, and what each made.
Undo, asked twice, deletes only the questions that import created and the pictures no other
question names. Each question links to its import (`source_import`, empty for those there
before). Undo is refused, with the reason, once any of its questions has been put in a
practice paper (`first_served_on`, set by `practice.paper.draw`): the answers stay in the
candidate's browser, so being served is the most the server can know, and from then on a
candidate may have answered it. Retire those questions instead.

Every route of the import answers 403 to anyone signed in who is not a staff superuser
(signed out, the page asks to sign in), and every POST needs the CSRF token.

**Demo questions.** `python manage.py seed_practice_demo` adds three per subject, each
stem starting `DEMO:`, topic `Demo`, as drafts with no reviewer, so they are never served.
They are for tests and a fresh demo; real questions come through the admin.

## Pictures

A question's stem and each of its options may carry a picture: a diagram, a graph, a
labelled cell. Optional everywhere: a question without one is stored, sent and shown
exactly as before.

**In the CSV**, ten more columns, all optional and in any order beside the others:
`stem_image, stem_image_alt, option_a_image, option_a_image_alt, option_b_image,
option_b_image_alt, option_c_image, option_c_image_alt, option_d_image,
option_d_image_alt`. A file with only the twelve columns imports exactly as before.

- Each `_image` cell is blank or a **file name** in the zip (`cell-diagram.png`), matched
  ignoring case. No folder and no `..`.
- Each picture needs its **`_alt`**: what it shows, for a candidate who cannot see it, at
  most 200 characters. An `_alt` with no picture is a mistake and is refused.
- **An option with a picture may have no words.** Every option has words, a picture, or
  both, and the four must still differ. The model and the database hold both rules.

**The zip** is uploaded on the import page beside the CSV (or holds it), and is only
needed when the file names pictures.

| limit | |
|---|---|
| types | PNG, JPG, WebP, SVG, by the file's own bytes, not its name |
| one picture | at most 500 KB, and about 16 million pixels |
| the zip | at most 20 MB, as uploaded and as unpacked |
| names | the file names alone: a folder, `..` or a name twice in the zip is refused |

**Checked before anything is saved.** Every row, every picture a row names and every
file in the zip. A picture not in the zip, one with no description, a wrong type, one too
large, a folder or `..`, or a file in the zip that is not a picture: nothing is saved,
and the page lists each problem by row, or by file for one no row names.

**Kept as a school's CBT question picture is** (`practice/pictures.py`): through the one
upload service (`files.service`, kind `question_image`) in the public schema, drawn as a
WebP at most 960 px wide and one half as wide, with nothing of the original kept. A
picture named by several rows is kept once.

**SVG is drawn as a PNG on import** (`files/svg.py`), never kept or served as SVG. It is
cleaned first: no DTD entities, and out go scripts, event handlers, `foreignObject`,
`image`, animation, links (`a` keeps its text) and every reference outside the picture.
Then resvg draws it 640 to 960 px wide, and the PNG goes on as any other picture.

**On the page.** The stem's picture is under the stem and each option's inside its
option button, with its description as `alt`, its width and height set so the page keeps
its place, `loading="lazy"`, and a phone's half-width copy in `srcset`. Only the question
shown is drawn, so a picture is fetched when its question first shows, and the page as
opened weighs what it did. The result's review shows the same pictures. A picture that
cannot be fetched (offline before its question was shown) is said by its description in
its place and asked for again when the network is back; answering, the timer and the
submit never wait on one. A question whose picture is gone or could not be drawn is not
put in a paper. The route sends a picture only while a live question names it, and a
browser keeps it an hour.

## The page: start, sit, result

`static/practice/`, plain ES modules with no build step.

| module | what it is | loaded |
|---|---|---|
| `app.js` | the entry: Start, the mock's picker, the kept test, the counts | with the page |
| `ready.js` | Start's screens | with the page |
| `store.js` | the browser's copy (`localStorage`, or memory if refused) | with the page |
| `exam.js` | the exam screen's controller, the submit, the result | at Start |
| `states.js` | the exam screen and the result with its review | at Start |
| `paper.js` | the sums: score per subject and total, time used, the copied text | at Start |
| `sit/screen.js`, `sit/clock.js`, `sit/calculator.js` | **the school's exam screen**: timer, legend, calculator, submit question | at Start |

**The look and controls are `/sit/`'s.** The same classes (`sit/sit.css`) and, where the
markup is the same, the same functions (`sit/screen.js`, which `sit/states.js` now
imports and re-exports): timer, question card, flag for review, number grid and legend,
the phone's strip and foot bar, calculator, previous and next, and submit with
confirmation. The icons are one file for both, `templates/design/exam_icons.html`. What is
the practice's own: subject tabs and a grid of one subject at a time in the mock, and
the result.

**Offline.** Start fetches the paper (with its answers and explanations, because the test
is marked in the browser) and `exam.js` together. After that nothing needs the network:
every choice, flag and move is written to `localStorage` at once, a dropped connection
shows a line and changes nothing else, and submit and the result work offline. A reload
carries on where it was, on the deadline set at Start; one after the deadline submits as
the clock would have. At 00:00 the test submits itself with no question asked.

**The result.** Each subject out of 100 (the share right, rounded), a full mock's total
out of 400 (the sum), time used, Copy result (text ending `www.classnode.co/tools/cbt-practice/`),
the call to action for teachers linking `/cbt-software-for-schools/`, and every question
with the right answer, the candidate's answer and the explanation, filterable to the
wrong and blank ones.

## What is stored: a count, nothing else

`PracticeCount`: day, subject, mode, started, finished. A full mock counts once under
each of its four subjects. No address, device, cookie, time of day, answer, score or
name, and the route sets no cookie. A count that cannot be sent waits in the browser
and goes with the next. Not rate limited: limiting would mean keeping an address, and a
count is worth less than that promise.

## Speed

The page as opened is under the 170 KB budget: HTML, the site's and the exam screen's
stylesheets, the fonts, and `app.js` with its static imports. The exam screen and its
result come at Start with the paper, through the same import map, so a deploy cannot hand
a browser a stale module (`practice/tests/test_pages.py`, `TheSpeedBudgetTests`).

## Tests

- `practice/tests/`: separation, only live served, selection and shuffle, counts and
  privacy, the admin and the CSV import, the demo seed, and the pages (titles, JSON-LD,
  FAQ, sitemap, `llms.txt`, words, dashes, budget). `test_pictures.py`: the import with
  and without the picture columns, every refusal, SVG never served, the paper and the
  picture route, and the admin's previews. `test_import_staging.py`: the staged import,
  upload to undo, and who may use it.
- `tests/js/practice_import.test.js` (`npm test`): the import page's checks before
  sending, the pieces and their retries, and its screens.
- `tests/js/practice.test.js` (`npm test`): the sums, the screens, and the page against a
  fake site: the network dropping mid-test, a reload, the clock running out, and that
  only counts are ever sent; pictures on the exam screen and the result, and a picture
  that cannot be fetched offline.
- `tests/ui/cbt_practice.test.js` (`npm run screens`): a real browser at 320px with text
  at 130%, the network cut mid-test, and a reload.
