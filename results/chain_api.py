"""HTTP for the approval chain: see where every class stands, and take a step.

The chain has existed since the first results PR and has had **no HTTP surface
at all** — `submit`, `check`, `approve`, `release` and `send_back` were
reachable only from the ORM. This is the door, and `results/views.py`'s page is
what walks through it.

## The list is over class groups, not over sheets

A `ResultSheet` is created lazily: `open_sheet()` is `get_or_create`, so a
class nobody has looked at yet has no row. A list built from `ResultSheet`
would therefore show the classes somebody had already opened and silently omit
the ones nobody had — which is exactly backwards for a screen whose job is
"where does every class stand".

So the list is every active `ClassGroup` for the current term, with its sheet's
state where a sheet exists and `draft` where none does. Those two are the same
answer: `is_open_for_writing(None)` is true, and a term with no sheet is open
rather than closed.

## Nothing in the list costs a child

Three queries regardless of how many classes, and **not one of them touches a
student**: the groups, the sheets for this term, and the groups this login is
class teacher of. No roster, no marks, no counts. (A principal with a released
class gets a fourth, over `ReleaseOmission`, and a fifth, over `ReleaseCheck`.
That is the exception below, and it reads records rather than a roster.)

That is deliberate. A list that counted "38 of 45 marked" per class would be a
per-child read per row on the one screen a principal refreshes while waiting,
and the number it produced would be a second implementation of something the
marking sheet already answers. Detail is loaded when a sheet is opened.

## One exception: the children a release left out, and only for the principal

A released row carries `without_a_card`, the `ReleaseOmission` rows for that
sheet: the children placed into the class while its release ran, who got no
card (issue #47). That is a fourth query, over the record table and never over
a roster, so its cost is the number of omissions and not the size of a class;
and a fifth, over `ReleaseCheck`, one row per released sheet.

**Only a login that may release sees it**, and everybody else gets `null`
rather than an empty list, so "none" and "not yours to see" stay two answers.
A third stays apart from both: **"not known"**. A released sheet with no
`ReleaseCheck` is one whose release nobody checked, and its row carries
`left_out_checked: false` and `without_a_card: null` rather than an empty list
that would read as "nobody" (the review of #164). The check runs inside the
release and a failure stops it, so a release made through `services.release()`
always has its row. The "not known" answer is for any sheet released without
one, which the page must not report as a class that left nobody out.

A release whose check failed is not released at all. The step answers **503**
with `code: "left_out_not_checked"` and a sentence saying who was left out
could not be checked, and that nothing went home. Releasing again is the
recovery, and the row still offers it.

The rest of this list names no child for the reason above. The principal is
the exception because she pressed release and is the one who can act on it.

**The slip count is a second exception of the same kind.** A released row
carries `slips_printed` for a login that may print result-checker slips (the
principal or an administrator, `docs/messaging.md` D11): one more query, over the
released cards and the PINs, never over a roster. It is a number, and it names
nobody.
The same rows come back on the release step itself, because the check that
writes them commits with the release, before this module builds its answer.

## A step on a class with papers unmarked asks first

`submit`, `check` and `approve` answer **428** with `UnmarkedOut` when the class
has papers unmarked and the request did not carry that count: how many, per
subject. The same request with `{"unmarked": <the count>}` is taken, and the
count is written on the step's row in the log. The service counts under the
sheet's lock and is the gate (`services._require_unmarked_acknowledged()`);
the list above still carries no count, for the reason given there. Audit
finding F-05.

## Actions are computed here, and enforced in `services`

Each row carries the steps this login may take. That is a **convenience for
the screen, not the gate** — `services.submit()` and friends ask
`_require_authority()`, `_require_class_teacher_scope()` and
`_require_not_already_signed()` themselves, on the row read under the lock.
A page that hid a button would be a restriction anybody could bypass with a
POST, which is why the buttons are drawn from the same sets the service reads
rather than from a list written twice.

`may_submit` consults the class-teacher scope because `SUBMITTING_ROLES`
admits TEACHER and `_require_class_teacher_scope()` narrows it to their own
group — the hole issue #25 closed. An ADMIN is unaffected by that scope and so
is not asked about it.
"""

