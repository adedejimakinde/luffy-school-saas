"""Entering and clearing marks. The only supported way to write a `Score`.

Two functions, because there are only two things a teacher does to a mark:
they set it, or they take it back. There is deliberately no `create_sheet()`
and no "initialise this class's scores" — a sheet is thirty students and
however many of them have been marked, and materialising rows for the rest is
the thing `models.py` exists to prevent.

Every write goes through `set_score()`, and every one of them answers the same
three questions before touching the table:

1. **Is this child ours?** `student_membership_id` is a bare id with no foreign
   key (docs/tenancy.md), so the column will take any integer, including a
   child at another school. Asked here because it cannot be asked in SQL.
2. **Can the assessment hold this mark?** A value above `max_score` is a
   percentage over 100 somewhere downstream. A cross-row rule, so no check
   constraint can express it.
3. **Is the mark still what the teacher was shown?** Two teachers with the same
   sheet open is ordinary. Every write is conditional on the `version` the
   caller was handed, and a stale one is refused rather than applied on top of
   whoever moved first.

A fourth question — **may this person mark at all?** — is asked only by the
`_as()` variants at the foot of this module, on the idiom `accounts.services`
set: the plain functions are primitives an import or a data migration can use,
and anything with a request behind it goes through `set_score_as()`. Authority
is the one rule that cannot live in the primitive, because a management command
has no actor to check. So is its narrowing: once a term has subject assignments,
a teacher marks only the subjects and classes given to them (`assignments.py`,
`_require_assigned()` below).

Still no screens and no HTTP here, for the same reason `fees.services` has
none: the other three rules have to hold for an import too, and a rule that
lives in a view only holds for the view. `gradebook/api.py` is a caller of this
module, not a second place the rules are written.
"""

from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from academics.services import placement_of
from accounts.models import Role
from accounts.students import why_not_a_student_here
from schools import sections

from . import assignments
from .models import ClearedMark, Score, ScoreConflict


class GradebookError(Exception):
    """A mark could not be written as asked.

    One base class for the whole module, as `fees.services.FeeLedgerError` and
    `schools.models.InvitationError` are for theirs: `except GradebookError`
    catches every refusal made here, not the half the caller thought to import.
    """


class NotThisSchoolsStudent(GradebookError):
    """The membership named is not a student of the school being marked.

    The check that earns the bare id, and the same one `fees.services` makes.
    Deliberately duplicated rather than shared: a gradebook that imports the
    bursar's module in order to score a child has the dependency backwards, and
    the two apps answer to different people. If a third tenant app needs it, it
    moves to `accounts` — where the `Membership` it asks about already lives —
    rather than one tenant app importing another.
    """


class InvalidScore(GradebookError):
    """Not a mark this assessment can hold.

    Three cases, one refusal from the caller's side: a fractional mark, a
    negative one, or one above what the assessment was out of. The last is the
    load-bearing one — `max_score` is the denominator of every percentage this
    data produces, so a value above it is a mark over 100% that no report card
    can explain, and it is a comparison between two rows, which is why it is
    here and in `Score.clean()` rather than in a check constraint.
    """


class ScoreChangedMeanwhile(GradebookError):
    """Somebody else wrote this mark after the caller was shown it.

    The refusal that makes a shared sheet safe. Carries `current` — the `Score`
    as it now stands, or `None` if the mark has since been cleared — so the
    caller can say *what* changed rather than only that something did.

    **The server's value is never touched by the write this refuses.** That is
    the whole promise, and since audit finding H-01 it holds after a mark is
    cleared and entered again: versions never repeat for one cell (`Score.version`),
    so a queued edit or a resent clear made against an earlier version cannot
    match the new mark. `record_conflict()` writes it down.
    """

    def __init__(self, message, current=None):
        super().__init__(message)
        #: The row as it stands now, or None if there is no longer one.
        self.current = current


class MarksLocked(GradebookError):
    """The sheet has left `draft`, so its marks are part of what is being checked.

    Carries `state` — where the sheet actually is — so the caller can say
    whether this is "the vice principal has it" or "this went home in March".
    The same shape as `results.ratings.RatingsLocked`, deliberately: the two
    halves of one report card should not refuse in two different vocabularies.

    **Over HTTP this is a 423.** Not a 409, which in this codebase means "the
    row moved while you were typing" and is answered by reloading and sending
    again — a released term never reopens, so that client retries for ever. Not
    a 403, which is a refusal of the caller's authority, and the caller's
    authority has not changed; the resource's state has.
    `gradebook.api` implements it and states the case in full.
    """

    def __init__(self, message, state=None):
        super().__init__(message)
        self.state = state


class _AnyVersion:
    """Sentinel type. See `ANY_VERSION`."""

    def __repr__(self):  # pragma: no cover - debugging aid
        return "ANY_VERSION"


