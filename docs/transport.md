# School transport

Routes and their stops, the school's buses, which pupils ride which bus, the transport
fee on each rider's bill, a printed list for each bus, and an optional boarding check on
the attendant's phone. The app is `transport`, a school's own (in `TENANT_APPS`), so
every row is in the schema of the school it belongs to.

Status: **built.** This was written before the code; the one rule it left open, what a move
in the middle of a term adds to the bill, was decided by the owner on 26 December 2026: see
"Moving or removing a pupil", below. "Controls", at the end, says how each rule was proved.

## What was here before

Checked on 26 December 2026 against `main` at `715b129`, with no pull request open.

- **No** routes, buses or riders anywhere. "Transport" is only a name in the list of
  expense categories (`money/migrations/0003`), for what the school spends.
- `website/landing_school.py` told schools that Classnode has no school bus records. The
  sentence went in the pull request that shipped this.

| | What it is | What this reuses |
| --- | --- | --- |
| `fees.services` | The only way to write in the fee book | `charge()` for the fee, `discount_once()` for a credit |
| `fees.schedules` | A bill is a list of items for a **class**; applying it charges everybody in the class | Nothing. See "Why the fee is not a line on the class's bill" |
| `money.debtors` | Who owes, and the one guardian and phone shown for each child | Counts the fee with no change; its choice of guardian is the bus list's too |
| `attendance`, `sync`, `static/web/store.js` | The register, kept on the phone and sent once | The same outbox, keys and receipts for the boarding check |
| `academics.sections` | The sections a school runs, and the one a person is looking at | `view_for()` narrows the rider lists and the class picker |
| `accounts.Guardianship` | Who is a parent of whom | The parents' page |
| `audit.record()` | Who changed what, kept for good | Every change here, and every bus list printed |

## Switching it on

- **Off by default** (`schools.School.transport_on`). It is on the school's shared row, as
  `sections` is, so the menu knows without one more query on every page.
- Only the **administrator** switches it, from Setup (`/setup/transport/`). Each switch is a row in the audit trail.
- While it is off, every page and route of it answers "not here" to everybody, and the menu
  and the parents' pages do not name it.
- Switching it off deletes nothing. Charges already on a bill stay. Switched on again,
  everything is as it was.

## Models (all in the school's schema, except the switch)

People are bare ids (`docs/tenancy.md`, option 2). Money is whole kobo.

| Model | One row per | Holds |
| --- | --- | --- |
| `TransportSettings` | school | boarding check on or off (off), contact number for parents, show the driver's phone to parents (off) |
| `Bus` | bus | name, plate number, seats, driver's name and phone, attendant (a staff membership, optional), in use or not |
| `Route` | route | name, bus, one-way fee, both-ways fee, in use or not |
| `Stop` | stop on a route | name, landmark, morning pickup time, afternoon drop time, position |
| `Rider` | pupil's place on a route, for one term | pupil, term, stop, morning, afternoon, start date, the day it stopped (empty while they ride; they do not ride that day) |
| `RiderCharge` | place that was charged | the place, the ledger entry, the kind of fee (one-way or both ways), the fee for the full term on that day |
| `RiderCredit` | credit given when a place ended | the place, the ledger entry |
| `Boarding` | pupil, day and direction | boarded and dropped, each with when and by whom |

- **One current place per pupil per term**, held by a unique constraint.
- A place is for the morning, the afternoon or both, never neither. The start date is in
  the term.
- A `Rider` row is never deleted. A move ends one and starts another.
- About the driver only a name and a phone number are stored. There is no field for a
  licence or an ID number.
- A bus may serve more than one route.
- A route, stop or bus that has had riders is taken out of use, not deleted. A stop with
  current riders cannot be taken out until they are moved.

## Seats

Riders are counted **for each direction**, over every route the bus serves. When there are
more riders than seats the office is warned, on the route, on the bus and when the pupil
who goes over is assigned. **It is a warning and never a refusal.** A bus that makes two
runs in one morning is counted as one, so the warning can come early for such a bus.

