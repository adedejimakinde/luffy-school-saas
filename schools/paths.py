"""Every path a school's own host routes, in the one of two kinds it belongs to.

A school's host serves two things from one namespace: the portal its staff,
parents and students sign in to, and, later, the school's public website
(`docs/school-sites.md`). They must never trade places. A search engine may only
ever be let into the website, and the website may only ever have the paths the
note fixes for it, so that no page of it can land on `/home/` (the staff
dashboard), `/register/` (the attendance register) or `/sit/` (the exam door).

So every first path segment `urls.py` routes is named here, once, as one or the
other, and `schools/tests/test_paths.py` fails on a route that is neither, on a
name that is both, and on a name here that nothing routes.

- **`PUBLIC_SITE`**: the website's paths. The only ones that may be indexed, and
  even then only for a response its view marks (`website.crawlers`). Today only
  the root is routed, and it is not marked: every school host is noindex.
- **`PORTAL`**: everything the host already routes for signed-in people and for
  the doors with no session (the result checker, the demo's sign-in pages).
  Never indexed, whatever a view says.
- **`RESERVED`**: names held for work not yet built. Routed now, to a 404
  (`schools.views.reserved`), so nothing else can take them and nothing is
  served there by accident. Never indexed. When the work is built, its name
  moves from here to `PORTAL` in the same change that routes the real view.
"""

#: `docs/school-sites.md` §2.1. `""` is the root. `pages` holds the pages a
#: school makes itself, at `/pages/<slug>/` (§2.1.1). `robots.txt` is the site's
#: own file for crawlers, never itself indexed. `apply` is the online application form
#: (`admissions.public`): the website's rule that nothing reads a login or sets a cookie
#: is what it needs, and its view never marks it indexable.
PUBLIC_SITE = frozenset(
    {"", "about", "admissions", "apply", "news", "gallery", "contact", "pages", "media", "sitemap.xml", "robots.txt"}
)

PORTAL = frozenset(
    {
        "absences",
        "api",
        # The applicants (`admissions`, `docs/admissions.md`): staff only.
        "applicants",
        # Notes and assignments (`docs/assignments.md`): the staff page and, at
        # `/assignments/mine/`, the pupils' and parents'. Never indexed.
        "assignments",
        "bank",
        "broadsheet",
        "cards",
        "check",
        "comments",
        "exam-slips",
        "fees",
        "money",
        # A school's private files: photos, signatures, documents (`files.views`).
        "files",
        # "Forgot password" (`accounts.password_reset`): the page that asks for a
        # link, and below, the page a link opens. Doors, for nobody signed in.
        "forgot-password",
        "help",
        "home",
        # Student ID cards (`idcards`): the staff page that prints them.
        "id-cards",
        # Where an invitation's link lands, on the school it is for (the portal
        # keeps its own for links already sent).
        "invitations",
        # A teacher asking to join through the school's join link (`signup.join`).
        # Never indexed: the code in it is the school's to share.
        "join",
        "marking",
        # One class's master broadsheet (`results.broadsheet`): staff only.
        "master-broadsheet",
        "notices",
        # Staff pay (`docs/payroll.md`): the office's pages, and a member of staff's own payslips.
        "payroll",
        "payslips",
        "ogsera",
        # What the installed app shows with no connection (`schools.pwa`): the same for
        # everybody, never indexed.
        "offline",
        "promotion",
        "register",
        "reset-password",
        "results",
        "roll",
        # Where the section switcher sends its choice (`academics.section_views`). A post only.
        "section",
        "setup",
        "sign-in",
        "sign-out",
        # Files staff share with staff and parents (`docs/file-share.md`).
        "shared",
        # This host's manifest (`schools.pwa`): a school's name and crest on its host.
        "site.webmanifest",
        # The exam door and screen (`docs/cbt.md`, step 4): no account, a test code and
        # an exam PIN. Never indexed.
        "sit",
        "staff",
        "staff-sign-in",
        "start",
        "subject-teachers",
        "sw.js",
        "teaching",
        # Released test scores (`docs/cbt.md`, step 5): a parent's children's, and a
        # student's own behind the exam door's three. Never indexed.
        "test-scores",
        # Question banks and tests (`docs/cbt.md`, step 3). Staff only.
        "tests",
        "timetable",
        # School transport (`docs/transport.md`): the office's page, the attendant's and, at
        # `/transport/family/`, the parents'. Never indexed.
        "transport",
        # What a student ID card's QR code opens (`idcards.views.verify_page`): valid or
        # expired, with a name, class and photo. For anybody, on the school's own host.
        "verify",
        # The school's website editor and its preview (docs/school-sites.md, PR 4).
        "website",
        # The one-time link a self-signed-up school's administrator arrives by
        # (`signup.views.handoff`). A door; never indexed: the token is one person's.
        "welcome",
    }
)