import json
from typing import List, Optional

from django.db.models import Count

from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.text import slugify
from ninja import Router, Schema

from academics.models import ClassGroup, ClassTeacher, Term
from academics.sections import view_for
from accounts.models import Role
from accounts.session import session_auth
from schools import sections

from notices import services as notices_services
from notices.models import Notice

from . import checker, omissions, pdf, services
from .models import ResultSheet, SheetState

router = Router(auth=session_auth)


class MessageOut(Schema):
    detail: str


#: The release step's answer when the check for children left out failed and
#: the release rolled back. A code as well as a sentence, because a 503 can
#: also come from something in front of this server, with no body of ours.
LEFT_OUT_NOT_CHECKED = "left_out_not_checked"


class NotCheckedOut(Schema):
    detail: str
    code: str = LEFT_OUT_NOT_CHECKED


#: A submit, check or approve refused because the class has papers unmarked
#: and the request did not say the number was seen. Audit finding F-05.
UNMARKED_PAPERS = "unmarked_papers"


class UnmarkedSubjectOut(Schema):
    subject: str
    unmarked: int


class UnmarkedOut(Schema):
    """The papers still unmarked, per subject, and the number to send back.

    **428, Precondition Required**: nothing is wrong with the request or the
    caller, and the same request with `{"unmarked": <this number>}` is taken.
    That second request is the page's "Submit anyway", and the number goes on
    the step's row in the log. Its own status so that this body does not share
    a schema with the 409s, which carry a signatory.
    """

    detail: str
    code: str = UNMARKED_PAPERS
    unmarked: int
    subjects: List[UnmarkedSubjectOut]


class SignatoryOut(Schema):
    """Who took a step, and when. The audit as a sentence rather than a row."""

    from_state: str
    to_state: str
    actor_id: int
    at: str


class AlreadySignedOut(Schema):
    """The same-signatory refusal, carrying the step they already took.

    **A 409 with a body, in the shape `gradebook.api.ConflictOut` established.**
    `AlreadySignedThisCycle` carries the prior transition for exactly this
    reason and nothing exposed it: "you may not check this" is not a sentence
    somebody can act on, and "you submitted this sheet — ask somebody else to
    check it" is.

    `existing` is nullable because the unique index can refuse a concurrent
    pair where this guard saw nothing yet. The page then prints `detail` alone,
    which is still true.
    """

    detail: str
    existing: Optional[SignatoryOut] = None


class NoCardOut(Schema):
    """A child the release left without a card, as `ReleaseOmission` froze her."""

    student_membership_id: int
    name: str
    reference: str
    noticed_at: str


class SheetRowOut(Schema):
    """One class group's standing, and what this login may do about it.

    `sheet_id` is null for a class nobody has opened. The page does not need it
    to act — the transition routes are keyed on the class group, and open the
    sheet themselves — but a null is the honest way to say "no row yet" rather
    than inventing one for a list.

    `without_a_card` is null unless the class is released **and** this login may
    release; see the module docstring.
    """

    class_group_id: int
    class_group: str
    sheet_id: Optional[int] = None
    state: str
    state_label: str
    may_submit: bool = False
    may_check: bool = False
    may_approve: bool = False
    may_release: bool = False
    may_send_back: bool = False
    without_a_card: Optional[List[NoCardOut]] = None
    #: For a released class and a login that may release: whether its release
    #: checked who it left out. False means `without_a_card` is not known,
    #: which is not the same as empty. Null for everybody else.
    left_out_checked: Optional[bool] = None
    #: A released class whose families this login may tell (`docs/messaging.md`
    #: D9): the principal, at a school that sends result notices.
    may_tell_families: bool = False
    #: How many result notices have been asked for about this class. Null for
    #: anybody who may not tell families, and for a class not released.
    families_told: Optional[int] = None
    #: A released class this login may print result-checker slips for
    #: (`docs/messaging.md` D11): the principal or an administrator.
    may_print_slips: bool = False
    #: How many children on this released class have a slip. Null for anybody
    #: who may not print them, and for a class not released.
    slips_printed: Optional[int] = None
    #: "Print report cards" (`results.class_print`): the principal, the vice
    #: principal (academic) and an administrator for any class, a class teacher
    #: for their own. A preview until the class is released. A mirror of
    #: `class_print.may_print()`, which every print route asks again.
    may_print_cards: bool = False
    #: The class's master broadsheet for this term (`results.broadsheet`), for a
    #: login that may read it: the same people as `may_print_cards`, by the same
    #: rule (`broadsheet.may_see` is `class_print.may_print`). Null for anybody
    #: else, whose "Broadsheet" link goes to the broadsheet page as before. The
    #: route behind the link asks again.
    master_broadsheet_url: Optional[str] = None