## The fee

- A route has two amounts for a term: **one way** (morning or afternoon) and **both ways**.
  Each is above zero, because the ledger refuses a charge of nothing.
- Assigning a pupil posts one charge for the term through `fees.services.charge()`. The
  narration is copied when it is posted ("School bus: Panseke route, both ways"), so
  renaming a route changes no bill.
- The full term's fee is charged for a pupil's first place in a term, whatever the start
  date. Nothing is worked out by the day.
- **Once, however many times it is saved.** The place and its charge are written in one
  transaction, a place has at most one charge (`RiderCharge` is one to one with both the
  place and the ledger entry), and saving the same place again finds the one that is there.
- Changing a route's fee changes the next charge, never one already posted, as with a
  class's bill.
- It is a charge like any other, so the pupil's account, the debtor list, the money reports
  and the parents' balance count it with no change to any of them.

### Why the fee is not a line on the class's bill

A bill line belongs to a class: applying the bill charges **everybody** in it. And a child
who holds a charge naming a line of some other bill is skipped by their own class's bill
(`AppliedSummary.billed_elsewhere`), so a "transport bill" made of such lines would leave
every bus rider without their tuition. `charge()` with no line is the ledger's own way to
bill one child, and the class's bill takes no notice of it. A test holds that a rider is
still charged their class's bill.

### Moving or removing a pupil

**Nothing is reversed and nothing is deleted.** The new route's fee is its own charge, in
full unless the bursar says otherwise, and the old route's charge stays unless the bursar
credits some or all of it. Decided by the owner on 26 December 2026.

One form does it. Before anything is saved it shows, worked out by the server:

| | What the bursar may do with it |
| --- | --- |
| **Suggested credit** for the old route, by the weeks of term left | use it, give another amount, or keep the charge with no credit |
| **Suggested charge** for the new route, the same way | use it, give another amount, or charge the fee in full |
| What the family owes now, and **what they will owe** with the choices made | read it before saving |

- **Nothing changes the bill until it is saved.** The form asks the server for the figures
  and writes nothing.
- Neither choice is made for the bursar. A save without them is refused.
- **Any credit needs a reason**, and cannot be more than what is left of that place's charge
  (nothing, once the bursar has reversed it in the fee book). A place ends once, so it has at
  most one credit from here. It is posted by `fees.services.discount_once()`.
- A new charge is above zero and not more than the new route's fee.
- "What they owe" is the pupil's own account, as the fee book keeps it: a brother or sister
  has an account of their own.
- If the family's balance has changed since the form was shown (a payment came in), the save
  is refused and the form shows the new figures, so nobody saves a total they did not see.
- Taking a pupil off a route altogether asks for the credit half only.
- A pupil put back on a route in the same term is asked for the charge half, because they
  have been charged once already. A pupil's **first** place in a term is always the full fee.
- Changing only the stop, on the same route and in the same direction, charges nothing and
  asks nothing.

**The weeks.** A term's weeks are its days divided by seven, rounded up. The weeks gone are
the whole weeks from the first day of term to the day of the move. The weeks left are the
rest. A move in the seventh week of thirteen has six weeks gone and seven left:

| | Fee for the term | Suggested |
| --- | --- | --- |
| Credit for the old route | N30,000 | 7/13, N16,154 |
| Charge for the new route | N40,000 | 7/13, N21,538 |

Both are rounded to the nearest naira. The credit is worked out from the fee for the full
term as it was when the pupil was put on the route, not from what they were charged for part
of a term, and never comes to more than what is left of the charge.

## The bus list

For one bus, one direction and one day: each route, stop by stop, in the order the bus
reaches them, with each pupil's name and class and one guardian's phone number.

- The guardian is the primary contact, else the one who receives invoices, else the first
  linked. The number is the one this school entered, else the guardian's own where their
  link to this school is live. This is the debtor list's rule, in one place for both.
- Pupils who have left the school, and places that have not started or have ended, are not
  on it. Everybody who rides is, whatever section the reader is looking at.
