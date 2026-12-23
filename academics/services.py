"""Putting a child in a class, and moving them. The only supported way to write
a `ClassPlacement`.

Three things a school does to a placement: it makes one, it changes one, and it
carries a term's worth forward into the next term. Each is a separate function
because each is a different act with a different failure — and in particular
**placing and moving are not the same call**. `place_student()` refuses a child
who is already placed that term rather than quietly reassigning them: a silent
reassignment is a position in class changing under a report card that has
already been printed, and it is precisely the kind of write that should have to
be spelled.

Every write answers the same question first, on the idiom `fees.services` and
`gradebook.services` established: **is this child ours?** `student_membership_id`
is a bare id with no foreign key (docs/tenancy.md), so the column will take any
integer, including a child at another school. The rule itself now lives in
`accounts.students` — this module is the third caller, which is the trigger
`gradebook.services.NotThisSchoolsStudent` named for moving it there.

Authority is asked only by the `_as()` variants at the foot of the module, the
same split `gradebook.services` uses: the plain functions are primitives an
import or a data migration can call, and anything with a request behind it goes
through `place_student_as()`. A management command has no actor to check, so
authority cannot live in the primitive.

No screens and no HTTP here, for the reason the other two service modules have
none: the rules have to hold for an import too, and a rule that lives in a view
only holds for the view.
"""

from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from accounts.models import LIVE_STATUSES, Membership, Role
from accounts.staff import why_not_a_teacher_here
from accounts.students import why_not_a_student_here

from .models import ClassGroup, ClassPlacement, ClassTeacher, Term


class AcademicsError(Exception):
    """A placement could not be written as asked.

    One base class for the module, as `fees.services.FeeLedgerError` and
    `gradebook.services.GradebookError` are for theirs: `except AcademicsError`
    catches every refusal made here, not the half the caller thought to import.
    """


class NotThisSchoolsStudent(AcademicsError):
    """The membership named is not a student of the school doing the placing.

    Raised here rather than in `accounts.students`, which returns a sentence and
    raises nothing. That split is deliberate and its reasoning is in that
    module: each app keeps its own exception hierarchy, so a caller writing
    `except AcademicsError` still means "the placement was not written".
    """


class AlreadyPlaced(AcademicsError):
    """This child already sits in a group this term.

    Carries `current` — the placement as it stands — so a caller can say *which*
    group they are in rather than only that they are in one. Refused rather than
    overwritten: see this module's docstring on why placing and moving are two
    calls.
    """

    def __init__(self, message, current=None):
        super().__init__(message)
        #: The placement that already exists, or None if it was removed in the
        #: moment between the collision and the re-read.
        self.current = current


class NotPlaced(AcademicsError):
    """There is no placement to move, so there is nothing to change."""


class ResultsInTheChain(AcademicsError):
    """The class being joined or left has results submitted, checked or approved.

    What the vice principal checked and the principal approved was reckoned from
    a roster, and a release reads the roster afresh: positions, the class
    average and "of N" on every card. A child placed or moved in between would
    send home numbers nobody signed. Sending the sheet back opens the class
    again. Audit finding F-01.
    """


class NotAllowedToPlace(AcademicsError):
    """The actor holds no role at this school that may place children.

    Under `AcademicsError` like every other refusal here, so `except
    AcademicsError` still means "the placement was not written". A caller that
    needs to tell a refusal of *authority* from one of *state* — an HTTP layer
    choosing between 403 and 409 — catches this one first.
    """


#: SQLSTATE 23505, named rather than spelled inline.
_UNIQUE_VIOLATION = "23505"

#: The constraint whose firing means "somebody placed this child first".
_COLLISION = "one_class_placement_per_student_per_term"


class NotAllowedToSetTermLength(AcademicsError):
    """The actor holds no role at this school that may declare a term's length.

    Its own class rather than `NotAllowedToPlace`, even though the role set is
    identical today: the two answer different questions, and a caller catching
    "you may not place children" to explain a refusal about the calendar would
    print the wrong sentence the moment either set moves.
    """


class NotThisSchoolsTeacher(AcademicsError):
    """The membership named is not a TEACHER of the school being written to.

    The sibling of `NotThisSchoolsStudent`, and it names the school the teacher
    actually works at — correct for a log and a test, and a cross-tenant leak if
    it were ever returned to an HTTP caller. `results.api` answers a flat 404 for
    that reason; this message is for the people who can already see both.
    """