class ChainOut(Schema):
    term_id: Optional[int]
    term: Optional[str]
    rows: List[SheetRowOut]
    #: Looking at nursery, whose report card is not made yet: said where its classes would be.
    nursery: bool = False


class SendBackIn(Schema):
    """`reason` is required and must not be blank.

    Enforced in three places and that is not redundancy: the field is required
    here so a client learns before sending, `services.send_back()` refuses a
    blank one because it is callable without HTTP, and a check constraint
    refuses the row because neither of the first two is the database. A refusal
    that does not say what is wrong sends a teacher back to forty-five scores
    with no idea which to look at.
    """

    reason: str


def _school_of(request):
    """The school whose schema this request is already on.

    A 404 on the portal, matching every other tenant app: these tables do not
    exist there rather than existing and being empty.
    """
    school = getattr(request, "school", None)
    if school is None:
        raise Http404("No results on this host.")
    return school


#: One sentence for every refusal of authority on this router, so that "may you
#: act?" and "does that class exist?" cannot be told apart by their wording —
#: the gate `gradebook.api._MAY_NOT_MARK` sets, for the same oracle reason.
_MAY_NOT_ACT = (
    "Results are moved along by the class teacher, the vice principal "
    "(academic) and the principal of the school the class belongs to."
)


def _refuse_outsiders(request, school, roles):
    """The authority check, **before either lookup**.

    Takes `roles` rather than asking for them, because `roles_at()` is a query
    and every caller here needs the set anyway. Asking twice made the list cost
    three reads of one person's memberships — the middleware's, this one's and
    the view's — on the screen a principal refreshes while waiting.

    `OPENING_ROLES` is the union of everyone who can take any step, which is
    the same set `open_sheet()` admits — looking at where a class stands
    decides nothing. Asked first, because `get_object_or_404()` answers 404 for
    a row that is not there and lets the request reach a 403 for one that is:
    ask authority second and every route here becomes an existence oracle for
    class groups and terms, readable by any parent signed in at the school.
    """
    if not roles & services.OPENING_ROLES:
        return 403, MessageOut(detail=_MAY_NOT_ACT)
    return None


def _my_class_groups(request, school, term):
    """The group ids this login is class teacher of, this term. One query.

    `membership_id_at()` is access-scoped exactly as `roles_at()` is, so a
    suspended teacher has no membership here to be a class teacher with — the
    authority and the identity have to agree, and they only do if both ask the
    same question.
    """
    membership_id = request.user.membership_id_at(school, Role.TEACHER)
    if membership_id is None:
        return set()
    return set(
        ClassTeacher.objects.filter(
            term=term, teacher_membership_id=membership_id
        ).values_list("class_group_id", flat=True)
    )


