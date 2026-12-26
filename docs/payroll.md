# Staff records and payroll

Monthly payroll for a school: staff records, pay, PAYE under the Nigeria Tax Act 2025,
pension, optional NHF, payslips, and the files the school needs to pay its staff and remit
what it deducted. Built in the `payroll` app.

**Classnode works figures out and makes files. It never pays anyone, never holds money and
never files a return.** Payroll is off for every school until its administrator (the
proprietor signs in as one) switches it on.

This page was written before the code and brought up to date with it. Where the two disagree,
one of them is a bug.

## What was here before (Step 0, 26 December 2026)

- **No** staff pay record, payroll, payslip or pension on main, and no open pull request at
  all. The nearest thing is one total a month in the Salaries expense category
  (`docs/money-reports.md`), which names nobody. It stays as it is.
- **Staff accounts.** A `User` is a login. A `Membership` is that person's role at one school:
  administrator, principal, vice principal (academic), teacher or bursar. One person may hold
  several. Cleaners, drivers and guards have no login, so a staff record here stands on its
  own and may name a login. There is no proprietor role.
- **Audit trail.** `audit.Change`, in each school's schema: who (id, name, roles then), when,
  what, and a sentence. A trigger refuses any update or delete. `audit.log.record()` writes it
  inside the caller's transaction.
