# Self sign-up

A secondary school signs itself up on the portal, confirms its email with a
code, and lands in its own school on Step 1 of 3 (`docs/onboarding.md`). No
operator is needed. The code is the `signup` app; the mockups it was built
from are in `docs/mockups/signup/` (screenshots in `docs/signup-shots/`).

## The pages

| Page | Where | What |
|---|---|---|
| `/signup/` | the portal | name, role, school name, email, phone, how they heard (optional), a referral code behind "Have a referral code?" (optional), password, and the box "I agree to the terms and the privacy policy". "First term free. No card needed." and a link to the demo school (`SIGNUP_DEMO_HOST`) |
| `/signup/code/` | the portal | the 6-digit code from the email, with "send a new code" and "Change email" |
| `/signup/preparing/` | the portal | where the code always leads. "Preparing your school" while the school is not there yet; once it is, the same address sends the person onto it, signed in. Asks `/signup/preparing/status/` every two seconds by script (a meta refresh without one) |
| `/signup/created/` | the portal | "You have already created <school>", with Continue to your school: the same browser, or the same email and password, signing up again |
| `/welcome/<token>/` | the school's own address | the one-time link from the portal that signs the administrator in there and opens the next setup step |
| `/start/school/` and on | the school's own address | the three setup steps (`docs/onboarding.md`) |
| `/join/<code>/` | the school's own address | a teacher asks to join through the school's join link |
| `/platform/signups/` | the portal, platform staff | the funnel (below) |

Every page works without JavaScript (`static/signup/signup-flow-app.js` only makes
the code button say "Checking your code..." and the preparing page wait without
reloading) and stays well under the 150 KB page
budget (`tests/test_budget.py`, `onboarding/tests/test_flow.py`).

## From the form to a school