#: Write regardless of what is already there. For callers with no screen and
#: nobody to conflict with — a bulk import, a data migration, a management
#: command — where the version check protects nothing and would only mean
#: reading every row twice.
#:
#: A sentinel rather than `expected_version=None` meaning "don't care", because
#: `None` already means something: *"I was shown no mark at all."* Overloading
#: it would make the default an unchecked overwrite, and the default has to be
#: the safe one — a caller who forgets to pass the version they were given is
#: refused, not silently allowed to clobber.
ANY_VERSION = _AnyVersion()


def _require_student_of_this_school(membership):
    """Refuse a membership that is not a student here, before anything is written.

    The rule itself now lives in `accounts.students`, which is where the
    docstring on `NotThisSchoolsStudent` above said it would go once a third
    tenant app needed it. `academics.ClassPlacement` was the third. What stays
    here is the *raising*: a caller catching `GradebookError` must still catch
    this, which it would not if the shared module raised a type of its own.
    """
    reason = why_not_a_student_here(membership, subject="a mark", holder="gradebook")
    if reason:
        raise NotThisSchoolsStudent(reason)
    return membership


def _require_this_card_has_not_gone_home(assessment, membership):
    """Has a card for this child, this term, already been frozen and sent home?

    Asked of the frozen rows, and **placement never enters into it**.
    `_require_the_sheet_is_open()` below reaches the sheet through
    `placement.class_group` — the class the child is in *today* — so releasing
    JSS 1A and then moving the child to JSS 3B leaves it looking at JSS 3B's
    untouched draft and permitting a write onto a card already in a parent's
    hand. `results.ratings._require_this_card_has_not_gone_home()` and
    `results.comments._require_this_card_has_not_gone_home()` are the same guard
    one and two tables over: **a guard on a released artefact keys off the
    artefact, not off the child's current placement**, because placement is a
    live fact that changes while release is an event that happened.

    **Asked of `ReleasedCard`, which every release writes for every child.**
    This used to ask `ReleasedTraitRating`, and `ratings.freeze_for_release()`
    writes none of those when the school has no conduct group switched on or no
    trait visible, so such a school lost this lock for a child who was then
    moved (issue #34, audit finding F-06). `results.cards.a_card_went_home()`
    reads the one row that exists unconditionally, so the answer no longer
    depends on what the card carried.
    """
    # Deferred on purpose, like the import below. See that docstring.
    from results.cards import a_card_went_home
    from results.models import SheetState

    # Asked of `ReleasedCard`, the row every release writes for every child on
    # the roster, whatever the school has switched on.
    if a_card_went_home(membership, assessment.term):
        # **Not "correcting one is a revision rather than an edit".** That
        # is what this said until task 8 was built and found it false: a
        # revision re-freezes a card from these tables, and these tables
        # refuse a write once the term is released — so reissuing reproduces
        # the same mark and the message sent the reader after a remedy that
        # does not exist. Issue #54 holds the decision that would make it
        # true; until then the honest thing is to name who can act.
        raise MarksLocked(
            f"{membership.name}'s report card for {assessment.term} has been "
            f"released to a parent. Its marks are part of what that card says, "
            f"so this one cannot be changed here. A released card is corrected "
            f"by reissuing it, and reissuing cannot yet reach a mark, so a "
            f"wrong one has to be raised with the principal.",
            state=SheetState.RELEASED,
        )


