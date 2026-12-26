"""The sidebar and the tab bar, built from the roles of whoever is signed in.

Project-level, beside `pages.py`, for its reason: it is every staff page's and
no one app's.

## A link is shown only where its page will answer

Every link names the role set **its own page's API gates on**, imported from the
module that gates, never written out again here. A menu that listed roles of
its own would be a second opinion on who may open a page, and the day the two
disagreed somebody would tap a link and read "This page is not yours".
`tests/test_menu.py` holds the other half: for a login of each role, at two
schools, every link shown opens and every page not shown refuses.

The roles are `request.school_roles`, which `SchoolAccessMiddleware` already
read with `User.roles_at()` for this request: the same answer every gate reads,
and no extra query. On the portal, or signed out, it is empty, and so is the
menu.

## The tab bar is one role's main screens

`design.css` draws one equal column per tab, for "the role's main screens"
(`docs/design.md`): four for most roles. A login holding more than one role
gets the tabs of the role that leads (`_LEADING`), with the page being looked
at swapped in for the last when it is not among them: the tab bar never loses
the page you are on.
The sidebar, behind the menu button, still lists everything.
"""

from dataclasses import dataclass
from typing import Optional

from django import template

from accounts.models import MEMBERSHIP_GRANTING_ROLES, STAFF_ROLES, Role
from academics.sections import view_for
from academics.services import PLACEMENT_ROLES, SETUP_ROLES
from admissions.access import SEEING_ROLES as APPLICANT_ROLES
from attendance.absences import VIEWING_ROLES as ABSENCE_ROLES
from attendance.services import MARKING_ROLES as REGISTER_ROLES
from cbt.access import PRINTING_ROLES as EXAM_SLIP_ROLES
from cbt.access import TEST_ROLES
from fees.authority import READING_ROLES as FEES_ROLES
from gradebook.assignments import VIEWING_ROLES as SUBJECT_TEACHER_ROLES
from gradebook.services import MARK_ENTERING_ROLES
from homework.access import STAFF_ROLES_HERE as ASSIGNMENT_ROLES
from home.dashboard import HOME_ROLES
from money.authority import READING_ROLES as MONEY_ROLES
from payroll.authority import reading_roles as payroll_roles
from idcards.access import PRINTING_ROLES as ID_CARD_ROLES
from notices.services import SETTINGS_ROLES as NOTICES_ROLES
from results.api import POSITION_VIEWING_ROLES
from results.comments_api import VIEWING_ROLES as REMARK_ROLES
from results.grades import CONFIGURING_ROLES as RESULTS_SETTINGS_ROLES
from results.national_ca import USING_ROLES as NATIONAL_CA_ROLES
from results.services import OPENING_ROLES as CHAIN_ROLES
from schools.sections import NURSERY, PRIMARY
from schoolsite.access import READING_ROLES as WEBSITE_ROLES
from timetable.services import MY_TIMETABLE_ROLES
from timetable.services import READING_ROLES as TIMETABLE_ROLES
from transport.access import READING_ROLES as TRANSPORT_ROLES


@dataclass(frozen=True)
class Link:
    key: str
    href: str
    icon: str
    label: str
    #: The roles this page's API admits, from the module that gates it.
    roles: frozenset
    #: The sidebar heading it sits under; None for Home, which sits above them.
    group: Optional[str] = None