def _actions(state, roles, group_id, mine):
    """Which steps this login may take on a sheet in this state.

    A mirror of what `services` enforces, and **only** a mirror: every one of
    these is asked again by the service on the locked row. Drawn from the same
    role sets so the two cannot drift by a role.
    """
    may_submit = (
        state == SheetState.DRAFT
        and bool(roles & services.SUBMITTING_ROLES)
        # A TEACHER is narrowed to their own group — issue #25's scope. An
        # ADMIN is not a teacher of anything, so the scope does not apply.
        and (Role.ADMIN.value in roles or group_id in mine)
    )
    return {
        "may_submit": may_submit,
        "may_check": state == SheetState.SUBMITTED and bool(roles & services.CHECKING_ROLES),
        "may_approve": state == SheetState.CHECKED and bool(roles & services.APPROVING_ROLES),
        "may_release": state == SheetState.APPROVED and bool(roles & services.RELEASING_ROLES),
        "may_send_back": state in {SheetState.SUBMITTED, SheetState.CHECKED, SheetState.APPROVED}
        and bool(roles & services.SENDING_BACK_ROLES),
    }


@router.get("/chain/", response={200: ChainOut, 403: MessageOut})
def chain(request):
    """Where every class stands this term, and what this login may do.

    Three queries, none of which touches a student — see the module docstring
    for why a "38 of 45 marked" column is deliberately absent, and for the one
    exception: a principal's released rows name the children the release left
    out.

    **Every class is listed, including the ones this login cannot act on.** A
    teacher seeing "JSS 3B — awaiting check" is reading her own school's
    progress, not somebody's results; the sheet carries no mark, no name and no
    number. Hiding those rows would make an empty list ambiguous — nothing to
    do, or nothing you may see — and a colleague asking "where is 3B?" would
    get "I cannot see it" from a system that simply declined to say.
    """
    school = _school_of(request)
    roles = set(request.user.roles_at(school))
    refused = _refuse_outsiders(request, school, roles)
    if refused is not None:
        return refused

    term = Term.objects.filter(is_current=True).first()
    if term is None:
        return ChainOut(term_id=None, term=None, rows=[])

    mine = _my_class_groups(request, school, term)
    sheets = {
        s.class_group_id: s for s in ResultSheet.objects.filter(term=term)
    }
    left_out = _left_out(roles, sheets.values())
    telling = _telling(roles, sheets.values())
    printing = _printing(roles, sheets.values())

    rows = []
    for group in view_for(request).reported(ClassGroup.objects.filter(is_active=True)):
        sheet = sheets.get(group.pk)
        # No row is the same answer as a draft row: `open_sheet()` is
        # `get_or_create`, so a class nobody has looked at is simply unopened.
        state = sheet.state if sheet else SheetState.DRAFT
        rows.append(
            SheetRowOut(
                class_group_id=group.pk,
                class_group=group.name,
                sheet_id=sheet.pk if sheet else None,
                state=state,
                state_label=SheetState(state).label,
                without_a_card=_no_card(left_out, sheet, state),
                left_out_checked=_check_finished(left_out, sheet, state),
                **_told(telling, sheet, state),
                **_printed(printing, sheet, state),
                **_actions(state, roles, group.pk, mine),
                may_print_cards=_may_print_cards(roles, group.pk, mine),
                master_broadsheet_url=_master_broadsheet_url(roles, group.pk, mine, term),
            )
        )
    view = view_for(request)
    return ChainOut(
        term_id=term.pk, term=view.headed(term), rows=rows,
        nursery=not view.plain and sections.NURSERY in view.looking_at,
    )


def _may_print_cards(roles, group_id, mine):
    """The chain's mirror of `class_print.may_print()`, from what it already read."""
    from . import class_print

    return bool(roles & class_print.PRINTING_ROLES) or (Role.TEACHER.value in roles and group_id in mine)