def _require_the_sheet_is_open(assessment, membership):
    """Marks are editable while the sheet is in `draft`, and not after.

    The seam this closes: the approval chain and the gradebook were built in the
    right order and never introduced, so a mark could be changed at any point
    after the chain left `draft` — including after release, which means a parent
    holding a card the database now disagrees with, with no revision and no
    audit row. `results` makes release terminal for the sheet's *state*; this is
    what makes it terminal for its *contents*.

    **A late import, and it is not stylistic.** `results` already imports this
    app — `results/api.py` for `Subject`, `results/positions.py` for `Score` —
    so a module-level import here would make the two apps mutually dependent at
    the package level. It happens to work today because `results/services.py`
    imports nothing from `gradebook`, but that is a fact about which module the
    edge lands on rather than a layering that holds. Deferring it to call time
    keeps the import graph honest at module scope and costs one dict lookup on
    a path that is already doing a locking query.

    Moving `ResultSheet` down into `academics` would resolve it properly and is
    a larger change than the bug being fixed; a released result is editable
    today, and a cleanliness concern should not gate a correctness fix. The
    import is reversible where the model move is not.

    **The sheet is locked, not merely read**, and the caller writes the mark in
    the same transaction — `results.services.locked_sheet_for()` is the same
    `SELECT ... FOR UPDATE` that `ratings._require_the_sheet_is_open()` takes.
    Unlocked, this is a check followed by an act on what it checked: a teacher
    pressing save while the vice principal presses submit would find the sheet
    in `draft` and commit a mark into a document submitted a millisecond later,
    leaving the signature attached to a sheet nobody signed.

    **A child with no placement is not refused.** Entering a mark has never
    required one, and adding that requirement here would be a different change
    with its own argument; no placement means no class, which means no sheet
    governs the mark. It is also the honest answer: there is nothing this
    function could be checking against.

    **Why this keys on the placement, and what stands in front of it.** `Score`
    reaches a class only through `academics.ClassPlacement`, because an
    assessment belongs to a `(term, subject)` and is sat by every class taught
    that subject. So this asks where the child sits *today*, which is the wrong
    key for a released card and the only key available here.
    `_require_this_card_has_not_gone_home()` runs first and asks the right one,
    off `ReleasedCard`, which every release writes for every child — so a
    child whose card went home never reaches this function, wherever they sit
    now.

    **The pre-sheet race, which the lock above does not close.**
    `locked_sheet_for()` returns `None` and locks nothing when no sheet exists,
    so the ordering promised above is a guarantee about sheets that *exist*. A
    mark begun before anybody opens the class's sheet can still land after
    somebody else opens *and* submits it in the same window. Closing that needs
    a lock on something other than the row;
    `results.ratings._require_the_sheet_is_open()` carries the identical residue
    and files it as
    [issue #30](https://github.com/adedejimakinde/luffy-school-saas/issues/30).
    This is that same race, not a second one.

    Returns nothing. The sheet it looked at is deliberately not handed back:
    neither caller needs it, and returning it would imply the mark is written
    against that row rather than merely permitted by it.
    """
    # Deferred on purpose. See the docstring — `results` imports this app.
    from results.models import SheetState
    from results import services as results_services

    placement = placement_of(membership.pk, assessment.term)
    if placement is None:
        return

    sheet = results_services.locked_sheet_for(placement.class_group, assessment.term)
    if results_services.is_open_for_writing(sheet):
        return

    if sheet.state == SheetState.RELEASED:
        # **Not "correcting one is a revision rather than an edit".** That
        # is what this said until task 8 was built and found it false: a
        # revision re-freezes a card from these tables, and these tables
        # refuse a write once the term is released — so reissuing reproduces
        # the same mark and the message sent the reader after a remedy that
        # does not exist. Issue #54 holds the decision that would make it
        # true; until then the honest thing is to name who can act.
        raise MarksLocked(
            f"{placement.class_group} for {assessment.term} has been released to "
            f"parents. Its marks are part of a card somebody is holding, so this "
            f"one cannot be changed here. A released card is corrected by "
            f"reissuing it, and reissuing cannot yet reach a mark, so a wrong "
            f"one has to be raised with the principal.",
            state=sheet.state,
        )
    raise MarksLocked(
        f"{placement.class_group} for {assessment.term} is "
        f"{sheet.get_state_display().lower()}, so its marks are part of what is "
        f"being reviewed and cannot be changed. Ask for the sheet to be sent "
        f"back if one is wrong.",
        state=sheet.state,
    )


def _require_not_uploaded_nationally(assessment, membership, value=None):
    """A CA mark that went up to the national portal stays as it went, until reopened.

    `docs/national-ca.md`. Asked of the upload's own record of what it covered
    (`results.national_ca.covering_upload()`), never of the child's class today,
    for rule 1's reason. The paper named Exam is never CA and never locked here.
    Writing the mark it already holds changes nothing and is let through, so a
    retried save is not refused for having worked. The database holds the same
    rule (`gradebook_scores_stop_at_national_upload`).
    """
    # Deferred, as `_require_the_sheet_is_open()` defers its import: `results`
    # imports this app.
    from results.national_ca import covering_upload

    upload = covering_upload(assessment, membership.pk)
    if upload is None:
        return
    if value is not None:
        current = _current(assessment, membership.pk)
        if current is not None and current.value == value:
            return
    raise MarksLocked(
        f"{assessment.subject.name} {assessment.name} for {membership.name} was uploaded to the "
        f"national CA portal with {upload.class_group_name}'s {upload.term_label} CA on "
        f"{upload.at:%d %B %Y} by {upload.marked_by_name}. Past CA must not be altered, so this "
        f"mark cannot be changed. The principal can reopen it, with a written reason, on the "
        f"National CA upload page.",
        state="uploaded",
    )