#: Every staff page, in the order the sidebar lists them.
LINKS = (
    Link("home", "/home/", "i-home", "Home", HOME_ROLES),
    Link("register", "/register/", "i-register", "Register", REGISTER_ROLES, "Teaching"),
    Link("marking", "/marking/", "i-marks", "Marks", MARK_ENTERING_ROLES, "Teaching"),
    Link("comments", "/comments/", "i-comments", "Remarks", REMARK_ROLES, "Teaching"),
    Link("timetable", "/timetable/", "i-calendar", "Timetable", TIMETABLE_ROLES, "Teaching"),
    # A teacher's own week and today's list, from the published timetable (`timetable.api.mine`).
    Link("my-timetable", "/timetable/mine/", "i-calendar", "My timetable", MY_TIMETABLE_ROLES, "Teaching"),
    # Question banks and tests: teachers, the vice principal and the principal; the
    # administrator for the list alone, with no question in it (`cbt.access`).
    Link("tests", "/tests/", "i-book", "Tests", TEST_ROLES, "Teaching"),
    # A member of staff the principal or an exam officer named invigilator of a test: the
    # live view of that test, by naming alone (`named_keys()`, `cbt.access.offers_invigilate()`).
    Link("invigilate", "/tests/live/", "i-people", "Invigilate", frozenset(), "Teaching"),
    # Notes and assignments: teachers, and everybody who reads them all (`homework.access`).
    Link("assignments", "/assignments/", "i-book", "Assignments", ASSIGNMENT_ROLES, "Teaching"),
    # Files shared with them, and for the four who may send, what they sent (`fileshare`).
    Link("shared", "/shared/", "i-sheet", "Shared files", STAFF_ROLES, "Teaching"),
    Link("results", "/results/", "i-results", "Results", CHAIN_ROLES, "Results"),
    Link("broadsheet", "/broadsheet/", "i-sheet", "Broadsheets", POSITION_VIEWING_ROLES, "Results"),
    Link("absences", "/absences/", "i-absent", "Absences", ABSENCE_ROLES, "Results"),
    # The EMIS officer's too, by naming (`named_keys()`, as `academics.national.menu_keys()`).
    Link("national-ca", "/results/national-ca/", "i-flag", "National CA", NATIONAL_CA_ROLES, "Results"),
    Link("results-settings", "/results/settings/", "i-settings", "Grades and positions", RESULTS_SETTINGS_ROLES, "Results"),
    Link("fees", "/fees/", "i-fees", "Fees", FEES_ROLES, "Office"),
    Link("bank", "/bank/", "i-bank", "Bank", FEES_ROLES, "Office"),
    # Money in, money out and who owes: the bursar, the administrator and the principal
    # (`money.authority`). Never the vice principal, who keeps the fee pages.
    Link("money", "/money/", "i-money", "Money", MONEY_ROLES, "Office"),
    # Routes, buses and riders (`transport.access`), while the school has transport on
    # (`_menu()` hides it while it is off). A bus's attendant with no office role is taken
    # to their own bus instead, by naming alone (`named_keys()`): one item, either way.
    Link("transport", "/transport/", "i-bus", "Transport", TRANSPORT_ROLES, "Office"),
    Link("transport-bus", "/transport/bus/", "i-bus", "Transport", frozenset(), "Office"),
    # Staff pay (`docs/payroll.md`): the administrator, and the bursar and the principal where the
    # school allows it, which is the school's setting and so read per school (`payroll_keys()`).
    Link("payroll", "/payroll/", "i-money", "Payroll", frozenset(), "Office"),
    Link("setup", "/setup/", "i-settings", "Setup", SETUP_ROLES, "Office"),
    Link("teaching", "/teaching/", "i-book", "Subjects", SETUP_ROLES, "Office"),
    Link("subject-teachers", "/subject-teachers/", "i-staff", "Who teaches what", SUBJECT_TEACHER_ROLES, "Office"),
    # The principal and the administrator by role; an exam officer by the principal's
    # naming, which `named_keys()` reads as `cbt.access.menu_keys()` does (`menu_for()`'s `also`).
    Link("exam-slips", "/exam-slips/", "i-flag", "Exam slips", EXAM_SLIP_ROLES, "Office"),
    # The principal, the vice principal (academic) and the administrator, as `idcards.api` admits.
    Link("id-cards", "/id-cards/", "i-people", "ID cards", ID_CARD_ROLES, "Office"),
    # Those who may see an applicant, as `admissions.api` admits (`docs/admissions.md`).
    Link("applicants", "/applicants/", "i-people", "Applicants", APPLICANT_ROLES, "Office"),
    Link("promotion", "/promotion/", "i-promote", "Promotion", PLACEMENT_ROLES, "Office"),
    # The roll is read by whoever may admit a child or place one: the wider of
    # the two sets `enrolment_api._refuse_outsiders()` admits on.
    Link("roll", "/roll/", "i-people", "Roll", MEMBERSHIP_GRANTING_ROLES | PLACEMENT_ROLES, "Office"),
    Link("staff", "/staff/", "i-staff", "Staff", MEMBERSHIP_GRANTING_ROLES, "Office"),
    Link("notices-settings", "/notices/settings/", "i-megaphone", "Notices", NOTICES_ROLES, "Office"),
    # The school's website: the principal's, and the administrator's to read
    # (and to edit while the principal allows it), as `schoolsite.api` admits.
    Link("website", "/website/", "i-flag", "Website", WEBSITE_ROLES, "Office"),
)