class NotAllowedToSetUp(AcademicsError):
    """The actor holds no role at this school that may shape its calendar.

    Its own class rather than reusing `NotAllowedToSetTermLength`: declaring
    how long a term was is a statement about a term that exists, and creating
    one is a statement about what the school teaches. They happen to admit the
    same roles today, and a caller catching one should not silently start
    catching the other if that stops being true.
    """


class NotAllowedToAssignClassTeachers(AcademicsError):
    """Who may say which teacher is answerable for a class group."""


def _is_the_placement_colliding(exc) -> bool:
    """Did `one_class_placement_per_student_per_term` fire, or something else?

    `IntegrityError` is the table refusing a row and says nothing about *which*
    rule refused it. Exactly one of them means a second writer got there first,
    which is what `AlreadyPlaced` describes and what a caller fixes by reloading.
    Reporting any other failure that way would send a caller looking for a
    placement that does not exist, and bury the real fault behind a
    routine-looking refusal.

    Which other failures can actually arrive here was measured rather than
    assumed, and the answer is narrower than it looks. Django declares
    PostgreSQL foreign keys `DEFERRABLE INITIALLY DEFERRED`, so a placement
    naming a `ClassGroup` or `Term` that does not exist **does not raise here at
    all** — the insert succeeds and the violation surfaces at commit, far from
    this `except`. `test_a_missing_class_group_is_not_reported_as_a_collision`
    pins that, because it is the sort of thing that changes under you: were a
    future migration to make those keys immediate, the guard below is what keeps
    them from being relabelled as a conflict.

    What does arrive here immediately is the unique constraint and the check
    constraints on the two positive-integer columns.

    Asked of the constraint that actually fired, via psycopg2's `diag`, rather
    than inferred from whether a row is there now — the inference is wrong in
    both directions under concurrency. Same reasoning, same shape, as
    `gradebook.services._is_the_first_mark_colliding()`.

    A cause carrying no `pgcode` is treated as "not a collision", so an
    unrecognised error is re-raised intact rather than relabelled.
    """
    cause = exc.__cause__
    diagnostics = getattr(cause, "diag", None)
    return (
        getattr(cause, "pgcode", None) == _UNIQUE_VIOLATION
        and getattr(diagnostics, "constraint_name", None) == _COLLISION
    )


def _require_student_of_this_school(membership):
    reason = why_not_a_student_here(
        membership, subject="a class placement", holder="register"
    )
    if reason:
        raise NotThisSchoolsStudent(reason)
    return membership


def _stamp(by):
    """A user, a pk, or None — all three spellings a caller might reach for."""
    return getattr(by, "pk", by)


def _require_results_not_in_the_chain(term, *class_groups):
    """Refuse while any of these classes' results for `term` are with a signatory.

    Submitted, checked and approved refuse. A draft, a class nobody has opened
    and a released class do not: a released card is frozen and is not changed
    by a placement, which is how it was before this guard.

    **Read first without a lock, then again with one.** The first read is what
    refuses nearly every time, and it never waits. A class in the middle of
    being released still reads `approved` from here, because the release has
    not committed, so a placement arriving mid-release is refused at once and
    does not queue behind the freeze to land the moment it commits.

    The second read is for the open sheet: it takes the row lock
    `results.services._move()` takes, and the caller writes the placement in
    the same transaction, so a submit either landed first and is seen here or
    waits until the placement has committed. In `pk` order, so two moves
    between the same pair of classes cannot deadlock on the pair.
    `order_by("pk")` also replaces `ResultSheet.Meta.ordering`, which would
    otherwise join and lock a term and a class row
    (`results.services.locked_sheet_for()`). A class with no sheet has no row
    to lock, the residue `gradebook.services._require_the_sheet_is_open()`
    describes.

    A late import: `results.services` imports this module.
    """
    from results.models import ResultSheet, SheetState

    in_the_chain = {
        SheetState.SUBMITTED: "are waiting for approval",
        SheetState.CHECKED: "are waiting for approval",
        SheetState.APPROVED: "have been approved",
    }
    ids = sorted({getattr(group, "pk", group) for group in class_groups if group is not None})
    if not ids:
        return

    def refuse_any(sheets):
        for sheet in sheets:
            if sheet.state in in_the_chain:
                raise ResultsInTheChain(
                    f"{sheet.class_group}'s results {in_the_chain[sheet.state]}. "
                    f"Send them back first to change the class."
                )

    sheets = list(
        ResultSheet.objects.filter(term=term, class_group_id__in=ids).order_by("pk")
    )
    refuse_any(sheets)
    # By `pk`, not by `state=draft`: a row that a submit changed while this
    # waited would fail a re-checked `WHERE state = 'draft'` and vanish from
    # the answer, which would read as "nothing to refuse".
    open_ids = [sheet.pk for sheet in sheets if sheet.state == SheetState.DRAFT]
    if open_ids:
        refuse_any(
            ResultSheet.objects.select_for_update(of=("self",))
            .filter(pk__in=open_ids)
            .order_by("pk")
        )