def _require_not_on_a_ca_sheet(assessment, membership, value=None):
    """A CA mark a submitted CASS or BECE sheet carried stays as it went, until reopened.

    `docs/ca-ledger.md`. The same shape as the national upload above, asked of what the
    sheet carried (`results.ca_ledger.covering_submission()`). The database holds it too
    (`gradebook_scores_stop_at_ca_sheet`).
    """
    from results.ca_ledger import REOPEN_HOW, covering_submission

    sheet = covering_submission(assessment, membership.pk)
    if sheet is None:
        return
    if value is not None:
        current = _current(assessment, membership.pk)
        if current is not None and current.value == value:
            return
    raise MarksLocked(
        f"{assessment.subject.name} {assessment.name} for {membership.name} is on "
        f"{sheet.class_group_name}'s {sheet.get_exam_display()} sheet for {sheet.session}, marked as "
        f"submitted on {sheet.at:%d %B %Y} by {sheet.marked_by_name}, so it cannot be changed. {REOPEN_HOW}",
        state="ca-sheet",
    )


def _require_a_mark_this_assessment_can_hold(assessment, value):
    if not isinstance(value, int) or isinstance(value, bool):
        raise InvalidScore(
            f"A mark is a whole number, like 12; {value!r} is not one. Half marks are not recorded."
        )
    if value < 0:
        raise InvalidScore(f"A mark cannot be negative. Got {value}.")
    if value > assessment.max_score:
        raise InvalidScore(
            f"{assessment.name} is out of {assessment.max_score}; {value} is more "
            f"than that."
        )
    return value


def _stamp(by):
    """A user, a pk, or None — all three spellings a caller might reach for."""
    return getattr(by, "pk", by)


def _current(assessment, membership_id):
    return Score.objects.filter(
        assessment=assessment, student_membership_id=membership_id
    ).first()


def _created(**fields):
    """`Score.objects.create()`, with the version the database actually gave it.

    The insert asks for the column's default, 1, and the trigger in
    `migrations/0007_a_marks_version_never_repeats` raises it above the cell's last
    clear. `create()` returns only the primary key, so without this read the
    caller would be handed 1 and the phone would save its next edit against a
    version the row never had.
    """
    score = Score.objects.create(**fields)
    score.refresh_from_db(fields=["version"])
    return score


#: SQLSTATE 23505. Named rather than spelled inline at two call sites.
_UNIQUE_VIOLATION = "23505"

#: The constraint whose firing means "somebody else got there first". Matched by
#: name, because it is the only one of the eight on this table that means that.
_COLLISION = "one_score_per_student_per_assessment"


def _is_the_first_mark_colliding(exc) -> bool:
    """Did `one_score_per_student_per_assessment` fire, or something else?

    `IntegrityError` is the table refusing a row, and it says nothing about
    *which* rule refused it. Exactly one of them — the uniqueness of a mark per
    student per assessment — means a second writer got there first, which is the
    conflict `ScoreChangedMeanwhile` describes and the one a caller fixes by
    reloading. The other seven are the five `CHECK (... >= 0)` constraints, the
    primary key, and the foreign key onto `Assessment`; reporting any of those
    as "somebody changed this mark" sends the caller round a reload loop that
    cannot terminate and buries a real failure behind a routine-looking refusal.

    Asked of the constraint that actually fired, via psycopg2's `diag`, rather
    than inferred from whether a row is there now. The inference is a proxy and
    wrong in both directions: a genuine collision whose row is cleared in the
    moment between the failed insert and the check looks like a real failure,
    and a `CHECK` violation on a student who *does* already have a mark looks
    like a collision. The constraint name is the fact itself.

    Postgres-only, like the rest of this codebase — `django_tenants` puts each
    school in its own schema and no other backend has those. A cause that
    carries no `pgcode` is treated as "not a collision", so an unrecognised
    error is re-raised intact rather than relabelled as a conflict.
    """
    cause = exc.__cause__
    diagnostics = getattr(cause, "diag", None)
    return (
        getattr(cause, "pgcode", None) == _UNIQUE_VIOLATION
        and getattr(diagnostics, "constraint_name", None) == _COLLISION
    )