- **The money ledgers** (#369, #413): whole kobo in a `BigIntegerField`, append-only by a
  trigger as well as in the model, and a mistake put right by a new row with a reason and a
  name. Names are copied on to a record as they were that day.
- **PDFs** are WeasyPrint from a Django template, black on white, with the school's crest.
  Files are made by a POST which also writes the record of who took them.
- **Field encryption**: none for a stored column. `messaging.seal` seals a sign-in code for
  the queue with Fernet (`cryptography`, already a dependency). A child's NIN is stored
  plain and guarded by who may read it. `EXAM_PIN_KEY` is the precedent for a key of its own
  in `secrets.env`, with one derived from `DJANGO_SECRET_KEY` until it is set.

## Who sees what

| | Administrator | Bursar | Principal | Everybody else on the staff |
|---|---|---|---|---|
| Switch payroll and its settings | yes | no | no | no |
| Add staff, change pay, bank details or numbers | yes | **never** | no | no |
| Staff pay list, runs, summary | yes | if "Bursar can prepare payroll" is on | if "Principal can view payroll" is on | no |
| Prepare a run, add an adjustment | yes | same setting | no | no |
| Approve a run | yes | **never** | no | no |
| Files (bank, PAYE, pension, NHF, summary, a payslip PDF) | yes | same setting | no | no |
| The rent document | yes | no | no | no |
| Payslips | everybody's | everybody's, same setting | everybody's, same setting | their own only |

- Both settings are off to begin with. Changing either is in the audit trail.
- Somebody who may not read payroll gets the same flat 404 the money reports give, before
  anything is read. Somebody who may read it and tries to do more is told so in a sentence.
- One "Payroll" menu item, for those the first two rows admit. Staff reach their payslips from
  a card on Home, which is there once they have one.
- Another school's payroll is in another schema. No query crosses one.
- The three switches (`payroll_on`, `payroll_bursar_prepares`, `payroll_principal_views`) are
  columns on `schools.School`, which every page has already read, so the menu asks no extra
  question. Everything else is in the school's own schema.

## Data protection

- **Collected, and nothing else**: full name, staff number, role, employment type (full time,
  part time, contract), start and end date, bank, account number and account name, "Tax ID or
  NIN", pension fund administrator and RSA PIN, NHF number (optional), and the pay. No BVN, no
  next of kin, no health details, and no box they could be typed into.
- **Encrypted at rest** (`payroll.sealed`): account number, Tax ID, RSA PIN and NHF number, on
  the staff record and on each locked payslip. Fernet, under a key that is only in the
  server's environment: `PAYROLL_KEY` in `secrets.env`, or one derived from
  `DJANGO_SECRET_KEY` until that is set. Reading tries both, so adding the key later loses
  nothing. **A database backup without `secrets.env` cannot be read back**, so the key is kept
  with the server's other secrets (`docs/first-day.md`, step 11).
- **Masked** to the last four characters everywhere, payslips included. Only the bank file and
  the PAYE, pension and NHF schedules carry them whole.
- **The audit trail** has a row for every opening of the payroll list or of a run, every file,
  and every change, with who and when. A row never holds an account number or an ID, only that
  it was changed.
- **Kept**: nothing here is ever deleted by the platform. A school keeps payroll records for
  at least six years. A member of staff who leaves is given an end date.
- **Privacy notice**: a short text the school edits, shown to each member of staff with their
  first payslip and linked from the list after that. The starter text is marked "have this
  checked" for the administrator until the school saves its own.

### Change alerts

Sending somebody's salary to another account is the commonest payroll fraud, so a change to pay
or bank details, whoever makes it, is seen by two people who did not have to look for it:

- **The administrator**, on the approval screen: every change since the last approved run, with
  what it was and is now, who made it, when, and whether the person was emailed.
- **The person it is about**, by email, on Home for thirty days, and on their payslips page. The
  email names the kind of change and never an amount, and an account by its last four digits.

"Pay" here is the pay lines, allowances, deductions, NHIS, NHF, rent and its proof, and the start
and end dates, since each moves what is paid. The email goes to the login that **was** on the
record, so taking the login off first and then changing the account still tells its owner; and a
change of the login is itself a change that is listed. It goes at any hour, as "your password was
changed" does. Somebody with no login or no email is shown as "Not emailed", so that the
administrator can ask them. A demo school sends nothing (`schools.quiet`). An alert a broker
never took is sent by the next `release_held_notices` (`payroll.tasks`).

Emails need `MESSAGING_EMAIL_PROVIDER` in `secrets.env`, as every school email does.

## What is stored

| Model | What it holds |
|---|---|
| `PayrollSettings` | one row: pension on or off and its two rates, NHF, ITF, the privacy notice |
| `StaffRecord` | the person, their bank and numbers, basic, housing, transport, NHIS, yearly rent and the proof of it, and the login that may read their payslips |
| `PayItem` | a named allowance, or a regular deduction with its last month or number of months |
| `PayChange` | one change to somebody's pay, bank details or login: before and after with numbers masked, who, when, whom to tell and whether the email went. Only that last part ever changes |
| `Adjustment` | a one-time amount, plus or minus, with a name, a reason and who added it. It waits for the next run to be approved, which stamps it |
| `PayrollRun` | one month: a draft, or locked, with who prepared it, who approved it and its totals |
| `PayrollLine` | one person's payslip in a locked run: every figure, the PAYE working, and their name, bank and numbers as they were that day |

Amounts are **whole kobo** in `BigIntegerField`, as in the ledgers. Rates are whole numbers
of hundredths of a percent. There is no float anywhere.

## How pay is worked out

For one person and one month, each line rounded **half up to the kobo**:

1. **Regular pay** = basic + housing + transport + other allowances.
2. **Pension base** = basic + housing + transport only. Employee 8% comes off pay. Employer
   10% does not. Both are settings, and neither goes below those minimums.
3. **NHF** = 2.5% of basic, only when the school has NHF on **and** the person opted in.
4. **NHIS** = the amount on their record, if any.
5. **Taxable for the year** = 12 x (regular pay - employee pension - NHF - NHIS) - rent relief,
   never below nothing.
6. **Rent relief** = 20% of the yearly rent, at most N500,000, and only when the rent proof is
   recorded: a document uploaded, or "seen by" with a name and a date.
7. **PAYE for the month** = the tax on that taxable income, band by band, divided by 12. The
   bands are printed on the payslip. **Nothing** when 12 months of regular pay is not more than
   12 months of the minimum wage.
8. **A one-time amount** (an adjustment that is pay) is counted once: its tax is the tax on the
   year with it added, less the tax on the year without it. An amount taken away gives tax back
   the same way, and never more than the month took: PAYE does not go below nothing, and the
   draft says how much was left over. An adjustment marked as not pay (a cost paid back) moves
   the net and no tax.
9. **Net** = regular pay + adjustments - employee pension - NHF - NHIS - PAYE - other deductions.

**Part of a month.** The full month's pay is used, with a warning that works out regular pay x
days away / days in the month. Used, it becomes an ordinary adjustment with its reason.

Shown on the summary and taken from nobody: employer pension, NSITF at 1% of the month's gross
pay, and ITF at 1% of it when the run has 5 or more staff and the ITF setting is on.

### The rates and where they come from

One file, `payroll/rates.json`: each set of rates with the day it starts and its source.
No rate is written in the code. A month before the first set is refused.

| Rate | From | Source |
|---|---|---|
| PAYE: first 800,000 at 0%; next 2,200,000 at 15%; next 9,000,000 at 18%; next 13,000,000 at 21%; next 25,000,000 at 23%; the rest at 25% | 1 January 2026 | Nigeria Tax Act 2025, section 58 and Fourth Schedule |
| Rent relief 20% of rent, at most 500,000. Pension, NHF and NHIS come off first. No Consolidated Relief Allowance | 1 January 2026 | Nigeria Tax Act 2025, section 30 |
| Pension: employer 10%, employee 8% of basic, housing and transport | 1 July 2014 | Pension Reform Act 2014, section 4 |
| NHF: 2.5% of basic | in force | National Housing Fund Act |
| NSITF: 1% of payroll | in force | Employees' Compensation Act 2010 |
| ITF: 1% of payroll, 5 or more staff | in force | Industrial Training Fund Act, as amended in 2011 |
| Minimum wage: 70,000 a month | 29 July 2024 | National Minimum Wage (Amendment) Act 2024 |

The figures are the owner's, agreed with several published summaries. **The Act's own PDF
could not be opened from where this was written**, so the section numbers are from those
summaries. The PAYE screen says "Worked out with the Nigeria Tax Act 2025 bands. Check with
your tax adviser."

### The figures the tests hold

Tax for the year, worked by hand. With rent of 1,500,000 the relief is 300,000.

| Taxable before rent relief | Tax | Tax with 300,000 relief |
|---|---|---|
| 800,000 | 0 | 0 |
| 3,000,000 | 330,000 | 285,000 |
| 12,000,000 | 1,950,000 | 1,896,000 |
| 25,000,000 | 4,680,000 | 4,617,000 |
| 50,000,000 | 10,430,000 | 10,361,000 |
| 60,000,000 | 12,930,000 | 12,855,000 |

On the minimum wage, with no pension taken: 70,000 a month is exempt, so 0. 70,001 a month is
840,012 a year, 40,012 of it over the first band, at 15% = 6,001.80 a year, 500.15 a month.

## A payroll run

- **One run a month**, in order, and one draft at a time.
- **A draft stores no figures.** It is worked out from the staff records each time it is
  opened, so it is never out of date. Approving sends back a mark of the figures that were on
  the screen; if anything has changed since, it is refused and the page shows the new ones.
- **Approving locks the run in the same moment.** The lines are written, the adjustments are
  stamped, and staff can open their payslips. There is no time when a run is approved and can
  still be changed.
- **A locked run cannot be changed or deleted**, nor a line of it, in the app or in the
  database (triggers, with a control test).
- **A mistake is put right in the next run**, by an adjustment with a name and a reason.
- **It will not approve** while somebody's net pay is below nothing. It **warns**, and lets
  the administrator go on, about full-time pay below the minimum wage, no bank account, no Tax
  ID, no RSA PIN, a first payment, and a start or an end inside the month.
- Regular deductions stop by themselves after their last month or their number of months.
  Union dues, which have neither, run until somebody stops them.

## Files

Made by a POST, each recorded in the audit trail: payslip PDF, bank transfer CSV, PAYE
schedule, pension schedule for each PFA, NHF schedule when anybody pays it, and the summary
with the employer's charges. The CSVs follow `money.exports`: a byte-order mark, plain naira,
and nothing a spreadsheet would run as a formula. Account numbers and PINs keep their leading
noughts in the file; a spreadsheet may drop them if it is opened and saved there first, so send
the bank the file as it was taken. The bank file has no total row, which a bank would read as one
more payment. Somebody with no bank account is not in it, and the page names them.

## Out of scope

- Paying anybody, filing a return, or sending a file to a bank, PFA or tax office.
- Posting the month's total to the expense ledger. The school records its Salaries total as
  it does today.
- Emailing payslips. They are read on Classnode, or the school prints them.
- Other reliefs in section 30 (mortgage interest, life assurance): they need data the school
  has not agreed to collect.
- Leave, attendance pay, overtime, 13th month as features. Each can be an adjustment.
- Withholding tax for contractors who are not employees.
- Deleting old payroll records.
- The marketing site, which does not mention payroll yet.

## Decisions, 26 December 2026

The four the brief left open, as the owner settled them, and the smaller ones made while building.

| Question | Answer |
|---|---|
| Somebody on the minimum wage or less | No PAYE. The Act exempts them. The amount is in `rates.json`, so a new minimum wage is one more entry there |
| PAYE on a one-time amount | Counted once: the year's tax with it, less the year's tax without it |
| May the bursar change pay or bank details? | No. The bursar only prepares the run |
| A month somebody joined or left part of the way through | A warning with a suggested deduction by calendar days, to use, change or leave. Nothing comes off until somebody chooses |
| Is a one-time amount pensionable? | No. Pension stays on basic, housing and transport as recorded |
| The key | `PAYROLL_KEY`, or one derived from `DJANGO_SECRET_KEY` until it is set |
| May the principal take the files? | No. "Can view" is reading: the files hold whole account and ID numbers |

## The tests, and what each one was seen to catch

In `payroll/tests/`, two schools in every test, and `tests/js/payroll.test.js`. Each rule below
was broken on purpose, its test seen to fail, and the rule put back.

| Broken on purpose | The test that failed |
|---|---|
| PAYE bands (15% typed as 18%) | `PayeTests.test_the_bands_match_the_figures_worked_by_hand` |
| The minimum wage exemption removed | `PayeTests.test_the_minimum_wage_is_exempt_and_one_naira_more_is_not` |
| A one-time amount taxed as if paid every month | `PayeTests.test_a_one_time_amount_is_counted_once_and_not_twelve_times` |
| Rent relief with no document; rent relief with no ceiling | `PayeTests.test_rent_relief_stops_at_500_000_and_needs_its_document` |
| Pension, NHF and NHIS left in taxable income | `PayeTests.test_reliefs_come_off_before_tax` |
| Rounded down instead of half up | `PayeTests.test_a_half_goes_up_to_the_kobo` |
| Pension on every allowance | `PensionAndNhfTests.test_pension_is_on_basic_housing_and_transport_only` |
| NHF taken with the school's setting off | `PensionAndNhfTests.test_nhf_needs_the_school_and_the_person` |
| The database triggers removed | `ALockedRunIsKeptTests.test_postgres_refuses_what_goes_around_the_app` |
| The app's own refusal to change a locked row removed | `ALockedRunIsKeptTests.test_the_app_refuses_every_way_of_changing_one` |
| An adjustment not marked as used | `ApprovingTests.test_an_adjustment_appears_in_the_next_run_and_only_that_one` |
| Approving figures that moved since the page was opened | `ApprovingTests.test_figures_that_moved_since_the_page_was_opened_are_not_approved` |
| Changes left off the approval screen | `ApprovingTests.test_every_change_since_the_last_run_is_listed_with_who_and_when` |
| A part month worked out on 30 days | `PartMonthTests.test_a_deduction_is_suggested_by_calendar_days_and_nothing_is_taken_until_somebody_chooses` |
| The principal's setting ignored; the bursar's setting ignored | `WhoSeesPayTests.test_only_the_administrator_until_the_school_says_otherwise` |
| The bursar allowed to edit staff and approve | `WhoSeesPayTests.test_the_bursars_setting_opens_it_to_the_bursar_and_lets_them_prepare_only` |
| A role held at another school counted here | `WhoSeesPayTests.test_an_administrator_elsewhere_who_only_teaches_here_sees_nothing_here` |
| Payroll in everybody's menu | `WhoSeesPayTests.test_the_menu_shows_payroll_exactly_when_it_opens` |
| Any payslip opened from "Your payslips" | `MyPayslipsTests.test_staff_see_only_their_own_and_only_once_approved` |
| Numbers stored as typed | `NumbersArePrivateTests.test_they_are_encrypted_in_every_column_that_holds_one` |
| Numbers shown whole | `NumbersArePrivateTests.test_no_screen_payslip_or_audit_row_holds_one_whole` |
| Views not recorded; files not recorded | `FilesTests.test_every_file_and_every_look_is_in_the_audit_trail_with_who_and_when` |
| A changed account shown whole to its owner | `ChangeAlertTests.test_it_is_on_their_own_page_and_home_and_nobody_elses` |
| The login just taken off not told | `ChangeAlertTests.test_taking_the_login_off_tells_the_login_that_was_there` |
