"""The HTTP surface: sign-in and staff invitations here, the gradebook in its own module.

`/api/login/` and `/api/logout/` are the door. Sign-in is unauthenticated by
definition and is served on the portal, for every school a login reaches, and
on each school's own host, for that school alone — see `_door_school()`.
Sign-out is authenticated, which is what puts it behind a CSRF check.

The invitation endpoints are five, in two halves that differ in who is on the
other end.

The three `/api/schools/{slug}/...` routes are administrative and authenticated:
a signed-in person acting at a school they hold authority at. Authority is not
re-implemented here — `invitations.py` calls the same
`_require_grant_authority()` every other membership write goes through, so an
admin's reach stops at their own school in exactly the same way.

The two `/api/invitations/{token}/` routes are the opposite: the caller is not
signed in and by definition cannot be, because the whole point of the flow is
that they may not have a usable password yet. The token *is* the credential.
Both are therefore unauthenticated, both look their invitation up through
`Invitation.validate_token()`, and both answer a bad token with a flat 404 —
never "expired" versus "revoked" versus "no such thing", which would tell
somebody testing guessed tokens which of them were real.

`/api/gradebook/...` is mounted from `gradebook/api.py` rather than written out
below, and the split is the tenancy line rather than file length. Everything in
this file writes **shared** tables, which is why those paths name their school
in a `{slug}`: the school is a row and has to be identified. The gradebook is a
tenant app whose tables live in the school's own schema, already chosen from the
hostname by `TenantMainMiddleware` — so its paths carry no slug, and keeping the
two conventions in one file would invite a route that mixes them. That module's
docstring has the argument in full.
"""

from typing import Dict, List, Optional

from django.db.models import Q
from django.http import Http404
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from ninja import NinjaAPI, Schema
from ninja.errors import AuthenticationError, HttpError
from ninja.utils import check_csrf

from accounts import guardian_signin, signin
from accounts.enrolment_api import router as enrolment_router
from accounts.models import ROLE_DESCRIPTIONS, STAFF_ROLES, Membership, MembershipStatus, Role
from accounts.services import NotPermitted, can_grant_memberships
from accounts.session import SESSION_EXPIRED, session_auth, why_unauthenticated
from academics.api import router as academics_router
from academics.promotion_api import router as promotion_router
from admissions.api import router as applicants_router
from attendance.api import router as attendance_router
from attendance.absences import VIEWING_ROLES as ABSENCE_VIEWING_ROLES
from attendance.services import MARKING_ROLES
from cbt.api import router as cbt_router
from cbt.sitting_api import router as cbt_sitting_router
from cbt.results_api import router as cbt_results_router
from cbt.live_api import router as cbt_live_router
from cbt.gate import NOT_CBT_STAFF, NOT_HERE, NotCbtStaff
from fees.api import router as fees_router
from fees.bank_api import router as fees_bank_router
from fees.virtual_api import router as fees_virtual_router
from fees.authority import READING_ROLES as FEES_READING_ROLES
from fileshare.api import router as shared_router
from homework.api import router as homework_router
from homework.home_api import router as homework_home_router
from gradebook.api import MessageOut, router as gradebook_router
from gradebook.assignments_api import router as subject_teachers_router
from gradebook.teaching_api import router as teaching_router
from home.api import router as home_router
from idcards.api import router as id_cards_router
from schoolsite.api import router as website_router
from notices.api import router as notices_router
from results.api import router as results_router
from results.card_api import checker_router
from results.card_api import router as report_card_router
from results.chain_api import router as chain_router
from results.comments_api import router as comments_router
from results.conduct_api import router as conduct_router
from results.session_api import router as year_settings_router
from results.ogsera_api import router as ogsera_router
from results.ca_ledger_api import router as ca_ledger_router
from results.national_ca_api import router as national_ca_router
from results.health_api import router as health_router
from results.broadsheet_api import router as broadsheet_router
from results.settings_api import router as results_settings_router
from results.print_api import router as print_router
from results.withholding import CardWithheld
from schools import invitations as invitation_service
from schools.platform_api import router as platform_router
from onboarding.progress import LEAD_ROLES
from onboarding.progress import progress_for as onboarding_progress
from schools.delivery import DeliveryFailed, DeliveryNotConfigured, NoDeliveryAddress
from schools.demo import single_host
from schools.sessions import end_every_session
from schools.models import (
    Domain,
    Invitation,
    InvitationError,
    InvitationStatus,
    InviteeDeactivated,
    PasswordRequired,
    School,
    WeakPassword,
)
from schools.quiet import SwitchedOff
from money.api import router as money_router
from payroll.api import router as payroll_router
from timetable.api import router as timetable_router
from transport.api import router as transport_router
from timetable.services import READING_ROLES as TIMETABLE_READING_ROLES

api = NinjaAPI(title="Luffy School API", version="1.0.0")

api.add_router("/gradebook/", gradebook_router, tags=["gradebook"])

# Student ID cards: `/id-cards/`. Tenant-host only, and the principal, the vice
# principal (academic) and the administrator alone, asked on every route.
api.add_router("/id-cards/", id_cards_router, tags=["id-cards"])

# Applicants (`docs/admissions.md`): `/applicants/`. Tenant-host only, and the principal,
# the vice principal (academic) and the administrator alone; only the administrator
# accepts one, which makes a student.
api.add_router("/applicants/", applicants_router, tags=["applicants"])
# Files staff share with staff and parents: `/shared/`. Tenant-host only; who may send
# is `fileshare.access`, and only somebody on a share's own list opens its files.
api.add_router("/shared/", shared_router, tags=["shared"])
# Notes and assignments (`docs/assignments.md`): `/assignments/mine/`, for a pupil signed in
# with their exam slip or a parent, and `/assignments/`, for staff. Tenant-host only.
api.add_router("/assignments/home/", homework_home_router, tags=["assignments"])
api.add_router("/assignments/", homework_router, tags=["assignments"])

# The office's subjects, papers and class teachers: `/teaching/`. Tenant-host only, like the rest.
api.add_router("/teaching/", teaching_router, tags=["teaching"])

# Who teaches which subject to which class: `/subject-teachers/`. Tenant-host only.
api.add_router("/subject-teachers/", subject_teachers_router, tags=["subject-teachers"])