def placement_of(membership_id, term):
    """Where this child sits this term, or None."""
    return ClassPlacement.objects.filter(
        term=term, student_membership_id=membership_id
    ).first()


def place_student(class_group, term, membership, *, by=None):
    """Put one child in one group for one term. Returns the `ClassPlacement`.

    Refuses a child who is already placed that term, **including one already in
    this very group**. That second case looks like it should be a no-op, and is
    not: two administrators both believing they made the placement is a real
    disagreement about who did what, and `placed_by_id` would name whichever of
    them lost. A caller that genuinely wants "make sure they are in JSS 1A"
    asks `placement_of()` first, which is one line and says what it means.

    Deliberately does **not** refuse a child whose membership has ended. Placing
    one is usually a mistake, but not always: entering a past term's roster after
    the fact is real work, and the children in it have often left by then.
    Refusing here would block that with no way round it, and the failure it would
    prevent is a person placing the wrong child in the current term — which no
    status check catches anyway. `carry_forward_placements()`, which is the
    automated path and the one that would repeat such a mistake silently across a
    whole school, does filter them out.
    """
    _require_student_of_this_school(membership)

    try:
        # Its own atomic block: an IntegrityError marks the *enclosing*
        # transaction unusable, so a caller placing a whole class inside one
        # `transaction.atomic()` and catching AlreadyPlaced could otherwise not
        # go on to place the next child.
        with transaction.atomic():
            _require_results_not_in_the_chain(term, class_group)
            return ClassPlacement.objects.create(
                class_group=class_group,
                term=term,
                student_membership_id=membership.pk,
                placed_by_id=_stamp(by),
            )
    except IntegrityError as exc:
        if not _is_the_placement_colliding(exc):
            raise
        # `current` can still be None: the row this collided with may have been
        # removed in the moment since. A different sentence, not a different
        # outcome — the caller's write did not happen either way.
        current = placement_of(membership.pk, term)
        sits_in = (
            "has since been taken out of it"
            if current is None
            else f"is in {current.class_group}"
        )
        raise AlreadyPlaced(
            f"{membership.name or membership.user} {sits_in} for {term}. Move "
            f"them rather than placing them again.",
            current=current,
        ) from None


def move_student(class_group, term, membership, *, by=None):
    """Move a child who is already placed into a different group. Returns the row.

    Separate from `place_student()` because it is a different act: this one
    changes a position in class and a class average that may already have been
    read, and a school should have had to mean it.

    Moving a child into the group they are already in is a no-op rather than an
    error — the end state the caller asked for is the end state that holds, and
    a retried request should not fail because it succeeded the first time. That
    is the opposite of `place_student()`'s answer to the same input, and
    deliberately so: there, a second placement is a claim about who placed them;
    here, it is a claim about where they sit, and they already sit there.
    """
    _require_student_of_this_school(membership)

    with transaction.atomic():
        # Locked, because this is read-modify-write on one row and two
        # administrators moving the same child at the same instant would
        # otherwise both read the old group and both write their own — losing
        # one move with nothing to show a move was lost.
        current = (
            ClassPlacement.objects.select_for_update()
            .filter(term=term, student_membership_id=membership.pk)
            .first()
        )
        if current is None:
            raise NotPlaced(
                f"{membership.name or membership.user} is not in any group for "
                f"{term}, so there is nothing to move. Place them instead."
            )
        if current.class_group_id == class_group.pk:
            return current

        # Both classes: the one being left loses a child from its positions
        # and its average, the one being joined gains one.
        _require_results_not_in_the_chain(term, current.class_group_id, class_group)

        current.class_group = class_group
        current.placed_by_id = _stamp(by)
        # When they joined *this* class: what a bill reads to charge a child who
        # moved the lines the new class adds after they arrive (G-13).
        current.class_since = timezone.now()
        # `updated_at` is listed so that `auto_now` fires for it. Unlike a
        # queryset `update()`, `save(update_fields=...)` does run each named
        # field's `pre_save`, so it does not need setting by hand here — see
        # `gradebook.services._update_the_mark_shown()`, which does need to.
        current.save(update_fields=["class_group", "placed_by_id", "class_since", "updated_at"])
        return current