1. **The form** (`service.start`). In this order: the honeypot (a hidden
   `website` field; filled in, the page thanks and keeps nothing), the limits
   by address and by email, Turnstile, the fields, then the limits are
   counted. **An email that already made a school here**, from the browser that
   confirmed it or with that login's own password, goes to "You have already
   created <school>" (`service.AlreadyCreated`): nothing new is made or sent.
   Any other email that already has an account is sent a "you already have an
   account" email (with the address of the school it made, if any) and no
   code, and the page reads the same as for anybody else, so the form cannot be
   used to find out who has an account. A second form for
   the same email while one is waiting **replaces** the first: one pending
   sign-up per email (`one_pending_signup_per_email`).
   **The questions.** "Your role" (Proprietor, Principal, Administrator,
   Other) and "Phone number (WhatsApp if possible)" are required, on the
   server as well. The phone goes through `accounts.identifiers.normalize_phone`
   (a number with no country code is read as Nigerian), so 0803 412 7781 and
   +234 803 412 7781 are both kept as `+2348034127781`; anything else is
   refused with "Enter a phone number like 0803 412 7781." under the field. "How
   did you hear about Classnode?" and the referral code (trimmed, in capitals,
   not checked against any list yet) may be left empty; an answer not on the
   list is dropped, not refused. Every answer comes back on the page when the
   form is refused, and with "Change email" (`?again=1`).
   **Where they came from.** The browser's first visit to `/signup/` keeps its
   `utm_source`, `utm_medium` and `utm_campaign` and the referring page
   (scheme, host and path; never the query) in the session
   (`signup.views.SOURCE`), never replaced by a later visit; the form saves
   them on the sign-up, and a form sent again keeps the first values. Our own
   pages send no referrer to another host (`SECURE_REFERRER_POLICY =
   "same-origin"`), so a link from www to the sign-up says where it is from
   only through its `utm_*`.
   **The agreement box** is unticked to start with and must be ticked: the
   server refuses the form without it ("Tick this box to agree to the terms and
   privacy policy.", under the box), and then nothing is saved, nothing is sent
   and nothing is counted against the limits. Ticked, the sign-up keeps when
   (`agreed_at`) and which wording of each page (`terms_version`,
   `privacy_version`). A version is the first 12 hex characters of the SHA-256
   of the page's template (`website.legal`): it changes whenever the wording
   does, and hashing the template at any commit finds the wording it names. A
   confirmed sign-up without them cannot be saved
   (`a_confirmed_signup_agreed_to_the_terms`). They stay when an unconfirmed
   sign-up is emptied; none of it is personal. The form also asks which sections the school
   runs (Nursery, Primary, Junior secondary, Senior secondary), at least one, kept on
   `SignUp.sections` and written to the school when it is made (`docs/sections.md`).
2. **The code.** Six digits, kept only as a hash (`SignUp.code_hash`), sealed
   on the broker on its way to the worker (`messaging.seal`). It lasts 30
   minutes (`SIGNUP_CODE_TTL`). Five wrong codes end it
   (`SIGNUP_CODE_MAX_WRONG`), and the count is written outside the transaction
   so a refused code cannot roll it back. A new code at most once a minute and
   five in all (`SIGNUP_RESEND_AFTER`, `SIGNUP_MAX_CODES`).
3. **Confirmed** (`service.confirm`). Under a row lock: the user is made with
   the password hash the form kept (never the password) and with what was
   agreed (`User.agreed_terms_at`, `agreed_terms_version`,
   `agreed_privacy_version`, copied from the sign-up) and the phone (unless
   another login already has that number: a phone signs in one person), a ready school is
   claimed from the pool and named, its address made from the school's name
   (`sunrisecollege`, then `sunrisecollege2` when taken), the person made its
   administrator, and the school's contact email set. The school is **inactive
   until this moment**: a pooled school is inactive by constraint. A few row
   writes in one short transaction, measured in tens of milliseconds: no
   schema is built or renamed (the pooled school keeps its `sch_…` schema), no
   password is hashed, no email is sent. A confirmed sign-up confirmed again
   (a second tap, two requests at once) is returned untouched.
4. **No ready school** (the pool was empty): `preparing_since` is set, the
   page waits, and `signup.tasks.prepare_school` makes one for this sign-up.
5. **Onto the school.** The code's answer is always `/signup/preparing/` on the
   portal, never the new address. Once the school exists, that page makes a
   one-time link (`service.issue_handoff`: a random token, kept only as a hash
   on the sign-up, good for `SIGNUP_HANDOFF_TTL` seconds, 120) and sends the
   browser to `https://<address>/welcome/<token>/`. There `service.use_handoff`
   spends the token in the same transaction that finds it, and the person is
   signed in **in the school's own session** (its cookie, bound to the school,
   as the school's sign-in door makes) and sent to `/start/`, the next step not
   done. Each visit to `/signup/preparing/` makes a new link and ends the last
   one. A spent or stale link signs nobody in: somebody already signed in there
   goes on to the steps, anybody else gets "This link has been used" and the
   school's sign-in.

**Refresh-proof.** The sign-up stays in the portal's session from the form to
the end, so a refresh anywhere comes back to the same screen: the code page
(until confirmed), "Preparing your school", or onto the school again with a new
link. The sign-up form opened again in that browser goes to "You have already
created <school>"; "Sign up a different school" under it starts afresh.

**Why** (the first live sign-up, 11 December 2026). The old confirm signed the
person in on the portal, **took the sign-up out of the session**, and sent the
browser straight to the brand-new address. When that address took long to
open on the phone, the person refreshed; the browser reloaded the code page,
which no longer knew the sign-up and showed an empty form, and signing up
again with the same email said to sign in instead. Every step on the server
took milliseconds; the dead end was the order.

After confirming, two jobs are queued on commit: `refill_pool`, and
`tell_classnode`, which emails `SIGNUP_INBOX` and platform staff with the
school's name, who signed it up (name, role, email, phone), how they heard, the
referral code, the `utm_*` and the page they came from, and a link to its
handover page (`/platform/handover/`), where a card "Signed up by" shows the same.

## The pool of ready schools

`signup.pool`. Making a school is a `CREATE SCHEMA` and a full migration, which
has no place in a web request, so `SIGNUP_POOL_SIZE` schools (3) are kept
ready: real `School` rows, schema migrated, inactive, no `Domain`, nobody in
them (`School.in_pool`). A school is put in the pool only once its schema is
whole: its row is saved (and committed) before the seconds of migration, so
`_make_pooled()` saves it out of the pool and puts it in afterwards. Pooled schools are left out of the platform's school
list, its API and the handover page.

- `claim()` locks the oldest pooled row `FOR UPDATE SKIP LOCKED`: two
  confirmations at once never get the same school and never wait on each
  other.
- `fill()` holds a Postgres advisory lock for its run, taken without waiting:
  a burst of refills makes the pool up to the target once.
- The refill runs after each claim (Celery) **and** every 10 minutes from cron
  (`manage.py signup_housekeeping`, `deploy/cron/classnode`), so a lost job
  only delays it. There is no Celery beat.

## Removing what was never confirmed

`service.remove_unconfirmed()`, from the same housekeeping command. A sign-up
not confirmed within `SIGNUP_KEEP_UNCONFIRMED_DAYS` (7) keeps its row for the
funnel's counts, but its email, names, password hash and code hash are blanked
and `removed_at` is set (`a_removed_signup_keeps_nothing_personal`). No school
was ever made for it.

## The code screen

Six digit boxes (`signup-flow-app.js`) fill the one real `code` field; a paste or
an autofilled code spreads over them and the sixth digit sends the form. Without
script the single field is all there is. "Change" sits inside the "Sent to" box,
a Gmail address gets an "Open Gmail" button, and "send a new code" counts down
the seconds the server will make it wait (`SIGNUP_RESEND_AFTER`, `resend_in`).
Sizes for this screen, the sign-up and the three setup steps come from
`static/web/form-scale.css` (a later screen links it, or adds `.compact`).

## Deleting a test sign-up

`manage.py delete_signup_school <slug>` says what would go and changes nothing;
`--confirm <slug>` deletes it, in one transaction: the schema, every shared row
pointing at the school (its `Domain`, memberships, join link and requests), its
sign-ups and any other sign-up with the same email, and every login whose only
memberships were there (`accounts.deletion.hard_delete_user`). Only a school a
confirmed sign-up made; anything else is refused. For test sign-ups, never a
real school.

For the test school `oluseguncollege` (look first, nothing changes):

    python manage.py delete_signup_school oluseguncollege
    python manage.py delete_signup_school oluseguncollege --confirm oluseguncollege   # only after reading the list

## Guards

| Guard | Where | Setting |
|---|---|---|
| By address | `/signup/`, per hour | `SIGNUP_MAX_PER_ADDRESS` (5) |
| By email | `/signup/`, per hour | `SIGNUP_MAX_PER_EMAIL` (3) |
| By address | `/join/<code>/`, per hour | `JOIN_MAX_PER_ADDRESS` (10) |
| Honeypot | both forms | the hidden `website` field |
| Turnstile | both forms | `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY` |
| One pending sign-up per email | the database | `one_pending_signup_per_email` |
| Sign-up on or off | `/signup/` | `SIGNUP_OPEN` (`0` shows "closed") |

The limits use the sign-in throttle (`accounts.throttling`) with their own
scopes. **Turnstile is off until both keys are set**; one key without the other
is a `check` error (`signup.E001`). Set both in the server's secrets.

## The teacher join link

`signup.join`. One live link per school, made on Step 3 (or `/staff/join/`).
The code is 6 characters from an alphabet with no look-alikes. A link works
only on its own school's address; a turned-off or unknown code is a 404 that
names no school. A request keeps the teacher's password only as a hash and
makes **no account**. The administrator (whoever may grant memberships,
`accounts.services.can_grant_memberships`) approves or declines each:

- **Approve**: the account is made, or an existing one reused, an active
  teacher membership granted, the kept hash cleared, and the teacher emailed
  that they can sign in.
- **Decline**: the kept hash is cleared; nothing else is made.

While teachers wait, the dashboard of those who may approve says "N teachers
waiting for you to approve", refreshed the moment one asks or is decided
(`home.facts.forget`).

## The funnel

`/platform/signups/`, `signup.funnel`, platform staff on the portal. Over the
sign-ups started in the last 7, 30, 90 or 365 days, not counting someone who
already had an account:

1. Signed up
2. Verified (the code was typed)
3. Step 1 done (`School.school_step_done_at`)
4. Students added
5. Teachers invited (an invitation, or a join request)
6. First register

Each is read from the tables. The last reads `attendance_register` in each
school's schema, all in one statement, and only for schools with students.
Beside it, the same sign-ups counted by their answer to "How did you hear about
Classnode?" and by `utm_source` (blank answers last, as "Not said" and "No
utm_source"). Under it, the latest 50 sign-ups and how far each got.

## Not in this pull request

- **Fees and Paystack.** Setup has no fees step, and nothing here mentions
  fees or payments. The mockup for a "Set up fee payments" card is kept in
  `docs/mockups/signup/10-jit-fees.html` for a later pull request.
- **The read-only demo school.** "Explore the demo school first" links to
  `SIGNUP_DEMO_HOST` (Crestfield). Making Crestfield read-only for visitors is
  separate work.