# Computer-based tests: exam slips and exam officers, `/exam-slips/`. Tenant-host only.
api.add_router("/cbt/", cbt_router, tags=["cbt"])
# Running a sitting (`docs/cbt.md`, step 4): the code, opening and closing by hand, extra
# time, retakes and the sitting log. Staff only; the student's own routes are under `/sit/`.
api.add_router("/cbt/", cbt_sitting_router, tags=["cbt"])
# Marking, key corrections, sending to CA and release (`docs/cbt.md`, step 5), and a
# parent's own children's released scores (`/test-scores/`).
api.add_router("/cbt/", cbt_results_router, tags=["cbt"])
# Live invigilation (`docs/cbt.md`, "Live invigilation"): the light live view of a sitting,
# counted per account, and a test's named invigilators.
api.add_router("/cbt/", cbt_live_router, tags=["cbt"])

# Tenant-host only in practice — `_school_of()` in that module answers 404 on the
# portal, where `attendance_register` does not exist at all rather than existing
# and being empty. Mounted here beside the others rather than on a second api
# object, because the 404 is the routing decision and it is made in one place.
api.add_router("/attendance/", attendance_router, tags=["attendance"])

# The school's calendar. Tenant-host only, like the register above — and with no
# page in front of it, deliberately: see `academics.api` and D12.
api.add_router("/academics/", academics_router, tags=["academics"])
# End-of-session promotion: one read, one confirm. Tenant host only.
api.add_router("/academics/promotion/", promotion_router, tags=["academics"])
api.add_router("/enrolment/", enrolment_router, tags=["enrolment"])
# The platform admin screen: every school, and a way to make one. Portal host
# only and platform staff only; see `schools.platform_api`.
api.add_router("/platform/", platform_router, tags=["platform"])
# The school's books. Tenant-host only like the two above, and refused with a
# flat 404 to anybody who may not read them — see `fees.api`.
api.add_router("/fees/bank/", fees_bank_router, tags=["fees"])
api.add_router("/fees/virtual/", fees_virtual_router, tags=["fees"])
api.add_router("/fees/", fees_router, tags=["fees"])

# The money reports and the school's expenses (`docs/money-reports.md`). Tenant-host only,
# and a flat 404 to anybody who may not read them: see `money.api`.
api.add_router("/money/", money_router, tags=["money"])
# School transport (`docs/transport.md`): routes, buses, riders and the bus list. Tenant-host
# only, and a flat 404 to everybody while the school has it off: see `transport.api`.
api.add_router("/transport/", transport_router, tags=["transport"])
# Staff pay (`docs/payroll.md`). Tenant-host only, off until the administrator switches it on,
# and a flat 404 to anybody it is not open to: see `payroll.api`. `/mine/` is a person's own.
api.add_router("/payroll/", payroll_router, tags=["payroll"])
# Tenant-scoped like the gradebook, so no `{slug}` in its paths either — the
# schema is already chosen from the hostname before any of it runs.
api.add_router("/results/", results_router, tags=["results"])
# The family-facing half of the same tenant app, mounted from its own module
# rather than added to `results/api.py`. That file serves the broadsheet, whose
# subject is `position`; this one serves a card to the child it is about. Issue
# #21 asks that the two never share a schema, and keeping them in separate
# modules is what makes that structural instead of a convention — there is
# nothing importable in `card_api` that carries a staff-only field.
api.add_router("/results/", report_card_router, tags=["results"])
# The result checker: the same card, opened with an admission number and a PIN
# by a family with no account (`docs/messaging.md` D11). Unauthenticated, which
# is why it is a router of its own; its one route puts the card through the
# same gate as the two above.
api.add_router("/results/", checker_router, tags=["results"])
api.add_router("/results/", chain_router, tags=["results"])
api.add_router("/results/", comments_router, tags=["results"])
# A child's health: its own router and its own four readers (`results.health`).
api.add_router("/results/", health_router, tags=["results"])
# Filling an OGSERA template (Ogun State template schools).
api.add_router("/results/", ogsera_router, tags=["results"])
# The national CA upload: the check, the file, and the record of uploads
# (`results.national_ca`, `docs/national-ca.md`).
api.add_router("/results/", national_ca_router, tags=["results"])
# The CA ledger and its CASS and BECE sheets (`results.ca_ledger`, `docs/ca-ledger.md`).
api.add_router("/results/", ca_ledger_router, tags=["results"])
# The conduct and skills sections: switches, traits and scale (the setup page).
api.add_router("/results/", conduct_router, tags=["results"])
# The grade bands and what position follows a tie (`docs/grades.md`).
api.add_router("/results/", results_settings_router, tags=["results"])
# How the year is reckoned: the term weighting and the pass mark (audit G-04).
api.add_router("/results/", year_settings_router, tags=["results"])
# "Print report cards": a class's cards as one PDF, made off the request
# (`results.class_print`, `docs/class-print.md`).
api.add_router("/results/", print_router, tags=["results"])
# The master broadsheet of one class and term, and its PDF and Excel files,
# which are made and fetched through the print routes above
# (`results.broadsheet_api`, `docs/broadsheet.md`).
api.add_router("/results/", broadsheet_router, tags=["results"])
# The bell schedule and who teaches what, per class per term. Tenant-host only
# and refused with a flat 404 to anybody who may not read it — see
# `timetable.api`.
api.add_router("/timetable/", timetable_router, tags=["timetable"])
# The principal's home: one read over the figures the pages above own. Tenant
# host only, like them, and refused before any read to anybody it is not for.
api.add_router("/home/", home_router, tags=["home"])
# The school's website editor (`docs/school-sites.md` PR 4).
api.add_router("/website/", website_router, tags=["website"])
# The notices settings screen: the three switches and who gets the daily
# money summary. Tenant host only and refused with a flat 404 on the portal,
# like the routers above.
api.add_router("/notices/", notices_router, tags=["notices"])