- The PDF is A4, black on white, and every page is marked "Confidential: for the driver and
  attendant only".
- Each PDF made is a row in the audit trail: who, which bus, which direction, which day. A
  list that cannot be recorded is not sent. It is made by a POST, so a link fetched ahead
  of time records nothing.

## The boarding check

A school setting, off by default.

- The attendant opens today's list on a phone and ticks **Boarded** and **Dropped** for each
  pupil. A tick made by mistake can be taken off.
- **With no connection** it works as the register does (`docs/offline.md`): the page is kept
  by the service worker, the list from a copy on the phone, and the ticks wait in an outbox
  under the name of the person who made them. Each send carries a key, and `SyncReceipt`
  makes a second arrival of the same send do nothing.
- Only the ticks the attendant changed are sent, each with the time it was tapped. A tick has two values, so two people cannot leave a conflict: whatever one of them
  changed is either already so or becomes so.
- The page's frame names nobody, as the register's does, because it is kept on the phone.
- **Marked present, not boarded.** On the afternoon list, a pupil the day's register has
  present and who is not ticked Boarded is named at the top, under "Before the bus
  leaves", until they are ticked. It is worked out on the phone, so it also works with no
  connection, from the register as it was when the list was last fetched, and the page says
  when that was. A pupil with no register that day is not flagged: the page says there is no
  register for them yet, and never calls them absent.
- A page left open overnight files nothing under yesterday: the first tap brings up today's
  list. With no connection, yesterday's copy opens as today's names with nobody ticked.
- A pupil who has been moved off the bus since the list was drawn has nothing written, and
  the attendant is told by name.
- Nothing is sent to a parent.

## Who sees what

| | Switch on or off | Settings | Routes, stops, buses | Riders | Fees and credits | Bus list | Boarding check |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Administrator | yes | yes | change | change | yes | every bus | every bus |
| Bursar | no | yes | change | change | yes | every bus | every bus |
| Principal | no | no | read | read | no | every bus | read |
| Attendant | no | no | no | no | no | their bus | their bus |
| Parent | no | no | their child's | no | on the bill, as today | no | no |
| Anybody else | no | no | no | no | no | no | no |

- The principal reads. Assigning a pupil writes in the fee book, which the principal does
  not do (`fees.authority.WRITING_ROLES`). No amount is sent to the principal by any route
  here. They still read the fee book on its own pages, as today.
- The **attendant** is whoever a bus names, by their staff membership here, and only while
  it is active. It is a naming and not a new role, as an exam officer is. Somebody who works
  on the bus and nowhere else therefore needs a staff login with one of today's roles.
- A **parent** sees, for each of their own children: the route, the stop, its times, the
  bus's name, and the school's transport contact number. Never another child, another stop's
  riders or the attendant. The driver's name and phone only when the school switches that on.
- Everybody with no place here gets one flat 404, on every route, before anything is looked up.
- Another school's routes, buses and riders are in another schema. No query crosses one.

## Screens

- `/transport/`: for the office and the principal. Routes, buses and riders. One "Transport"
  item in the menu, which takes an attendant with no office role to their own bus.
- `/setup/transport/`: the switch, a plain form linked from Setup beside School sections.
- `/transport/bus/`: today's list, made for a phone and kept for no signal.
- `/transport/family/`: the parents', linked from their report cards page.
- The section switcher narrows the riders shown and the classes offered. It never narrows a
  bus list, the count of riders or the seats, which are about the whole bus. The boarding
  page is kept on the phone, so it carries no switcher.
- Every page keeps the 170 KB budget (`tests/test_budget.py`).

## Out of scope

- Messages to parents, and live tracking of a bus.
- A new "attendant" or "driver" role, and any sign-in for a driver.
- A driver's licence, ID number or documents; fuel, repairs and mileage (an expense is
  recorded in `/money/`).
- Fees worked out by the day or the distance. The weeks in "Moving or removing a pupil" are a
  suggestion a person accepts, never a charge the system makes.
