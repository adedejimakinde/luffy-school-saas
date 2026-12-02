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

The subjects, their titles, intros and questions and answers are `practice/subjects.py`.
The pace is the UTME's: 180 questions in 2 hours is 40 seconds a question, and a
one-subject test keeps it. A subject with fewer live questions than its count gives what
it has, at the same pace; a subject with none says so at Start.

## When a subject is public

A subject page is public only with enough **live** questions (drafts and retired ones do
not count): `PRACTICE_MIN_LIVE_QUESTIONS`, 80, and `PRACTICE_MIN_LIVE_QUESTIONS_ENGLISH`,
120 for Use of English (`settings.py`, or the environment variable of the same name).
`practice/availability.py` counts them with one query, so every place below agrees and a
subject that falls under the number is out at the next request.

- **Below the number** the subject's page still answers for anyone with the link, but says
  noindex (head and `X-Robots-Tag`), and it is left out of `sitemap.xml`, `llms.txt`,
  `llms-full.txt`, the `/tools/cbt-practice/` list and the other subjects' links.
- **The mock** offers only subjects that meet the number, and the paper route refuses a
  mock naming one that does not. The mock page is public only when it can be sat: English
  and at least three other subjects. Otherwise it is noindex, unlisted, and not linked.
- The choice page, `/tools/cbt-practice/`, is always public.
- Tests: `practice/tests/test_threshold.py`, at 79 and 80, 119 and 120, and the setting.
  The site's other tests run with both numbers at 0 (`SiteSetUp`, `BlogSetUp`), so they
  need no questions in the bank.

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
- **Import CSV** (`practice/importing.py`): a header row naming the columns
  `subject, topic, stem, option_a, option_b, option_c, option_d, answer, explanation,
  reviewer, reviewed_on, status`, in any order. Subject is the name or the slug, answer
  A to D, date `2026-12-02` or `02/12/2026`, blank status is draft. Every row is checked
  first: one bad row saves nothing and the page lists each problem by row. A row whose
  subject and stem are already in the bank is skipped, so a file can be imported twice.

**Demo questions.** `python manage.py seed_practice_demo` adds three per subject, each
stem starting `DEMO:`, topic `Demo`, as drafts with no reviewer, so they are never served.
They are for tests and a fresh demo; real questions come through the admin.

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
  privacy, the admin and the CSV import, the demo seed, the threshold, and the pages
  (titles, JSON-LD, FAQ, sitemap, `llms.txt`, words, dashes, budget).
- `tests/js/practice.test.js` (`npm test`): the sums, the screens, and the page against a
  fake site: the network dropping mid-test, a reload, the clock running out, and that
  only counts are ever sent.
- `tests/ui/cbt_practice.test.js` (`npm run screens`): a real browser at 320px with text
  at 130%, the network cut mid-test, and a reload.