@api.exception_handler(CardWithheld)
def card_withheld(request, exc):
    """A 403 that names somebody to call, which a `{"detail": ...}` cannot.

    Every other 403 in this file is `HttpError(403, str)`, whose body is one
    string. That is the right shape for a refusal aimed at a member of staff who
    knows the system; it is the wrong shape here, because this refusal is read by
    a parent who has done nothing wrong and whose only useful next step is
    ringing the school. `contact` is the entire reason
    `ReportCardSettings.withholding_contact` exists and is constrained non-empty,
    and a plain-string 403 would drop it — which is why this handler is part of
    the design rather than a nicety.

    It is a handler and not a `return 403, ...` in the views because the gate is
    a **raising** helper shared by two routes (`card_api._require_servable()`),
    and a helper cannot return a response on its caller's behalf. Both routes
    declare `403: WithheldOut`; without that declaration django-ninja would
    refuse the status and this would be unreachable.

    **No balance and no reason.** See `card_api.WithheldOut` for why each is
    absent — one is a number the school has not reconciled, the other is a
    staff note about a family.
    """
    return api.create_response(
        request,
        {
            "school_name": exc.school_name,
            "contact": exc.contact,
            "detail": (
                f"{exc.school_name} is holding this report card. Please get in "
                f"touch with the school: {exc.contact}"
            ),
        },
        status=403,
    )


@api.exception_handler(NotCbtStaff)
def not_cbt_staff(request, exc):
    """The CBT door's 404 (`cbt.gate`): a code for the pages and a sentence for a person."""
    return api.create_response(request, {"code": NOT_CBT_STAFF, "detail": NOT_HERE}, status=404)


@api.exception_handler(AuthenticationError)
def unauthenticated(request, exc):
    """A 401 that says which 401 it is.

    ninja's stock answer is `{"detail": "Unauthorized"}` whether the caller never
    signed in or signed in and has since been timed out. Those are the same
    status code and completely different situations, and the difference is the
    whole of this item: a teacher part-way through a marking sheet whose session
    lapses has work in the browser that is still perfectly good, and a client
    that cannot tell a lapsed session from a missing one has to treat every 401
    as fatal and drop it.

    `code` is what a client branches on; `detail` is for a person. Both are the
    caller's own situation — whether the browser sent a session cookie — so this
    discloses nothing about anybody else, unlike the deliberately flat 404s the
    invitation routes answer a bad token with.

    `retryable` is stated rather than left to be inferred from `code`, because
    it is the thing a client most needs to know and it rests on a premise worth
    saying out loud: authentication runs *before* the view, so a request that
    came back 401 did not happen. Not "probably did not" — the operation was
    never entered. Sending it again after signing in therefore applies it once,
    not twice, and that holds for every endpoint here rather than only the
    idempotent ones.

    It is a narrower claim than "this request is safe to repeat in general". A
    write whose *response* was lost is a different situation, indistinguishable
    from this one at the browser and genuinely at risk of being applied twice.
    What covers that is the gradebook's own version check, not this flag — see
    `gradebook.api._is_our_write_arriving_twice()`.
    """
    expired = why_unauthenticated(request) == SESSION_EXPIRED
    return api.create_response(
        request,
        {
            "detail": (
                "Your session has ended. Sign in again, and anything you were "
                "part-way through can be sent again once you have."
                if expired
                else "Sign in to use this endpoint."
            ),
            "code": why_unauthenticated(request),
            "retryable": expired,
        },
        status=401,
    )


# -- signing in and out ------------------------------------------------------


class SignInIn(Schema):
    """One field for the identifier, because there is one sign-in door.

    Not `email` / `phone` / `username` as three fields: staff reach for their
    email, parents for the phone number the school has on file, and a student
    for a school-issued handle that is neither. `User.matching_identifier()`
    resolves all three, and asking the person to first classify what they are
    about to type would be asking them to know something about our schema.
    """

    identifier: str
    password: str


class SchoolOut(Schema):
    """A school this login may act at, and where to go to do it.

    `host` is the reason this is not just a list of names. Sign-in happens on
    the portal and the work happens on a school's own host, so a client that is
    told only "St Mary's" still cannot get the teacher back to their marking
    sheet. It is `None` for a school with no primary domain registered — a
    setup fault rather than an ordinary state, and one this endpoint reports by
    omission rather than by refusing to sign somebody in.
    """

    slug: str
    name: str
    host: Optional[str] = None
    #: Every link to this school is a path on the host the page is already on,
    #: never `//host/path`: true when the door answering is the school's own
    #: (the page is on the school's host, under whichever of its names the
    #: browser used), and in development's single-host demo
    #: (`settings.DEMO_SINGLE_HOST`), where behind a forwarded port the `Domain`
    #: row's name is not one the browser can reach. False on the portal.
    path_only: bool = False

    #: May this login take a register at this school? The **same predicate the
    #: route enforces** — `attendance.services.can_mark_attendance()`, which is
    #: `roles_at(school) & MARKING_ROLES` — and not a role, because a role is
    #: the near-enough thing. A bursar and a vice principal (academic) are
    #: staff and do not mark, so a link keyed on "is staff" would send them to
    #: a screen that refuses them.
    #:
    #: The union across roles, because a bursar who also teaches may mark: one
    #: school is one row on the landing and one row is one answer.
    may_take_a_register: bool = False

    #: May this login read who is absent too often here? The same predicate
    #: `attendance.absences.may_see()` is — principal, vice principal
    #: (academic) and administrator — so a teacher is not sent to a list that
    #: answers them with a 404.
    may_see_absences: bool = False

    #: May this login read the school's books? `fees.authority.may_read()`'s
    #: question — bursar, administrator, principal, vice principal (academic)
    #: — so a teacher is not sent to a page that answers with a 404, and a
    #: bursar, who had nothing on the landing until now, has somewhere to go.
    may_see_fees: bool = False

    #: May this login read the timetable here? `timetable.services.may_read()`'s
    #: question: every member of the school's staff, and nobody else.
    may_see_timetable: bool = False

    #: Has this login a child at this school — their own card, or one they are
    #: a guardian of? `card_api._children_of()`'s question, which is
    #: `role=STUDENT` and (`user=actor` or `guardianships__guardian=actor`).
    #:
    #: **Not a PARENT membership**, which is the near-enough thing here: a
    #: PARENT row with no `Guardianship` behind it stands for nobody, and
    #: `/cards/` would answer such a caller with "No children on this
    #: account" — the school's answer to a question they did not ask.
    #:
    #: That `/cards/` really does serve this to a member of staff on a password
    #: session is proved rather than assumed, by
    #: `results.tests.test_card_api.AStaffParentOnAPasswordSessionIsServedHerOwnChild`.
    has_children_here: bool = False

    #: Is this login the administrator here, at a school whose setup has never
    #: been finished (`onboarding.progress`, `School.setup_completed_at`)? The
    #: landing then goes straight to Start here when this is the only school,
    #: and lists Start here first when it is one of several. Nobody else is
    #: ever sent anywhere: everyone else keeps the normal landing.
    start_here: bool = False


