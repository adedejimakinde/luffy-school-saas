"""Blank schools kept ready, so a confirmed sign-up is handed one at once.

Making a school is a `CREATE SCHEMA` and a full migration: seconds of DDL that
has no place inside a web request (`schools.onboarding` says the same of the
operator's `create_school`). So `settings.SIGNUP_POOL_SIZE` schools (three) are
made ahead of time by a background job, each a real `School` row with its
schema migrated, inactive, with no `Domain` and nobody in it (`School.in_pool`,
and a constraint that a pooled school is inactive). A school joins the pool only
once its schema is whole (`_make_pooled()`). Confirming a sign-up claims
one in a single short transaction (`claim()`), and a job makes another.

## Two claims never get one school

`claim()` locks the oldest pooled row `FOR UPDATE SKIP LOCKED`: a second claim
at the same moment skips the row the first holds and takes the next, or finds
none. It never waits for, and never shares, a school.

## Never more than the target, whoever fills

`fill()` takes a Postgres advisory lock for the length of its run, without
waiting: a second filler that cannot have it returns at once, so a burst of
sign-ups queueing a refill each makes the pool up to the target once, not once
per sign-up.

## When the pool is empty

`claim()` returns None and the sign-up waits on "Preparing your school" while
`signup.tasks.prepare_school` makes one for it (`make()`), then refills.
"""

import secrets

from django.conf import settings
from django.db import connection, transaction

from schools.models import Domain, School

from . import addresses

#: What a pooled school is called until a sign-up names it. Never shown.
POOL_NAME = "Ready school"
#: `pg_try_advisory_lock`'s key for the filler: "pool" in ASCII.
_FILL_LOCK = 0x706F6F6C


def build_schema(school):
    """Save `school` and build its schema (CREATE SCHEMA and every migration).

    The one place a schema is built here; the tests put a copy of the template
    schema in its place, as `schools.tests.tenants.make_school` does."""
    school.save()


def _new_names():
    token = secrets.token_hex(6)
    return f"pool-{token}", f"sch_{token}"


def size() -> int:
    return School.objects.filter(in_pool=True).count()


def _make_pooled():
    """One blank school, claimable only once its schema is whole.

    The row is saved (and committed) before its schema is built and migrated,
    which takes seconds. So it is saved out of the pool and put in only after
    the build: a claim in between can never take a school whose tables are
    still being made. A build cut off half way (the worker killed) leaves an
    inactive school with no `Domain`, never served and never claimed."""
    slug, schema_name = _new_names()
    school = School(name=POOL_NAME, slug=slug, schema_name=schema_name, is_active=False, in_pool=False)
    build_schema(school)
    School.objects.filter(pk=school.pk).update(in_pool=True)
    school.in_pool = True
    return school


def fill(target=None) -> int:
    """Make pooled schools until there are `target` (the setting). Returns how many were made.

    Returns 0 at once when another filler is running."""
    target = settings.SIGNUP_POOL_SIZE if target is None else target
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [_FILL_LOCK])
        (locked,) = cursor.fetchone()
    if not locked:
        return 0
    made = 0
    try:
        while size() < target:
            _make_pooled()
            made += 1
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s)", [_FILL_LOCK])
    return made


def _name(school, *, name, label):
    school.name = name
    school.slug = label
    school.in_pool = False
    school.is_active = True
    school.save(update_fields=["name", "slug", "in_pool", "is_active"])
    Domain.objects.create(tenant=school, domain=addresses.host_for(label), is_primary=True)
    return school


@transaction.atomic
def claim(*, name, label):
    """Take the oldest ready school and give it `name` and the address `label`.

    Returns the school, or None when the pool is empty. One short transaction:
    an update and an insert, no DDL."""
    school = (
        School.objects.select_for_update(skip_locked=True)
        .filter(in_pool=True)
        .order_by("created_at", "pk")
        .first()
    )
    if school is None:
        return None
    return _name(school, name=name, label=label)


def make(*, name, label):
    """Make a school for one sign-up now, when the pool had none. In a job, never a request."""
    slug, schema_name = _new_names()
    # Never in the pool, so no claim can take it between being built and named.
    school = School(name=POOL_NAME, slug=slug, schema_name=schema_name, is_active=False)
    build_schema(school)
    with transaction.atomic():
        locked = School.objects.select_for_update().get(pk=school.pk)
        return _name(locked, name=name, label=label)


__all__ = ["POOL_NAME", "build_schema", "claim", "fill", "make", "size"]