BY_KEY = {link.key: link for link in LINKS}

#: Each role's main screens, for the tab bar: four, or as many as the role
#: has. The principal and the bursar keep Fees on it; the vice principal, who
#: may read the fee book but does not keep it, keeps Broadsheets.
TABS = {
    Role.PRINCIPAL.value: ("home", "results", "fees", "absences"),
    Role.VICE_PRINCIPAL_ACADEMIC.value: ("home", "results", "broadsheet", "absences"),
    Role.ADMIN.value: ("home", "roll", "staff", "fees"),
    Role.TEACHER.value: ("home", "register", "marking", "my-timetable"),
    Role.BURSAR.value: ("home", "fees", "money", "bank"),
}

#: Whose four a login with several roles gets. The one that sees the most of
#: the school first, so a teacher who is also the principal lands on the
#: principal's screens and still has her register one tap into the sidebar,
#: and on the tab bar whenever she is on it.
_LEADING = (
    Role.PRINCIPAL.value,
    Role.VICE_PRINCIPAL_ACADEMIC.value,
    Role.ADMIN.value,
    Role.TEACHER.value,
    Role.BURSAR.value,
)


@dataclass(frozen=True)
class Group:
    heading: Optional[str]
    links: tuple


@dataclass(frozen=True)
class Menu:
    groups: tuple
    tabs: tuple
    current: str
    #: Classnode's own staff on the portal, whose pages are not a school's: no
    #: Help and next steps (that is a school's page), no tab bar.
    platform: bool = False

    @property
    def links(self):
        return tuple(link for group in self.groups for link in group.links)

    @property
    def home(self) -> Optional[str]:
        """Where the logo goes: the first tab, else the first link, else nowhere."""
        first = self.tabs or self.links
        return first[0].href if first else None


#: The platform operator's pages, on the portal. A platform login has no roles
#: at any school for `menu_for()` to read, and these pages answer to
#: `user.is_platform_staff` instead (`schools.platform_api`, `onboarding.handover`),
#: so the menu is not built from roles at all.
PLATFORM_LINKS = (
    Link("platform", "/platform/", "i-people", "Schools", frozenset(), "Platform"),
    Link("handover", "/platform/handover/", "i-flag", "New school handover", frozenset(), "Platform"),
    Link("signups", "/platform/signups/", "i-people", "Sign-ups", frozenset(), "Platform"),
    Link("admin", "/admin/", "i-settings", "Admin", frozenset(), "Platform"),
)


#: Links that do not apply to a section, whoever is asking (`docs/sections.md`, "What each
#: section shows"). A link is hidden when none of the sections being looked at has it.
#: Results stays for nursery: it is where "Nursery report coming soon" is said.
NOT_IN = {
    "national-ca": frozenset({NURSERY, PRIMARY}),
    "marking": frozenset({NURSERY}),
    "comments": frozenset({NURSERY}),
    "tests": frozenset({NURSERY}),
    "exam-slips": frozenset({NURSERY}),
    "broadsheet": frozenset({NURSERY}),
    "results-settings": frozenset({NURSERY}),
}