def set_score(assessment, membership, value, *, expected_version=None, by=None):
    """Enter or change one student's mark on one assessment. Returns the `Score`.

    `expected_version` is the contract with whoever is holding a sheet: it is
    the `version` they were shown, and `None` means they were shown no mark at
    all. The write happens only if that is still true, so the second of two
    teachers editing the same cell is refused with `ScoreChangedMeanwhile`
    rather than quietly overwriting the first. Pass `ANY_VERSION` to write
    regardless — see the sentinel's own note for when that is the honest answer.

    Not `update_or_create()`, which reads and then writes and loses the race in
    between; the version lives in the `WHERE` clause of a single statement, and
    the unique constraint catches the insert half. Both losses are reported the
    same way, because from the caller's side they are the same event.
    """
    _require_student_of_this_school(membership)
    _require_a_mark_this_assessment_can_hold(assessment, value)

    # The state check is *inside* the transaction that writes, holding the
    # sheet's row lock across it — see `_require_the_sheet_is_open()`. Checking
    # outside and writing inside is two transactions with a submission free to
    # land between them. The helpers below open their own atomic blocks, which
    # become savepoints here, which is exactly what their note asks for: an
    # `IntegrityError` still rolls back only the failed write.
    with transaction.atomic():
        # The artefact first, then the placement. The order is the rule: a card
        # that went home is a fact about this child, and the sheet check below
        # can only ask about the class they sit in now.
        _require_this_card_has_not_gone_home(assessment, membership)
        _require_the_sheet_is_open(assessment, membership)
        _require_not_uploaded_nationally(assessment, membership, value)
        _require_not_on_a_ca_sheet(assessment, membership, value)

        if expected_version is ANY_VERSION:
            return _write_regardless(assessment, membership.pk, value, by)
        if expected_version is None:
            return _insert_first_mark(assessment, membership.pk, value, by)
        return _update_the_mark_shown(
            assessment, membership.pk, value, expected_version, by
        )


def _insert_first_mark(assessment, membership_id, value, by):
    """The caller was shown no mark, so this must be an insert."""
    try:
        # Its own atomic block: an IntegrityError marks the *enclosing*
        # transaction unusable, so a caller who wraps a whole sheet in
        # `transaction.atomic()` and catches ScoreChangedMeanwhile could
        # otherwise not go on to write the next student.
        with transaction.atomic():
            return _created(
                assessment=assessment,
                student_membership_id=membership_id,
                value=value,
                recorded_by_id=_stamp(by),
                updated_by_id=_stamp(by),
            )
    except IntegrityError as exc:
        # Which IntegrityError, though? Only the uniqueness collision means
        # somebody entered the first mark between the caller being shown the
        # sheet and this write. Anything else is a real failure and leaves here
        # untouched — see `_is_the_first_mark_colliding()` for why that is asked
        # of the constraint rather than of whether a row is there now.
        if not _is_the_first_mark_colliding(exc):
            raise
        # `current` can still be None: the row this collided with may have been
        # cleared in the moment since. That is a different sentence, not a
        # different outcome — the caller's write did not happen either way.
        current = _current(assessment, membership_id)
        stands_at = (
            "has been marked and cleared since"
            if current is None
            else f"now stands at {current.value}/{assessment.max_score}"
        )
        raise ScoreChangedMeanwhile(
            f"This was unmarked when you opened it and {stands_at}. Reload "
            f"before entering it again.",
            current=current,
        ) from None


def _update_the_mark_shown(assessment, membership_id, value, expected_version, by):
    """Conditional on the version the caller was handed, in one statement."""
    rows = Score.objects.filter(
        assessment=assessment,
        student_membership_id=membership_id,
        version=expected_version,
    ).update(
        value=value,
        version=F("version") + 1,
        updated_by_id=_stamp(by),
        # Set by hand: `auto_now` is applied by `Model.save()`, and a queryset
        # `update()` never calls it. Without this line the column would keep
        # the time of the last write that went through the ORM's save path,
        # which after this function exists is none of them.
        updated_at=timezone.now(),
    )
    if rows == 0:
        current = _current(assessment, membership_id)
        if current is None:
            raise ScoreChangedMeanwhile(
                f"Conflict: you sent {value} against version {expected_version}, "
                f"and that mark has been cleared since you were shown it. Your "
                f"{value} was not saved. Enter it afresh if it should be there.",
                current=None,
            )
        raise ScoreChangedMeanwhile(
            f"Conflict: you sent {value} against version {expected_version}, and "
            f"this mark now stands at {current.value}/{assessment.max_score} "
            f"(version {current.version}). {current.value} was kept and your "
            f"{value} was not saved. Reload before saving.",
            current=current,
        )
    return Score.objects.get(
        assessment=assessment, student_membership_id=membership_id
    )


def _write_regardless(assessment, membership_id, value, by):
    """`ANY_VERSION`: update if there is a row, insert if there is not.

    Two attempts, because either half can lose a race with a concurrent writer
    — the update finding nothing because the row was just cleared, or the
    insert colliding because it was just created. A second pass resolves it;
    a third would mean something other than a race, so it is reported.
    """
    for attempt in (1, 2):
        rows = Score.objects.filter(
            assessment=assessment, student_membership_id=membership_id
        ).update(
            value=value,
            version=F("version") + 1,
            updated_by_id=_stamp(by),
            updated_at=timezone.now(),
        )
        if rows:
            return Score.objects.get(
                assessment=assessment, student_membership_id=membership_id
            )
        try:
            with transaction.atomic():
                return _created(
                    assessment=assessment,
                    student_membership_id=membership_id,
                    value=value,
                    recorded_by_id=_stamp(by),
                    updated_by_id=_stamp(by),
                )
        except IntegrityError as exc:
            # Same question as `_insert_first_mark()`, and it matters more here
            # because this path retries: a constraint that is not the collision
            # will fail again on the second pass and every pass after it, so
            # retrying it only delays the error and then mislabels it.
            if not _is_the_first_mark_colliding(exc):
                raise
            if attempt == 2:
                raise ScoreChangedMeanwhile(
                    "This mark is being written by somebody else faster than it "
                    "can be replaced. Try again.",
                    current=_current(assessment, membership_id),
                ) from None
    raise AssertionError("unreachable")  # pragma: no cover