def remove_placement(term, membership) -> bool:
    """Take a child out of their group for a term. True if a row went.

    Returns False rather than raising when there was nothing there, on the same
    reasoning as `gradebook.services.clear_score()`: the end state asked for is
    the end state that holds.
    """
    _require_student_of_this_school(membership)
    with transaction.atomic():
        current = (
            ClassPlacement.objects.select_for_update()
            .filter(term=term, student_membership_id=membership.pk)
            .first()
        )
        if current is None:
            return False
        _require_results_not_in_the_chain(term, current.class_group_id)
        current.delete()
        return True


def carry_forward_placements(from_term, to_term, *, by=None) -> int:
    """Copy a term's placements into the next term. Returns how many were made.

    Without this, the first day of every term is a school with no rosters: every
    position in class and every class average has no denominator until somebody
    re-enters forty-five children per group by hand. That is not a convenience
    — it is the difference between per-term placement being viable and being
    quietly abandoned.

    **Children already placed in `to_term` are left exactly as they are**, not
    overwritten. Running this twice is therefore safe, and running it after a
    few children have already been placed by hand does not undo that work. The
    count returned is placements actually made, so a second run returns 0 and
    says so honestly rather than reporting the same work twice.

    Promotion is deliberately *not* what this does. It carries each child into
    the same group they were in, because moving JSS 1A into JSS 2A is a decision
    about who passed, and that decision is not this function's to make.

    Children whose membership has ended are left behind — see the comment on
    `still_enrolled` below for why that is a correctness rule and not a tidiness
    one. Their existing placement in `from_term` is untouched: they *were* in
    that class that term, and the report card for it says so.
    """
    already = set(
        ClassPlacement.objects.filter(term=to_term).values_list(
            "student_membership_id", flat=True
        )
    )
    source = list(ClassPlacement.objects.filter(term=from_term))

    # **Children who have left are not carried forward.** A placement is not
    # evidence that somebody is still enrolled — it is a record of where they
    # sat last term, and it stays true for the report card of the term it
    # belongs to. Copying it forward is a different claim, and for a child who
    # graduated or transferred in December it is a false one: they would appear
    # on January's roster, be counted in the class size, and drag the class
    # average towards a mark they were never going to be given.
    #
    # `LIVE_STATUSES`, not `ACCESS_STATUSES` — the question is "is this child
    # still ours?", not "can they sign in?". A suspended student is still
    # enrolled and still sits in the class.
    #
    # The school is checked as well as the status, cheaply, because this is the
    # one path that writes placements *without* going through
    # `_require_student_of_this_school()` for each child: the ids come from rows
    # already in this schema, and a guard that trusts its own input is the guard
    # that stops guarding the day something else writes that input.
    still_enrolled = set(
        Membership.objects.filter(
            pk__in=[placement.student_membership_id for placement in source],
            role=Role.STUDENT,
            status__in=LIVE_STATUSES,
            school__schema_name=connection.schema_name,
        ).values_list("pk", flat=True)
    )

    carried = [
        ClassPlacement(
            class_group_id=placement.class_group_id,
            term=to_term,
            student_membership_id=placement.student_membership_id,
            placed_by_id=_stamp(by),
        )
        for placement in source
        if placement.student_membership_id not in already
        and placement.student_membership_id in still_enrolled
    ]
    if not carried:
        return 0

    with transaction.atomic():
        # `ignore_conflicts` so that a placement created by somebody else
        # between the read above and this write is left alone rather than
        # taking the whole batch down. The alternative — one insert per child in
        # its own atomic block — is forty-five round trips to avoid a race this
        # handles in one, and the outcome is the same: the existing row stands.
        #
        # Counted before and after rather than from `bulk_create`'s return
        # value, which with `ignore_conflicts` hands back the list it was given
        # and cannot say which of them landed. The count is therefore of rows
        # that appeared, which is the honest number; a concurrent writer adding
        # a placement to `to_term` inside this window would be counted here too,
        # and that is the one inaccuracy, in a number used for reporting rather
        # than for any decision.
        _require_results_not_in_the_chain(
            to_term, *{placement.class_group_id for placement in carried}
        )
        before = ClassPlacement.objects.filter(term=to_term).count()
        ClassPlacement.objects.bulk_create(carried, ignore_conflicts=True)
        after = ClassPlacement.objects.filter(term=to_term).count()
    return after - before


# ---------------------------------------------------------------------------
# Actor-checked entry points.
#
# The functions above are primitives in the sense `accounts.services` means it:
# they keep a placement honest but ask nothing about who is making it, which is
# what lets an import and a management command use them. Anything with a request
# behind it comes through here instead.
# ---------------------------------------------------------------------------

