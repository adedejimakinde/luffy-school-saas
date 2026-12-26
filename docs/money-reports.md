# Money reports

What the proprietor and the bursar read about the school's money: who owes, what
was spent, and what came in and went out. Built in the `money` app. The fee
ledger itself is `docs/fees.md`; this page is only about the reports on top of
it, and about school expenses, which have a ledger of their own.

## What was here before

- **No** expenses, debtor list, money report or money CSV on main, and no open
  pull request for any of them. Issue #74 ("A takings report") had asked for
  part of this, and its rules are kept: money is counted on the day it is for
  (`effective_on`), a payment is never mixed with a discount, one teller number
  may cover several children, and nothing stores a total.
- `fees_feeledgerentry` is the one source for fees. Amounts are **whole kobo,
  signed** (`BigIntegerField`): a charge or a refund is above zero, a payment or
  a discount below it, and a balance is the plain sum.
- A bill (`FeeSchedule`) is a class's fee items for a term; applying it posts one
  charge per child per item, and the child's concessions as discounts.
- A **reversal** (#369) is a new row, the exact opposite of the entry it names,
  with a reason and a person. An entry is reversed at most once. Postgres
  refuses any update or delete.
- A balance from an earlier term is **not stored**. It is the sum of the entries
  whose term is earlier.
- A payment names a child and a term. It does **not** name a fee item, and the
  database refuses one that tries (`a_schedule_line_only_produces_charges`).
- Fees are written by the bursar and the administrator, and read by them, the
  principal and the vice principal (academic). There is **no proprietor role**:
  the proprietor signs in as an administrator (`docs/messaging.md`, D15).

## Who sees what

| | Reports, exports, receipts | Record or reverse an expense | Approve an expense | Categories | The approval setting |
|---|---|---|---|---|---|
| Bursar | yes | yes | no | yes | no |
| Administrator (the proprietor) | yes | yes | yes, never their own | yes | yes |
| Principal | yes | no | no | no | no |
| Vice principal (academic) | no | no | no | no | no |
| Teacher, parent, student | no | no | no | no | no |

- The administrator writes here because it writes in the fee book today.
- The vice principal (academic) keeps the fee pages they have. Spending and
  salary totals are for fewer people, so nothing here is theirs.
- Everybody with a "no" in the first column gets the same flat 404 from every
  report, export and receipt, whatever the school holds. The principal, who may
  read, gets a sentence (403) when they try to write.
- Another school's figures are in another schema. No query here crosses one.

## The debtor list

For one term, normally the current one, each child who owes:

| Column | What it is |
|---|---|
| Brought forward | the sum of every entry for an **earlier** term |
| Billed | this term's charges, less charges reversed |
| Discounts | this term's discounts, less discounts reversed |
| Paid | this term's payments, less payments reversed and refunds given |
| Total owed | brought forward + billed - discounts - paid |
| Last payment | the day of the latest payment for this term or an earlier one that was not reversed |

- **Earlier** is by the date a term starts. Entries for a term **after** the one
  chosen are not in the list: choose the later term to see them.
- Only a child whose total owed is above zero is listed.
- **A family in credit is never set against one that owes.** That is the rule the
  dashboard and the fee book already follow (`fees/outstanding.py`). The list
  says how much credit there is, on its own line.
- So for any term, to the kobo:

      brought forward + billed - discounts - payments + reversals (+ refunds)
          = total owed - credit held for families

  and the rows of the list add up to exactly "total owed". The screen, the PDF
  and the CSV print this working under the list.
- **Nobody is dropped.** After the classes come two more sections:
  - **Left the school**: the child's membership has ended. Their last class is shown.
  - **Not in a class this term**: on the roll, but placed in no class.
- Sorted by total owed, highest first, inside each class. Totals per class and for
  the school.
- Filters: a class (or one of the two sections), a least amount owed, and "Owes
  from earlier terms only" (brought forward above zero). The ledger does not say
  which bill a payment was for, so the list does not guess whether this term's
  payment cleared last term's debt. Under a filter the working is not shown, as it is
  the whole school's.
- The guardian is the primary contact, else the one who receives invoices, else
  the first linked. The name and phone are the ones **this school** entered; a
  guardian's own details are used only where they have verified their link to
  this school, as on the roll.
- The dashboard's "Outstanding (all terms)" counts children placed this term.
  This list adds those who left and those in no class, so its total can be
  larger. The overview says how much of it is from those who left.

The PDF is A4, one class per page, the school's crest and name at the top, black
text on white.

## Expenses

An expense has a date, a category, a description, an amount, who was paid, how
(cash, transfer or POS), and optionally a receipt: a photo (15 MB) or a PDF
(20 MB), the limits photos and documents already have.

- **Never edited, never deleted**, in the app or in the database
  (`money_expense_append_only`, a trigger). A mistake is corrected with a
  **reversal**: a new row, the exact opposite, once, with a reason and the name
  of who did it (`money_reversal_is_exact`, `an_expense_reversal_says_why`,
  `an_expense_says_who_recorded_it`, `an_expense_is_reversed_at_most_once`).
- The recorder's name and the category's name are kept as they were that day.
  Reports group by category under its present name.
- A receipt is attached when the expense is recorded and cannot be swapped later.
- A double tap records one expense (`an_expense_form_records_once`).
- An expense cannot be dated in the future.

**Categories** start as Salaries, Diesel and power, Repairs and maintenance,
Teaching materials, Transport, Food, Utilities and internet, Exams and
registration fees, Levies and taxes, Other. The school can rename any and add
more. None is removed, as expenses point at it.

**Salaries** are one total for a month. An expense in that category names its
month, and a month takes one standing total: a second is refused until the first
is reversed. Nothing here asks for, or has a place for, a member of staff's name.
What each person is paid is payroll (`docs/payroll.md`), which does not post to this list: the total is typed here.

**Approval** is a school setting, "Expenses need the proprietor's approval", off
by default and changed only by an administrator. When it is on:

- An expense waits until **an administrator who did not record it** approves it.
  The service and the database both refuse a person approving their own
  (`money_approval_is_a_second_person`). A school with one administrator leaves
  the setting off.
- A waiting expense counts in no report. The reports say how many wait, and how much.
- Each expense keeps the rule of the day it was recorded. Turning the setting off
  does not wave through what was already waiting, and turning it on does not
  un-approve what was recorded before.
- There is no "refuse" button: an expense that should not stand is reversed, with
  the reason. A reversed expense can no longer be approved.

## Income and expenses

> This report counts money actually received and spent, not fees still owed.

For a term, or any two dates:

- **Money in**: fee payments received, less payments reversed, less refunds given.
  One line, "School fees received", because the ledger does not say which fee
  item a payment was for.
- **Money out**: approved expenses less expenses reversed, by category.
- **Money in minus money out.**
- Below, separately: total billed (after reversals and discounts) and total still
  owed. For a term these are the debtor list's own figures. For two dates, billed
  is what was charged between them, and still owed is what was owed at the end of
  the second.
- **The previous term** in one more column, when it has money in or out.

Rules:

- Money counts on the day it is for: a payment's `effective_on`, an expense's date.
  A reversal counts on the day it was made, so a term that was closed and printed
  does not change when an old mistake is corrected later. The one thing that can
  still change a printed report is approving an expense that was waiting, and the
  report says when any are.
- **A term's money runs from its first day to the day before the next term
  starts**, so holiday money belongs to the term that just ended, and every naira
  lands in exactly one term. December salaries count in the term the work was
  done. The cost of the rule: fees paid early, in December for second term, are
  first term income. The debtor list already shows what each term's bills have
  collected, and this report takes any two dates.
- When the next term is not set up yet, the term's money runs on until it is.
  Money dated before the school's first term is in no term; use dates to see it.
- Bank payments that arrived and are not yet matched to a child are not in the
  ledger, so they are not counted. The report says how many there are and how much.

## The overview

`/money/`: received this term, spent this term, still owed, and the **five classes
owing most**, each with its total and how many students owe, each opening that
class's debtor list. **No child is named on it**: it may be opened in front of
other people.

## Exports

CSV for payments (with refunds and reversals), the debtor list, expenses (with
reversals and approvals), and income and expenses. The debtor list as PDF too.

- Every one made, CSV or PDF, is recorded with who, when, which filters and how
  many rows (`money_moneyexport`, append-only). An export that cannot be recorded
  is not sent.
- UTF-8 with a byte-order mark. Amounts are plain naira with two decimals and no
  commas (`15000.50`), so a spreadsheet can add them. On screens and in the PDF
  they have the naira sign and commas.
- A text cell that starts with `=`, `+`, `-` or `@` gets a leading apostrophe, so
  a spreadsheet does not run it. A phone number keeps its plus sign that way too.
- The payments file adds up to the report's "School fees received", and the
  expenses file's counted rows to its "Money out".

## Out of scope

- Any amount for one member of staff. That is payroll, `docs/payroll.md`.
- Splitting a payment across fee items. The ledger would have to record it first.
- Budgets, bank reconciliation, a chart of accounts, a balance sheet, VAT.
- Income that is not school fees (uniform sales, donations, hall hire).
- Adding a receipt to an expense after it is recorded.
- Changing anything in the fee ledger: these pages only read it.

## The tests, and what proves them

`money/tests/`: two schools in every test, with the figures worked out by hand at the top
of `schools.py`. `tests/js/money.test.js` holds what each page draws, and
`tests/ui/money_expense.test.js` records an expense with a 12 megapixel receipt photo on a
360px phone.

Each rule was broken on purpose, its test seen to fail, and the rule put back:

| Broken | What failed |
|---|---|
| Reversals left out of the ledger sum | `test_the_total_is_billed_less_discounts_less_payments_plus_reversals` |
| Earlier terms left out of it | the same |
| Students who left dropped from the list | `test_a_student_who_left_and_owes_is_in_their_own_section` |
| Credit set against families who owe | `test_a_family_in_credit_is_not_listed_and_not_set_against_the_rest` |
| The model lets an expense be changed | `test_the_app_refuses_every_way_of_changing_one` |
| The trigger on expenses taken away | `test_postgres_refuses_what_goes_around_the_app` |
| A reversal needs no reason | `test_it_needs_a_reason_at_the_route_and_at_the_database` |
| A waiting expense counts | `test_a_waiting_expense_does_not_count_and_an_approved_one_does` |
| An administrator may approve their own (app, then database) | `test_nobody_approves_their_own`, both times |
| Discounts counted as money received | `test_only_money_received_and_approved_spending_count_and_match_the_ledger` |
| A payment's reversal not taken off | `test_a_payment_reversed_comes_off_on_the_day_it_was_reversed` |
| Holiday money left out of the term | `test_every_naira_lands_in_exactly_one_term_the_holiday_in_the_one_that_ended` |
| Reports open to every member of the school | `test_nobody_else_opens_any` |

The first two rounds found two tests that could not fail: Ada's two reversals were the same
amount and cancelled out, and the credit test never looked at the total. Both were mended
and broken again.

`docs/samples/money-*` are Crestfield's own files, as its principal downloads them.