#: Pages about the whole school, where a section chosen at the top would say something untrue:
#: School sections (each names its own), school transport's switch, the money reports, payroll, and
#: the one grade scale.
WHOLE_SCHOOL = (
    "/setup/sections/", "/setup/transport/", "/money/", "/payroll/", "/payslips/", "/results/settings/",
)


def hidden_in(view) -> frozenset:
    """The keys of the links this person is not shown for the section they are looking at."""
    if view.plain:
        return frozenset()
    looking = set(view.looking_at)
    return frozenset(key for key, groups in NOT_IN.items() if looking <= groups)


def platform_menu(current: str) -> Menu:
    return Menu(groups=(Group("Platform", PLATFORM_LINKS),), tabs=(), current=current, platform=True)


def menu_for(roles, current: str, also=frozenset(), hidden=frozenset()) -> Menu:
    """`also` names links this login holds by a permission rather than a role: an exam
    officer's exam slips page (`cbt.access.menu_keys()`)."""
    roles = set(roles)
    shown = [link for link in LINKS if (link.roles & roles or link.key in also) and link.key not in hidden]

    groups, seen = [], {}
    for link in shown:
        if link.group not in seen:
            seen[link.group] = []
            groups.append(link.group)
        seen[link.group].append(link)

    tabs = ()
    leading = next((role for role in _LEADING if role in roles), None)
    if leading is not None:
        keys = [key for key in TABS[leading] if key not in hidden]
        if current in BY_KEY and BY_KEY[current] in shown and current not in keys:
            keys[-1] = current
        tabs = tuple(BY_KEY[key] for key in keys)

    return Menu(
        groups=tuple(Group(heading, tuple(seen[heading])) for heading in groups),
        tabs=tabs,
        current=current,
    )


# -- the template side -------------------------------------------------------

register = template.Library()


def _is_platform_page(request) -> bool:
    """Classnode's own staff, on the portal: no school here, so no roles to read."""
    user = getattr(request, "user", None)
    return bool(
        user is not None
        and user.is_authenticated
        and user.is_platform_staff
        and getattr(request, "school", None) is None
    )


def _menu(context, current):
    request = context.get("request")
    if _is_platform_page(request):
        return platform_menu(current)
    roles = getattr(request, "school_roles", frozenset())
    also = hidden = frozenset()
    if roles:
        # Asked once per request: `shell_open` and `shell_close` both build the menu.
        also = getattr(request, "_menu_also", None)
        if also is None:
            also = request._menu_also = named_keys(roles, request.user, request.school) | payroll_keys(
                roles, request.school
            )
        hidden = hidden_in(view_for(request))
        if not getattr(request.school, "transport_on", False):
            hidden |= {"transport", "transport-bus"}
    return menu_for(roles, current, also, hidden)


def payroll_keys(roles, school) -> frozenset:
    """Payroll, for the roles this school lets open it. Read off the school's own row, which the
    request already holds, so it costs no query (`payroll.authority.reading_roles()`)."""
    return frozenset({"payroll"}) if set(roles) & payroll_roles(school) else frozenset()


