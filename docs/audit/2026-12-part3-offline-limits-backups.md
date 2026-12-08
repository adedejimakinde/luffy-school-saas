# Classnode audit, part 3: offline writes, rate limits, uploads, backups, database role

Date: 7 December 2026. Read and run against `main` at `87422c9` (#378).

**Findings only.** No application code, setting, workflow or deployment file was
changed. The only additions are:

- the proof tests named under each finding;
- `tests/known_gaps.py`;
- `docs/restore.md`, the restore runbook check 7 asked for.

Production was not touched. Every check here ran locally, against Postgres in this
container. Where a check needs the server, the finding says **needs server check**,
and section 5 gives Deji the exact read-only commands.

Part 1 (`docs/audit/2026-11-security-and-correctness.md`) numbered its findings F-01
to F-16. Part 2 numbered G-01 onwards. This part numbers H-01 onwards.

**How the proof tests are marked.** The brief asked for
`pytest.mark.xfail(strict=True, reason="H-xx")`. This repository runs its tests with
Django's unittest runner (`manage.py test`, `scripts/run-tests.sh`), not pytest, so
a pytest marker would be ignored and the test would simply fail CI. Each proof test
is therefore marked `@known_gap("H-xx")` instead (`tests/known_gaps.py`). That
decorator wraps `unittest.expectedFailure`, which is strict in the same way:

- an unexpected pass fails the run;
- so when the fix lands, the marker must be removed;
- the test then becomes the fix's acceptance test.

`AUDIT_SHOW_GAPS=1 python manage.py test <module>` runs them unmarked and shows the
real failure. Checks that held are kept as ordinary passing tests beside them.

Every test that touches marks, attendance, CBT answers, fees, results or isolation
runs at **two schools** (St Mary's and Grace Academy) through the real routes
against Postgres.

## 1. Summary

| ID | Severity | Issue | Effort | Model |
| --- | --- | --- | --- | --- |
| H-01 | High | A mark that was cleared and entered again restarts at version 1, so a stale queued edit or a resent clear overwrites or deletes the new mark, and nobody is told. **Fixed in PR #380** | M | Opus |
| H-02 | Medium | Nothing reconciles what phones sent against what the server kept; a refused or lost queued write leaves no trace on the server | M | Opus |
| H-03 | Medium | CBT: an answer the server cannot read is neither acked nor refused, and a submit with over 500 queued choices records the first 500, closes the attempt, and the computer deletes the rest. **Fixed in PR "Audit part 3: H-03, H-04 and sync conflicts"** | M | Opus |
| H-04 | Low | Register: a child the phone showed and marked, who has since left the class, appears in no list of the server's answer, so the teacher is not told the mark was not written. **Fixed in PR "Audit part 3: H-03, H-04 and sync conflicts"** | S | Opus |
| H-05 | High | No limit on slow or concurrent requests anywhere: four slow unauthenticated uploads tie up all four Gunicorn workers and stop every school (proven locally) | M | Sonnet |
| H-06 | Medium | No per-account or per-address limit on uploads, signed-in APIs, PDF builds, CBT sync or the practice counter; upload size is checked only after the whole body arrives; the address limits may all count one Cloudflare address (**needs server check**) | M | Sonnet |
| H-07 | Medium | The weekly restore drill counts one school, saves no counts with each backup, keeps no history, does not email on failure, does not check disk first, and has never been tried against a broken backup | M | Sonnet |
| H-08 | Medium | No restore has ever been timed or recorded, so recovery time is unknown (**needs server check**) | S | Sonnet |
| H-09 | Low | Class broadsheets and class ID-card PDFs, kept on disk for one day, go into the media backup and stay in B2 for up to 12 months | S | Sonnet |
| H-10 | High | The app connects as a Postgres superuser that owns every table, so it can switch off, drop or walk round the fee-ledger and gradebook guards (**needs server check** to confirm on the live role) | L | Opus |
| H-11 | Medium | Part 1's F-06 is half open: the database trigger that stops released marks being edited still keys on the conduct ratings table, so a child's released mark can be edited at a school with conduct switched off after the child changes class. **Fixed in PR #380** | S | Opus |

Part 1 findings re-verified (section 4): F-10, F-11, F-12, F-14, F-15 and F-16 are
**still open**. F-13 is **still open**, though the code now records it as a deliberate
choice. The F-06 trigger was **still open** (H-11), and is fixed in PR #380.

## 2. What each check found

### Check 1. Every offline write path

There are three outboxes and one counter. Nothing else in `static/` queues a write
(`grep -rln outbox static`; the only browser storage is in `static/web/store.js`,
`static/web/snapshots.js`, `static/sit/` and `static/practice/store.js`).

| what | where it waits | how it is sent | duplicate guard |
| --- | --- | --- | --- |
| **Marks**, one per cell | IndexedDB `luffy-marks-outbox` (`static/web/store.js`, `static/marking/outbox.js`) | `PUT /api/gradebook/assessments/{a}/scores/{child}/` with `{value, expected_version, key}`. A cleared box is `DELETE …?expected_version=n` with **no key** (`static/marking/api.js:133`) | `SyncReceipt` on `key` (`sync/receipts.py`), plus the version check in the `UPDATE`'s `WHERE` (`gradebook/services.py`, `_update_the_mark_shown`) |
| **Attendance registers**, one per class per day | the same IndexedDB (`static/register/outbox.js`) | `PUT /api/attendance/classes/{g}/terms/{t}/{day}/` with `{absent_ids, shown_ids, base, key}`. The server merges child by child (`attendance/services.py:259-410`) | `SyncReceipt` on `key`; `base` makes a change since the phone's copy a per-child conflict |
| **CBT answers and events** | IndexedDB on the exam computer (`static/sit/outbox.js`), with a sequence number per session | `POST /sit/api/sync/` and `POST /sit/api/submit/` with `{answers:[{seq,item,chosen,chosen_at}], events}` (`static/sit/api.js:40-42`). The server reads at most `MAX_BATCH = 500` (`cbt/sitting.py:145`, `:816`, `:835`) | a unique `(session, client_seq)` (`cbt/models.py:142`) |
| **Practice counts** ("started", "finished") | `localStorage` (`static/practice/store.js`) | `POST` to the practice `count` URL, one at a time, dropped after any answer below 500 (`static/practice/app.js:72-91`) | none. A resend can count twice; it is an anonymous tally, not a school's record |

Offline copies of pages (`static/web/snapshots.js`) are read-only. They are covered
by F-15 in section 4.

### Check 2. Offline mark conflicts

**What held** (passing tests in `sync/tests/test_audit3_offline_marks.py`):

- **Two queued edits of one cell from the same version** (two teachers, or one
  teacher on two phones). The first to arrive is kept. The second gets a 409 naming
  the server's value, and the page shows both values for the teacher to choose
  (`static/marking/app.js:111-119`).
- **A queued edit after the class's sheet was submitted.** It is refused with a 423
  and a sentence: "…its marks are part of what is being reviewed and cannot be
  changed. Ask for the sheet to be sent back if one is wrong." Meanwhile Grace's
  queued edit for its own class lands with a 200: one school's chain does not block
  another's.
- **A queued edit after release** is refused with a 423. So is a queued clear.
- **A refused write leaves no `SyncReceipt`**, so a resend is refused again rather
  than answered "already done".

**What did not:** H-01. The design keys a conflict on a version number, not on the
value the edit replaced. The version restarts at 1 when a mark is cleared and
entered again. The safe design in the brief (each queued edit carries the value it
replaced) would have caught both cases in H-01.

### Check 3. Duplicates and gaps

| | marks | registers | CBT answers |
| --- | --- | --- | --- |
| (a) the same batch sent twice | **holds**: one score, the value that landed | **holds**: one register, one mark per child, one receipt | **holds**: each `(session, seq)` once |
| (b) cut off part way, then sent again | **holds**: each mark once | **holds**: three days, each register once, each child once per day | **holds**: each answer once, in order |
| (c) per-record answer; phone clears only what landed | **holds**: one request per cell; 200, 409 or 423 per cell, and the outbox drops an entry only on its own answer | **partly**: per child (`present`, `absent`, `conflicts`, `not_on_the_roster`, …), **except a child who left the class (H-04)** | **partly**: acked or refused by `seq`, **except an unreadable answer, and anything past 500 on submit (H-03)** |

The tests are:

- `sync/tests/test_audit3_offline_marks.py`, class `AQueuedRunOfMarksSentAgainTests`;
- `attendance/tests/test_audit3_offline_registers.py`;
- `cbt/tests/test_audit3_offline_answers.py`.

A clear (DELETE) sent twice was **not** safe. It is part of H-01, fixed in PR #380.

### Check 4. Sync reconciliation

There is none. H-02 records it, with a design.

### Check 5. Rate limiting

**What held.** These limits exist and their tests pass: 244 tests across
`accounts`, `results` (checker), `cbt` (door) and `website`, run locally.

| door | per account or identifier | per address | where |
| --- | --- | --- | --- |
| sign in | 10 failures / 15 min | 50 / 15 min | `settings.py:597-602` |
| guardian sign in by phone | 10 / channel | (sign-in bucket) | `settings.py:618` |
| password reset | 5 / hour / account | 20 / hour | `settings.py:671-673` |
| result checker | 10 failures / admission number | 50 | `settings.py:632-636` |
| CBT door | 10 failures / admission number | 100 | `settings.py:648-652` |
| verification codes | 5 / channel | 200 / school | `settings.py:695-699` |
| public demo form | | 5 / hour | `website/views.py:355`, `settings.py:150` |

**What did not:**

- The Caddyfile has no rate limit, no `request_body` size limit and no buffering
  (`deploy/caddy/Caddyfile:49-59`).
- Gunicorn runs 4 sync workers with a 60 s timeout (`Dockerfile:78`).
- Everything else is open. See H-05 and H-06.
- Part 1's F-09 is still open for the result checker and the password door. A
  classmate can use up a victim's failure allowance there.

### Check 6. Uploaded files

**What held:**

- **On disk, by school.** Files live under `/srv/classnode/media/<schema>/`
  (`files/storage.py`).
- **Keys are not guessable.** Each key is `secrets.token_hex(16)`
  (`files/models.py:37`).
- **Served by a check, not a path.** Django decides whether a file may be sent and
  answers with `X-Accel-Redirect`, built from the current school's schema only.
  Caddy has no route that serves `/srv/media` directly (Caddyfile comment at
  lines 41-47). The 37 tests for file isolation, photo access and made files pass
  at two schools.
- **Type and size are checked on the server.** The type comes from the file's
  bytes, and each kind has its own `max_bytes` (`files/kinds.py`,
  `files/service.py:155-164`).
- **Images are re-encoded and compressed** to WebP or AVIF.
- **There is a per-school quota** of 1 GB (`files/service.py:101`).
- **Uploads are refused near a full disk**: once it is 90% full
  (`files/service.py:111`). An hourly `check_storage` cron alerts.
- **In the nightly backup.** restic at 01:45 UTC (`deploy/cron/classnode`,
  `deploy/media-backup.sh:104-105`).

**What did not:**

- The size limit is checked after the whole body is received (H-06).
- One-day files go into the 12-month backup (H-09).

### Check 7. Backups and restore

**What the nightly backup holds.** Two things:

- **The whole Postgres cluster.** A WAL-G base backup at 00:30 UTC, plus WAL
  archived every minute. It covers `public` and every school's schema. Kept 7
  nightly, 4 weekly and 12 monthly.
- **Every uploaded file.** restic at 01:45 UTC. Kept 14 daily, 8 weekly and 12
  monthly.

Both are encrypted, both go to B2, and the full table is in `docs/restore.md`.

**What it does not hold:**

- Redis (queued jobs only);
- Caddy's certificates (re-issued);
- `/etc/classnode/*.env`;
- incoming and half-written uploads;
- a class's printed report cards.

**The restore itself was not run.** This session has no access to the server or to
B2, and the brief forbids touching production. `docs/restore.md` now holds the exact
steps:

- disk check first, stop past 70%;
- per-school live counts;
- restore into the scratch `restore-db` server, never production, timed;
- compare every school;
- drop the scratch server;
- record the result.

**No restore time exists to record** (H-08).

### Check 8. Scheduled restore drill

A weekly drill exists. `deploy/restore-check.sh` runs Sunday at 02:00. It restores
into `restore-db`, compares counts with `verify_restore`, and checks in to Sentry's
`restore-check` monitor. It falls short of the brief in six ways (H-07), and H-07
gives a design.

### Check 9. Database account

The app connects as `classnode`. That is the Postgres image's `POSTGRES_USER`
(`deploy/production.env:29`), which the image creates as a superuser. It owns every
schema and table, and the same role runs migrations (`deploy/deploy.sh:81`). The
proof tests show it can switch the guards off (H-10). H-10 proposes a least-powerful
app role and a separate migration role, with SQL.

### Check 10. Part 1 re-verified

See section 4. The F-06 trigger is H-11.

## 3. Findings

### H-01. A cleared and re-entered mark reuses version 1, so stale queued writes land silently (High)

**Status.** Fixed in PR #380. A clear now leaves a `ClearedMark` at the cleared
version plus one, and the next mark starts above it, held by a trigger
(`gradebook/migrations/0007_a_marks_version_never_repeats`). A stale edit or resent
clear is a 409 saying "conflict" with both values, the server keeps its value, and
`ScoreConflict` records the refusal. The two proof tests are ordinary tests now;
`gradebook/tests/test_versions_never_repeat.py` holds the rest. The "better still"
below (each queued write carrying the value it replaced) was not needed and is not
done.

**What is wrong.** After a mark is cleared and entered again, a queued edit or a
resent clear from before the clear still matches its version number, so it
overwrites or deletes the new mark with a 200, and neither teacher is told.

**Evidence:**

- `gradebook/models.py:237`: `version = models.PositiveIntegerField(default=1)`.
  A clear deletes the row (`gradebook/services.py`, `clear_score`), so the next
  entry is a new row at version 1.
- `gradebook/services.py`, `_update_the_mark_shown`, puts only the version in the
  `UPDATE`'s `WHERE`. It does not use the value the phone replaced.
- `gradebook/api.py`, `clear_score`, takes no idempotency key.
  `static/marking/api.js:133` says so: "DELETE, which names no key".
- The outbox resends any write whose answer did not arrive.

Both proof tests fail, at both schools:

```
AUDIT_SHOW_GAPS=1 python manage.py test sync.tests.test_audit3_offline_marks
test_a_mark_cleared_and_entered_again_is_not_overwritten_by_a_stale_edit
    AssertionError: Lists differ: [17] != [12]          (St Mary's and Grace)
test_a_resent_clear_does_not_take_back_somebody_elses_new_mark
    AssertionError: Lists differ: [] != [18]            (St Mary's and Grace)
```

**How to reproduce.** Two teachers, A and B, who may both mark the paper.

1. A's phone shows a child's mark of 10 at version 1. A goes offline and changes
   it to 17.
2. B clears the 10 and enters 12. That is a new row at version 1.
3. A reconnects. The queued 17 arrives with `expected_version=1`, matches, and
   replaces the 12. Both teachers see a 200.

The second case:

1. A clears the 10. The clear lands, but its answer is lost.
2. B enters 18, at version 1.
3. A's outbox resends the clear with `expected_version=1`. The 18 is deleted.

The tests are in `sync/tests/test_audit3_offline_marks.py`, class
`TwoOfflineEditsOfOneMarkTests`, the two `@known_gap("H-01")` tests.

**Proposed fix.** Do both of these:

1. **Make versions never repeat** for one (assessment, child). Either:
   - keep the row on clear (`value = NULL`, `version + 1`) instead of deleting it;
   - or take the next version from a per-cell counter that survives the delete.

   This alone closes both tests.
2. **Give the clear an idempotency key**, the same as a save. Send it in the body
   or in an `Idempotency-Key` header, and record a `SyncReceipt`. Then a resent
   clear is answered "already done" rather than run again.

Better still, and matching the brief's safe design: have every queued write carry
the value it replaced (`was`), as well as the version. The server compares both.
On a mismatch it keeps the server's value and answers 409 with both values. The
page already shows the 409 that way.

**Effort:** M. **Model:** Opus (marks, data loss).

### H-02. No reconciliation between what phones sent and what the server kept (Medium)

**What is wrong.** Nothing on the server can say which queued marks or registers a
device sent, which were refused, or which never arrived, so a lost or refused
offline write cannot be found after the fact.

**Evidence:**

- `docs/offline.md:34` and `:516`: "OPEN-4, a 'pending on a device' signal: None
  in v1."
- A refused write leaves nothing. The marks test
  `test_after_submission_it_is_refused_with_a_sentence` shows no `SyncReceipt`
  survives a 423, by design (`docs/operating-rules.md`, rule 8). The only record
  of the refusal is the sentence shown on the phone, and only while that page is
  open.
- There is no management command or admin page that lists sync outcomes
  (`ls */management/commands/`; `sync/` has only receipts and the worker).

**How to reproduce:**

1. A teacher queues marks offline.
2. The class is submitted.
3. The teacher reconnects, sees "Ask for the sheet to be sent back", and closes
   the page.
4. Afterwards, ask the server which marks that teacher tried to enter. It cannot
   say.

The same happens with a phone lost while it still holds an outbox. No one knows
what was on it.

**Proposed fix (design).**

1. **A `SyncOutcome` table**, tenant-side. Write one row for every queued write
   that is refused (423 or 409) or conflicted. Record the key, the kind (mark or
   register), the target, the value sent, the value kept, the reason, the user,
   the device id and the time. Write it in its own transaction, so a refusal's
   rollback does not take it with it. That keeps rule 8: the refusal itself
   changes nothing, but its outcome is recorded.
2. **A device report.** On each sync the outbox posts a small manifest: device id,
   user, number of entries pending, and the oldest pending entry's age. The server
   keeps the latest per device.
3. **`manage.py sync_report --school <slug> --term <id>`.** It lists:
   - refused and conflicted writes not since resolved;
   - devices with pending entries older than a day;
   - duplicate receipts (there should be none);
   - marks or registers whose receipt exists but whose row does not.

   It exits non-zero if any are found.
4. **An admin page "Unsent and refused changes"** for the principal and the VP.
   It shows the same lists per class, with "resolved" buttons.

**Effort:** M. **Model:** Opus (marks and attendance data).

### H-03. CBT: unreadable answers are never answered, and submit drops choices past 500 (Medium)

**Status.** Fixed in PR "Audit part 3: H-03, H-04 and sync conflicts". Every answer in
a sync or submit is answered by sequence number in `results` as `applied`, `duplicate`
or `refused` with a reason; an unreadable one is refused `unreadable` (still in `acks`,
so the computer drops it) and counted on the attempt's log as a new `unreadable` event
(`cbt/migrations/0007`). A sync reads `MAX_BATCH` and names the rest `unread`; the
computer sends no more than that per sync. A submit reads every answer up to
`MAX_SUBMIT` (10,000); past that it is a 413 before anything is written or closed, and
the computer sends a batch by sync and submits again. On a submit's 200 the computer
drops only what was answered by number, and the finished screen counts anything left.
**Not changed, and still open:** `keep()` emptying `pending` when another session
starts, and a 401 clearing the outbox. Both still delete answers the school never
confirmed; neither can simply keep them (the old session's cookie is gone, and the
next student on a shared computer must not inherit them), so the remedy needs a
decision. No issue is open for it yet: one should be (operating rules, "Track anything
found-but-not-fixed in a GitHub issue").

**What is wrong.** An answer the server cannot read gets neither an ack nor a
refusal. A submit carrying more than 500 queued choices records only the first 500
and closes the attempt, and the exam computer then deletes the rest, which include
the student's final answers.

**Evidence:**

- `cbt/sitting.py:715-759`: `_record_answer` returns `None` for an unknown item,
  an option not on the paper, or a bad time, and is then left out of both `acks`
  and `refused`.
- `cbt/sitting.py:145`: `MAX_BATCH = 500`. Line 816 reads
  `sorted((answers or [])[:MAX_BATCH], …)`, so anything past 500 is ignored.
- `static/sit/app.js:348-393`: `finish` calls `forget()` after a 200 from
  submit. `forget()` clears the whole outbox (`static/sit/app.js:255-264`).

Proof tests, both failing at both schools:

```
AUDIT_SHOW_GAPS=1 python manage.py test cbt.tests.test_audit3_offline_answers
test_an_answer_the_school_cannot_read_is_refused_by_number
    AssertionError: 2 not found in [1]
test_a_submit_with_more_than_max_batch_choices_reads_every_one
    AssertionError: 500 != 501
```

There are two more ways the computer clears unsent answers without the server
having them:

- `static/sit/outbox.js:98-110`: `keep()` empties `pending` when a new session of
  the same attempt starts on that computer.
- A 401 on sync or submit also calls `forget()` (`static/sit/app.js:311-313`,
  `:382-384`).

**How to reproduce:**

1. Start a sitting.
2. Send `sync/` with `[{seq:1, item:<real>, chosen:1}, {seq:2, item:<real>, chosen:99}]`.
3. The answer says `acks: [1]` and `refused: []`. Seq 2 is resent on every sync
   until submit, then forgotten.

For the second gap:

1. Stay offline and make 501 choices.
2. Submit.
3. The answer is 200 `closed: true` with acks up to 500, and the 501st choice is
   not counted.

The tests are in `cbt/tests/test_audit3_offline_answers.py`.

**Proposed fix:**

- **Refuse by number.** Put every answer that is not recorded into `refused` with
  its `seq` and a reason. The computer then drops it and the invigilator log
  shows it.
- **Read everything on submit**, in chunks, under the same lock. Or refuse a
  submit whose batch is over `MAX_BATCH` with a 413-style "send the rest first",
  without closing the attempt. The outbox already sends in batches on `sync/`.
- **Clear only what was acked.** On a submit 200, have `finish` drop only the
  acked sequence numbers, and keep and report any left over.
- **Do not empty `pending` in `keep()`** while it holds unacked answers. Send them
  first, under the old session if the server still accepts it, or show the
  invigilator a count of answers that could not be sent.

**Effort:** M. **Model:** Opus (exam results).

### H-04. Register: a child who left the class is not named in the answer (Low)

**Status.** Fixed in PR "Audit part 3: H-03, H-04 and sync conflicts".
`not_on_the_roster` is now every child sent (`shown_ids` or `absent_ids`) who is not on
the roster, and `refused` names each with what the teacher sent and the reason "left
the class". The phone keeps it as "Not saved, left the class: …" until dismissed.

**What is wrong.** A register taken offline names a child as present, and that
child is moved to another class before it arrives. That child is not written and
appears in no list of the answer, so the phone treats the register as fully
landed.

**Evidence:**

- `attendance/services.py:312` reports `not_on_the_roster` only for children in
  `absent_ids`. A child in `shown_ids` who is no longer on the roster drops out
  silently (`_merge_register`, `:342-410`).

The proof test fails at both schools:

```
AUDIT_SHOW_GAPS=1 python manage.py test attendance.tests.test_audit3_offline_registers
test_every_child_the_phone_sent_is_accounted_for
    AssertionError: 37 not found in [35, 36, 34]   (St Mary's)
    AssertionError: 44 not found in [43]           (Grace)
```

**How to reproduce.** This is `attendance/tests/test_audit3_offline_registers.py`,
`test_every_child_the_phone_sent_is_accounted_for`.

1. Draw a register on the phone.
2. Move one child to another class.
3. Send the register with that child shown and present.
4. The answer's lists (`present`, `absent`, `appeared`, `not_on_the_roster`,
   `marked_elsewhere`, `untouched`, `already`, `conflicts`) do not contain that
   child.

The harm is small. A present mark that was not written leaves the child "not
marked", not absent. But the teacher is not told.

**Proposed fix.** Compute `not_on_the_roster` from `shown_ids | absent_ids`, not
`absent_ids` alone. Add a test that every id sent is in exactly one list.

**Effort:** S. **Model:** Opus (attendance).

### H-05. Slow or concurrent requests can stop every school (High)

**What is wrong.** Nothing limits how long a client may take to send a request or
how many requests one address may hold open, and the app has only four
single-threaded workers. So four slow unauthenticated uploads make the app
unresponsive for every school until they time out.

**Evidence:**

- `Dockerfile:78`:
  `gunicorn … --workers 4 --timeout 60`, using the default sync worker class.
  Each worker serves one request at a time, including while it reads the body.
- `deploy/caddy/Caddyfile:49-59`: `reverse_proxy web:8000` has no
  `request_buffers`, no `request_body { max_size }`, no rate limit, and no
  connection limit. Caddy 2 streams the body to the upstream as it arrives
  (`request_buffers` defaults to 0), so a slow client holds a Gunicorn worker.
  (**Needs server check:** confirm the running Caddy's version and that nothing
  in front buffers; see section 5.)
- The test, run locally against Gunicorn with the production command line and the
  production settings (`/tmp` script reproduced below):

  ```
  4 slow uploads open: a page at another host answered TimeoutError('timed out') after 30.0s
  ```

  Four connections to `POST /` on the public site send their headers, with a
  CSRF cookie and `Content-Length: 100000000`, then one byte a second. During
  that, a plain `GET /` for another host (`app.classnode.test`) got no answer for
  30 s. No sign-in is needed. The Gunicorn `--timeout 60` frees a worker only
  after 60 s, and the client can simply reconnect.

**How to reproduce (locally only, never against production):**

```bash
# terminal 1, against a local migrated database
gunicorn wsgi:application --bind 127.0.0.1:8011 --workers 4 --timeout 60
# terminal 2
python3 - 4 <<'EOF'
import socket, sys, time, threading, urllib.request
N = int(sys.argv[1]); PORT = 8011
def slow():
    s = socket.create_connection(("127.0.0.1", PORT))
    s.sendall(b"POST / HTTP/1.1\r\nHost: www.classnode.test\r\nReferer: https://www.classnode.test/\r\n"
              b"Cookie: csrftoken=abcdefghijklmnopqrstuvwxyzABCDEF\r\n"
              b"Content-Type: multipart/form-data; boundary=x\r\nContent-Length: 100000000\r\n\r\n")
    try:
        for _ in range(40): s.sendall(b"a"); time.sleep(1)
    except OSError: pass
[threading.Thread(target=slow, daemon=True).start() for _ in range(N)]
time.sleep(2); t0 = time.time()
try: code = urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}/", headers={"Host": "app.classnode.test"}), timeout=30).status
except Exception as e: code = repr(e)
print(f"{N} slow uploads open: answered {code} after {time.time()-t0:.1f}s")
EOF
```

**Proposed fix:**

1. **In the Caddyfile**, inside `reverse_proxy`, set `request_buffers 1MiB` so
   small bodies arrive whole before a worker is taken. In the site block, add
   `request_body { max_size 60MB }` (above the largest `files.kinds` limit).
   Set `servers { timeouts { read_body 30s read_header 10s } }` in the global
   options.
2. **Per-address connection and rate limits at the edge.** Use the
   `caddy-ratelimit` module (the image is already custom-built:
   `scripts/caddy-image.sh`) or Cloudflare rules.
3. **Gunicorn:** move to `--worker-class gthread --threads 4`, or use more
   workers, so one slow request does not hold a whole worker. Set a
   `--graceful-timeout`.

**Effort:** M. **Model:** Sonnet.

### H-06. Rate-limit gaps on uploads, signed-in APIs, PDFs, CBT sync and the practice counter (Medium)

**What is wrong.** Only the sign-in style doors in check 5 are limited. A signed-in
user, or anybody for the public practice counter, can send as many uploads, PDF
builds, API calls and CBT syncs as they like. The upload size is enforced only
after the whole body has been received.

**Evidence:**

- `grep -rln "throttl\|too_many" --include=*.py` finds limits only on the doors
  listed in check 5: sign-in, guardian codes (`api.py:750`), the checker
  (`results/card_api.py:1757`), the exam and score doors (`cbt/sitting.py:349`),
  password reset and the demo form (`website/views.py:355`).
- There is none on:
  - `files` uploads (`files/views.py`, `files/service.py:183` `accept`);
  - the PDF routes (the card PDF, `results/class_print.py`,
    `results/broadsheet_files.py`, `idcards/`);
  - the gradebook, attendance and fee APIs;
  - `POST /sit/api/sync/` (`cbt/sit_views.py`);
  - the practice `count` view (`practice/views.py:232-256`, `csrf_exempt`,
    anonymous, no limit). Anyone can inflate the public practice counts
    (`practice/paper.py:84`).
- `files/service.py:155-164`: `check()` compares `upload.size` with
  `profile.max_bytes`, after Django has already written the whole body to a
  temp file. `settings.py` sets neither `DATA_UPLOAD_MAX_MEMORY_SIZE` nor any
  body limit, and Caddy sets none (H-05). So a 2 GB upload is fully received and
  written to `/tmp` before it is refused.
- The per-school quota (`files/service.py:101`) and the 90% disk stop (`:111`)
  limit what is *kept*, not what is sent or processed.
- **F-09 is still open** for the result checker and the password door:
  `CHECKER_MAX_FAILURES_PER_ADMISSION_NUMBER` (`settings.py:632`) and
  `SIGN_IN_MAX_FAILURES_PER_IDENTIFIER` still count the victim's identifier, not
  the guesser.
- **Needs server check.** `deploy/production.env:23` sets `TRUSTED_PROXY_COUNT=1`.
  `accounts/throttling.py:99-130` then takes the last `X-Forwarded-For` entry,
  which is the address Caddy saw. If the DNS records are **proxied through
  Cloudflare** (orange cloud), that address is a Cloudflare edge. Then every
  per-address bucket is shared by thousands of users, and 50 failed sign-ins from
  anyone close sign-in by address for everyone on that edge. The repository uses a
  Cloudflare API token (`docs/first-day.md:386`), but whether the records are
  proxied is a dashboard setting. See section 5.

**How to reproduce:**

1. Signed in as a teacher, loop
   `POST /api/files/…` with a file just under the kind's limit, or
   `GET` a class broadsheet PDF.
2. Nothing slows it.

For the counter: loop `curl -X POST -H 'Content-Type: application/json' -d
'{"event":"started","mode":"…"}' https://<host>/<practice count url>`.

For size: send a multipart upload of 1 GB to an upload route. The 413 arrives only
after the last byte.

**Proposed fix:**

1. **A small per-user and per-address limiter** in `accounts/throttling.py`
   (it already has the cache-backed buckets), applied as a decorator:
   - uploads: 60 / hour / user;
   - PDF builds: 30 / 10 min / user;
   - CBT sync: 1 / second / session;
   - practice count: 30 / hour / address.
2. **Size before the body is read.** Set `request_body max_size` in Caddy (H-05).
   Also check `CONTENT_LENGTH` against the kind's `max_bytes` before reading
   `request.FILES`.
3. **F-09:** count checker and password failures per (identifier, address), as
   was done for the exam door in PR #351.
4. **If Cloudflare proxies:** set `trusted_proxies cloudflare` in Caddy (the
   `caddy-cloudflare-ip` module), or read `CF-Connecting-IP` only from Cloudflare
   ranges, and set `TRUSTED_PROXY_COUNT=2`.

**Effort:** M. **Model:** Sonnet.

### H-07. The weekly restore drill falls short of what it must prove (Medium)

**What is wrong.** The Sunday drill restores and compares one school only, keeps no
record of past runs, alerts only through Sentry, does not check disk first, and has
never been shown to fail on a bad backup.

**Evidence:**

- **One school.** `deploy/restore-check.sh` runs
  `verify_restore --print-counts ${RESTORE_CHECK_SCHOOL:+--school …}`, then
  `--expect-counts` once. `schools/restore_check.py:97` (`pick_school`) chooses
  that one school, or else the first by slug. The other schools' counts are never
  compared. Their schemas and migrations are checked, their rows are not.
- **Counts are not saved with each backup.** The live counts are taken at drill
  time, not at backup time. So a drill run days after a backup compares against
  rows written since, and leans on `tolerance = max(10, expected // 100)`
  (`schools/restore_check.py:77`).
- **No history.** The output goes to `/var/log/classnode-restore-check.log`
  (`deploy/cron/classnode`). No date, duration or result is stored anywhere a
  person or the app can read.
- **No email.** Failure reaches only Sentry's `restore-check` monitor
  (`schools/management/commands/verify_restore.py:26-35`), if `SENTRY_DSN` is set.
  `hello@classnode.co` is emailed by the media backup's alert path
  (`deploy/media-backup.sh:36`), but not by this drill.
- **No disk check.** `restore-db`'s volume is on the root disk
  (`deploy/compose.yml`, `restore-data`). The script does not check free space
  before fetching a whole cluster.
- **Never tested broken.** No test or documented step runs the drill against a
  deliberately damaged backup.

**How to reproduce.** Read `deploy/restore-check.sh` and `schools/restore_check.py`.
At two schools, a drill with `RESTORE_CHECK_SCHOOL` unset compares only the first
slug's tables.

**Proposed fix (design):**

1. **Save counts at backup time.** After `classnode-backup` finishes at 00:30, run
   `verify_restore --print-counts --all-schools` and save the JSON beside the
   backup:
   - as a `backups_snapshot` row (date, backup name, per-school counts);
   - and as a small object in B2 next to the base backup.

   Taking the counts and the backup in the same minute shrinks the tolerance
   needed.
2. **`manage.py restore_drill`**, weekly, replacing `restore-check.sh`:
   1. check the root disk and stop if the restore would pass 70% (the formula in
      `docs/restore.md` step 1);
   2. bring up `restore-db` from that night's backup;
   3. compare **every** school against the saved counts;
   4. drop the scratch server;
   5. record date, backup name, restore seconds, compare seconds, schools
      compared, and pass or fail in a `RestoreDrill` table in `public`, shown on
      the platform admin page.
3. **On any failure, or a missed run**, email `hello@classnode.co` through the
   app's mail path, as well as checking in to Sentry.
4. **Prove it fails.** Add a monthly variant, `--break`, that corrupts a copy of
   the backup in a scratch B2 prefix, or restores with a wrong
   `WALG_LIBSODIUM_KEY`, and asserts the drill reports FAIL and sends the email.
   Add a unit test of the compare step with a missing school and a short table.

**Effort:** M. **Model:** Sonnet.

### H-08. No restore has ever been timed or recorded (Medium, needs server check)

**What is wrong.** Nobody knows how long it takes to get Classnode back from B2,
because no restore time or drill result has been written down anywhere in the
repository.

**Evidence:**

- `docs/first-day.md` steps 27-29 ask for Drill A (into `restore-db`) and Drill B
  (a real restore) to be timed and recorded. No results are recorded there, in
  `docs/demo-server.md` section 7, or anywhere else in the repository.
- `docs/restore.md` step 6 now has the table to record it, and it is empty.

**How to reproduce.** Look for a recorded restore duration in the repository. There
is none.

**Proposed fix.** Deji runs `docs/restore.md` steps 1-6 once, after school hours,
and records the result there. Steps 1 and 2 are read-only. Step 3 writes only to
the scratch `restore-db` volume, never production. The weekly drill (H-07) then
records every later run.

**Effort:** S (about an hour on the server). **Model:** Sonnet.

### H-09. One-day class files go into the twelve-month media backup (Low)

**What is wrong.** Class broadsheets and class ID-card PDFs are made for one person
and deleted from disk after a day, but the nightly media backup does not exclude
them, so any found on disk at 01:45 are kept in B2 for up to 12 months.

**Evidence:**

- `deploy/media-backup.sh:104-105` excludes `.incoming`, `.part-*`,
  `.disk-alert-sent`, `.building` and `*-class-cards.pdf` only.
- `files.service.KEEP_MADE_FOR` is one day.
- The proof test fails:

  ```
  AUDIT_SHOW_GAPS=1 python manage.py test tests.test_audit3_backups
  test_every_file_made_for_one_person_is_left_out
      AssertionError: Lists differ: ['id-cards.pdf', 'class-broadsheet.pdf', 'class-broadsheet.xlsx'] != []
  ```

**How to reproduce.** Run the test above. Or build a broadsheet at 01:00 and look
for it in the next restic snapshot (`restic ls latest`).

**Proposed fix.** Exclude every `files.kinds.Family.MADE` variant. Better, write
made files under their own directory (for example `<schema>/made/`) and exclude
that one path, so a new kind cannot be missed.

**Effort:** S. **Model:** Sonnet.

### H-10. The app's database role is a superuser that owns every table (High, needs server check)

**What is wrong.** The web app connects to Postgres as a superuser that also owns
every school's tables. Any SQL that reaches it, from a bug, an injection, a shell
or an import, can switch off, drop or alter the database guards that keep the fee
ledger append-only and released marks unchanged (#369, F-06).

**Evidence:**

- `deploy/production.env:29`: `POSTGRES_USER=classnode`, used both by the `db`
  container and by the app. The official Postgres image creates `POSTGRES_USER`
  as the cluster's bootstrap superuser.
- `deploy/deploy.sh:81` runs `migrate_schemas` with the same credentials.
- `schools/models.py:173`: `auto_create_schema = True`. With
  `schools/platform_api.py:172`, that means a web request runs `CREATE SCHEMA`
  and every migration as the app's role.

The proof tests, run at two schools against Postgres in CI's configuration (where
the role is created the same way):

```
AUDIT_SHOW_GAPS=1 python manage.py test gradebook.tests.test_audit3_database_guards
test_the_role_cannot_switch_the_triggers_off
    AssertionError: (1, 1) is not None : the role changed (1, 1) rows with triggers off
test_the_role_is_neither_a_superuser_nor_the_owner_of_the_guarded_tables
    AssertionError: Lists differ: [(True, True), (True, True)] != [(False, False), (False, False)]
```

`SET LOCAL session_replication_role = replica` (superuser only) switches every
ordinary trigger off for the transaction. The role then changed a released mark
and rewrote a fee-ledger amount, one row each, at each school. The test rolls
both back.

The passing test `test_with_triggers_on_the_role_is_refused_both_writes` shows the
guards themselves work: "this term has been released" and
`fees_feeledgerentry is append-only; UPDATE is not allowed`.

As owner, the role can also:

- `ALTER TABLE … DISABLE TRIGGER`;
- `DROP TRIGGER`;
- `DROP TABLE`;
- `TRUNCATE fees_feeledgerentry`. The triggers are row-level and deliberately
  skip TRUNCATE (`fees/migrations/0002_ledger_is_append_only.py:17`), so only a
  privilege can stop it.

**Needs server check.** Confirm the live role's attributes. See section 5.

**How to reproduce.** Run the tests above. On a local database,
`psql -U classnode -c '\du classnode'` shows `Superuser`.

**Proposed fix.** Use three roles:

- **`postgres` (or the existing bootstrap `classnode`).** Superuser, used only by
  the `db` container, WAL-G and a human. Never in the app's env.
- **`classnode_migrator`.** `LOGIN NOSUPERUSER NOCREATEROLE`, with `CREATE` on the
  database. It owns every schema, table, sequence and trigger function. It is used
  by `deploy.sh`'s `migrate_schemas` and by school creation.
- **`classnode_app`.** `LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS`,
  owner of nothing. It has DML only, and no `UPDATE`, `DELETE` or `TRUNCATE` on
  the append-only tables.

```sql
-- once, as the superuser
CREATE ROLE classnode_migrator LOGIN PASSWORD :'migrator_pw' NOSUPERUSER NOCREATEROLE NOCREATEDB;
CREATE ROLE classnode_app      LOGIN PASSWORD :'app_pw'      NOSUPERUSER NOCREATEROLE NOCREATEDB NOBYPASSRLS;
GRANT CONNECT, CREATE ON DATABASE classnode TO classnode_migrator;
GRANT CONNECT          ON DATABASE classnode TO classnode_app;

-- hand ownership over, schema by schema (REASSIGN OWNED BY the bootstrap
-- superuser is refused: it also owns system objects)
DO $$
DECLARE s text; r record;
BEGIN
  FOR s IN SELECT nspname FROM pg_namespace
           WHERE nspname NOT LIKE 'pg\_%' AND nspname <> 'information_schema' LOOP
    EXECUTE format('ALTER SCHEMA %I OWNER TO classnode_migrator', s);
    FOR r IN SELECT c.relname, c.relkind FROM pg_class c
             WHERE c.relnamespace = s::regnamespace AND c.relkind IN ('r','p','S','v','m') LOOP
      EXECUTE format('ALTER %s %I.%I OWNER TO classnode_migrator',
        CASE r.relkind WHEN 'S' THEN 'SEQUENCE' WHEN 'v' THEN 'VIEW'
                       WHEN 'm' THEN 'MATERIALIZED VIEW' ELSE 'TABLE' END, s, r.relname);
    END LOOP;
    FOR r IN SELECT p.oid::regprocedure AS f FROM pg_proc p WHERE p.pronamespace = s::regnamespace LOOP
      EXECUTE format('ALTER FUNCTION %s OWNER TO classnode_migrator', r.f);
    END LOOP;
    EXECUTE format('GRANT USAGE ON SCHEMA %I TO classnode_app', s);
    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA %I TO classnode_app', s);
    EXECUTE format('GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA %I TO classnode_app', s);
  END LOOP;
END $$;

-- every future school schema and table the migrator makes
ALTER DEFAULT PRIVILEGES FOR ROLE classnode_migrator GRANT USAGE ON SCHEMAS TO classnode_app;
ALTER DEFAULT PRIVILEGES FOR ROLE classnode_migrator GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO classnode_app;
ALTER DEFAULT PRIVILEGES FOR ROLE classnode_migrator GRANT USAGE, SELECT ON SEQUENCES TO classnode_app;
```

The append-only tables then lose `UPDATE` and `DELETE` for the app, as a second
wall behind the triggers:

- `fees_feeledgerentry`;
- the concession and payment-correction tables;
- `audit_*`;
- `results` transitions.

Do this in a migration run by the migrator, for example
`REVOKE UPDATE, DELETE ON fees_feeledgerentry FROM classnode_app` in each schema.
Add the matching default rule in the migration that creates such a table.

**What has to change in the app:**

- `DATABASES["default"]` uses `classnode_app`.
- A second alias, `migrator`, is used only by `migrate_schemas` (`deploy.sh`) and
  by school creation. Set `auto_create_schema = False` on `School`. Make
  `schools.onboarding.create_school()` create the schema and run its migrations
  under the `migrator` alias, or hand them to a one-off job that has the
  migrator's credentials. The web container should not hold them.
- Swap the proof test's expected `(True, True)` for the new role's attributes.
- Run the whole suite under `classnode_app` once, to find any code that issues
  DDL at run time.

**Effort:** L (roles, the school-creation path, deploy, CI). **Model:** Opus (data
integrity, money, results).

### H-11. F-06's database trigger still keys on the conduct ratings table (Medium)

**Follow-up: a card withheld for fees.** Checked after PR #380: a child whose card is
held back for fees after (or before) the class's release keeps the same protection as
every other child on it. `release()` freezes a `ReleasedCard` for every child
whatever the fees say, and the trigger asks that card and the class's sheet state,
never the withholding log. `gradebook/tests/test_audit3_withheld_card_marks.py` proves
it at two schools with the conduct section off: UPDATE, DELETE and INSERT round the
service are refused with the child still in the class and after a move to a draft
class, and the service refuses too. Standing the trigger's card check down turns the
two moved-child tests red at both schools.

**Status.** Fixed in PR #380. `gradebook/migrations/0008_the_release_trigger_asks_the_card`
asks `results_releasedcard` (child, term). The proof test is an ordinary test now,
and `ConductOffAndAClassMoveAfterReleaseTests` adds INSERT and DELETE and a second
school.

**What is wrong.** The trigger that stops a released mark from being changed asks
whether the child has a *released conduct rating*, not whether the child has a
*released card*. So at a school with the conduct section switched off, a child
whose card went home and who was then moved to a class still in draft can have
the released mark changed by any write that goes round the service.

**Evidence:**

- `gradebook/migrations/0002_a_released_mark_stays_released.py:97-108`: the trigger
  `gradebook_scores_stop_at_release` joins `results_releasedtraitrating rt`.
  Nothing since changes it (`grep -rn "gradebook_scores_stop_at_release"
  */migrations`).
- The service half of F-06 is fixed. `gradebook/services.py`,
  `_require_this_card_has_not_gone_home`, asks `ReleasedCard`. The passing test
  `test_the_service_refuses_the_moved_childs_released_mark` shows it.

The proof test fails at both schools:

```
AUDIT_SHOW_GAPS=1 python manage.py test gradebook.tests.test_audit3_database_guards
test_the_database_refuses_it_too_with_the_conduct_section_off
    AssertionError: IntegrityError not raised          (St Mary's and Grace)
```

**How to reproduce.** This is `TheReleaseTriggerAfterAClassMoveTests`:

1. Turn the conduct section off.
2. Release the class.
3. Move the child to a new class still in draft.
4. Run `UPDATE gradebook_score SET value = 3 WHERE …` for that child.
5. One row changes. Nothing refuses it.

**Proposed fix.** In a new migration, replace the trigger function's
`results_releasedtraitrating` lookup with `results_releasedcard` (child, term).
Keep the current sheet-state branch for children who have not moved. Remove the
`@known_gap("H-11")`.

**Effort:** S. **Model:** Opus (results).

## 4. Part 1 re-verified (check 10)

| Part 1 | Status now | Evidence |
| --- | --- | --- |
| F-06 database trigger | **Still open** (fixed since in PR #380) | H-11: proof test above. The trigger at `gradebook/migrations/0002_a_released_mark_stays_released.py:97-108` still joins `results_releasedtraitrating`. The service half is fixed and tested |
| F-10 CSP and hand escaping | **Still open** | A Content-Security-Policy is still sent only by `schoolsite/views.py:128`, `schoolsite/editor.py:140` and `files/views.py:60`. No middleware in `settings.MIDDLEWARE` adds one, so the signed-in app pages send none. `static/signin/app.js:129` still writes `${school.name ? \`${school.name}. \` : ""}` without `esc()` |
| F-11 `no-store` on card and fee answers | **Still open** | Locally, `GET /api/results/cards/{child}/{term}/` as the parent of a child with a released card gave `200 Cache-Control = None`. `no-store` is set route by route (the health copy at `results/card_api.py:1617`, `ogsera_api.py:177`, `chain_api.py:835`, the CBT, enrolment and ID-card routes). There is no general `/api/` rule, and the fee JSON (`fees/api.py`) sets none |
| F-12 checker PINs as plain SHA-256 | **Still open** | `results/checker.py:257` stores `hash_token(pin)`. `schools/models.py:236-238` defines that as `hashlib.sha256(raw).hexdigest()`, with no key |
| F-13 revised card's position and class size | **Still open, now a recorded decision** | The code is unchanged: `results/revision.py:179` recomputes `positions.class_results()` live. The module docstring (`revision.py:20-30`) now calls it "a knowing trade rather than an oversight", issue #55. Attendance is carried forward, position is not. Close F-13 as decided, or carry `position` and `roster_size` forward as attendance is |
| F-14 mark landing as the first sheet is submitted | **Still open** | `results/services.py:303-308`: `locked_sheet_for` still returns `None` and locks nothing when no sheet exists. `gradebook/services.py:247-256` documents the residue as issue #30. Offline queues do not widen it much: each cell is one request |
| F-15 offline copies shown to whoever opens the phone | **Still open** | `static/web/snapshots.js:144-152`: offline, it reads `shelf.last(host)` and returns the copy with no age check. Copies are cleared only when an online answer says signed out (`:140-142`). The session is 12 hours (`settings.py:527`); a copy is shown however old it is |
| F-16 roles to confirm | **Still open** (no decision written) | `results/card_api.py:148-156`: `CARD_VIEWING_ROLES` still includes `TEACHER` and `BURSAR`. `fees/authority.py:17`: `WRITING_ROLES = {BURSAR, ADMIN}`. No decision record was found (`grep -rn "F-16" docs` finds only the two audit reports) |

## 5. Needs server check: commands for Deji

All read-only. Run them on the server as root, from `/opt/classnode/deploy`, after
`export CLASSNODE_TAG=$(cat deployed-sha)`.

**H-10: the live database role.**

```bash
docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "\du" -c "SELECT current_user, rolsuper FROM pg_roles WHERE rolname = current_user" -c "SELECT tableowner, count(*) FROM pg_tables WHERE tablename IN ('"'"'gradebook_score'"'"','"'"'fees_feeledgerentry'"'"') GROUP BY 1"'
grep -E '^POSTGRES_(USER|DB)=' production.env
```

Expected if H-10 holds: `classnode | Superuser, Create role, Create DB, …`, and
`tableowner = classnode` for every school.

**H-06: is Cloudflare in front, and what address does the app see?**

```bash
dig +short app.classnode.co; dig +short www.classnode.co     # Cloudflare ranges (104.16.x, 172.64.x, 188.114.x) mean proxied
curl -sI https://www.classnode.co | grep -i -E '^(server|cf-ray):'   # "server: cloudflare" means proxied
docker compose logs --since 10m caddy | grep -o '"remote_ip":"[^"]*"' | sort | uniq -c | sort -rn | head
```

If the top `remote_ip` values are Cloudflare addresses, every per-address throttle
bucket is shared.

**H-05: does anything buffer request bodies?**

```bash
docker compose exec -T caddy caddy version
docker compose exec -T caddy caddy adapt --config /etc/caddy/Caddyfile | grep -o '"request_buffers":[^,}]*' || echo "no request_buffers: bodies are streamed"
```

**H-07 and H-08: the drill's history and the disk.**

```bash
df -h / /srv/classnode
tail -n 40 /var/log/classnode-restore-check.log
grep -c "RESTORE FAILED" /var/log/classnode-restore-check.log
tail -n 20 /var/log/classnode-backup.log
docker compose exec -T db wal-g backup-list 2>/dev/null | tail -n 5
```

Then run `docs/restore.md` steps 1-6 once, after 17:00 Lagos, and fill in its
table. Step 1 stops the drill if the root disk would pass 70%.

## 6. What was not checked

- **The restore itself** (H-08): no server or B2 access from here.
- **Cloudflare, Caddy's running version, the live role** (section 5).
- **Load on production**: none was sent, as the brief required. H-05 was proven
  against a local Gunicorn with the production command line only.
- **The rate-limit numbers.** They were confirmed to exist and work. Whether they
  are the right numbers for a school's traffic was not tested.