def _telling(roles, sheets):
    """`sheet id -> notices asked for`, for a login that may tell families; else None.

    One query for the whole list, over the notice table, and only when the
    school sends result notices and this login may release.
    """
    if not roles & services.RELEASING_ROLES or not notices_services.offered().result_notices:
        return None
    released = [s.pk for s in sheets if s.state == SheetState.RELEASED]
    counts = dict.fromkeys(released, 0)
    for row in (
        Notice.objects.filter(card__sheet_id__in=released)
        .values("card__sheet_id")
        .annotate(n=Count("id"))
    ):
        counts[row["card__sheet_id"]] = row["n"]
    return counts


def _master_broadsheet_url(roles, group_id, mine, term):
    """Where this login opens the class's master broadsheet, or None if it may not."""
    if not _may_print_cards(roles, group_id, mine):
        return None
    return f"/master-broadsheet/{group_id}/{term.pk}/"


def _printing(roles, sheets):
    """`sheet id -> children with a slip`, for a login that may print them; else None."""
    if not roles & checker.PRINTING_ROLES:
        return None
    return checker.slips_printed(s for s in sheets if s.state == SheetState.RELEASED)


def _printed(printing, sheet, state):
    if printing is None or sheet is None or state != SheetState.RELEASED:
        return {}
    return {"may_print_slips": True, "slips_printed": printing.get(sheet.pk, 0)}


def _told(telling, sheet, state):
    if telling is None or sheet is None or state != SheetState.RELEASED:
        return {}
    return {"may_tell_families": True, "families_told": telling.get(sheet.pk, 0)}


def _left_out(roles, sheets):
    """For released sheets, if this login may release: `rows`, sheet id -> its
    omissions, and `checked`, the sheets whose check after release finished.

    `None` for anybody else, so the extra queries are not even asked on their
    behalf.
    """
    if not roles & services.RELEASING_ROLES:
        return None
    released = [s.pk for s in sheets if s.state == SheetState.RELEASED]
    if not released:
        return {"rows": {}, "checked": set()}
    return {"rows": omissions.of_sheets(released), "checked": omissions.checked(released)}


def _check_finished(left_out, sheet, state):
    """True or False for a released sheet this login may release; None otherwise."""
    if left_out is None or sheet is None or state != SheetState.RELEASED:
        return None
    return sheet.pk in left_out["checked"]


def _no_card(left_out, sheet, state):
    if not _check_finished(left_out, sheet, state):
        # Not released, not this login's to see, or not known: none of them `[]`.
        return None
    return [
        NoCardOut(
            student_membership_id=row.student_membership_id,
            name=row.student_name,
            reference=row.student_reference,
            noticed_at=row.noticed_at.isoformat(),
        )
        for row in left_out["rows"].get(sheet.pk, [])
    ]


def _signatory(transition):
    if transition is None:
        return None
    return SignatoryOut(
        from_state=transition.from_state,
        to_state=transition.to_state,
        actor_id=transition.actor_id,
        at=transition.created_at.isoformat(),
    )