- Copying riders from one term to the next. A place is for one term.
- Pupils seeing their own route.
- More than one current place for a pupil, such as one route in the morning and another in
  the afternoon.

## Controls

Each rule was broken on purpose, its test seen to fail for that reason, and the code put back
(`docs/operating-rules.md`). Every test has two schools in it.

| What was broken | The test that went red |
| --- | --- |
| One way is charged as both ways | `test_one_way_and_both_ways_each_put_the_routes_own_fee_on_the_bill` |
| The charge is one kobo and not the route's fee | `TheMoneyReportsTests` (debtor list and income page) |
| The form's key is not looked for | `test_a_form_sent_again_after_the_pupil_moved_on_charges_nothing` |
| Saving the place they already have is taken for a move | `test_the_place_they_already_have_saved_from_a_new_form_charges_nothing` |
| A move deletes the old charge | `test_the_old_place_ends_the_day_the_new_one_starts_and_neither_is_deleted` |
| Taking a pupil off reverses the charge | `test_kept_is_the_bill_as_it_was` |
| The database triggers are not made | `test_the_database_refuses_to_delete_a_place_or_rewrite_a_charge` |
| A credit needs no reason | `test_any_credit_needs_a_reason` |
| A form with no choice made keeps the charge | `test_neither_choice_is_made_for_the_bursar` |
| A credit may be more than the charge | `test_a_credit_is_never_more_than_the_charge_nor_a_charge_more_than_the_fee` |
| A total that has moved is saved anyway | `test_a_total_that_is_no_longer_the_one_shown_is_refused_and_writes_nothing` |
| The weeks gone are rounded up | `test_the_owners_example_seven_thirteenths_each_way` |
| The pupil is looked for at every school | `test_another_schools_pupil_or_stop_is_not_found` |
| A bus over its seats says nothing | `test_more_riders_than_seats_is_a_warning_and_never_a_refusal` |
| Only one route's riders are counted | `test_every_route_of_the_bus_counts_and_a_pupil_who_left_does_not` |
| The list ignores the direction | `test_the_right_pupils_at_each_stop_each_way` |
| A pupil is still listed on the day they stop | `test_only_who_rides_that_day` |
| A print is not recorded | `test_each_print_is_in_the_audit_trail_and_looking_is_not` |
| The confidential mark is gone | `test_a4_black_on_white_and_confidential_on_every_page` |
| A send that arrives twice is written twice | `test_a_run_sent_again_with_its_key_lands_once_and_puts_nothing_back` |
| Any day's register counts for today | `test_another_days_register_says_nothing_about_today` |
| An attendant is sent every bus | `test_sees_only_their_own_buss_list_and_boarding` |
| A parent is shown any child's place | `test_sees_their_own_childs_route_and_nobody_elses` |
| The driver is sent whatever the school chose | `test_never_the_driver_until_the_school_switches_it_on` |
| Parents see nothing outside the term's days | `test_shown_before_the_first_day_and_in_the_holiday_until_the_next_term` |
| The principal is sent the fees | `test_the_office_reads_everything_and_the_principal_everything_but_the_money` |
| The switch is not asked | `test_off_answers_nobody_and_deletes_nothing` |
| On the phone: a repeated send has a new key | `transport_bus.test.js`, "a send whose answer was lost goes again" |
| On the phone: what landed stays in the outbox | `transport_bus.test.js`, "ticks made with no signal are kept" |
| On the phone: nobody is flagged, or somebody already ticked is | `transport_bus.test.js`, "present and not boarded is named" |
| On the phone: whoever is signed in sends the last person's ticks | `transport_bus.test.js`, "never under another's name" |
| On the phone: a page left open overnight files under yesterday | `transport_bus.test.js`, "yesterday's copy opens today" |

Letting whoever is signed in send the last person's ticks at first turned nothing red: no test had
a page still open behind another person's sign-in. The test was made to, and the control repeated.

`tests/ui/transport.test.js` runs the attendant's page in a real browser with the network off.