#: Roles that may place a child in a group at their own school.
#:
#: Narrower than `gradebook.services.MARK_ENTERING_ROLES`, and the difference is
#: the point: a teacher enters marks for the children in front of them, but
#: which children those are is not a teacher's decision. Moving a child between
#: arms changes whose class average they count towards and whose position they
#: displace, which is an office act.
#:
#: A bursar keeps the books; a parent and a student are the subjects of this
#: data. None of the three appear.
PLACEMENT_ROLES = frozenset({Role.PRINCIPAL.value, Role.ADMIN.value})


def set_school_days(term, count, *, by=None):
    """Declare how many teaching days a term held. Returns the `Term`.

    **The school declares this; nothing computes it.** `Term.school_days`
    already carries the argument at length — weekends come out, but so do
    mid-term break, public holidays that move year to year, sports day and any
    day the school shut for weather. A computed count that disagreed with the
    school's own register would make every attendance figure wrong in a way
    nobody could explain. This function is the door onto that column, which
    until now had constraints, documentation and no writer at all: it was
    reachable only from the ORM, so `days_open` was null on every card that
    could ever have been released.

    `None` clears it, and clearing is a real act rather than an oversight — a
    term whose length was entered wrongly and is not yet known again is better
    described by a blank than by a number somebody has stopped believing. The
    constraints refuse the rest: at least one day, and no more than the term's
    own calendar span.

    Locked, because this is read-modify-write on one row and two administrators
    setting it at the same instant would otherwise both read the old value and
    both write their own, losing one with nothing to show a change was lost —
    the same reasoning `move_student()` records.

    **There is no screen for this**, and that is D12 in `docs/attendance.md`
    rather than an omission: there are no staff pages anywhere in this project
    yet, and inventing one here would drag this slice into the staff-UI problem
    the register screen already has to solve. The route exists; the screen comes
    when staff pages do.
    """
    with transaction.atomic():
        locked = Term.objects.select_for_update().get(pk=term.pk)
        locked.school_days = count
        locked.full_clean(exclude=["session", "name"])
        # Only the column that changed. `Term` carries no `updated_at` — see
        # the model — so there is no `auto_now` field to list, and listing one
        # that does not exist is a `FieldError` at save time rather than at
        # import.
        locked.save(update_fields=["school_days"])
        return locked


#: Roles that may set up a school's calendar and its class groups.
#:
#: The same set as `PLACEMENT_ROLES`, and for the same reason it gives: this is
#: office work rather than a teacher's. A term and a class group are the two
#: things every other tenant table hangs off — a placement, a register, a
#: result sheet, a card — so the set that may create them is the set that
#: answers for the school's shape.
SETUP_ROLES = PLACEMENT_ROLES


def create_term(session, name, starts_on, ends_on, **fields):
    """Open a term's record. Returns it, in `draft` as far as anything else is
    concerned — a `ResultSheet` is created lazily and a register needs marks.

    **Creating does not make it current.** Those are two decisions, and a
    school opening next term's record in advance while this one is still being
    taught is ordinary rather than a corner case. `set_current_term()` is the
    other one, said out loud.

    `full_clean()` before the write, so `term_ends_after_it_starts` and
    `next_term_starts_after_this_one_ends` arrive as sentences a person can
    act on rather than as an `IntegrityError` from Postgres. The constraints
    are still what hold the rule — this is what turns them into a message,
    which is the layering `_require_not_already_signed()` describes for the
    chain.
    """
    term = Term(session=session, name=name, starts_on=starts_on, ends_on=ends_on, **fields)
    term.full_clean()
    term.save()
    return term


@transaction.atomic
def set_current_term(term):
    """Make this the term the school is teaching. Returns it.

    **The old one is cleared in the same transaction**, and that is not
    tidiness: `one_current_term` is a `UniqueConstraint` on `is_current` where
    it is true, so setting a second without clearing the first is refused by
    the database. Doing both here means a school never has to know that, and
    never gets half of it.

    Clearing first, then setting — the order matters for the same constraint.
    The reverse raises before the clear can run.

    Idempotent: making the current term current again is a no-op rather than an
    error, because a screen doing it on a double click is not a mistake worth a
    refusal.
    """
    Term.objects.filter(is_current=True).exclude(pk=term.pk).update(is_current=False)
    locked = Term.objects.select_for_update().get(pk=term.pk)
    if not locked.is_current:
        locked.is_current = True
        locked.save(update_fields=["is_current"])
    return locked