def _cleared_since(assessment, membership_id, expected_version) -> bool:
    """Has this empty cell been entered and cleared again since `expected_version`?

    A clear made against version *v* leaves the cell's `ClearedMark` at *v* + 1.
    Anything higher means a mark was entered after that and cleared too, so a clear
    still carrying *v* is stale. `ANY_VERSION` and "shown no mark" have nothing to
    be stale against.
    """
    if expected_version is ANY_VERSION or expected_version is None:
        return False
    cleared = ClearedMark.objects.filter(
        assessment=assessment, student_membership_id=membership_id
    ).first()
    return cleared is not None and cleared.version > expected_version + 1


def _entered_and_cleared_again(expected_version):
    return ScoreChangedMeanwhile(
        f"Conflict: you cleared this mark against version {expected_version}, and "
        f"since then it has been entered again and cleared again. Nothing was "
        f"changed. Reload to see it as it stands.",
        current=None,
    )


def clear_score(assessment, membership, *, expected_version, by=None):
    """Take back a mark. Returns nothing; the row is gone, and its version is not.

    A delete, not a zero and not a null. That is the module's whole premise:
    "not marked yet" is the absence of a row, so un-marking is removing one. A
    teacher who clears a mark and a teacher who enters 0 have said two different
    things, and the table has to keep them apart.

    `expected_version` is required — there is no default, because "clear
    whatever is there" is exactly the destructive write the version exists to
    prevent, and it is not worth a convenient spelling. `ANY_VERSION` is
    accepted for the callers that genuinely have no sheet.

    **The version carries on.** The trigger in
    `migrations/0007_a_marks_version_never_repeats` writes a `ClearedMark` at the
    deleted row's version plus one, and the next mark entered in this cell starts
    above it. So a stale edit or a resent clear made against the old mark can never
    match a new one (audit finding H-01). This function adds only who cleared it.

    Clearing a mark that is already gone is a no-op rather than an error: the
    end state the caller asked for is the end state that holds, and a retried
    request should not fail because it succeeded the first time. **But only when
    nothing has happened to the cell since the caller was shown it.** A clear sent
    against version 1 of a cell that has since been entered again and cleared
    again is not this caller's clear arriving twice; it is a stale write, and it is
    refused as a conflict like any other, though the cell is empty either way. The
    `ClearedMark` is what tells the two apart: the caller's own clear left it at
    exactly the version they sent plus one.

    **That promise survives the sheet guard, and it took an ordering to keep
    it.** The guards run *after* the check for a mark to delete, not before. Run
    first, they would refuse a retried DELETE of an already-cleared mark on a
    sheet that has since been submitted — the request whose whole point is that
    it is safe to send twice, failing precisely because it worked the first
    time. There is nothing for a released card to protect in that case: no row
    is being written, and the end state is the one the caller asked for.

    The existence check is unversioned on purpose. A row that is present at some
    *other* version is still a mark on a closed sheet, so it is `MarksLocked`
    and not `ScoreChangedMeanwhile`: telling that caller to reload and retry
    sends them round a loop that cannot terminate, because the sheet is what
    refused them and reloading does not reopen it.
    """
    _require_student_of_this_school(membership)

    with transaction.atomic():
        if _current(assessment, membership.pk) is None:
            if not _cleared_since(assessment, membership.pk, expected_version):
                return  # Already clear. Nothing to write, so nothing to guard.
            # Refused either way; a closed sheet is the more final answer.
            _require_this_card_has_not_gone_home(assessment, membership)
            _require_the_sheet_is_open(assessment, membership)
            raise _entered_and_cleared_again(expected_version)

        _require_this_card_has_not_gone_home(assessment, membership)
        _require_the_sheet_is_open(assessment, membership)
        _require_not_uploaded_nationally(assessment, membership)
        _require_not_on_a_ca_sheet(assessment, membership)

        rows = Score.objects.filter(
            assessment=assessment, student_membership_id=membership.pk
        )
        if expected_version is not ANY_VERSION:
            rows = rows.filter(version=expected_version)

        deleted, _ = rows.delete()
        if deleted and by is not None:
            ClearedMark.objects.filter(
                assessment=assessment, student_membership_id=membership.pk
            ).update(cleared_by_id=_stamp(by))
    if deleted:
        return

    current = _current(assessment, membership.pk)
    if current is None:
        if _cleared_since(assessment, membership.pk, expected_version):
            raise _entered_and_cleared_again(expected_version)
        return  # Already clear. Nothing to do and nothing to complain about.
    raise ScoreChangedMeanwhile(
        f"Conflict: you cleared this mark against version {expected_version}, and "
        f"it now stands at {current.value}/{assessment.max_score} (version "
        f"{current.version}). {current.value} was kept and has not been cleared. "
        f"Reload before clearing it.",
        current=current,
    )