class SignedInOut(Schema):
    """What a client gets back, which is what it needs to do anything next.

    `csrf_token` is here because every authenticated route in this API is
    cookie-authenticated and therefore CSRF-checked (ninja's `SessionAuth`
    does the check itself, since ninja exempts its own views from Django's
    middleware). `login()` rotates the token and the response carries the
    cookie, but a client that cannot read that cookie — `CSRF_COOKIE_HTTPONLY`
    is one setting away — would have a session it could not use for anything
    but GETs. Returning the token makes the endpoint sufficient on its own.
    It is not a secret: it defends against another origin making the request,
    not against the person holding it reading it.
    """

    full_name: str
    schools: list[SchoolOut]
    csrf_token: str
    #: Classnode's own staff. Their home is `/platform/`, not a school, and a
    #: sign-in page that told them they had no school was wrong about them.
    #: Only ever true on the portal, where `/platform/` is.
    is_platform_staff: bool = False
    #: On a school's own host only: the path on this host to go to now, the
    #: school's portal for this login. Start here for an administrator whose
    #: school is not set up, the dashboard for its staff, the report cards for
    #: its families, and None when this login has nothing to open there yet
    #: (the page then says so). Always None on the portal, which lands on the
    #: list of schools as it always has.
    home: Optional[str] = None


class RefusedOut(Schema):
    """A sign-in that did not happen, in the shape the 401 handler already uses.

    Same four keys as every other refusal from this API — `detail` for a
    person, `code` to branch on, `retryable` for whether sending it again could
    ever help — so a client has one refusal shape to handle rather than two.
    `retry_after` is whole seconds, and only present when waiting is the thing
    that fixes it.
    """

    detail: str
    code: str
    retryable: bool
    retry_after: Optional[int] = None


def _door_school(request):
    """The school whose own door this is, or None for the portal's.

    The three sign-in routes answer on both, and they are two different doors.
    **The portal's** signs in anybody with an account and names every school the
    login reaches, which is what a parent with children at three schools and a
    teacher who is also a parent elsewhere need. **A school's own**, on
    `<school>.<domain>`, signs in that school's members and nobody else
    (`accounts.signin`, `accounts.guardian_signin`), names that school alone,
    and makes a session that is good on that host and on no other
    (`schools.sessions`).

    It used to be `_portal_only()`: a 404 on every school's host, because a
    school's host refused anybody without a membership there and a door needs a
    host that lets a stranger in. What changed is that the school's own door is
    meant to refuse that stranger, with the same sentence as a wrong password,
    and a teacher who is also a parent elsewhere still has the portal's.
    """
    return getattr(request, "school", None)


def _home_on(user, here, school: "SchoolOut", *, parent_scoped) -> Optional[str]:
    """Where a sign-in on this school's own host goes: the school's portal for this login.

    Start here for an administrator whose school is not set up; the dashboard
    (`/home/`, whose readers are `home.dashboard.HOME_ROLES`, every staff role)
    for its staff; the report cards for its families. A code session is never
    staff (`SchoolAccessMiddleware`), so it goes to the cards.
    """
    if school.start_here:
        return "/start/"
    if not parent_scoped and (
        user.memberships.with_access().filter(school=here, role__in=STAFF_ROLES).exists()
    ):
        return "/home/"
    if school.has_children_here:
        return "/cards/"
    return None