def create_class_group(name, level=0, **fields):
    """Open a class group. Returns it.

    `level` is the school's own ordering and is **not** derived from the name:
    "JSS 1A" sorts before "JSS 10A" as text, and no string rule survives a
    school running Nursery, Primary and Senior in one place. The model says so
    at length; this is the writer that respects it.

    The name is kept as typed but for its spaces: none at either end and one
    between words, so " JSS  1A " is "JSS 1A" and cannot sit beside it as a
    second class that only looks the same.
    """
    group = ClassGroup(name=" ".join(str(name).split()), level=level, **fields)
    group.full_clean()
    group.save()
    return group


def can_set_up(actor, school) -> bool:
    """May `actor` create terms and class groups at `school`?

    Access-scoped like every other authority question here: an invited or
    suspended administrator has a membership and no authority, because
    `roles_at()` is scoped to ACCESS_STATUSES.
    """
    if not getattr(actor, "is_authenticated", False):
        return False
    return bool(set(actor.roles_at(school)) & SETUP_ROLES)


def _require_setup_authority(actor, school):
    if not can_set_up(actor, school):
        raise NotAllowedToSetUp(
            f"{actor} may not set up the calendar at {school}. That is done by "
            f"a principal or an administrator of the school."
        )


def create_term_as(actor, session, name, starts_on, ends_on, *, school, **fields):
    """`create_term()` for a caller with a request behind it."""
    _require_setup_authority(actor, school)
    return create_term(session, name, starts_on, ends_on, **fields)


def set_current_term_as(actor, term, *, school):
    """`set_current_term()` for a caller with a request behind it."""
    _require_setup_authority(actor, school)
    return set_current_term(term)


def create_class_group_as(actor, name, *, school, level=0, **fields):
    """`create_class_group()` for a caller with a request behind it."""
    _require_setup_authority(actor, school)
    return create_class_group(name, level=level, **fields)


#: Roles that may declare a term's length at their own school.
#:
#: The same set as `PLACEMENT_ROLES` and for the same reason: this is an office
#: act, not a teacher's. It is also the denominator of a number printed on every
#: card the school sends home, so the set that may change it is the set that
#: answers for the calendar.
TERM_LENGTH_ROLES = PLACEMENT_ROLES


def can_set_school_days(actor, school) -> bool:
    """May `actor` declare a term's length at `school`?"""
    if not getattr(actor, "is_authenticated", False):
        return False
    return bool(set(actor.roles_at(school)) & TERM_LENGTH_ROLES)


def _require_term_length_authority(actor, school):
    if not can_set_school_days(actor, school):
        raise NotAllowedToSetTermLength(
            f"{actor} may not set a term's length at {school}. How many days a "
            f"term taught is declared by a principal or an administrator."
        )


class CutoffFixed(AcademicsError):
    """A class of the term is past draft, so the term's attendance cut-off holds."""


def set_attendance_cutoff(term, day):
    """Set the last day whose registers count on the term's cards. `None` is the
    term's last day. Returns the `Term`.

    **Refused once any class of the term is past draft** (submitted, checked,
    approved or released). Each card's attendance is frozen at its release,
    counted to the cut-off then in force; moving it after one class has gone
    home would leave the classes of one term counted to different days, with
    nothing on either card to say so. Refusing from submission, not only from
    release, is also what keeps a release from reading the cut-off while it
    changes: between this check and any release are three more signed steps.

    The database holds the other rule, that the day is one of the term's
    (`the_attendance_cutoff_is_a_day_of_the_term`); `full_clean()` turns it
    into a sentence.
    """
    from results.models import ResultSheet, SheetState

    with transaction.atomic():
        locked = Term.objects.select_for_update().get(pk=term.pk)
        if locked.attendance_cutoff != day:
            moving = (
                ResultSheet.objects.filter(term=locked)
                .exclude(state=SheetState.DRAFT)
                .select_related("class_group")
                .order_by("pk")
                .first()
            )
            if moving is not None:
                raise CutoffFixed(
                    f"{moving.class_group}'s results for {locked} are "
                    f"{moving.get_state_display().lower()}, counted to "
                    f"{locked.attendance_through.day} {locked.attendance_through:%B %Y}. "
                    f"Every card of a term is counted to the same day, so the cut-off "
                    f"cannot be changed now."
                )
        locked.attendance_cutoff = day
        locked.full_clean(exclude=["session", "name"])
        locked.save(update_fields=["attendance_cutoff"])
        return locked