def record_conflict(assessment, membership_id, *, sent_value, expected_version, error, by=None):
    """Write down a write that `ScoreChangedMeanwhile` refused. Returns the row.

    `sent_value` is the mark the phone sent, or `None` for a clear; `error` is
    the refusal, which carries the mark the server kept. Rule 8: a refusal leaves
    nothing else behind (see `ScoreConflict`).

    **Called by the caller, after the refused write's transaction is over**, not
    from inside `set_score()` or `clear_score()`. The refusal is an exception, so
    a row written inside their atomic block would roll back with it; and a keyed
    write from the outbox runs inside `sync.receipts.once()`, which rolls back
    everything a refused attempt did, on purpose, so that its receipt goes too.
    `gradebook.api` calls this once `once()` has answered.
    """
    current = error.current
    return ScoreConflict.objects.create(
        assessment_id=assessment.pk,
        assessment_name=assessment.name,
        student_membership_id=getattr(membership_id, "pk", membership_id),
        kind=ScoreConflict.Kind.CLEAR if sent_value is None else ScoreConflict.Kind.EDIT,
        sent_value=sent_value,
        expected_version=expected_version,
        kept_value=None if current is None else current.value,
        kept_version=None if current is None else current.version,
        detail=str(error)[: ScoreConflict._meta.get_field("detail").max_length],
        by_id=_stamp(by),
    )


# ---------------------------------------------------------------------------
# Actor-checked entry points.
#
# The functions above are primitives, in the same sense `accounts.services`
# means it: they keep a mark honest but ask nothing about who is entering it,
# which is what lets an import and a management command use them. Anything with
# a request behind it comes through here instead.
# ---------------------------------------------------------------------------

#: Roles that may write a mark at their own school.
#:
#: A teacher does the marking. A principal and an administrator are here
#: because entering a term's marks from a paper sheet is office work in most
#: schools, and a system that refused it would be worked around with a borrowed
#: teacher login — which is strictly worse, because then `recorded_by_id` names
#: the wrong person on every row it touches.
#:
#: The load-bearing half is who is absent. A bursar keeps the books and does not
#: mark; a parent and a student are the *subjects* of this data, and a STUDENT
#: membership is the very thing a `Score` is keyed on. Narrow this set if a
#: school wants marking kept to teachers — nothing else reads it.
MARK_ENTERING_ROLES = frozenset(
    {Role.TEACHER.value, Role.PRINCIPAL.value, Role.ADMIN.value}
)


class NotAllowedToMark(GradebookError):
    """The actor holds no role at this school that may enter marks.

    Under `GradebookError` like every other refusal here, so `except
    GradebookError` still means "the mark was not written". Callers that need to
    tell a refusal of *authority* from a refusal of *state* — an HTTP layer
    choosing between 403 and everything else — catch this one first.

    The parenthetical used to read "403 and 409", which stopped being true when
    `MarksLocked` became a 423: a refusal of state is now 409 when the mark
    moved and 423 when the sheet shut, and the only claim this class needs to
    make is that neither of them is this one.
    """


def can_enter_marks(actor, school) -> bool:
    """May `actor` write marks at `school`?

    Access-scoped, like every other authority question in this codebase: an
    invited or suspended teacher has a membership and no authority, because
    `roles_at()` is scoped to ACCESS_STATUSES.

    Platform staff are **not** admitted, and that is the one place this departs
    from `accounts.services.can_grant_memberships()`. Support staff repairing a
    membership is an operational act on the platform's own plumbing. Writing a
    child's academic record is not: it is the school's own act, it is what a
    report card is built from, and `recorded_by_id` would name a platform
    operator on the row. There is no case needing the override either — a mark
    is always entered by somebody at the school that taught it.
    """
    if not getattr(actor, "is_authenticated", False):
        return False
    return bool(set(actor.roles_at(school)) & MARK_ENTERING_ROLES)


def _require_marking_authority(actor, school):
    if not can_enter_marks(actor, school):
        raise NotAllowedToMark(
            f"{actor} may not enter marks at {school}. Marking is done by a "
            f"teacher, a principal or an administrator of the school that set "
            f"the assessment."
        )