def _schools_of(user, *, parent_scoped=False, here=None):
    """Every school this login may act at, with where to go and what is there.

    **Four queries regardless of how many schools**, which matters for the
    parent this shape exists for and for the teacher at three schools it now
    also serves. `is_primary` because a school may answer on several hostnames
    and only one of them is the one to send somebody to.

    ## Why the two booleans are computed here and not read off a role

    The landing draws a link per school, and what it needs to know is whether
    the surface behind that link will *serve this person* — not what they are
    called. Those differ, and the difference is the whole argument
    `docs/sign-in-page.md` made against shipping a link in the previous slice:

    - a bursar and a vice principal (academic) are staff and do not mark, so a
      register link keyed on "is staff" sends them to a 403; and
    - a PARENT membership with no `Guardianship` rows stands for nobody, so a
      `/cards/` link keyed on the role sends them to "No children on this
      account… ask the school office to add you as a guardian".

    So each boolean is the **same question the surface behind it asks**.
    `may_take_a_register` is `roles_at(school) & MARKING_ROLES`, which is what
    `attendance.services.can_mark_attendance()` is. `has_children_here` is
    `card_api._children_of()`'s predicate. Both are answerable from the public
    schema — `Membership` and `Guardianship` are in SHARED_APPS — which is why
    this is two set lookups rather than a query per school per boolean.

    Marking roles are read from `Membership` directly rather than by calling
    `roles_at()` once per school, which would be one query each. The filter is
    ACCESS_STATUSES for the same reason `roles_at()` is: an invited or
    suspended teacher holds a membership and no authority.

    **`user.schools()` is already ACCESS_STATUSES**, so a school reaching this
    list at all is one the person may act at; the booleans say what they may do
    *there*, which is a narrower question and sometimes "nothing yet".

    ## `parent_scoped` is what a six-digit code buys, said at the door

    `guardian_session()` calls this too, and a session opened with a code
    reaches "a parent-scoped read of their own children and nothing else" —
    `settings.GUARDIAN_SESSION_AGE` rests thirty days on that sentence and
    `User.roles_at()` is what makes it true on a school's host.

    It is **not** true here without being said. `roles_at()` narrows on
    `user.parent_scoped_credential`, which `SchoolAccessMiddleware` sets only on
    a school's host — and this route is portal-only, so the flag is False when
    this runs whichever way the roles are read. A guardian who also teaches
    would therefore have been told `may_take_a_register: true` on a credential
    that `can_mark_attendance()` will refuse the moment she uses it, which is
    precisely the link-to-a-page-that-refuses-you this field exists to prevent.

    So the caller says which door it is rather than this function guessing from
    a request it does not have. `has_children_here` is untouched by it: her own
    children are exactly what the code is *for*.

    ## `here` is a school's own door

    Signed in on a school's own host, the answer is that school alone, linked by
    path on this host, whatever else the login reaches: the session made there is
    good nowhere else (`schools.sessions`), so naming another school would be a
    link into a refusal.
    """
    schools = list(user.schools())
    if here is not None:
        schools = [school for school in schools if school.pk == here.pk]
    hosts = dict(
        Domain.objects.filter(tenant__in=schools, is_primary=True).values_list(
            "tenant_id", "domain"
        )
    )
    markers = set(
        user.memberships.with_access()
        .filter(school__in=schools, role__in=MARKING_ROLES)
        .values_list("school_id", flat=True)
    )
    absence_readers = set(
        user.memberships.with_access()
        .filter(school__in=schools, role__in=ABSENCE_VIEWING_ROLES)
        .values_list("school_id", flat=True)
    )
    book_readers = set(
        user.memberships.with_access()
        .filter(school__in=schools, role__in=FEES_READING_ROLES)
        .values_list("school_id", flat=True)
    )
    timetable_readers = set(
        user.memberships.with_access()
        .filter(school__in=schools, role__in=TIMETABLE_READING_ROLES)
        .values_list("school_id", flat=True)
    )
    # The child's own login and the guardian's, in one query — the two halves
    # of `_children_of()`, asked as "is there any such child" per school.
    families = set(
        Membership.objects.filter(school__in=schools, role=Role.STUDENT)
        .filter(Q(user=user) | Q(guardianships__guardian=user))
        .values_list("school_id", flat=True)
    )
    # Start here, for an administrator whose school has never finished setup.
    # One query for the administrator memberships, then the steps of each such
    # school (one statement each, in its own schema); none at a school whose
    # setup was finished, which is every school after its first weeks.
    starting = set()
    if not parent_scoped:
        administered = set(
            user.memberships.with_access()
            .filter(school__in=schools, role__in=LEAD_ROLES)
            .values_list("school_id", flat=True)
        )
        starting = {
            school.pk
            for school in schools
            if school.pk in administered
            and school.setup_completed_at is None
            and not onboarding_progress(school).complete
        }
    return [
        SchoolOut(
            slug=school.slug,
            name=school.name,
            host=hosts.get(school.pk),
            path_only=single_host() or here is not None,
            may_take_a_register=not parent_scoped and school.pk in markers,
            may_see_absences=not parent_scoped and school.pk in absence_readers,
            may_see_fees=not parent_scoped and school.pk in book_readers,
            may_see_timetable=not parent_scoped and school.pk in timetable_readers,
            has_children_here=school.pk in families,
            start_here=school.pk in starting,
        )
        for school in schools
    ]


def _signed_in(request, user, *, parent_scoped=False):
    """The 200 both doors answer, on the portal or on a school's own host."""
    here = _door_school(request)
    schools = _schools_of(user, parent_scoped=parent_scoped, here=here)
    return SignedInOut(
        full_name=user.full_name,
        schools=schools,
        csrf_token=get_token(request),
        is_platform_staff=bool(user.is_platform_staff) and here is None and not parent_scoped,
        home=(
            _home_on(user, here, schools[0], parent_scoped=parent_scoped)
            if here is not None and schools
            else None
        ),
    )


#: A request that could not be shown to have been meant by the person sending
#: it. Fixable by fetching a token from `/api/csrf/` and sending it again.
CSRF_FAILED = "csrf_failed"


class CsrfOut(Schema):
    csrf_token: str


@api.get("/csrf/", response=CsrfOut, auth=None, tags=["session"])
def csrf_token(request):
    """Hand out a CSRF token, and set the cookie that goes with it.

    This exists because `/api/login/` needs one and a caller who is not signed
    in has no way to have got one: ninja exempts its own views from Django's
    CSRF middleware, so nothing in this API was setting the cookie. Django's
    templates normally do it, and this API has no templates.

    `GET`, and it has to be: a route whose whole purpose is to be reachable
    before anybody is authenticated must not change anything. It does not — the
    token identifies the *browser session*, not the person, and handing one out
    tells the caller nothing it did not already know about itself.
    """
    return CsrfOut(csrf_token=get_token(request))


@api.post(
    "/login/",
    response={200: SignedInOut, 401: RefusedOut, 403: RefusedOut, 429: RefusedOut},
    auth=None,
    tags=["session"],
)
def sign_in(request, payload: SignInIn):
    """Exchange an identifier and password for a session.

    The rules — one refusal for every kind of failure, a throttle that counts
    rather than locks — are in `accounts/signin.py`, where they hold for any
    caller rather than only for this view. On a school's own host they hold
    there exactly as on the portal, with one more refusal: see `_door_school()`.
    """

    # CSRF, checked here by hand because ninja exempts its views from Django's
    # middleware and does the check inside cookie auth instead — which this
    # route, being the one you use *before* you have a cookie, does not have.
    #
    # Login CSRF is the attack this closes, and it is worth naming because it
    # runs the wrong way round: the attacker does not steal a session, they
    # give the victim one of *theirs*. A teacher whose browser is quietly
    # signed in as somebody else then marks a class of thirty into an account
    # the attacker can read at leisure. `SameSite=Lax` does not stop it — the
    # forged request needs no cookie of ours to succeed, it sets one.
    #
    # The cost is that a client must fetch `/api/csrf/` before its first
    # sign-in. Django's own `LoginView` has always required exactly this, and
    # the alternative is a door anybody can push somebody else through.
    if check_csrf(request) is not None:
        return 403, RefusedOut(
            detail=(
                "This sign-in could not be verified as intended. Fetch a token "
                "from /api/csrf/ and send it as X-CSRFToken."
            ),
            code=CSRF_FAILED,
            retryable=True,
        )

    try:
        user = signin.sign_in(
            request, payload.identifier, payload.password, school=_door_school(request)
        )
    except signin.TooManyAttempts as exc:
        response = api.create_response(
            request,
            {
                "detail": str(exc),
                "code": signin.TOO_MANY_ATTEMPTS,
                "retryable": True,
                "retry_after": exc.retry_after,
            },
            status=429,
        )
        # The standard header as well as the field, for the clients and proxies
        # that honour it without reading the body.
        response["Retry-After"] = str(exc.retry_after)
        return response
    except signin.BadCredentials as exc:
        return 401, RefusedOut(
            detail=str(exc), code=signin.BAD_CREDENTIALS, retryable=False
        )

    return 200, _signed_in(request, user)


