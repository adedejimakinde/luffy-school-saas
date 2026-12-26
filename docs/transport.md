# School transport

Routes and their stops, the school's buses, which pupils ride which bus, the transport
fee on each rider's bill, a printed list for each bus, and an optional boarding check on
the attendant's phone. The app will be `transport`, a school's own (in `TENANT_APPS`), so
every row is in the schema of the school it belongs to.

Status: **the design, written before the code. Nothing here is built yet.** One rule is
still to be decided by the owner: see "To decide", below.

## What was here before

Checked on 26 December 2026 against `main` at `715b129`, with no pull request open.

- **No** routes, buses or riders anywhere. "Transport" is only a name in the list of
  expense categories (`money/migrations/0003`), for what the school spends.
- `website/landing_school.py` tells schools that Classnode has no school bus records. That
  sentence changes in the same pull request that ships this.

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
- Only the **administrator** switches it, from Setup. Each switch is a row in the audit trail.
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
| `Rider` | pupil's place on a route, for one term | pupil, term, stop, morning, afternoon, start date, last day (empty while they ride) |
| `RiderCharge` | place that was charged | the place, the ledger entry, the kind of fee (one-way or both ways) |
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
- The full term's fee is charged whatever the start date. Nothing is worked out by the day.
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
bill one child, and the class's bill takes no notice of it. A test will hold that a rider is
still charged their class's bill.

### Removing or moving a pupil

- Nothing is reversed and nothing is deleted.
- The bursar or administrator must choose, with nothing chosen for them:
  - **keep the charge**, or
  - **add a credit**, with an amount and a reason, posted by `fees.services.discount_once()`.
    It cannot be more than that place's charge, less credits already given on it.
- Changing only the stop, on the same route and in the same direction, charges nothing and
  asks nothing.

### To decide

**When a pupil moves in the middle of a term to a route or direction with another fee, what
is added to the bill?** Not decided. For a pupil billed N30,000 for Route A who moves to
Route B, at N40,000:

| | Added | Owed if the old charge is kept | Owed if N30,000 is credited |
| --- | --- | --- | --- |
| **1. The new fee in full** (suggested) | N40,000 | N70,000 | N40,000 |
| **2. Only the difference** | N10,000 | N40,000 | N10,000 |
| **3. The bursar picks 1 or 2 each time** | either | either | either |

The same answer settles a pupil who is taken off a route and put back in the same term.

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
- Only the ticks the attendant changed are sent, compared with what the screen first
  showed. A tick has two values, so two people cannot leave a conflict: whatever one of them
  changed is either already so or becomes so.
- The page's frame names nobody, as the register's does, because it is kept on the phone.
- **Marked present, not boarded.** On the afternoon list, a pupil the day's register has
  present and who is not ticked Boarded is named at the top, under "Check before the bus
  leaves", until they are ticked. It is worked out on the phone, so it also works with no
  connection, from the register as it was when the list was last fetched, and the page says
  when that was. A pupil with no register that day is not flagged and is shown as "no
  register yet", never as absent.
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
- Fees worked out by the day or the distance.
- Copying riders from one term to the next. A place is for one term.
- Pupils seeing their own route.
- More than one current place for a pupil, such as one route in the morning and another in
  the afternoon.