def _step(request, class_group_id, move, *, reason=None, unmarked=None, counts=False):
    """Open the sheet for this class and take one step on it.

    The sheet is opened rather than looked up, because a class nobody has
    opened is a class whose teacher may still submit it — and `open_sheet()` is
    `get_or_create`, so the second person to look is not an error.

    Every refusal the chain can raise is mapped to the status that says what
    kind of refusal it is: **403** for authority, **409** for the
    same-signatory rule (with the step they already took), **409** for a state
    that moved under them, **422** for a send-back with nothing in it, **428**
    for a submit, check or approve of a class with papers unmarked that did not
    say the number was seen (`UnmarkedOut`), and **503** for a release that
    could not check who it left out and so did not happen.
    """
    school = _school_of(request)
    roles = set(request.user.roles_at(school))
    refused = _refuse_outsiders(request, school, roles)
    if refused is not None:
        return refused

    group = get_object_or_404(ClassGroup, pk=class_group_id)
    term = Term.objects.filter(is_current=True).first()
    if term is None:
        return 409, MessageOut(
            detail="No term is open, so there are no results to move along."
        )

    try:
        sheet = services.open_sheet(group, term, request.user)
        if counts:
            moved = move(sheet, request.user, unmarked=unmarked)
        elif reason is None:
            moved = move(sheet, request.user)
        else:
            moved = move(sheet, request.user, reason)
    except services.UnmarkedPapers as exc:
        return 428, UnmarkedOut(
            detail=str(exc),
            unmarked=exc.total,
            subjects=[
                UnmarkedSubjectOut(subject=s.subject, unmarked=s.unmarked)
                for s in exc.subjects
            ],
        )
    except services.AlreadySignedThisCycle as exc:
        return 409, AlreadySignedOut(
            detail=str(exc), existing=_signatory(getattr(exc, "existing", None))
        )
    except services.NotAllowedToActOnResults:
        # Deliberately not the exception's own text, which names the actor and
        # the school; that belongs in a log, not in a response body.
        return 403, MessageOut(detail=_MAY_NOT_ACT)
    except (services.WrongState, services.ReleaseIsFinal) as exc:
        return 409, MessageOut(detail=str(exc))
    except services.LeftOutNotChecked as exc:
        # Before `ResultsError`, which would make it a 422: nothing is missing
        # from the request. The release rolled back and may simply be tried
        # again, which is what a 503 says.
        return 503, NotCheckedOut(detail=str(exc))
    except services.ResultsError as exc:
        # `send_back` with a blank reason lands here. 422: the request is well
        # formed and the caller is allowed, and what is missing is a sentence
        # they can type.
        return 422, MessageOut(detail=str(exc))

    # `_move()` returns the **transition**, not the sheet — the audit row is
    # what the chain's functions are about. `to_state` is where the sheet now
    # is, and reading it off the transition saves a re-read of the row the
    # service has only just written under its own lock.
    state = moved.to_state
    released = [moved.sheet] if state == SheetState.RELEASED else []
    left_out = _left_out(roles, released)
    mine = _my_class_groups(request, school, term)
    return 200, SheetRowOut(
        class_group_id=group.pk,
        class_group=group.name,
        sheet_id=moved.sheet_id,
        state=state,
        state_label=SheetState(state).label,
        without_a_card=_no_card(left_out, moved.sheet, state),
        left_out_checked=_check_finished(left_out, moved.sheet, state),
        **_actions(state, roles, group.pk, mine),
        may_print_cards=_may_print_cards(roles, group.pk, mine),
        master_broadsheet_url=_master_broadsheet_url(roles, group.pk, mine, term),
    )


_STEP_RESPONSES = {
    200: SheetRowOut,
    403: MessageOut,
    409: AlreadySignedOut,
    422: MessageOut,
    428: UnmarkedOut,
    503: NotCheckedOut,
}


def _seen(request):
    """The unmarked count the caller says it was shown, or None.

    Read off the body by hand and not through a schema: these three routes took
    no body before the count existed, and a declared one makes a request with
    an empty body a 400. Anything that is not `{"unmarked": <whole number>}`
    is "nothing was seen", which the service answers with the count.
    """
    try:
        seen = json.loads(request.body or b"{}").get("unmarked")
    except (ValueError, AttributeError):
        return None
    return seen if type(seen) is int else None


@router.post("/chain/{int:class_group_id}/submit/", response=_STEP_RESPONSES)
def submit(request, class_group_id: int):
    """Teacher: these results are ready to be checked."""
    return _step(
        request, class_group_id, services.submit, unmarked=_seen(request), counts=True
    )


@router.post("/chain/{int:class_group_id}/check/", response=_STEP_RESPONSES)
def check(request, class_group_id: int):
    """Vice principal (academic): the academic check."""
    return _step(
        request, class_group_id, services.check, unmarked=_seen(request), counts=True
    )


@router.post("/chain/{int:class_group_id}/approve/", response=_STEP_RESPONSES)
def approve(request, class_group_id: int):
    """Principal: approved."""
    return _step(
        request, class_group_id, services.approve, unmarked=_seen(request), counts=True
    )