class OpenDayIsTheClassTeachers(NotAllowedToMark):
    """An Open Day paper is written by the class teacher, once, for every subject.

    `docs/oyo-template.md`. The Open Day part of the Oyo State sheet is entered on
    the class teacher's screen (`gradebook.open_day.set_as()`) and copied to every
    subject; in a subject teacher's grid it is read-only, and this is the server
    saying so, whoever asks and however.
    """


def _require_not_open_day(assessment):
    from .models import PaperPart

    if assessment.part == PaperPart.OPEN_DAY:
        raise OpenDayIsTheClassTeachers(
            "The Open Day mark is entered once by the class teacher and copied to "
            "every subject, so it cannot be changed here."
        )


class NotAssignedToMark(NotAllowedToMark):
    """The term's marking is restricted, and this pair is not one of the actor's.

    A `NotAllowedToMark`, so every caller that turns that into a 403 already does the
    same with this, and a queued write in a teacher's outbox is held as final
    (`docs/offline.md` D6) rather than sent for ever.
    """


class NotThisClassesSubject(NotAllowedToMark):
    """The paper's subject belongs to another section, or to levels this class is not at."""


def _require_the_class_takes_it(assessment, class_group):
    """A paper is marked only in a class that takes its subject (`docs/sections.md`).

    Primary's Mathematics and Secondary's are two subjects with two sets of papers, so a
    mark in the wrong one would be a subject the child's card has no business printing.
    """
    if not assessment.subject.taken_by(class_group):
        raise NotThisClassesSubject(f"{class_group.name} does not take this {assessment.subject.name}.")


def _require_assigned(actor, assessment, membership):
    """Once the paper's term is restricted, a teacher marks only their own pairs, if any.

    The class is where the child sits in the paper's term, the same join
    `_require_the_sheet_is_open()` makes, and a child in no class that term cannot be
    marked by a narrowed teacher. `assignments.may_mark()` is the same rule for a caller
    that already knows the class; this is where it is asked on the way to the table, so
    no screen can walk past it.
    """
    school = membership.school
    term = assessment.term
    by_class_teacher = assignments.class_teacher_sections(school)
    if by_class_teacher or not sections.only_secondary(school):
        placement = placement_of(membership.pk, term)
        if placement is not None:
            group = placement.class_group
            _require_the_class_takes_it(assessment, group)
            if assignments.may_mark(actor, school, term, assessment.subject_id, group.pk):
                return
            raise NotAssignedToMark(
                f"The class teacher of {group.name} enters its scores. You are not its class "
                f"teacher this term, and have not been given {assessment.subject.name} there."
                if group.section in by_class_teacher
                else f"You are not down to teach {assessment.subject.name} to this child's class "
                f"this term, so you cannot mark it. The principal says who teaches what."
            )
    if not assignments.narrowed(actor, school, term):
        return
    placement = placement_of(membership.pk, term)
    held = assignments.pairs_of(actor, school, term)
    if placement is None or (assessment.subject_id, placement.class_group_id) not in held:
        raise NotAssignedToMark(
            f"You are not down to teach {assessment.subject.name} to this child's class "
            f"this term, so you cannot mark it. The principal says who teaches what."
        )


def set_score_as(
    actor, assessment, membership, value, *, expected_version=None, by=None
):
    """`set_score()` for a caller with a request behind it.

    Authority is asked at the *student's* school, which
    `_require_student_of_this_school()` then pins to the schema being written.
    Both questions have to be asked and they are not the same one: the first is
    whether this person may mark here at all, the second whether this child is
    taught here.

    `by` defaults to the actor, because on this path they are the same person
    and repeating them at every call site is how they eventually disagree.
    """
    _require_marking_authority(actor, membership.school)
    _require_not_open_day(assessment)
    _require_assigned(actor, assessment, membership)
    return set_score(
        assessment,
        membership,
        value,
        expected_version=expected_version,
        by=actor if by is None else by,
    )


def clear_score_as(actor, assessment, membership, *, expected_version, by=None):
    """`clear_score()` for a caller with a request behind it."""
    _require_marking_authority(actor, membership.school)
    _require_not_open_day(assessment)
    _require_assigned(actor, assessment, membership)
    return clear_score(
        assessment,
        membership,
        expected_version=expected_version,
        by=actor if by is None else by,
    )


__all__ = [
    "ANY_VERSION",
    "MARK_ENTERING_ROLES",
    "GradebookError",
    "InvalidScore",
    "MarksLocked",
    "NotAllowedToMark",
    "NotAssignedToMark",
    "NotThisSchoolsStudent",
    "OpenDayIsTheClassTeachers",
    "ScoreChangedMeanwhile",
    "can_enter_marks",
    "clear_score",
    "clear_score_as",
    "record_conflict",
    "set_score",
    "set_score_as",
]