def named_keys(roles, actor, school) -> frozenset:
    """Links a login holds by naming rather than by role, read in one statement.

    The exam slips page for an exam officer (`cbt.access.menu_keys()`), the National CA
    page and the roll for the EMIS officer (`academics.national.menu_keys()`), and
    Invigilate for a member of staff named invigilator of a test (`cbt.access.
    invigilated_tests()`), and their bus for a bus's attendant (`transport.access.buses_of()`,
    asked only while the school has transport on). Each is asked of the same logins those functions ask, and all
    are answered by one statement over the login's memberships here, so a teacher pays for
    one question, not three. The logins Invigilate is offered to (a teacher, the vice
    principal, a bursar) are already asked one of the other two. The principal, the
    administrator and a parent are never asked.
    """
    from django.db import connection
    from django.db.models import Exists, OuterRef, Subquery

    from academics.models import NationalSettings
    from academics.national import EMIS_LINKS, NIN_ROLES
    from accounts.models import STAFF_ROLES, Membership
    from cbt.access import OFFICER_ROLES, PRINTING_ROLES, offers_invigilate
    from cbt.models import ExamOfficerGrant, InvigilatorGrant
    from transport.models import Bus

    roles = set(roles)
    asks_exam = bool(roles & OFFICER_ROLES) and not roles & PRINTING_ROLES
    asks_emis = bool(roles & STAFF_ROLES) and not roles & NIN_ROLES
    asks_live = offers_invigilate(roles)
    if not (asks_exam or asks_emis or asks_live) or not getattr(actor, "is_authenticated", False):
        return frozenset()
    # Grants and the naming are this school's own tables: read only on its own schema.
    if school is None or connection.schema_name != school.schema_name:
        return frozenset()
    named = NationalSettings.objects.filter(pk=1, emis_officer_membership_id=OuterRef("pk"))
    latest = ExamOfficerGrant.objects.filter(membership_id=OuterRef("pk")).order_by("-id").values("kind")[:1]
    # A `named` row for some test that no later row for that test and membership undoes.
    undone = InvigilatorGrant.objects.filter(
        test_id=OuterRef("test_id"), membership_id=OuterRef("membership_id"), id__gt=OuterRef("id")
    )
    invigilates = InvigilatorGrant.objects.filter(
        membership_id=OuterRef("pk"), kind=InvigilatorGrant.Kind.NAMED
    ).filter(~Exists(undone))
    # The bursar, the principal and the administrator have Transport itself, by role.
    asks_bus = school.transport_on and not roles & TRANSPORT_ROLES
    buses = Bus.objects.filter(in_use=True) if asks_bus else Bus.objects.none()
    rides = buses.filter(attendant_membership_id=OuterRef("pk"))
    rows = (
        Membership.objects.with_access()
        .filter(user_id=actor.pk, school=school, role__in=STAFF_ROLES)
        .annotate(emis=Exists(named), grant=Subquery(latest), live=Exists(invigilates), bus=Exists(rides))
        .values_list("role", "emis", "grant", "live", "bus")
    )
    keys = set()
    for role, emis, grant, live, bus in rows:
        if bus:
            keys.add("transport-bus")
        if asks_live and live:
            keys.add("invigilate")
        if asks_exam and role in OFFICER_ROLES and grant == ExamOfficerGrant.Kind.NAMED:
            keys.add("exam-slips")
        if asks_emis and emis:
            keys |= EMIS_LINKS
    return frozenset(keys)


def initials(name: str) -> str:
    """Two letters for an avatar or a crest: "Sunrise Demo Academy" is "SD"."""
    words = [w for w in (name or "").split() if w[:1].isalnum()]
    return "".join(w[0] for w in words[:2]).upper() or "?"


def _role_names(roles) -> str:
    """"Principal, Teacher": the login's roles here, leading role first."""
    order = {role: i for i, role in enumerate(_LEADING)}
    return ", ".join(Role(r).label for r in sorted(roles, key=lambda r: order.get(r, 99)))


def _brand(context, door=False):
    """The school's look on its own host, for a member and for somebody signed out.

    A signed-out page wears it (the host is the school's own public address, whose
    website already shows its crest and name; and an installed app never flashes
    Classnode's wordmark before the door). A signed-in login that is not a member
    here still gets Classnode's, as before. `for_request` answers None on the
    portal and for any other host.
    """
    # A look that cannot be read is Classnode's, never a broken page.
    try:
        return _look(context)
    except Exception:
        return None


def _look(context):
    from schools.brand import for_request

    request = context.get("request")
    # Signed out, or a member: the school. Signed in but not a member here (another
    # school's login, platform staff) is still told nothing of this school. Read only
    # off a user the middleware has already loaded: asking for it here would start a
    # session read on the school website's public pages, which read none.
    user = vars(request).get("_cached_user") if request is not None else None
    if user is not None and user.is_authenticated and not getattr(request, "school_roles", None):
        return None
    return for_request(request, door=True)