@router.post("/chain/{int:class_group_id}/release/", response=_STEP_RESPONSES)
def release(request, class_group_id: int):
    """Principal: publish to parents. The last thing that happens to this version.

    **In the request**, not on the queue. The freeze is one transaction over
    one class group, and the expensive half — rendering a PDF per child — is
    already asynchronous: `renders.mark_and_enqueue()` writes a PENDING marker
    and asks for the renders after the commit. Queuing the freeze as well would
    add a progress surface and a "did it work" state the chain does not have,
    to move work that is already bounded.
    """
    return _step(request, class_group_id, services.release)


class ToldOut(Schema):
    """What "Tell families" did, as the principal is told it."""

    detail: str
    messages: int
    segments: int
    #: When the messages go, if they were asked for in quiet hours; else null.
    held_until: Optional[str] = None
    #: Guardians live here with no usable channel. Told, not guessed at.
    unreachable: int = 0


_TELL_RESPONSES = {200: ToldOut, 403: MessageOut, 409: MessageOut, 422: MessageOut}


@router.get("/chain/{int:class_group_id}/tell-families/", response=_TELL_RESPONSES)
def preview_families(request, class_group_id: int):
    """Principal: what "Tell families" would send, before anything is. D9, D7.

    "The button says how many messages it will send before it sends them", and
    in quiet hours that they will go at 07:00. Writes nothing and queues
    nothing; refused as the press would be, over the cap included.
    """
    return _tell_or_ask(request, class_group_id, notices_services.preview_families, _preview_sentence)


@router.post("/chain/{int:class_group_id}/tell-families/", response=_TELL_RESPONSES)
def tell_families(request, class_group_id: int):
    """Principal: tell each family their child's card is ready. `docs/messaging.md` D9.

    Its own step after release, never part of it. Pressing it twice sends each
    notice once: the second press finds the first's notices and writes nothing.
    """
    return _tell_or_ask(request, class_group_id, notices_services.tell_families, _told_sentence)


def _tell_or_ask(request, class_group_id, act, say):
    """The preview and the press: one lookup and one set of refusals for both."""
    school = _school_of(request)
    roles = set(request.user.roles_at(school))
    refused = _refuse_outsiders(request, school, roles)
    if refused is not None:
        return refused
    group = get_object_or_404(ClassGroup, pk=class_group_id)
    term = Term.objects.filter(is_current=True).first()
    sheet = ResultSheet.objects.filter(class_group=group, term=term).first() if term else None
    if sheet is None:
        return 409, MessageOut(detail="These results have not been released, so there is nothing to tell families.")

    try:
        told = act(sheet, actor=request.user)
    except notices_services.NotAllowed:
        return 403, MessageOut(detail=_MAY_NOT_ACT)
    except notices_services.NotReleased as exc:
        return 409, MessageOut(detail=str(exc))
    except notices_services.NoticesError as exc:
        return 422, MessageOut(detail=str(exc))
    return 200, ToldOut(detail=say(told), **_told_fields(told))


def _told_fields(told):
    held = told["held_until"]
    return {
        "messages": told["messages"],
        "segments": told["segments"],
        "held_until": held.isoformat() if held else None,
        "unreachable": told["unreachable"],
    }


def _plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def _preview_sentence(told):
    from notices import hours

    n = told["messages"]
    if n == 0:
        return "Every family this class can reach has been told already." + _unreachable(told, "will")
    sentence = f"This will send {_plural(n, 'message')} to families"
    if told["segments"] != n:
        sentence += f" ({_plural(told['segments'], 'SMS segment')})"
    sentence += "."
    if told["held_until"]:
        sentence += (
            f" These will be sent at {hours.said(told['held_until'])}: "
            "messages are not sent between 20:00 and 07:00."
        )
    return sentence + _unreachable(told, "will")