class GuardianCodeIn(Schema):
    value: str


class GuardianOptionOut(Schema):
    """One guardian behind a shared handset, named by D9's opaque identifier.

    `guardian` is `GuardianAccount.public_id` — never the row pk, which leaks
    how many guardians exist, and never the channel value, which the caller
    typed and which says nothing about who else is on it.
    """

    guardian: str
    full_name: str


class GuardianChoiceOut(Schema):
    """The handset is proved and more than one person is behind it."""

    detail: str
    choose: list[GuardianOptionOut]


class GuardianSessionIn(Schema):
    """Both halves of the code door, because it is one step with two shapes.

    `code` on the first call; `guardian` on the second, and only where the value
    resolved to more than one person. A caller that never meets a shared handset
    sends `code` alone and never learns the second half exists.
    """

    value: str
    code: str = ""
    guardian: Optional[str] = None


def _guardian_csrf_failure(request):
    """The 403 both guardian routes answer an unverified request with.

    Written once because the two routes must not drift: the second is reachable
    only through the first, so a difference between them would show up as a flow
    that works until the handset turns out to be shared.
    """
    if check_csrf(request) is None:
        return None
    return 403, RefusedOut(
        detail=(
            "This request could not be verified as intended. Fetch a token "
            "from /api/csrf/ and send it as X-CSRFToken."
        ),
        code=CSRF_FAILED,
        retryable=True,
    )


def _throttled(request, exc):
    """A 429 carrying both the field and the header, as `/api/login/` does."""
    response = api.create_response(
        request,
        {
            "detail": str(exc),
            "code": signin.TOO_MANY_ATTEMPTS,
            "retryable": True,
            "retry_after": exc.retry_after,
        },
        status=429,
    )
    response["Retry-After"] = str(exc.retry_after)
    return response


@api.post(
    "/guardian/code/",
    response={200: MessageOut, 403: RefusedOut, 429: RefusedOut},
    auth=None,
    tags=["session"],
)
def guardian_code(request, payload: GuardianCodeIn):
    """Ask for a sign-in code on a guardian's verified channel.

    **The answer is the same for every value**, which is the whole route. D9
    forbids account creation, enumeration, and "we have sent you a code" for an
    unknown value; `guardian_signin.CODE_REQUESTED` says what follows *if* the
    number is on a guardian record, so the sentence is true whoever types it and
    a stranger learns nothing by typing somebody else's number into it.

    The one thing that can come back different is the 429, and
    `accounts.guardian_signin` explains why that is not an oracle: the window is
    counted against the value as typed, whether or not it resolves to anybody.

    CSRF-checked by hand, for `/api/login/`'s reasons — this is the other route
    a caller uses *before* it has a cookie. On a school's own host only that
    school's parents are sent anything, and the answer is the same sentence.
    """
    refusal = _guardian_csrf_failure(request)
    if refusal is not None:
        return refusal

    try:
        guardian_signin.request_code(request, payload.value, school=_door_school(request))
    except guardian_signin.TooManyAttempts as exc:
        return _throttled(request, exc)

    return 200, MessageOut(detail=guardian_signin.CODE_REQUESTED)


@api.post(
    "/guardian/session/",
    response={
        200: SignedInOut,
        202: GuardianChoiceOut,
        401: RefusedOut,
        403: RefusedOut,
        429: RefusedOut,
    },
    auth=None,
    tags=["session"],
)
def guardian_session(request, payload: GuardianSessionIn):
    """Answer a code and get a session — or, on a shared handset, the chooser.

    **202 and not 200 for the chooser**, following `report_card_pdf()`: a body
    with a different shape gets a different status, so a client that treats any
    2xx as "signed in" is wrong loudly rather than quietly. Nothing is signed in
    at 202; the handset is proved and the session carries the spent code until
    the pick comes back to this same route.

    Every failure is 401 with one sentence — unknown value, unverified channel,
    dormant channel, wrong code, expired code, replayed pick. The dormant case is
    the one worth naming: a school-facing caller needs to tell it apart, which
    is why the service raises it, and a guardian-facing one must not, which is
    why `guardian_signin` swallows it.
    """
    refusal = _guardian_csrf_failure(request)
    if refusal is not None:
        return refusal

    try:
        user = guardian_signin.sign_in_with_code(
            request,
            payload.value,
            payload.code,
            guardian_public_id=payload.guardian,
            school=_door_school(request),
        )
    except guardian_signin.TooManyAttempts as exc:
        return _throttled(request, exc)
    except guardian_signin.MustChooseGuardian as exc:
        return 202, GuardianChoiceOut(
            detail=str(exc),
            choose=[
                GuardianOptionOut(
                    guardian=str(account.public_id), full_name=account.user.full_name
                )
                for account in exc.offered
            ],
        )
    except guardian_signin.BadCode as exc:
        return 401, RefusedOut(
            detail=str(exc), code=guardian_signin.BAD_CODE, retryable=False
        )

    # This is the code door, so the answer is parent-scoped whatever else this
    # login is. See `_schools_of()`.
    return 200, _signed_in(request, user, parent_scoped=True)


@api.post("/logout/", response=MessageOut, auth=session_auth, tags=["session"])
def sign_out(request):
    """End the session now rather than waiting for it to lapse.

    Authenticated on purpose, which is what puts it behind ninja's CSRF check:
    an unauthenticated logout is a route any other origin can aim at a signed-in
    teacher's browser to throw away the session they are marking with. A caller
    whose session has *already* gone gets the ordinary `session_expired` 401,
    which is a true answer to "sign me out" — there is nothing left to end.

    `logout()` flushes the session rather than only forgetting the user, so the
    key that comes back is not one that was ever signed in. On a school's host
    the portal's session the browser holds beside the school's ends too
    (`schools.sessions.end_every_session`).
    """
    end_every_session(request)
    return MessageOut(detail="Signed out.")