#: Each held name, and what it is held for.
RESERVED: dict = {}

#: What `website.crawlers` keeps out of a search engine on a school's host
#: whatever the response says, and what `robots.txt` there names.
NEVER_INDEXED = PORTAL | frozenset(RESERVED)


def first_segment(path: str) -> str:
    """`"sit"` for `/sit/` and `/sit/a/b`, `""` for `/`, `"sw.js"` for `/sw.js`."""
    return path.lstrip("/").split("/", 1)[0]


def is_public_site(path: str) -> bool:
    """Whether `path` is one of the website's, and so ever allowed to be indexed."""
    segment = first_segment(path)
    return segment in PUBLIC_SITE and segment not in NEVER_INDEXED


def is_public_site_request(request) -> bool:
    """Is this a request for a page of a school's public website, on that school's host?

    What every layer that would otherwise read the session asks first
    (`accounts.middleware`, `blog.middleware`, `schools.sessions`): a public
    page is the same for everybody, signed in or not, so nothing on its way
    reads who is asking, refuses a stranger, or writes a cookie back. The
    portal and Classnode's own site are never a school's host.
    """
    from django.db import connection
    from django_tenants.utils import get_public_schema_name

    tenant = getattr(connection, "tenant", None)
    on_a_school = tenant is not None and tenant.schema_name != get_public_schema_name()
    return on_a_school and is_public_site(request.path)


#: The doors on a school's host: the two sign-in pages, the invitation page, the
#: two "Forgot password" pages, the page a student ID card's QR code opens and
#: the API routes they call. Each is for somebody who is not (yet) signed in
#: here, so `SchoolAccessMiddleware` lets a login with no membership at this
#: school reach them instead of refusing it; none of them reads the school's
#: data but the ID card's page (below), and signing in through one is refused
#: to anybody who is not a member (`accounts.signin`,
#: `accounts.guardian_signin`), as is a new password (`accounts.password_reset`).
DOORS = frozenset(
    {
        "/sign-in/",
        "/staff-sign-in/",
        "/api/csrf/",
        "/api/login/",
        "/api/logout/",
        "/api/guardian/code/",
        "/api/guardian/session/",
        # "Forgot password": somebody who cannot sign in, by definition.
        "/forgot-password/",
        # The installed app's manifest and offline page (`schools.pwa`): a browser asks
        # for them with no say in who is signed in, and they name only what the school's
        # public website already names.
        "/site.webmanifest",
        "/offline/",
    }
)
#: `/verify/` is the page a student ID card's QR code opens: for anybody with a phone,
#: signed in at another school or at none. It does read this school's data, and says
#: only a name, a class, a photo and valid or expired (`idcards.cards.Verification`).
#: `/join/` is the teacher join link (`signup.join`): a teacher signed in at another
#: school, where they also teach, must still be able to ask. It shows only the
#: school's name and grants nothing: the administrator approves each request.
#: `/welcome/` is the one-time link from the portal's sign-up onto the new school
#: (`signup.views.handoff`): it signs in only the login its token was made for.
DOOR_PREFIXES = ("/invitations/", "/api/invitations/", "/join/", "/reset-password/", "/verify/", "/welcome/")


def is_door(path: str) -> bool:
    """Is `path` one of the doors above?"""
    return path in DOORS or path.startswith(DOOR_PREFIXES)


def robots_path(segment: str) -> str:
    """The prefix `robots.txt` disallows for a segment: `/sit/`, but `/sw.js`."""
    return f"/{segment}" if "." in segment else f"/{segment}/"


__all__ = [
    "DOORS",
    "DOOR_PREFIXES",
    "NEVER_INDEXED",
    "PORTAL",
    "PUBLIC_SITE",
    "RESERVED",
    "first_segment",
    "is_door",
    "is_public_site",
    "is_public_site_request",
    "robots_path",
]