def set_open_day_as(actor, term, day, *, school):
    """The day of the term's Open Day, or `None` for none. Returns the `Term`.

    Printed beside "Open Day attended" on the Oyo State sheet. The office's act
    (`TERM_LENGTH_ROLES`); the database holds that it is a day of the term
    (`the_open_day_is_a_day_of_the_term`), and `full_clean()` says so in words.
    """
    _require_term_length_authority(actor, school)
    return set_open_day(term, day)


def set_open_day(term, day):
    """`set_open_day_as()` without asking who: for a caller that already has."""
    with transaction.atomic():
        locked = Term.objects.select_for_update().get(pk=term.pk)
        locked.open_day = day
        locked.full_clean(exclude=["session", "name"])
        locked.save(update_fields=["open_day"])
        return locked


def set_attendance_cutoff_as(actor, term, day, *, school):
    """`set_attendance_cutoff()` for a caller with a request behind it. The same
    people who declare the term's length (`TERM_LENGTH_ROLES`)."""
    _require_term_length_authority(actor, school)
    return set_attendance_cutoff(term, day)


def set_school_days_as(actor, term, count, *, school, by=None):
    """`set_school_days()` for a caller with a request behind it."""
    _require_term_length_authority(actor, school)
    return set_school_days(term, count, by=actor if by is None else by)


def can_place_students(actor, school) -> bool:
    """May `actor` place children into groups at `school`?

    Access-scoped like every other authority question here: an invited or
    suspended administrator has a membership and no authority, because
    `roles_at()` is scoped to ACCESS_STATUSES.

    Platform staff are **not** admitted, on the reasoning
    `gradebook.services.can_enter_marks()` set out: deciding which class a child
    sits in is the school's own act, it is what a position in class is computed
    from, and `placed_by_id` would name a platform operator on the row.
    """
    if not getattr(actor, "is_authenticated", False):
        return False
    return bool(set(actor.roles_at(school)) & PLACEMENT_ROLES)


def _require_placement_authority(actor, school):
    if not can_place_students(actor, school):
        raise NotAllowedToPlace(
            f"{actor} may not place children at {school}. Which group a child "
            f"sits in is set by a principal or an administrator of the school."
        )


def place_student_as(actor, class_group, term, membership, *, by=None):
    """`place_student()` for a caller with a request behind it.

    Authority is asked at the *student's* school, which
    `_require_student_of_this_school()` then pins to the schema being written.
    Both questions have to be asked and they are not the same one: the first is
    whether this person may place anyone here, the second whether this child is
    taught here.
    """
    _require_placement_authority(actor, membership.school)
    return place_student(
        class_group, term, membership, by=actor if by is None else by
    )


def move_student_as(actor, class_group, term, membership, *, by=None):
    """`move_student()` for a caller with a request behind it."""
    _require_placement_authority(actor, membership.school)
    return move_student(
        class_group, term, membership, by=actor if by is None else by
    )


def remove_placement_as(actor, term, membership) -> bool:
    """`remove_placement()` for a caller with a request behind it."""
    _require_placement_authority(actor, membership.school)
    return remove_placement(term, membership)


#: Who may say which teacher is answerable for a class group.
#:
#: The same set as `PLACEMENT_ROLES` and for the same reason: this is an office
#: act, not a teaching one. A teacher assigning themselves to a class group
#: would be granting themselves the authority to submit its results, which is
#: precisely the authority this table exists to scope (issue #25).
CLASS_TEACHER_ROLES = frozenset({Role.PRINCIPAL.value, Role.ADMIN.value})


def _require_teacher_of_this_school(membership):
    reason = why_not_a_teacher_here(
        membership, subject="a class teacher assignment", holder="class register"
    )
    if reason:
        raise NotThisSchoolsTeacher(reason)
    return membership


def class_teacher_of(class_group, term):
    """The `ClassTeacher` row for this group this term, or `None`."""
    return ClassTeacher.objects.for_class(class_group, term).first()


def is_class_teacher(membership_id, class_group, term) -> bool:
    """Is this membership the class teacher of this group, this term?

    `False` when nobody is assigned. An unassigned class has no class teacher,
    so nobody is it — which is a school configuration problem for a caller to
    phrase, not a hole for one to fall through.
    """
    return ClassTeacher.objects.is_class_teacher(membership_id, class_group, term)