# -- request and response shapes ---------------------------------------------


class InviteIn(Schema):
    role: str
    email: Optional[str] = None
    phone: Optional[str] = None
    full_name: str = ""


class InvitationOut(Schema):
    """What the issuing admin is told back.

    Deliberately says nothing about *who* the invitation resolved to. Identity
    is global here, so a matching account may belong to a person this school has
    no relationship with — echoing their stored name would hand a school admin a
    stranger's real name from another school. Worse, the echo differed between a
    reused account and a fresh placeholder, which made the endpoint an
    exists/does-not-exist oracle for any email or phone on the platform, one
    unsolicited invitation email per probe.

    The admin already knows who they invited: they typed the identifier. The
    invitee's own name is shown to the invitee, on `PreviewOut`, where the token
    is the proof that they are the person being named.
    """

    id: int
    status: str
    role: str
    school: str
    expires_at: str

    @staticmethod
    def of(invitation) -> "InvitationOut":
        return InvitationOut(
            id=invitation.pk,
            status=invitation.status,
            role=invitation.intended_role,
            school=invitation.school.name,
            expires_at=invitation.expires_at.isoformat(),
        )


class PreviewOut(Schema):
    """What the invitee is shown before they commit to anything.

    `needs_password` is the whole reason this endpoint exists. It is a question
    about the *person*, not this school: somebody who already signs in elsewhere
    keeps their password, and asking them to choose a second one would be both
    confusing and wrong. The form renders a password field if and only if this
    is true, and `/accept/` enforces the same rule server-side.

    `role` is the stored value here as it is on every other response, and
    `role_display` carries the label. This endpoint used to put the label in
    `role` itself, which made that field mean the database value on three
    endpoints and the human label on this one — so a client keying off it broke
    on whichever it had not been written against. Two fields say both things
    without either being a guess.
    """

    school: str
    role: str
    role_display: str
    invitee: str
    needs_password: bool
    expires_at: str


class AcceptIn(Schema):
    password: Optional[str] = None


class AcceptedOut(Schema):
    school: str
    role: str
    status: str


# -- administrative: issuing and cancelling ----------------------------------


class InvitationRowOut(Schema):
    """One invitation on the staff screen.

    `sent_to` is **what the inviting admin typed**, and the only "who" this
    carries — for `InvitationOut`'s reason: the account an address resolved to
    may be somebody else's teacher, with their own name and a second
    identifier, neither of which is this school's to read. None for an
    invitation issued before the column existed; the screen shows "-".

    `status` is the one the invitee would meet: a pending invitation past its
    expiry reads `expired`, whatever the row still says.
    """

    id: int
    sent_to: Optional[str]
    role: str
    role_display: str
    status: str
    expires_at: str


class InvitationListOut(Schema):
    invitations: List[InvitationRowOut]
    #: The roles the form may offer: `invite_staff()` refuses anything else.
    roles: List[str]
    #: What each of `roles` is called on the page (`Role`'s labels); the form
    #: submits the value and shows this.
    role_labels: Dict[str, str] = {}
    #: A line under each label: what the role does (`ROLE_DESCRIPTIONS`).
    role_descriptions: Dict[str, str] = {}
    #: Has the school a teacher yet, invited or signed in? With none and no
    #: invitation waiting, the page shows its empty state.
    has_teachers: bool = False


_MAY_NOT_INVITE = "Staff are invited by an administrator of the school."


@api.get(
    "/schools/{slug}/invitations/",
    response={200: InvitationListOut},
    auth=session_auth,
    tags=["invitations"],
)
def list_invitations(request, slug: str):
    """This school's invitations that are still somebody's to act on.

    **Authority before the read**, and it is `invite_staff()`'s own authority —
    whoever may issue an invitation may see the list, and nobody else.

    **One row per membership, the newest.** A resend is a second row that
    revokes the first, so listing every row would show each resend as a
    revoked invitation beside a live one. Accepted ones drop off: that person
    is on the staff list now.

    **`membership__school=` is the whole of the isolation.** `Invitation` lives
    in the public schema beside `Membership`, so no tenant schema stands behind
    this filter.
    """
    school = get_object_or_404(School, slug=slug)
    if not can_grant_memberships(request.user, school):
        raise HttpError(403, _MAY_NOT_INVITE)

    newest = {}
    for invitation in (
        Invitation.objects.for_school(school)
        .select_related("membership")
        .order_by("-created_at", "-pk")
    ):
        newest.setdefault(invitation.membership_id, invitation)

    rows = []
    for invitation in newest.values():
        if invitation.status == InvitationStatus.ACCEPTED:
            continue
        status = invitation.status
        if status == InvitationStatus.PENDING and invitation.is_expired:
            status = InvitationStatus.EXPIRED
        rows.append(
            InvitationRowOut(
                id=invitation.pk,
                sent_to=invitation.sent_to or None,
                role=invitation.intended_role,
                role_display=invitation.membership.get_role_display(),
                status=status,
                expires_at=invitation.expires_at.isoformat(),
            )
        )
    has_teachers = Membership.objects.filter(
        school=school, role=Role.TEACHER, status__in=(MembershipStatus.ACTIVE, MembershipStatus.INVITED)
    ).exists()
    return InvitationListOut(
        invitations=rows,
        roles=sorted(STAFF_ROLES),
        role_labels={role: Role(role).label for role in STAFF_ROLES},
        role_descriptions={role: ROLE_DESCRIPTIONS[role] for role in STAFF_ROLES},
        has_teachers=has_teachers,
    )