@register.simple_tag(takes_context=True)
def school_brand(context):
    """The school's look for the error pages' own inline-styled head, or None.

    Never raises: an error page is rendered when something is already wrong, and
    a database that is down is a reason to show Classnode's mark, not a second
    error.
    """
    from django.db import transaction

    try:
        # A savepoint, so a failed read cannot leave the request's transaction aborted
        # for whatever runs after the error page (the session save).
        with transaction.atomic():
            return _look(context)
    except Exception:
        return None


@register.inclusion_tag("design/brand_head.html", takes_context=True)
def brand_head(context):
    """The tab's icon and the brand colour, in every page's head (`design/head.html`).

    The school's on its own host, for a member of it or on a door there (the door
    views pass `door`); Classnode's anywhere else.
    """
    return {"brand": _brand(context, door=bool(context.get("door")))}


@register.inclusion_tag("design/brand_mark.html", takes_context=True)
def brand_mark(context, tag="div", href="", extra=""):
    """The crest and name, or Classnode's mark: the doors' and the family pages' head."""
    return {"brand": _brand(context, door=bool(context.get("door"))), "tag": tag, "href": href, "extra": extra}


@register.inclusion_tag("design/shell_open.html", takes_context=True)
def shell_open(context, current):
    """`<body>` through the start of `.content`: the sidebar and the top bar.

    Sign out is offered to anybody signed in, whatever their roles here: a
    parent or a refused teacher still has a session to end. The top bar names
    the school and carries the account menu; both are read off the request
    the middleware already built, so the bar costs no query.
    """
    from sync.views import PAGES as OFFLINE_PAGES

    request = context.get("request")
    user = getattr(request, "user", None)
    signed_in = bool(user is not None and user.is_authenticated)
    school = getattr(request, "school", None)
    path = request.path if request is not None else "/"
    # The pages the offline worker keeps (`sync.views.PAGES`) are served from
    # the phone's cache to whoever opens them next, and a staff-room phone is
    # shared (`docs/offline.md`, S7). Their frame names nobody: the account
    # menu there is a person icon and Sign out.
    personal = signed_in and path not in OFFLINE_PAGES
    name = (user.get_full_name() or user.get_username()) if personal else ""
    # The section switcher is one person's choice, so it is personal too: never on the
    # offline pages, whose lists name each class's section instead.
    sections = None
    if personal and school is not None:
        view = view_for(request)
        sections = None if view.plain or path.startswith(WHOLE_SCHOOL) else view
    # The setup chip: an administrator's, until the school's setup is first
    # finished, and never on the offline pages, which carry nothing personal.
    # `onboarding.progress.for_request()` reads nothing for anybody else.
    setup_chip = None
    if personal and request is not None:
        from onboarding.progress import for_request

        setup_chip = for_request(request)
    return {
        "menu": _menu(context, current),
        "signed_in": signed_in,
        "csrf_token": context.get("csrf_token"),
        "path": path,
        # Named only to a member here: a frame is served to whoever opens the
        # URL, and names no school to a stranger (`results/views.py`).
        "school_name": school.display_short_name if school is not None and getattr(request, "school_roles", None) else "",
        "user_name": name,
        "user_initials": initials(name) if name else "",
        "role_names": (
            "Platform staff"
            if personal and _is_platform_page(request)
            else _role_names(getattr(request, "school_roles", ())) if personal else ""
        ),
        "setup_chip": setup_chip,
        "sections": sections,
        # The school's crest, name and colour in place of Classnode's, for a
        # member here (`schools/brand.py`); "Powered by Classnode" under the menu.
        "brand": _brand(context),
        "classnode_href": _classnode_href(),
    }


def _classnode_href():
    from schools.brand import classnode_href

    return classnode_href()


@register.inclusion_tag("design/shell_close.html", takes_context=True)
def shell_close(context, current):
    """The end of `.content`, the tab bar, and the end of the shell."""
    return {"menu": _menu(context, current)}


__all__ = [
    "LINKS", "Link", "Menu", "PLATFORM_LINKS", "TABS", "brand_head", "brand_mark", "initials", "menu_for",
    "named_keys", "payroll_keys", "platform_menu", "register",
]