def _told_sentence(told):
    from notices import hours

    n = told["messages"]
    if n == 0:
        sentence = "Every family this class can reach has been told already."
    elif told["held_until"]:
        sentence = (
            f"{_plural(n, 'message')} will be sent at "
            f"{hours.said(told['held_until'])}: messages are not sent between 20:00 and 07:00."
        )
    else:
        sentence = f"{n} message{'s are' if n != 1 else ' is'} being sent."
    return sentence + _unreachable(told, "was")


def _unreachable(told, tense):
    u = told["unreachable"]
    if not u:
        return ""
    has = "has" if u == 1 else "have"
    sent = "will not be sent" if tense == "will" else ("was not sent" if u == 1 else "were not sent")
    return f" {_plural(u, 'guardian')} here {has} no verified phone or email, and {sent} anything."


class SlipsIn(Schema):
    """Blank for the class; an admission number for one child's lost slip."""

    admission_number: Optional[str] = None


@router.post(
    "/chain/{int:class_group_id}/checker-slips/",
    response={200: None, 403: MessageOut, 404: MessageOut, 409: MessageOut, 422: MessageOut},
)
def checker_slips(request, class_group_id: int, payload: SlipsIn):
    """Principal or administrator: result-checker slips for a released class. D11.

    Answers with the PDF itself, one slip per child, and that response is the
    only place the PINs are ever written out: they are minted in this request,
    kept only as digests, and the file is not stored. `Cache-Control: no-store`
    keeps a shared computer's browser from holding on to it either. `200: None`
    is `report_card_pdf()`'s: django-ninja hands the `HttpResponse` back
    untouched.

    With no admission number it prints the children who have no slip yet; with
    one, it prints a new slip for that child, and their old PIN stops working.
    See `checker.print_slips()` for why a second press does not reprint the
    class.

    The PINs are minted and the file rendered in **one transaction**, so a
    render that fails mints nothing: otherwise the class would hold PINs nobody
    ever saw, and the next press would skip every child on it.
    """
    school = _school_of(request)
    roles = set(request.user.roles_at(school))
    refused = _refuse_outsiders(request, school, roles)
    if refused is not None:
        return refused
    group = get_object_or_404(ClassGroup, pk=class_group_id)
    term = Term.objects.filter(is_current=True).first()
    sheet = ResultSheet.objects.filter(class_group=group, term=term).first() if term else None
    if sheet is None:
        return 409, MessageOut(detail=_NO_CARD_FOR_A_SLIP)

    wanted = (payload.admission_number or "").strip() or None
    try:
        with transaction.atomic():
            slips = checker.print_slips(sheet, actor=request.user, admission_number=wanted)
            if not slips.slips and not slips.without_a_number:
                return 409, MessageOut(detail=_EVERY_CHILD_HAS_A_SLIP)
            content = pdf.render_slips(slips, f"{request.get_host()}{reverse('result-checker')}")
    except checker.NotAllowed:
        return 403, MessageOut(detail=_MAY_NOT_ACT)
    except checker.NotReleased:
        return 409, MessageOut(detail=_NO_CARD_FOR_A_SLIP)
    except checker.NoSuchChild as exc:
        return 422, MessageOut(detail=str(exc))

    response = HttpResponse(content, content_type="application/pdf")
    name = f"checker slips {group.name} {term}" if wanted is None else f"checker slip {wanted}"
    response["Content-Disposition"] = f'attachment; filename="{slugify(name)}.pdf"'
    response["Cache-Control"] = "no-store"
    return response


_NO_CARD_FOR_A_SLIP = (
    "These results have not been released, so there is no card for a slip to open."
)
_EVERY_CHILD_HAS_A_SLIP = (
    "Every child in this class already has a slip. To replace a lost one, give "
    "that child's admission number."
)


@router.post("/chain/{int:class_group_id}/send-back/", response=_STEP_RESPONSES)
def send_back(request, class_group_id: int, payload: SendBackIn):
    """Refuse at whatever stage you sit, and say what is wrong."""
    return _step(request, class_group_id, services.send_back, reason=payload.reason)