def assign_class_teacher(class_group, term, membership, *, by=None):
    """Make one teacher answerable for one group for one term. Returns the row.

    Reassignment is an **update, not a second row**. A class has one class
    teacher at a time and the question every caller asks is "who is it now"; a
    history of who it has been is a different feature with a different table,
    and inventing it here would make `is_class_teacher()` ambiguous the first
    time anybody was replaced.

    That is a real limitation and it is worth naming: once a term's results are
    released, who signed them is recorded by `ResultSheetTransition.actor_id`,
    which is append-only and cannot be rewritten by a later reassignment. So the
    audit question — *who submitted this* — is already answered elsewhere and
    does not depend on this row still saying what it said in March.
    """
    _require_teacher_of_this_school(membership)

    row, _ = ClassTeacher.objects.update_or_create(
        class_group=class_group,
        term=term,
        defaults={
            "teacher_membership_id": membership.pk,
            "assigned_by_id": _stamp(by),
        },
    )
    return row


def unassign_class_teacher(class_group, term) -> bool:
    """Leave a group with no class teacher. True if there was one."""
    deleted, _ = ClassTeacher.objects.for_class(class_group, term).delete()
    return bool(deleted)


def can_assign_class_teachers(actor, school) -> bool:
    """May `actor` say who teaches what at `school`?

    Access-scoped like every other authority question here: an invited or
    suspended administrator has a membership and no authority, because
    `roles_at()` is scoped to ACCESS_STATUSES.
    """
    if not getattr(actor, "is_authenticated", False):
        return False
    return bool(set(actor.roles_at(school)) & CLASS_TEACHER_ROLES)


def _require_class_teacher_authority(actor, school):
    if not can_assign_class_teachers(actor, school):
        raise NotAllowedToAssignClassTeachers(
            f"{actor} may not assign class teachers at {school}. Who is "
            f"answerable for a class group is set by a principal or an "
            f"administrator of the school."
        )


def assign_class_teacher_as(actor, class_group, term, membership, *, by=None):
    """`assign_class_teacher()` for a caller with a request behind it.

    Authority is asked at the *teacher's* school, which
    `_require_teacher_of_this_school()` then pins to the schema being written —
    the two-question shape `place_student_as()` sets out, and not the same
    question twice.
    """
    _require_class_teacher_authority(actor, membership.school)
    return assign_class_teacher(
        class_group, term, membership, by=actor if by is None else by
    )


def unassign_class_teacher_as(actor, school, class_group, term) -> bool:
    """`unassign_class_teacher()` for a caller with a request behind it.

    This one was missing, and it was the only write in the module without an
    actor-checked sibling — which matters more here than the symmetry suggests.
    Taking the class teacher off a group is not the harmless half of assigning
    one: `results.services._require_class_teacher_scope()` then refuses *every*
    teacher with "has no class teacher for this term", so the group cannot
    submit its results at all. Exported unchecked, the first screen that needed
    "remove this class teacher" would have reached for the only function there
    was, and any signed-in teacher could have stopped a class they do not teach
    from being submitted.

    Takes `school` explicitly rather than reading it off a membership, because
    unlike every other `_as()` here there is no membership in the arguments —
    the whole act is the absence of one. The caller passes the school whose
    schema it is connected to, and `_require_class_teacher_authority()` asks
    whether this actor may set class teachers there.
    """
    _require_class_teacher_authority(actor, school)
    return unassign_class_teacher(class_group, term)


__all__ = [
    "SETUP_ROLES",
    "NotAllowedToSetUp",
    "can_set_up",
    "create_class_group",
    "create_class_group_as",
    "create_term",
    "create_term_as",
    "set_current_term",
    "set_current_term_as",
    "AcademicsError",
    "AlreadyPlaced",
    "CLASS_TEACHER_ROLES",
    "NotAllowedToAssignClassTeachers",
    "NotAllowedToPlace",
    "ResultsInTheChain",
    "NotAllowedToSetTermLength",
    "NotPlaced",
    "NotThisSchoolsStudent",
    "NotThisSchoolsTeacher",
    "PLACEMENT_ROLES",
    "TERM_LENGTH_ROLES",
    "assign_class_teacher",
    "assign_class_teacher_as",
    "can_assign_class_teachers",
    "can_place_students",
    "can_set_school_days",
    "carry_forward_placements",
    "class_teacher_of",
    "is_class_teacher",
    "move_student",
    "move_student_as",
    "place_student",
    "place_student_as",
    "placement_of",
    "remove_placement",
    "remove_placement_as",
    "set_school_days",
    "set_school_days_as",
    "CutoffFixed",
    "set_attendance_cutoff",
    "set_attendance_cutoff_as",
    "unassign_class_teacher",
    "unassign_class_teacher_as",
]