@api.post(
    "/schools/{slug}/invitations/",
    response={201: InvitationOut},
    auth=session_auth,
    tags=["invitations"],
)
def create_invitation(request, slug: str, payload: InviteIn):
    school = get_object_or_404(School, slug=slug)
    try:
        invitation, _raw_token = invitation_service.invite_staff(
            request.user,
            school,
            payload.role,
            email=payload.email,
            phone=payload.phone,
            full_name=payload.full_name,
            # No `accept_url_for` here on purpose. The link the invitee clicks
            # is a frontend route, not this API, and it now comes from
            # `settings.INVITATION_ACCEPT_URL` rather than from this request.
            # Building it with `request.build_absolute_uri()` made the origin of
            # a live credential depend on which host the admin was signed in on
            # — the portal host and a school's own host produced different
            # links for the same flow, and `TenantMainMiddleware` resolves both.
        )
    except NotPermitted as exc:
        raise HttpError(403, str(exc))
    except (
        invitation_service.AlreadyAMember,
        invitation_service.MembershipNotOpen,
        InviteeDeactivated,
    ) as exc:
        # 409, not 400: the request is well formed and the caller has the
        # authority. It is the state — at this school, or of the account being
        # invited — that leaves nothing to do. Ahead of the InvitationError
        # handler below, which is their base class.
        raise HttpError(409, str(exc))
    except (InvitationError, NoDeliveryAddress) as exc:
        raise HttpError(400, str(exc))
    except SwitchedOff as exc:
        # Classnode's demo school sends nothing (`schools.quiet`), and nothing
        # was written: the refusal came before the commit.
        raise HttpError(409, str(exc))
    except DeliveryNotConfigured as exc:
        # 503, not 400 or 500: nothing is wrong with the request and nothing is
        # wrong at this school. The platform has no accept URL or no mail host,
        # so no invitation can be issued by anyone until an operator sets one.
        # Raised before the transaction committed, so nothing was left behind.
        raise HttpError(503, str(exc))
    except DeliveryFailed as exc:
        # 502, and the invitation *exists*. `_deliver()` dispatches through
        # `on_commit`, and `invite_staff()` is the outermost atomic block, so
        # this arrives here after the commit — too late to undo, which is the
        # right outcome anyway: the row can be resent once mail is healthy, and
        # re-inviting is idempotent because `_issue()` revokes the stale token.
        # Told apart from a 500 so the admin knows which of those happened.
        raise HttpError(502, str(exc))
    return 201, InvitationOut.of(invitation)


@api.post(
    "/schools/{slug}/invitations/{invitation_id}/resend/",
    response={201: InvitationOut},
    auth=session_auth,
    tags=["invitations"],
)
def resend_invitation(request, slug: str, invitation_id: int):
    """Issue a fresh token and kill the old one.

    201 rather than 200, and the response carries a **new** id: a resend is a
    second row, not an update in place. That is what makes the previous link
    die the instant this one is minted, and it keeps both in the audit trail.
    Revoked and expired invitations may be resent — a link going stale is the
    ordinary reason somebody asks for another; an accepted one may not, which
    `resend_invitation()` enforces so a non-HTTP caller cannot get past it.
    """
    school = get_object_or_404(School, slug=slug)
    invitation = get_object_or_404(
        Invitation.objects.select_related("membership__school", "membership__user"),
        pk=invitation_id,
        membership__school=school,
    )
    try:
        fresh, _raw_token = invitation_service.resend_invitation(
            request.user,
            invitation,
            # Same as issuing: the accept link comes from settings, not from
            # whichever host this admin happened to be on.
        )
    except NotPermitted as exc:
        raise HttpError(403, str(exc))
    except NoDeliveryAddress as exc:
        raise HttpError(400, str(exc))
    except SwitchedOff as exc:
        raise HttpError(409, str(exc))
    except DeliveryNotConfigured as exc:
        raise HttpError(503, str(exc))
    except DeliveryFailed as exc:
        raise HttpError(502, str(exc))
    except InvitationError as exc:
        # AlreadyAccepted and MembershipNotOpen both land here, and so does
        # anything else the flow refuses on state grounds — which is what this
        # endpoint's refusals are. One handler is safe now that there is one
        # hierarchy; while there were two, a models-side refusal escaping here
        # was a 500.
        raise HttpError(409, str(exc))
    return 201, InvitationOut.of(fresh)


@api.post(
    "/schools/{slug}/invitations/{invitation_id}/revoke/",
    response=InvitationOut,
    auth=session_auth,
    tags=["invitations"],
)
def revoke_invitation(request, slug: str, invitation_id: int):
    school = get_object_or_404(School, slug=slug)
    invitation = get_object_or_404(
        Invitation.objects.select_related("membership__school", "membership__user"),
        pk=invitation_id,
        membership__school=school,
    )
    try:
        invitation_service.revoke_invitation(request.user, invitation)
    except NotPermitted as exc:
        raise HttpError(403, str(exc))
    except InvitationError as exc:
        raise HttpError(409, str(exc))
    return InvitationOut.of(invitation)


# -- the invitee's half, unauthenticated -------------------------------------


def _validated(request, token: str):
    invitation = Invitation.validate_token(token)
    if invitation is None:
        # One answer for unknown, spent, revoked and expired alike.
        raise Http404("No such invitation.")
    # On a school's host, that school's invitations and no other's: the link
    # an invitation sends is its own school's host (`configured_accept_url()`),
    # and another school's host answering it would be one school's page naming
    # another. The same 404, so the host says nothing about the token either.
    here = getattr(request, "school", None)
    if here is not None and invitation.membership.school_id != here.pk:
        raise Http404("No such invitation.")
    return invitation


@api.get("/invitations/{token}/", response=PreviewOut, auth=None, tags=["invitations"])
def preview_invitation(request, token: str):
    invitation = _validated(request, token)
    return PreviewOut(
        school=invitation.school.name,
        role=invitation.intended_role,
        role_display=invitation.membership.get_role_display(),
        invitee=invitation.user.full_name or invitation.user.username,
        needs_password=invitation.needs_password,
        expires_at=invitation.expires_at.isoformat(),
    )


@api.post(
    "/invitations/{token}/accept/", response=AcceptedOut, auth=None, tags=["invitations"]
)
def accept_invitation(request, token: str, payload: AcceptIn):
    invitation = _validated(request, token)
    try:
        membership = invitation.accept(password=payload.password)
    except (PasswordRequired, WeakPassword) as exc:
        # 422 rather than 400: the request was well formed and the token is
        # good, but the password field is missing or not good enough. Both are
        # things the invitee can fix and resubmit, unlike a spent link.
        raise HttpError(422, str(exc))
    except InvitationError as exc:
        raise HttpError(409, str(exc))
    return AcceptedOut(
        school=membership.school.name,
        role=membership.role,
        status=membership.status,
    )
