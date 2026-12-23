# The settings every Postgres in this repository starts with, in one place.
#
# Sourced by `entrypoint.sh` (production's database), `restore-serve.sh` (the
# weekly restore test's) and `.github/actions/test-database` (the one the suite
# and the screens job run against); `docker-compose.yml`'s development database
# repeats the number, and `schools/tests/test_lock_budget.py` holds all of them
# to it. Add a setting here and every one of them starts with it.
#
# ## max_locks_per_transaction
#
# Postgres's lock table is one shared pool of `max_locks_per_transaction x
# (max_connections + max_prepared_transactions)` slots, 64 x 100 = 6,400 by
# default. A transaction that creates tables holds a lock on every table and
# every index it made until it ends, and **making a school is one transaction**:
# `School.save()` runs CREATE SCHEMA and every migration inside the caller's
# `transaction.atomic()` (`schools.onboarding.create_school`). Today that holds
# about 2,750 locks (139 tables, 464 indexes), two fifths of the default pool. The
# suite does the same for every test (`schools/tests/tenants.py`, `make_school`,
# a clone that holds about 3,570) and runs four workers side by side, each
# holding up to three schools until its test ends, so a few overlapping tests
# used the pool up: CI failed with `out of shared memory` in whichever test was
# unlucky, never the same one twice.
#
# 768 makes the pool 76,800: about twenty schools being made at once, where the
# suite's worst case (twelve, with a quarter to spare) needs about 53,500. It also
# gives a `pg_dump` of the whole database, which locks every table of every school
# (139 each, today), room for hundreds of schools where the default had room for
# about forty five. The cost is shared memory for the lock table, tens of megabytes.
# It was 512 until the money reports and the shared files brought their tables, which
# together needed more than 51,200 (`schools/tests/test_lock_budget.py`).
#
# It is read at server start, so a running server cannot change it: a change here
# reaches production when the `db` container is recreated (`docs/deployment.md`,
# "Postgres settings").
#
# **A server restored from a backup must start with at least what the server
# that made the backup had** (Postgres refuses to recover with fewer), which is
# why `restore-serve.sh` takes these too.
CLASSNODE_PG_SETTINGS=(
  max_locks_per_transaction=768
)

CLASSNODE_PG_ARGS=()
for _setting in "${CLASSNODE_PG_SETTINGS[@]}"; do
  CLASSNODE_PG_ARGS+=(-c "$_setting")
done
unset _setting
