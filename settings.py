import hashlib
import hmac
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from website.caching import add_headers as add_root_file_headers

BASE_DIR = Path(__file__).resolve().parent

# ---------------------------------------------------------------------------
# The three settings a deploy is most likely to forget
#
# All three used to have a *convenient* default, which meant a deployment that
# set none of them started successfully and was wrong in three ways at once.
# They now fail the way the email backend does (see DEFAULT_EMAIL_BACKEND
# below): closed, loudly, and with development opting in explicitly rather than
# production opting out by accident.
# ---------------------------------------------------------------------------

# **Off unless something says otherwise.** This used to default to on, so a
# deploy that never set it served tracebacks — settings, environment and all —
# to anybody who could provoke one. Development turns it on in
# docker-compose.yml, beside EMAIL_BACKEND, for the same reason and in the same
# place.
DEBUG = os.environ.get("DJANGO_DEBUG", "0") == "1"

# **No usable default outside development.** A `SECRET_KEY` is what signs
# session cookies and CSRF tokens, so a known one is not a weaker key — it is no
# key at all: anybody holding this repository could mint a session for any
# account on the platform. That was survivable while sessions only ever came
# from `force_login()` in tests. It stopped being survivable the moment
# `/api/login/` could mint one from a password.
_DEVELOPMENT_SECRET_KEY = "dev-only-not-for-production"
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or (
    _DEVELOPMENT_SECRET_KEY if DEBUG else ""
)
if not SECRET_KEY:
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY is not set. Refusing to start with a known key: it "
        "signs every session cookie and CSRF token on the platform. Set it, or "
        "set DJANGO_DEBUG=1 for local development."
    )

#: **The key a student's exam PIN is hashed with** (`cbt.pins.digest()`), an
#: HMAC key that lives in the server's environment and never in the database, so
#: a copy of the database alone cannot be searched for PINs: eight digits are a
#: hundred million guesses, which an unkeyed hash gives up in seconds.
#:
#: Its own secret, made by `deploy/init-env.sh`, so that rotating the session
#: key does not cancel every printed slip. A server whose `secrets.env` predates
#: it falls back to a key derived from `SECRET_KEY`, which is still a server
#: secret and still not in the database. Changing either stops every exam PIN
#: from working, and the remedy is printing the slips again.
EXAM_PIN_KEY = os.environ.get("EXAM_PIN_KEY", "").strip() or hmac.new(
    SECRET_KEY.encode(), b"classnode.cbt.exam-pin-key", hashlib.sha256
).hexdigest()

#: **What payroll account numbers and IDs are encrypted with** (`payroll.sealed`). Its own
#: secret, made by `deploy/init-env.sh`. Until a server's `secrets.env` has it, a key derived
#: from `SECRET_KEY` is used, and what was written under that still opens once this is set.
#: Changing it, or losing it, makes every number already stored unreadable: `docs/payroll.md`.
PAYROLL_KEY = os.environ.get("PAYROLL_KEY", "").strip()

#: **The parent domain every host on the platform lives under** — the portal
#: and each school's `<slug>.<domain>` alike. One setting, and the three things
#: that must agree with it are derived from it rather than typed again: the
#: session cookie's domain, the allowed hosts, and the default From address.
#: Caddy reads the same variable for its certificate (`deploy/Caddyfile`), so a
#: deployment names its domain once, in `deploy/production.env`.
#:
#: Unset in development, where there is one host and none of the three needs it.
PLATFORM_DOMAIN = os.environ.get("PLATFORM_DOMAIN", "").strip().lower().lstrip(".") or None

#: **Where the portal answers**: sign-in, the staff door, the admin and the
#: invitation accept page. `app.` under the platform domain unless a deployment
#: says otherwise — a subdomain rather than the bare domain, so the bare domain
#: stays free for a public site and every host the platform serves is one label
#: under it, which is what one wildcard certificate covers. `setup_portal` makes
#: the `Domain` row from this, and `create_school` refuses a school whose
#: subdomain would collide with it.
PORTAL_HOST = os.environ.get("PORTAL_HOST", "").strip().lower() or (
    f"app.{PLATFORM_DOMAIN}" if PLATFORM_DOMAIN else None
)

#: **Where Classnode's own public site answers**: the homepage, and nothing
#: that signs anybody in. `www.` under the platform domain unless a deployment
#: says otherwise: the one address every page names as its own, in its canonical
#: link, its sitemap and its structured data. The bare domain and plain HTTP are
#: each sent here in one hop (`website.crawlers`, `deploy/caddy/Caddyfile`).
#: `www` is a name no school can take (`schools.onboarding.RESERVED`).
#:
#: It is not a `Domain` row and not a school: no tenant answers on it.
#: `schools.middleware.PlatformTenantMiddleware` sends it to `urls_site`, which
#: routes the site's own pages and nothing else, so the admin and the sign-in
#: doors stay on the portal alone. Unset in development without a
#: `PLATFORM_DOMAIN`, where there is no such host.
SITE_HOST = os.environ.get("SITE_HOST", "").strip().lower() or (
    f"www.{PLATFORM_DOMAIN}" if PLATFORM_DOMAIN else None
)
SITE_URLCONF = "urls_site"

#: **The one origin every absolute address of the public site is built from**:
#: canonical links, `og:url`, JSON-LD `url` and `@id`, the sitemap's `<loc>`s,
#: robots.txt's `Sitemap:` line, `/llms.txt`, and the target of the redirect from
#: the bare domain. `https://` plus `SITE_HOST`, so `https://www.` plus the domain
#: in production, unless a deployment names another. Never taken from a
#: request's Host header (`website.crawlers.site_url()` is the one reader).
CANONICAL_ORIGIN = (
    os.environ.get("CANONICAL_ORIGIN", "").strip().lower().rstrip("/")
    or (f"https://{SITE_HOST}" if SITE_HOST else None)
)

#: **Where Classnode is based** (the business location), said wherever the site,
#: `/llms.txt`, the FAQ and the footer say so. Not the market: Classnode serves
#: secondary schools across Nigeria. `website/contact.py` reads it.
SITE_LOCATION = os.environ.get("SITE_LOCATION", "Lagos, Nigeria").strip()
#: The registered office address, for the privacy notice and the terms only. A
#: separate setting from `SITE_LOCATION`, empty until the owner gives it; while
#: it is empty those pages keep their open TODO note instead.
SITE_REGISTERED_ADDRESS = os.environ.get("SITE_REGISTERED_ADDRESS", "").strip()

#: **Classnode's contact details: the one place they are written.** The support
#: phone line, the LinkedIn page and the Google Business Profile. The footer, the
#: About page, the FAQ, `/llms.txt` and the structured data all read them through
#: `website/contact.py`. The phone is Classnode's business line (0811 967 7219),
#: the same number on every listing (Trustpilot, Google). Each profile is a full
#: `https://` address; a deployment may set one to empty to leave it out.
SITE_PHONE = os.environ.get("SITE_PHONE", "+2348119677219").strip()
SITE_LINKEDIN_URL = os.environ.get("SITE_LINKEDIN_URL", "https://www.linkedin.com/company/classnode/").strip()
SITE_GOOGLE_BUSINESS_URL = os.environ.get("SITE_GOOGLE_BUSINESS_URL", "https://share.google/1MOPiuTETX2wehGWA").strip()
#: Classnode's YouTube channel (@Classnode), given to search engines as one of the
#: Organization's `sameAs` profiles (`website.schema`). Empty leaves it out.
SITE_YOUTUBE_URL = os.environ.get("SITE_YOUTUBE_URL", "https://www.youtube.com/@Classnode").strip()
#: Classnode's SaaSHub listing, the Organization's third `sameAs` profile. Empty by
#: default: no listing address has been given, so none is made up. Set it to the full
#: `https://www.saashub.com/...` address and every page's structured data names it.
SITE_SAASHUB_URL = os.environ.get("SITE_SAASHUB_URL", "").strip()

#: **The case study on the Ibadan and Oyo pages** (`website.local`): one school's
#: own words, shown only with that school's written permission. Off by default,
#: and off means the section is not drawn at all, with no heading and no empty
#: markup. Set `IBADAN_CASE_STUDY_ENABLED=1` and fill the slots below to show it;
#: it is still left out while the quote is empty. `photos` is a list of
#: (static path, alt text, width, height), each a WebP under `static/`.
IBADAN_CASE_STUDY = {
    "enabled": os.environ.get("IBADAN_CASE_STUDY_ENABLED", "0") == "1",
    "quote": os.environ.get("IBADAN_CASE_STUDY_QUOTE", "").strip(),
    "name": os.environ.get("IBADAN_CASE_STUDY_NAME", "").strip(),
    "role": os.environ.get("IBADAN_CASE_STUDY_ROLE", "").strip(),
    "school": os.environ.get("IBADAN_CASE_STUDY_SCHOOL", "").strip(),
    "photos": [],
}

#: **IndexNow** (Bing, Yandex and others learn of a changed page at once, instead
#: of on their next visit): the key file is served at `/<key>.txt` on the public
#: site (`website.indexnow`), and a published, changed or unpublished blog post
#: is sent to the endpoint after its transaction commits. The key is not a
#: secret (IndexNow asks that it be public); it only proves the site's owner
#: wrote the file. 8 to 128 letters, digits and dashes. Off unless
#: `INDEXNOW_ENABLED=1`, which `deploy/production.env` sets: development, the
#: demo and the test suite never call out.
INDEXNOW_KEY = os.environ.get("INDEXNOW_KEY", "").strip() or "df085cab2783b85c8e9070fc34d35249"
INDEXNOW_ENDPOINT = os.environ.get("INDEXNOW_ENDPOINT", "https://api.indexnow.org/indexnow").strip()
INDEXNOW_ENABLED = os.environ.get("INDEXNOW_ENABLED", "0") == "1"

#: How many demo requests one network address may leave in an hour. Counted from
#: the saved requests themselves (`website.views`), so it holds across worker
#: processes the way `accounts.throttling` explains a cache would not.
DEMO_REQUESTS_PER_HOUR = int(os.environ.get("DEMO_REQUESTS_PER_HOUR", 5))
#: Where every demo request is emailed, as well as to each platform staff login
#: with an address (`website.notify`): the `hello@` address the homepage gives a
#: school, on the platform's own domain unless set.
DEMO_REQUEST_INBOX = os.environ.get(
    "DEMO_REQUEST_INBOX", f"hello@{PLATFORM_DOMAIN}" if PLATFORM_DOMAIN else ""
)

#: How many CBT centre quote requests (`website.cbt_centre`, `/cbt-centre-setup/`) one
#: network address may leave in an hour, counted from the saved requests as the demo
#: requests are. They are emailed to the same inbox as demo requests.
QUOTE_REQUESTS_PER_HOUR = int(os.environ.get("QUOTE_REQUESTS_PER_HOUR", 5))
#: The WhatsApp number behind the "Chat on WhatsApp" button on `/cbt-centre-setup/`, with
#: the country code (digits, and a leading + is fine). Empty hides the button. The number
#: is only ever the button's link: no page prints it.
WHATSAPP_NUMBER = os.environ.get("WHATSAPP_NUMBER", "").strip()

#: Self sign-up (`docs/signup.md`). How many blank schools are kept migrated
#: and ready, so a confirmed sign-up is handed one at once (`signup.pool`).
SIGNUP_POOL_SIZE = int(os.environ.get("SIGNUP_POOL_SIZE", 3))
#: Where Classnode is told of each new school: the hello@ inbox, as with demo
#: requests.
SIGNUP_INBOX = os.environ.get("SIGNUP_INBOX", "").strip() or DEMO_REQUEST_INBOX
#: How long a sign-up's code works, in seconds, and how many wrong tries it takes.
SIGNUP_CODE_TTL = int(os.environ.get("SIGNUP_CODE_TTL", 30 * 60))
SIGNUP_CODE_MAX_WRONG = int(os.environ.get("SIGNUP_CODE_MAX_WRONG", 5))
#: How long before another code may be sent, and how many one sign-up may have.
SIGNUP_RESEND_AFTER = int(os.environ.get("SIGNUP_RESEND_AFTER", 60))
SIGNUP_MAX_CODES = int(os.environ.get("SIGNUP_MAX_CODES", 5))
#: How long the one-time link that carries a new administrator from the portal
#: onto their school's own address works (`signup.service.issue_handoff`). The
#: browser follows it at once; a new one is made each time it is needed.
SIGNUP_HANDOFF_TTL = int(os.environ.get("SIGNUP_HANDOFF_TTL", 120))
#: Days an unconfirmed sign-up is kept before its details are removed.
SIGNUP_KEEP_UNCONFIRMED_DAYS = int(os.environ.get("SIGNUP_KEEP_UNCONFIRMED_DAYS", 7))
#: The sign-up and join throttles (`accounts.throttling`): requests per hour.
SIGNUP_THROTTLE_WINDOW = int(os.environ.get("SIGNUP_THROTTLE_WINDOW", 3600))
SIGNUP_MAX_PER_ADDRESS = int(os.environ.get("SIGNUP_MAX_PER_ADDRESS", 5))
SIGNUP_MAX_PER_EMAIL = int(os.environ.get("SIGNUP_MAX_PER_EMAIL", 3))
JOIN_MAX_PER_ADDRESS = int(os.environ.get("JOIN_MAX_PER_ADDRESS", 10))
#: Cloudflare Turnstile on the sign-up and join pages (`signup.turnstile`).
#: Both blank (development, the test suite) turns the check off; production
#: sets both in its secrets, and `signup.checks` refuses a start with only one.
TURNSTILE_SITE_KEY = os.environ.get("TURNSTILE_SITE_KEY", "").strip()
TURNSTILE_SECRET_KEY = os.environ.get("TURNSTILE_SECRET_KEY", "").strip()
TURNSTILE_VERIFY_URL = os.environ.get(
    "TURNSTILE_VERIFY_URL", "https://challenges.cloudflare.com/turnstile/v0/siteverify"
).strip()

#: How many online applications one phone number, and one network address, may send to
#: one school in 24 hours (`admissions.services`). The address's is higher because the
#: mobile networks here put many families behind one address.
ADMISSIONS_MAX_PER_PHONE = int(os.environ.get("ADMISSIONS_MAX_PER_PHONE", "5"))
ADMISSIONS_MAX_PER_ADDRESS = int(os.environ.get("ADMISSIONS_MAX_PER_ADDRESS", "20"))
#: Whether `/signup/` takes sign-ups at all. On by default; `SIGNUP_OPEN=0`
#: closes the door without a deploy of code.
SIGNUP_OPEN = os.environ.get("SIGNUP_OPEN", "1") == "1"
#: The demo school a visitor may look around before signing up (Crestfield,
#: `docs/demo-school.md`), as a host, or blank for no link.
SIGNUP_DEMO_HOST = os.environ.get(
    "SIGNUP_DEMO_HOST", f"crestfield.{PLATFORM_DOMAIN}" if PLATFORM_DOMAIN else ""
).strip()

#: Whether the privacy notice and the terms draw their open TODO notes (the
#: boxes naming what the lawyer or the owner still has to settle). Off for the
#: public: a visitor sees the pages without them. On in development and the
#: demo (`DJANGO_DEBUG=1`), where the pages are read to finish them, and the
#: legal tests switch it on for themselves. `SHOW_LEGAL_TODOS=1` turns it on
#: anywhere else; `docs/handover.md` lists every note still open.
SHOW_LEGAL_TODOS = os.environ.get("SHOW_LEGAL_TODOS", "1" if DEBUG else "0") == "1"

#: **The price, in whole naira per term**: for each student in secondary, and for each
#: pupil in nursery and primary (the founder's figure, 24 December 2026). The first term
#: is free and there is no setup fee, whichever sections a school runs. The one place the
#: numbers are written: the homepage, the pricing page, the FAQ, the terms, `/llms.txt`,
#: every page's description and the structured data read them through `website/price.py`.
#: `docs/website.md`.
PRICE_PER_STUDENT_NAIRA = 1500
PRICE_PER_PUPIL_NAIRA = 400

#: **Development only: the whole demo through one host.** A Codespace forwards
#: one port, which is one hostname, so the portal and a school cannot both be
#: reached. With this on, the server trusts the forwarder's `X-Forwarded-Host`
#: and every link after sign-in is a path on that one host (a school's `Domain`
#: row), whose own doors sign its members in as every school's host does.
#: `schools.demo.single_host()` is the question every caller asks, and it asks
#: `DEBUG` too.
#:
#: **Impossible with `DEBUG` off, twice over.** Setting it there stops the
#: process starting, below, so a production environment that carries it by
#: accident fails loudly instead of trusting a header any client can send; and
#: `single_host()` re-checks `DEBUG` at each request.
DEMO_SINGLE_HOST = os.environ.get("DEMO_SINGLE_HOST", "0") == "1"

#: Trusted in the single-host demo only, where a Codespace forwards the
#: browser's name in `X-Forwarded-Host` and hands Django `Host: localhost:8000`.
#: Anywhere else that header is whatever the client chose to send.
USE_X_FORWARDED_HOST = DEMO_SINGLE_HOST
if DEMO_SINGLE_HOST and not DEBUG:
    raise ImproperlyConfigured(
        "DEMO_SINGLE_HOST=1 needs DJANGO_DEBUG=1. It trusts X-Forwarded-Host, "
        "which production must never do."
    )

# **The `Domain` table is the real allowlist**, which is why this could be `*`
# for as long as it was. `TenantMainMiddleware` resolves every request's host
# against `schools.Domain` and raises `Http404` for one it does not recognise,
# before any view runs — so an invented `Host` header is already refused, by
# data rather than by a list somebody has to remember to update.
#
# Kept overridable anyway, for defence in depth and for the paths that do not go
# through that middleware. `*` remains the default because narrowing it here
# without narrowing `Domain` buys nothing and would silently break a school the
# day it is added.
#
# Under a `PLATFORM_DOMAIN` the default narrows to it — a leading dot, which
# Django reads as the domain and every subdomain — because then there is a
# single parent every `Domain` row must sit under, and narrowing here costs no
# school anything.
ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get(
        "DJANGO_ALLOWED_HOSTS", f".{PLATFORM_DOMAIN}" if PLATFORM_DOMAIN else "*"
    ).split(",")
    if host.strip()
]

# ---------------------------------------------------------------------------
# Tenancy layout
#
# SHARED_APPS live in the `public` schema, once for the whole platform.
# TENANT_APPS are created per school schema.
#
# Identity and access control are deliberately SHARED, not per-tenant:
# a parent may have children at more than one school and must reach all of
# them from a single login, so `accounts.User` and `accounts.Membership`
# cannot be duplicated per schema. Academic and financial records — the data
# a school owns — belong in TENANT_APPS.
# ---------------------------------------------------------------------------
SHARED_APPS = [
    "django_tenants",
    "schools",
    "accounts",
    # Codes and the fake provider's outbox are the platform's, not a school's:
    # docs/messaging.md, and messaging/models.py.
    "messaging",
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.admin",
    # Classnode's own public site on `SITE_HOST`: the homepage and the demo
    # requests it collects. The platform's, not any school's.
    "website",
    # Classnode's own blog: posts, their pictures and its writers' sign-in
    # codes. The platform's too (`docs/blog.md`).
    "blog",
    # The free CBT practice on the public site (`docs/cbt-practice.md`): its
    # questions and its anonymous counts are the platform's and nobody's school's,
    # so they live here and never in a tenant schema.
    "practice",
    # Every upload's row: here for the blog's pictures, and in TENANT_APPS for
    # each school's own (`files.models` says why both, and how a lookup stays
    # in its own schema).
    "files",
    # Self sign-up and the teacher join link (`docs/signup.md`): on the portal,
    # before any school exists, and read across schools by the platform.
    "signup",
]

TENANT_APPS = [
    # Each school gets its own copy of these tables, in its own schema.
    # Attendance and report cards land here alongside these three.
    "django.contrib.contenttypes",
    "academics",
    # A school's own books. Separate from `academics` rather than a module
    # inside it because the two answer to different people and change on
    # different schedules — a bursar's ledger and a calendar of terms share only
    # the fact that both belong to one school.
    "fees",
    # What a teacher enters: subjects, assessments and marks. Separate from
    # both of the above on the same reasoning — a teacher's sheet and a
    # bursar's ledger have different readers and different release schedules,
    # and neither should have to migrate because the other changed.
    "gradebook",
    # Who was in the room. Separate from `academics` — which owns the roster a
    # register is taken against — for the reason the three below are separate
    # from each other: a register is written every morning by a form teacher and
    # is stale by lunchtime, while a calendar of terms changes three times a
    # year. Two tables with different relationships to time do not belong in one
    # app, and `docs/attendance.md` D9 is the long form.
    "attendance",
    # What a school tells families: docs/messaging.md, notices/models.py.
    "notices",
    # What a school *publishes*: the approval chain a term's results go
    # through, and the snapshot frozen when they are released. Separate from
    # `gradebook` for the reason `gradebook` is separate from `fees` — a
    # teacher's working sheet is edited daily by the person who owns it, while
    # a released result is read by parents years later and may not change at
    # all. Two tables with opposite relationships to time do not belong in one
    # app.
    "results",
    # Who teaches which subject to which class, and when. Separate from
    # `academics` because it reads `gradebook`'s subjects as well as the terms
    # and classes `academics` owns, and `academics` must not depend on the
    # gradebook; and separate from `gradebook` because a bell schedule is set
    # once a year by the office while marks are written daily by teachers.
    "timetable",
    "money",
    # The receipts that make a write queued on a phone land once however often
    # it is sent (`docs/offline.md` D3). Its own app because both `gradebook`
    # and `attendance` write through it, and neither should import the other.
    "sync",
    # The principal's home: no tables of its own, only a read over the ones
    # above. An app so its page template sits where every other page's does.
    "home",
    # Start here, the step pages and Help and next steps: no tables of its
    # own either. What is done is read from the tables above every time.
    "onboarding",
    # Computer-based tests (`docs/cbt.md`). Its own app because it reads the
    # terms and classes `academics` owns and, later, the gradebook's subjects,
    # and neither of those may depend on it. Phase 2 step 2 holds only exam
    # officers and the students' exam PINs.
    "cbt",
    # A school's own website: its draft, what it published and who did (`docs/school-sites.md`).
    "schoolsite",
    # What changed in the school's setup, by whom and when: one append-only
    # table in each school's schema (`audit.models`).
    "audit",
    # The school's uploads: crests, photos, signatures, website pictures,
    # documents and the hero loop. Rows here, bytes on disk (`files`).
    "files",
    # Student ID cards (`docs/id-cards.md`): the QR code's record and the print
    # log. Its own app because it reads the roll, the placements and the report
    # card's look without any of them depending on it.
    "idcards",
    # Online admissions (`docs/admissions.md`): the applicants, what was sent and who
    # moved each one on. Its own app because an applicant is not a student: it reads the
    # roll and the classes, and nothing that keeps the roll depends on it.
    "admissions",
    # Files staff share with staff or a class's parents, and who opened them
    # (`docs/file-share.md`). Its own app because it reads the roll, the
    # placements and who teaches what, and none of those may depend on it.
    "fileshare",
    # Notes, assignments and pupils' work (`docs/assignments.md`). Its own app because it
    # reads the roll, the placements, who teaches what, the exam PINs and the CA columns,
    # and none of those may depend on it.
    "homework",
    # Buses, routes, riders and the boarding check (`docs/transport.md`). Its own app
    # because it writes in the fee book, reads the register and the roll, and none of those
    # may depend on it.
    "transport",
    # Staff pay records and monthly payroll (`docs/payroll.md`). Its own app because pay is for
    # fewer people than anything else here: `money` knows a month's total and never a name.
    "payroll",
]

INSTALLED_APPS = SHARED_APPS + [app for app in TENANT_APPS if app not in SHARED_APPS]

TENANT_MODEL = "schools.School"
TENANT_DOMAIN_MODEL = "schools.Domain"

# Builds one migrated tenant schema per test database and lets `make_school()`
# clone it, instead of running `migrate_schemas` once per test method — which
# was about 90% of the suite's wall clock. It subclasses Django's own runner and
# changes nothing about discovery, selection or reporting; the only thing it
# adds is *when* that schema is built, which has to be after the test database
# exists and before Django clones it for the `--parallel` workers.
# `schools/tests/runner.py` says why that window is the only one that works.
TEST_RUNNER = "schools.tests.runner.TenantTemplateRunner"

MIDDLEWARE = [
    # Ahead of everything, including the security middleware's HTTPS redirect:
    # `/healthz/` is asked by the container's own healthcheck over plain HTTP
    # inside the compose network, and by the deploy script, neither of which
    # comes through the TLS proxy. It answers from one `SELECT 1` and returns
    # before any tenant is resolved — see `schools/health.py`.
    "schools.health.HealthCheckMiddleware",
    # Next, so it sees every response below it: `/robots.txt` on every host,
    # the bare domain sent to `www.` in one hop (ahead of the HTTPS redirect
    # for that reason, and ahead of the tenant lookup), and `X-Robots-Tag: noindex` on
    # everything that is not the public site. See `website/crawlers.py`.
    "website.crawlers.CrawlerMiddleware",
    # First of the real stack, as Django asks: it is the one that can end a
    # request before the rest of the stack has done any work. What it buys here is the header set
    # — nosniff, referrer policy, and HSTS once a deployment turns it on.
    "django.middleware.security.SecurityMiddleware",
    # Second, and **above the tenant middleware on purpose**. A stylesheet is
    # not a school's: it is the same bytes on thirty hostnames, and resolving a
    # tenant to serve one would mean a database query and a `search_path` set
    # per asset, on requests that touch no school's data at all. Placed here,
    # `/static/...` is answered and returned before `TenantMainMiddleware` is
    # ever asked which school this is — which also means a request for an asset
    # on a hostname that is not a school's cannot 404 as "no such tenant".
    "whitenoise.middleware.WhiteNoiseMiddleware",
    # django-tenants' own, plus one host it answers that is nobody's: the public
    # site on `SITE_HOST`. See `schools/middleware.py`.
    "schools.middleware.PlatformTenantMiddleware",
    # Django's, except that a page of a school's public website sends no
    # session cookie back (`schools/sessions.py`).
    "schools.sessions.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # A writer or an editor of the blog reaches the blog and nothing else:
    # refused on every school's host and on every portal page but /write/.
    # Ahead of the school check, so it answers whatever that one would.
    "blog.middleware.BlogAccountMiddleware",
    # Enforces that whoever is signed in actually belongs to the school whose
    # domain they are on. Must come after AuthenticationMiddleware.
    "accounts.middleware.SchoolAccessMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    # Last, so the header lands on whatever the stack finally produced. There is
    # nothing on this platform that belongs in somebody else's frame, and the
    # admin — a form that performs privileged writes on submit — is the exact
    # thing clickjacking is for.
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# ---------------------------------------------------------------------------
# Transport and header hardening
#
# Set here where the answer is the same everywhere, and deliberately left unset
# where it is a fact about a deployment's topology rather than about this
# application.
#
# `SECURE_HSTS_SECONDS` and `SECURE_SSL_REDIRECT` are the two left out. Both
# depend on where TLS is terminated and whether the load balancer already
# redirects; turning on the redirect in a process that is *behind* a terminator
# that does not set `X-Forwarded-Proto` produces an infinite redirect, and HSTS
# is close to irreversible for the length of its own max-age. `manage.py check
# --deploy` reports both as warnings, which is the right loudness for a decision
# somebody has to make with the infrastructure in front of them.
# ---------------------------------------------------------------------------
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

# ---------------------------------------------------------------------------
# Behind the TLS proxy
#
# The block above left the redirect and HSTS for "a decision somebody has to
# make with the infrastructure in front of them". This is that decision, for
# the one topology this platform deploys: Caddy terminates TLS for the portal
# and every school's host (`deploy/Caddyfile`) and speaks plain HTTP to
# gunicorn on the compose network. `deploy/production.env` turns it on.
#
# **`SECURE_PROXY_SSL_HEADER` is what makes the other two safe.** Without it
# Django sees every request as plain HTTP — because on its own socket it is —
# so the redirect below would send every HTTPS request back to HTTPS for ever,
# and CSRF's origin check would compare an `https://` Origin against an
# `http://` request and refuse every form and API write on the platform. It is
# only safe because Caddy *sets* `X-Forwarded-Proto` rather than passing along
# whatever the client sent; nothing else may ever be put in front of gunicorn
# without the same property.
#
# **HSTS starts at a day and includes subdomains.** Every school is a
# subdomain of one parent and is served by one wildcard certificate, so there is
# no subdomain that should ever be plain HTTP. A day is short on purpose for the
# first weeks: HSTS cannot be withdrawn faster than its own max-age, and a year
# is the number to move to once the certificate renewal has been seen to work.
# Not preloaded — see `SILENCED_SYSTEM_CHECKS`.
# ---------------------------------------------------------------------------
TLS_TERMINATED_BY_PROXY = os.environ.get("TLS_TERMINATED_BY_PROXY", "0") == "1"
if TLS_TERMINATED_BY_PROXY:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = int(os.environ.get("SECURE_HSTS_SECONDS", 60 * 60 * 24))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True

#: **Origins trusted beyond the request's own host, from the environment.**
#: `DJANGO_CSRF_TRUSTED_ORIGINS` is a comma-separated list of full origins
#: (`https://app.example.org`; Django's own check refuses one without a scheme).
#: Empty by default, and that is the design rather than an omission: the
#: platform never posts across hosts (`docs/sign-in-page.md`), so the
#: same-origin check alone is right and a deployment names an extra origin only
#: when it has a reason to.
CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]

#: A Codespace's forwarded port is HTTPS at its edge and plain HTTP to the
#: server, so a browser's `https://` Origin would fail CSRF's same-origin check
#: on every sign-in. Trusted only in the single-host demo, and only that
#: platform's own domain.
if DEMO_SINGLE_HOST:
    CSRF_TRUSTED_ORIGINS.append(
        "https://*."
        + os.environ.get("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN", "app.github.dev")
    )

#: `security.W021` is "HSTS preload is off". Preloading ships the domain inside
#: every browser and needs a year's max-age first; it cannot be taken back on
#: any timescale this project controls. Off deliberately, not by omission — and
#: silenced so that `check --deploy --fail-level WARNING` can gate CI on every
#: *other* warning.
#:
#: `messaging.W001` is "no phone message provider", and it is true: no real
#: provider exists yet (parent-access OPEN-5, `docs/messaging.md` M6), so a
#: production deploy cannot send a code to a phone. Silenced so CI can gate on
#: every other warning, and **to be removed in the same change that names a real
#: phone provider in `deploy/production.env`**.
SILENCED_SYSTEM_CHECKS = ["security.W021", "messaging.W001"]

AUTH_USER_MODEL = "accounts.User"

# Django ships no validators by default, which meant the one path in this
# codebase that sets a password on somebody's behalf — Invitation.accept() —
# would take a single character. What it writes is a *global* credential: it
# signs the person in at every school they hold a membership at, so it is worth
# a floor. Add the rest of Django's stock validators here if the policy grows.
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
]

# Staff, parents and students all sign in through the same door. They just
# reach for different identifiers, so accept any of username / email / phone.
AUTHENTICATION_BACKENDS = ["accounts.backends.IdentifierBackend"]

# ---------------------------------------------------------------------------
# Sessions
#
# Both settings below are Django defaults being overridden deliberately, so both
# say why. The case that decides them is a teacher marking a class of thirty:
# each cell saves as it loses focus, so a marking session is a long stretch of
# steady small writes rather than one form and one submit.
#
# **The window is idle time, not total time.** Django's default,
# `SESSION_SAVE_EVERY_REQUEST = False`, runs the clock from the moment of login
# and never extends it however hard the person is working. A teacher who signed
# in near the end of the window gets logged out mid-sheet, cursor still in a
# cell, having saved marks successfully seconds earlier. Sliding the expiry on
# every request is what makes "expired" mean "went away", which is the only
# meaning anybody expects.
#
# The cost is a session write per request, and with one request per blur that is
# thirty writes for one register rather than none. Accepted: the row is small and
# keyed by primary key, and the alternative is losing a teacher's work. If it
# ever shows up in the database's load, the fix is a cached session backend, not
# turning this back off.
#
# **Twelve hours, down from Django's two weeks.** A school day plus room either
# side, so a normal working day never trips it and a session left open on a
# shared staff-room computer is gone by the next morning. Two weeks of *idle*
# time on a machine several teachers use is a long time to leave a signed-in
# gradebook lying around; two weeks of idle time was never the intent, it was
# simply the default nobody had chosen.
#
# Not `SESSION_EXPIRE_AT_BROWSER_CLOSE`: half of marking is done in a browser
# that is never deliberately closed, and it would put the teacher back where this
# started — logged out at a moment they did not choose.
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_AGE = 60 * 60 * 12

# **A session belongs to the person, not to one school.** That is not a new
# decision here; it is the one this project already made and has been relying
# on. `accounts.Membership` is shared rather than per-tenant precisely so a
# parent with children at three schools has one login, and
# `SchoolAccessMiddleware` re-derives what they may do from the host on every
# request rather than from anything stored in the session. Writing the school
# into the session would put the same fact in two places, and make the copy in
# the session the stale one the moment a membership is suspended.
#
# What that costs is this setting. Sign-in happens on the portal host (see
# `/api/login/`), and a cookie with no Domain attribute is returned only to the
# exact host that set it — so without a domain spanning the portal and every
# school, a teacher would sign in successfully on the portal and arrive at their
# own school's host as a stranger. Set it to the parent of every host the
# platform answers on, with a leading dot: `.luffy.school`.
#
# Left unset it is not merely unconfigured, it is wrong in a way that only shows
# up on the second host, which is why `accounts/checks.py` refuses a production
# deploy without it rather than letting it be discovered by a teacher. Unset is
# still right for local single-host development, where it means "this host".
SESSION_COOKIE_DOMAIN = os.environ.get("SESSION_COOKIE_DOMAIN") or (
    f".{PLATFORM_DOMAIN}" if PLATFORM_DOMAIN else None
)

# The CSRF cookie has to travel exactly as far as the session it protects.
CSRF_COOKIE_DOMAIN = SESSION_COOKIE_DOMAIN

# The page a failed CSRF check shows: Classnode's own, with a way back, not Django's
# bare one (`accounts.views.csrf_failed`).
CSRF_FAILURE_VIEW = "accounts.views.csrf_failed"

# A session cookie is a credential from the moment `/api/login/` can mint one,
# so it should never cross a plain-HTTP hop. Tied to DEBUG rather than given its
# own switch: a deployment with DEBUG on has a larger problem than this setting.
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG

# **A school's own door makes a session for that school's host alone.** Signing
# in on `<school>.<domain>/staff-sign-in/` (or the parent door beside it) puts
# the session in this cookie, which carries no `Domain` attribute, so a browser
# returns it to that host and no other: not another school's, not the portal.
# The session is bound to the school as well, and `schools.session_store`
# refuses it on any other host whatever cookie it arrives in. The portal's
# session above is untouched by either and still spans every host.
#
# `__Host-` wherever the cookie is `Secure`: the browser then refuses the name
# from any response that gives it a `Domain`, so a sibling host cannot set one
# for this school. Plain in development over HTTP, where a browser would refuse
# a `__Host-` cookie that is not `Secure`.
SESSION_ENGINE = "schools.session_store"
SCHOOL_SESSION_COOKIE_NAME = ("__Host-" if SESSION_COOKIE_SECURE else "") + "school_session"

# ---------------------------------------------------------------------------
# Sign-in throttling
#
# The reasoning — counted rather than locked, failures rather than attempts,
# Postgres rather than the cache — is in `accounts/throttling.py`. These are the
# numbers, which are the part worth arguing about separately.
#
# Ten failures per identifier per quarter-hour: generous for somebody who has
# genuinely forgotten which of their two passwords this is, and against a
# ten-character minimum it leaves an attacker roughly a thousand guesses a day
# against a space where that is nothing.
#
# Fifty per address, because a staff room is one NAT address and a limit that a
# school trips by arriving in the morning would be turned off within a week.
# Only failures count, so ordinary arrivals never approach it.
# ---------------------------------------------------------------------------
SIGN_IN_THROTTLE_WINDOW = int(os.environ.get("SIGN_IN_THROTTLE_WINDOW", 15 * 60))
SIGN_IN_MAX_FAILURES_PER_IDENTIFIER = int(
    os.environ.get("SIGN_IN_MAX_FAILURES_PER_IDENTIFIER", 10)
)
SIGN_IN_MAX_FAILURES_PER_ADDRESS = int(
    os.environ.get("SIGN_IN_MAX_FAILURES_PER_ADDRESS", 50)
)

# Ten wrong codes per handset per quarter-hour. The same number as the
# identifier limit above and not for the same reason, which is worth saying so
# that changing one does not read as a reason to change the other.
#
# What bounds guessing *one* code is `MAX_VERIFICATION_ATTEMPTS` — five against
# a million, inside a fifteen-minute expiry. This bounds the *sequence*: a
# caller who burns a code, asks for another and keeps going. Ten leaves a
# guardian who mistypes twice, asks for a fresh code and mistypes again well
# inside it, and leaves an attacker two dead codes rather than an afternoon.
#
# It is a separate scope from the identifier on purpose — see
# `accounts.models.SignInScope.CHANNEL`. Sharing the bucket would let a number
# read off an enrolment form close a teacher's password door.
SIGN_IN_MAX_FAILURES_PER_CHANNEL = int(
    os.environ.get("SIGN_IN_MAX_FAILURES_PER_CHANNEL", 10)
)

# The result checker's wrong answers (`results.checker`, docs/messaging.md D11),
# in the same quarter-hour window and in buckets of their own.
#
# Ten per admission number, for the identifier's reason: a family that mistypes
# a twelve-digit PIN a few times is nowhere near it, and against 10^12 PINs it
# leaves a guesser about a thousand tries a day at one child. The PIN cannot be
# capped per PIN instead, because it is meant to be used all session.
#
# Fifty per address, because a cybercafe or a school's computer room is one
# address with many families behind it, and only failures count.
CHECKER_MAX_FAILURES_PER_ADMISSION_NUMBER = int(
    os.environ.get("CHECKER_MAX_FAILURES_PER_ADMISSION_NUMBER", 10)
)
CHECKER_MAX_FAILURES_PER_ADDRESS = int(
    os.environ.get("CHECKER_MAX_FAILURES_PER_ADDRESS", 50)
)

# The exam door's wrong answers (`cbt.door`, docs/cbt.md "Student sign-in"): a test
# code, an admission number and an eight-digit PIN, in the same window.
#
# Ten per admission number, the checker's reason: a student who mistypes their PIN a
# few times is nowhere near it, and a guesser at one number gets ten tries a quarter
# hour against 10^8 PINs, behind a code that lives for one sitting.
#
# A hundred per address, not fifty, because a whole computer room signs in at once
# through one address, forty children each allowed a slip of the finger or two.
SIT_MAX_FAILURES_PER_ADMISSION_NUMBER = int(
    os.environ.get("SIT_MAX_FAILURES_PER_ADMISSION_NUMBER", 10)
)
SIT_MAX_FAILURES_PER_ADDRESS = int(
    os.environ.get("SIT_MAX_FAILURES_PER_ADDRESS", 100)
)

# The CBT live view's refreshes (`cbt.live`, docs/cbt.md "Live invigilation"): every
# request counted, per signed-in account, over a minute. The page asks every fifteen
# seconds, four a minute, so twenty is five screens open under one account at once; a
# sixth is told to wait and tries again when told, rather than the lab's computers
# between them asking the school for the room every few seconds.
CBT_LIVE_WINDOW = int(os.environ.get("CBT_LIVE_WINDOW", 60))
CBT_LIVE_MAX_PER_ACCOUNT = int(os.environ.get("CBT_LIVE_MAX_PER_ACCOUNT", 20))

# "Forgot password" (`accounts.password_reset`, docs/sign-in-page.md "Forgot
# password"). These count **requests**, not wrong answers, over an hour: each
# request that reaches an account is an email to somebody who may not have asked
# for it, and a link that is a password for the half hour it lives.
#
# Half an hour for the link. Long enough to find the email on a slow phone,
# short for something that sits in an inbox.
#
# Five an hour per account: somebody whose first email is slow asks again once
# or twice, and five is past anything honest. Twenty an hour per address, not
# five, for the reason only failures are counted at the sign-in door: a staff
# room is one address with forty teachers behind it, and the page says the same
# sentence to a throttled request as to any other, so the sixth teacher to ask
# on the first morning of term would be told a link was on its way and never get
# one. Twenty still stops one machine working through a list of addresses.
PASSWORD_RESET_TTL = int(os.environ.get("PASSWORD_RESET_TTL", 30 * 60))
PASSWORD_RESET_THROTTLE_WINDOW = int(os.environ.get("PASSWORD_RESET_THROTTLE_WINDOW", 60 * 60))
PASSWORD_RESET_MAX_PER_ACCOUNT = int(os.environ.get("PASSWORD_RESET_MAX_PER_ACCOUNT", 5))
PASSWORD_RESET_MAX_PER_ADDRESS = int(os.environ.get("PASSWORD_RESET_MAX_PER_ADDRESS", 20))

# ---------------------------------------------------------------------------
# How many guardian verification codes may be SENT, and this counts successes
# rather than failures — which is the opposite of the sign-in throttle above
# and is why it is a separate set of numbers.
#
# A code is a metered SMS to a real handset (docs/parent-access.md, OPEN-4 and
# OPEN-5), so an unbounded send path is two problems at once: a bill, and a way
# to make a stranger's phone buzz all afternoon from a school's account. It also
# multiplies guesses — every resend is another MAX_VERIFICATION_ATTEMPTS.
#
# Five per channel per hour. A guardian who did not receive the first one asks
# again, maybe twice if the network is slow; five is past anything honest and
# holds total guessing to 25 tries an hour against a million codes.
#
# Two hundred per school per hour. D10 admits guardians one at a time, typed by
# a human, so a school cannot approach this by working normally even on a heavy
# intake day — but a runaway loop or a stolen admin session reaches it in
# seconds, which is the whole point of having it.
# ---------------------------------------------------------------------------
VERIFICATION_SEND_WINDOW = int(os.environ.get("VERIFICATION_SEND_WINDOW", 60 * 60))
MAX_VERIFICATION_SENDS_PER_CHANNEL = int(
    os.environ.get("MAX_VERIFICATION_SENDS_PER_CHANNEL", 5)
)
MAX_VERIFICATION_SENDS_PER_SCHOOL = int(
    os.environ.get("MAX_VERIFICATION_SENDS_PER_SCHOOL", 200)
)

# ---------------------------------------------------------------------------
# How long a phone channel may go unused before the guardian link is suspended,
# and how long a session opened by a one-time code lasts. The two are read
# together on purpose — see `accounts.checks`, which refuses a deployment where
# the session outlives the window.
#
# 180 days, phone only (docs/parent-access.md, D9). Nigerian operators churn a
# number after a total of 360 days of inactivity and reassign it, so finishing
# at 180 puts a school-mediated step in front of a reassignment while the number
# is still not even eligible for it. It never touches an active guardian: three
# terms a year means a natural sign-in roughly every four months, and the
# longest natural gap — the long vacation — is about two. Email is not churned
# and is not subject to it.
#
# Thirty days for the session, sliding (SESSION_SAVE_EVERY_REQUEST). OPEN-4 asks
# how long is acceptable "on a device that may be shared or lost" and no school
# has answered; this is reasoning, not a school, and OPEN-4 records which. A
# guardian opens this a handful of times a term, so thirty days means checking
# in monthly never costs a second metered send, while a lost handset is exposed
# for at most a month.
#
# **The other half of that trade is what makes thirty days the number it is, and
# it is enforced rather than asserted.** What a code-opened session reaches is a
# parent-scoped read of that guardian's own children and nothing else:
# `SchoolAccessMiddleware` sets `parent_scoped_credential` on a session carrying
# `guardian_signin.OPENED_BY_CODE`, and `User.roles_at()` — the one call every
# guard on the platform makes — narrows to PARENT when it is set. A guardian who
# is also a bursar is an ordinary person rather than a corner case
# (`results.tests.test_withholding.TheClaimIsNotABool` is about exactly her); on
# this session she reads her own child's card as a parent rather than as staff
# the fee gate spares, and cannot hold a card back. She gets her staff powers
# again by signing in with her password.
#
# So raising this number lengthens a parent-scoped exposure. It does not lengthen
# a staff one, and that is the only reason thirty days is tolerable at all — the
# comment here said so for one commit before the code did, and said that it was
# saying it.
# ---------------------------------------------------------------------------
GUARDIAN_DORMANCY_DAYS = int(os.environ.get("GUARDIAN_DORMANCY_DAYS", 180))
GUARDIAN_SESSION_AGE = int(os.environ.get("GUARDIAN_SESSION_AGE", 30 * 24 * 60 * 60))

# How many entries at the right-hand end of `X-Forwarded-For` this deployment's
# own proxies wrote. Zero — believe nothing, use REMOTE_ADDR — is the only safe
# default: every hop trusted beyond the ones we actually run is one the caller
# gets to forge, and forging it is exactly how the per-address limit is escaped.
# See `accounts.throttling.client_address()`.
TRUSTED_PROXY_COUNT = int(os.environ.get("TRUSTED_PROXY_COUNT", 0))

# Parsing default only, not a restriction: a number typed with no country
# code is read as Nigerian, but any other country's numbers are still valid.
# See accounts/identifiers.py.
PHONE_DEFAULT_REGION = os.environ.get("PHONE_DEFAULT_REGION", "NG")

# Two urlconfs, chosen by schema rather than by anything a view has to check.
# `urls` is what a school's host serves; `urls_public` replaces it on the public
# schema — the portal — and is the only one carrying the admin. See both files.
ROOT_URLCONF = "urls"
PUBLIC_SCHEMA_URLCONF = "urls_public"

# ---------------------------------------------------------------------------
# Invitations
#
# The channel is a dotted path rather than a hard-coded class so that adding
# WhatsApp for parents later is a settings change and a new class beside
# EmailChannel, not an edit to the Invitation model. See schools/delivery.py.
# ---------------------------------------------------------------------------
INVITATION_CHANNEL = os.environ.get(
    "INVITATION_CHANNEL", "schools.delivery.EmailChannel"
)

# ---------------------------------------------------------------------------
# Messaging: how a code, a notice or a reminder reaches a family.
#
# One provider per contact channel type, as a dotted path (docs/messaging.md
# D1). Whether a phone message goes by SMS or WhatsApp is the phone provider's
# business, so choosing (parent-access OPEN-5) is a new class and this line.
#
# **Development gets the fake, and nothing else does.** With DEBUG off and no
# provider named, a channel type has none: a send is refused with a sentence,
# never dropped. `messaging.E001` refuses a deploy that names the fake with DEBUG
# off, because the fake stores codes in the clear (D2). The test suite runs with
# DEBUG off, as CI does, and switches the fake on per test.
# ---------------------------------------------------------------------------
#: A school's messages go between these hours, Lagos time; asked for outside
#: them, they are held and sent at the opening hour (docs/messaging.md D7, as
#: decided in review). Codes are not bound by this.
NOTICE_HOURS = (7, 20)

#: Segments a school may ask for in one Lagos day, sent or held. A batch that
#: would cross it is refused whole, before anything is sent. A cost bound until
#: docs/messaging.md OPEN-M3 says who pays; an environment variable, so a school's
#: answer costs a deploy and not a migration.
NOTICE_DAILY_SEGMENTS = int(os.environ.get("NOTICE_DAILY_SEGMENTS", 3000))

#: At most one fee reminder per child in this many days (docs/messaging.md D10),
#: folded over the reminder rows. One the ledger moved under, which went nowhere,
#: does not count.
NOTICE_REMINDER_INTERVAL_DAYS = int(os.environ.get("NOTICE_REMINDER_INTERVAL_DAYS", 7))

_FAKE_PROVIDER = "messaging.fake.FakeProvider"
MESSAGING_PROVIDERS = {
    "email": os.environ.get("MESSAGING_EMAIL_PROVIDER", "").strip()
    or (_FAKE_PROVIDER if DEBUG else ""),
    "phone": os.environ.get("MESSAGING_PHONE_PROVIDER", "").strip()
    or (_FAKE_PROVIDER if DEBUG else ""),
}

#: The Termii SMS provider (`messaging.termii.TermiiProvider`, D2/M11), for a
#: deploy that selects it with `MESSAGING_PHONE_PROVIDER`. Never read unless it
#: does; the key is a secret and belongs in `secrets.env` with the SMTP ones.
TERMII_API_KEY = os.environ.get("TERMII_API_KEY", "")
TERMII_SENDER_ID = os.environ.get("TERMII_SENDER_ID", "")
TERMII_BASE_URL = os.environ.get("TERMII_BASE_URL", "https://api.ng.termii.com")
TERMII_TIMEOUT = int(os.environ.get("TERMII_TIMEOUT", "10"))

#: Paystack, **test mode only** (`fees/paystack.py`). The secret key is a
#: secret and belongs in `secrets.env`; nothing reads it until a school connects
#: a bank. A `sk_live_` key is refused by the client, not merely discouraged.
#: Paystack signs every webhook with this same secret key. There is no separate
#: webhook secret: `fees.webhook` verifies the signature with this key, so there
#: is no second setting that could drift out of step with it.
PAYSTACK_SECRET_KEY = os.environ.get("PAYSTACK_SECRET_KEY", "")
PAYSTACK_BASE_URL = os.environ.get("PAYSTACK_BASE_URL", "https://api.paystack.co")
PAYSTACK_TIMEOUT = int(os.environ.get("PAYSTACK_TIMEOUT", "15"))
#: The bank a dedicated account is asked for at (Paystack's slug). `wema-bank` is
#: Paystack's live default; its test mode uses `test-bank` (unverified: set it
#: for a test deploy). Never read until a child's account is made.
PAYSTACK_DVA_BANK = os.environ.get("PAYSTACK_DVA_BANK", "wema-bank")
#: A Paystack customer needs an email; a child rarely has one, so this domain is
#: given to a made-up one (`<school>-<child id>@<domain>`), which Paystack never
#: writes to for us. Set it to a domain the operator controls.
PAYSTACK_CUSTOMER_EMAIL_DOMAIN = os.environ.get("PAYSTACK_CUSTOMER_EMAIL_DOMAIN", "classnode.example")

#: Where the accept page lives, as a template containing `{token}`.
#:
#: This used to be built with `request.build_absolute_uri()` at the two API call
#: sites, which made the origin of a live credential a property of *whichever
#: host the issuing admin happened to be signed in on*. `TenantMainMiddleware`
#: resolves the portal host and a school's own host differently, so the same
#: flow emitted `http://testserver/invitations/...` or
#: `http://stmarys.luffy.school/invitations/...` depending on where the admin was
#: standing — for a page that is meant to live on a frontend which may be on
#: neither of them, and which no urlconf in this project serves.
#:
#: There is deliberately **no default** where nothing names the platform. Every
#: candidate default is wrong somewhere: a hard-coded origin is wrong for every
#: deploy that is not ours, and falling back to the request host is the bug this
#: setting exists to remove. So an unset value is a misconfiguration and is
#: refused — see `invitations.configured_accept_url()`, which raises *before* the
#: transaction commits, so a deploy that never sets this creates no orphaned
#: placeholder accounts while failing.
#:
#: **Where a deployment does name its portal, the page is there** — the accept
#: page lives on the portal (`urls_public.py`, `/invitations/<token>/`), so its
#: address follows from `PORTAL_HOST` and is neither of the two wrong defaults:
#: not a guessed origin, and not the host an admin happened to be standing on.
#: Derived rather than written into `production.env`, so the domain is still
#: named once. HTTPS, because a portal is only ever served behind the TLS proxy.
#:
#: **`{host}` is the invited school's own address** (its primary `Domain`), the
#: portal's where it has none: the page is routed on every school's host as
#: well, and opening the invitation where the school's own door is means its
#: last step, "Sign in", is that school's (`docs/sign-in-page.md`).
INVITATION_ACCEPT_URL = os.environ.get("INVITATION_ACCEPT_URL") or (
    "https://{host}/invitations/{token}/" if PORTAL_HOST else None
)

#: Not the console backend, which is what this used to default to. An invite
#: link is a live credential, and the console backend writes the whole message
#: — accept URL, token and all — to stdout, which in a container is the
#: application log, readable by anyone who can read logs. It failed open in the
#: other direction too: nothing was delivered and nothing raised, so a
#: production deploy that never set this looked exactly like a working one.
#:
#: SMTP is Django's own default and fails closed on both counts: no silent
#: non-delivery, and no credential in the logs. Local development opts into the
#: console backend explicitly — see docker-compose.yml. (Django's test runner
#: substitutes the locmem backend regardless of what is set here.)
DEFAULT_EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"

EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND", DEFAULT_EMAIL_BACKEND)
DEFAULT_FROM_EMAIL = os.environ.get(
    "DEFAULT_FROM_EMAIL",
    f"no-reply@{PLATFORM_DOMAIN}" if PLATFORM_DOMAIN else "no-reply@localhost",
)

#: Where that SMTP backend connects. Django's own defaults are `localhost:25`
#: with no credentials, which is not a mail server anywhere this runs — so the
#: deploy that sets `EMAIL_BACKEND` nowhere (the intended path, since SMTP is the
#: default above) got `ConnectionRefusedError` on every single invitation.
#:
#: Which host and which credentials is a deployment decision and stays one:
#: these are read from the environment and have no in-repo values. What is *not*
#: left to the deploy is what happens when they are missing — `EmailChannel`
#: refuses to accept an invitation it has nowhere to send, before the
#: transaction commits, rather than raising from inside an `on_commit` callback
#: where nothing can be undone. See `delivery.EmailChannel.check_configured()`.
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "1") == "1"
EMAIL_USE_SSL = os.environ.get("EMAIL_USE_SSL", "0") == "1"
#: Bounded on purpose. `send()` runs in the request/response cycle via
#: `on_commit`, so an unreachable mail host with no timeout holds the worker for
#: as long as the OS lets the connection hang.
EMAIL_TIMEOUT = int(os.environ.get("EMAIL_TIMEOUT", "10"))

DATABASES = {
    "default": {
        "ENGINE": "django_tenants.postgresql_backend",
        "NAME": os.environ.get("POSTGRES_DB", "luffy_db"),
        "USER": os.environ.get("POSTGRES_USER", "luffy_admin"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", "changeme"),
        "HOST": os.environ.get("POSTGRES_HOST", "db"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
        # **A connection per request, never pooled — issue #115.** Tenant
        # isolation is Postgres `search_path`, which is per-connection state
        # set per request by `TenantMainMiddleware`. With a connection per
        # request, connection identity and tenant identity coincide by
        # construction, and that is the only topology the test suite proves.
        # No pooler in front of Postgres, and **never one in transaction
        # mode**: it would hand one school's `search_path` to another school's
        # queries, silently. `docs/tenancy.md` holds the rule and
        # `tests/test_deployment.py` pins this value, so changing it means
        # breaking a test that cites #115.
        "CONN_MAX_AGE": 0,
    }
}

DATABASE_ROUTERS = ["django_tenants.routers.TenantSyncRouter"]

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        # The one project-level template: the design's `<head>` lines, which
        # every page includes and no single app owns (`templates/design/`).
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
            # `{% load shell %}`: the app shell's two tags, built from the
            # signed-in login's roles. Project-level (`menu.py`), like
            # `pages.py`, because it is every staff page's and no one app's.
            "libraries": {"shell": "menu", "typography": "typography"},
        },
    }
]

# ---------------------------------------------------------------------------
# Logging
#
# Every line says which school it is about. On a platform whose entire shape is
# one schema per customer, "IntegrityError on membership save" is the same line
# from St Mary's and from Grace Academy, and the log could not tell them apart —
# so the first question anybody asks of an incident was the one question it
# could not answer.
#
# `SchoolContextFilter` reads the *connection*, not the request, so this is
# still right in a management command, a migration and an `on_commit` callback,
# where there is no request to read. It is attached to every handler rather than
# to the loggers, because a filter on a logger does not apply to records that
# propagate up from its children — and the lines worth labelling most are
# Django's own (`django.request`) and third-party ones, which nobody can go and
# edit a call site for.
#
# See schools/logging.py.
# ---------------------------------------------------------------------------
LOGGING = {
    "version": 1,
    # Emphatically not True. Django configures `django` and `django.server`
    # before this runs, and disabling existing loggers silences them for the
    # life of the process — including the request logger this section exists to
    # label.
    "disable_existing_loggers": False,
    "filters": {
        "school": {"()": "schools.logging.SchoolContextFilter"},
        "require_debug_false": {"()": "django.utils.log.RequireDebugFalse"},
    },
    "formatters": {
        "school_aware": {
            "format": "{levelname} {asctime} [{school}] {name} {message}",
            "style": "{",
        }
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "filters": ["school"],
            "formatter": "school_aware",
        },
        # The error report. Subclassed so the school reaches the *subject*,
        # which is the part visible in a mailbox list of forty of them.
        "mail_admins": {
            "class": "schools.logging.SchoolAdminEmailHandler",
            "level": "ERROR",
            "filters": ["require_debug_false", "school"],
            "include_html": True,
        },
    },
    "root": {
        "handlers": ["console"],
        "level": os.environ.get("LOG_LEVEL", "INFO"),
    },
    "loggers": {
        "django.request": {
            "handlers": ["console", "mail_admins"],
            "level": "ERROR",
            # False: the root handler would otherwise print every 500 twice.
            "propagate": False,
        }
    },
}

# ---------------------------------------------------------------------------
# Error reports
#
# Sentry, EU region, personal data off (decided 2026-09-23). Off entirely unless
# SENTRY_DSN is set — development, CI and a deployment that has not signed up
# report nothing anywhere. What each option withholds, and what the two hooks
# scrub that options cannot, is in `schools/errors.py`.
#
# The hooks are imported lazily: `schools.errors` reaches `schools.logging`,
# which reaches the database connection, and neither belongs in the import of
# the settings module itself.
# ---------------------------------------------------------------------------
SENTRY_DSN = os.environ.get("SENTRY_DSN") or None
if SENTRY_DSN:
    import sentry_sdk
    from sentry_sdk.integrations.celery import CeleryIntegration
    from sentry_sdk.integrations.django import DjangoIntegration

    def _errors():
        from schools import errors

        return errors

    sentry_sdk.init(
        dsn=SENTRY_DSN,
        integrations=[DjangoIntegration(), CeleryIntegration()],
        send_default_pii=False,
        include_local_variables=False,
        max_request_body_size="never",
        traces_sample_rate=0.0,
        environment=os.environ.get("SENTRY_ENVIRONMENT", "production"),
        release=os.environ.get("CLASSNODE_RELEASE") or None,
        before_send=lambda event, hint: _errors().before_send(event, hint),
        before_breadcrumb=lambda crumb, hint: _errors().before_breadcrumb(crumb, hint),
    )

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LANGUAGE_CODE = "en-us"
TIME_ZONE = os.environ.get("TIME_ZONE", "Africa/Lagos")
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"

# ---------------------------------------------------------------------------
# Static files
#
# One server process serves the assets, through WhiteNoise, because this
# platform has no CDN and no separate web server in front of Django. The
# alternative is `runserver`'s static handler, which exists for development and
# says so.
#
# `STATIC_ROOT` is where `collectstatic` gathers them and the only directory
# WhiteNoise reads in production. It is deliberately outside the app tree, so a
# stale collected copy can never be mistaken for a source file.
STATIC_ROOT = BASE_DIR / "staticfiles"

# **One project-level tree, and this reverses what this comment said a change
# ago.** The report card page's assets started per-app, under
# `results/static/results/card/`, on the argument that an asset belongs to the
# app whose page loads it the way its template does. Two pages broke that:
#
# 1. The sign-in page and the card page share `esc()`. Two copies of an HTML
#    escaper is two places to fix an XSS and one of them will be missed, which
#    is the drift this codebase spends its review effort removing.
# 2. Per-app static makes the URL space and the disk layout diverge — the
#    finders merge `results/static/` and `accounts/static/` into one `/static/`
#    — so a relative `import` that is correct in a browser resolves to nothing
#    on disk. That breaks `node --test`, which has no finders and reads files.
#    The page's premise is ES modules with no build step, and that premise only
#    holds while one relative path means the same thing in both places.
#
# So `static/` mirrors what is served: `static/web/` for what every page shares,
# `static/card/`, `static/signin/`, `static/index/` for each page's own.
# `STATICFILES_DIRS` is what makes that tree visible to the finders.
STATICFILES_DIRS = [BASE_DIR / "static"]

# The few files a browser or a search engine asks for by a fixed name at the
# root of a host, whatever the page says: `/favicon.ico`, `/favicon.svg`,
# `/apple-touch-icon.png` and the two icons Classnode's manifest names
# (`scripts/favicons.py` draws them). `/site.webmanifest` is the exception: it is
# a view, in each host's own name (`schools/pwa.py`, `docs/pwa.md`). WhiteNoise serves them as they are, at
# that one address, on every host, and before any tenant is resolved, so the
# public site, the portal and every school answer each with a 200 and the
# file, never a redirect and never a 404. Not hashed, so their addresses stay
# put; a week's cache (`website/caching.py`).
WHITENOISE_ROOT = BASE_DIR / "webroot"
WHITENOISE_MIMETYPES = {".webmanifest": "application/manifest+json"}
#: ...and a week's cache for just those icons, not a minute: a phone asked for
#: them again on every page otherwise (`website/caching.py`). Hashed static files
#: keep WhiteNoise's year and `immutable`, and no other file changes.
WHITENOISE_ADD_HEADERS_FUNCTION = add_root_file_headers
#
# ## The hashed manifest, and why it is off in development
#
# `CompressedManifestStaticFilesStorage` renames every file to include a hash of
# its contents — `card.7f3c1e.js` — and rewrites `{% static %}` to match. That
# is what makes a far-future cache header safe: a changed file is a changed
# name, so no browser can hold yesterday's script against today's payload. It
# also pre-compresses, so the bytes on the wire are gzip/brotli without asking
# the CPU per request.
#
# It refuses to serve any file that is not in the manifest, and the manifest is
# written by `collectstatic` — which a test run and a `runserver` have not run.
# Under that storage `{% static %}` raises `ValueError: Missing staticfiles
# manifest entry` in development and in the test suite, and the failure looks
# like a broken template rather than an uncollected asset. So the manifest is
# conditioned on `DEBUG`: hashed and compressed where it is deployed, plain
# where nothing has collected anything.
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": (
            "django.contrib.staticfiles.storage.StaticFilesStorage"
            if DEBUG
            else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        )
    },
}

# ---------------------------------------------------------------------------
# Caches
#
# `default` is Django's own, in each process, as it always was (`home.facts`
# keeps the dashboard's figures in it). `sites` holds rendered pages of schools'
# public websites (`schoolsite.views`): in Redis where a deploy names it, so
# every web process shares one copy, and in the process otherwise, which is what
# development and the test suite use. Keys name the school's schema and its
# published revision, so a new publish is a new key and nothing is invalidated.
# ---------------------------------------------------------------------------
SITE_CACHE_URL = os.environ.get("SITE_CACHE_URL", "").strip()
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    "sites": (
        {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": SITE_CACHE_URL}
        if SITE_CACHE_URL
        else {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "sites"}
    ),
}

# ---------------------------------------------------------------------------
# Background work
#
# The reasoning — why a worker needs to be told which school it is working for,
# and what happens when it is not — is in `schools/tasks.py` and
# `docs/background.md`. These are the settings, which are the part a deployment
# changes.
#
# Everything Celery reads is namespaced `CELERY_` and comes from here rather
# than from a config file of its own, so a worker and a web process cannot
# disagree about the platform they are part of. See `celery_app.py`.
# ---------------------------------------------------------------------------

#: The broker. Defaults to the compose service name for the same reason
#: `POSTGRES_HOST` defaults to `db`: inside docker-compose that is the address,
#: and anywhere else this has to be set anyway.
CELERY_BROKER_URL = os.environ.get("CELERY_BROKER_URL", "redis://redis:6379/0")

#: **Deliberately off.** A result backend is where `AsyncResult.get()` reads a
#: return value from, and nothing on this platform asks a task what it returned:
#: the PDF job's answer is a file plus a row recording it, which is in Postgres
#: where a parent's next request can find it. A backend would put the same
#: answer in a second place, in a key that expires, and make a task's success
#: something the broker remembers rather than something the database does.
#:
#: Turning it on is a deployment's call — `flower` and any other tool that
#: watches task states needs one — and **the switch is the environment variable
#: rather than this line.** Celery reads `CELERY_RESULT_BACKEND` from the
#: environment itself and that value outranks anything configured here, so this
#: assignment cannot override a set variable and evaluates to `None` when the
#: variable is unset, which is already the default. It is kept because it is
#: where a reader looks for the decision, not because it is the mechanism.
CELERY_RESULT_BACKEND = os.environ.get("CELERY_RESULT_BACKEND") or None

#: JSON only, in both directions. Celery 5 already defaults to this, and it is
#: pinned anyway because the failure it prevents is not a bug — it is remote
#: code execution: `pickle` in `accept_content` means anybody who can write to
#: the broker can hand the worker an object that runs on unpickling, and the
#: worker runs as the process that can reach every school's schema.
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]

CELERY_TIMEZONE = TIME_ZONE
CELERY_ENABLE_UTC = True

#: Acknowledge a job when it is *finished*, not when it is picked up, so a
#: worker killed mid-render — a deploy, an OOM kill — leaves the job on the
#: queue for another worker instead of silently dropping it. The price is that
#: a task must be safe to run twice, which for "render this frozen snapshot to
#: a file" it is: the snapshot cannot have changed, so the second run writes
#: the same bytes over the first. A task that is *not* idempotent must not be
#: written under this setting without saying so in its docstring.
CELERY_TASK_ACKS_LATE = True

#: **`acks_late` alone does not deliver the sentence above, and this is the
#: half that makes it true.** When the *child process* running a task is killed
#: by a signal — which is what an OOM kill and most deploy stops actually do —
#: Celery acknowledges the message anyway, marks the task `WorkerLostError`, and
#: the job is gone. `task_reject_on_worker_lost` is what sends it back to the
#: queue instead. It is a separate switch precisely because redelivering a task
#: whose process died is only safe when the task is idempotent, which is the
#: condition already stated above.
CELERY_TASK_REJECT_ON_WORKER_LOST = True

#: The other half. Redis has no broker-side notion of an unacknowledged
#: delivery, so kombu emulates one: a message reserved and not acked comes back
#: only after `visibility_timeout`, whose default is 3600 seconds. With that
#: default a parent waiting for a re-rendered card waits an hour, which is not
#: "another worker picks it up" in any sense a school would recognise. Five
#: minutes is longer than task 7's measured render by a wide margin and short
#: enough to be a retry rather than an outage.
#:
#: It must stay comfortably *above* the longest task runtime: a task still
#: running when its visibility timeout expires is redelivered to a second
#: worker while the first is still going, which is the duplicate-execution
#: failure the idempotence rule above is what saves us from.
CELERY_BROKER_TRANSPORT_OPTIONS = {"visibility_timeout": 300}

#: With `acks_late` on, a worker that reserved ten long jobs and died would
#: hand all ten back at once. One at a time, so a redelivery is one job.
CELERY_WORKER_PREFETCH_MULTIPLIER = 1

#: A worker started before Redis is accepting connections — which is the normal
#: order in docker-compose and in most orchestrators — should wait rather than
#: exit. Celery 6 makes this the default and warns when it is unset; setting it
#: here is what silences the warning as well as choosing the behaviour.
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True


# ---------------------------------------------------------------------------
# Uploaded files (`files`, docs/school-sites.md §9)
#
# The bytes live on the server's disk under FILES_ROOT, never in Postgres.
# Django decides who may see a file; in production Caddy sends it
# (`X-Accel-Redirect`, deploy/caddy/Caddyfile), so gunicorn never streams one.
# ---------------------------------------------------------------------------
FILES_ROOT = os.environ.get("FILES_ROOT", "").strip() or str(BASE_DIR / "media-local")

#: On where Caddy is in front (production.env); off in development and the
#: suite, where Django sends the file itself.
FILES_X_ACCEL = os.environ.get("FILES_X_ACCEL", "0") == "1"

#: Each school's allowance, unless the platform operator set its own
#: (`School.storage_quota_bytes`). 2 GB, raised from 1 GB when staff could share
#: files (docs/file-share.md).
FILES_DEFAULT_QUOTA_BYTES = int(os.environ.get("FILES_DEFAULT_QUOTA_BYTES", str(2 * 1024 ** 3)))

# Pupils' work sent in for assignments (`homework`, docs/assignments.md) has its own
# allowance, the same for every school, so that full submissions never stop a school
# sharing a file or uploading a photo. At 80% the principal is told.
FILES_SUBMISSIONS_QUOTA_BYTES = int(os.environ.get("FILES_SUBMISSIONS_QUOTA_BYTES", str(2 * 1024 ** 3)))
# How long a pupil stays signed in at home, on `/assignments/mine/` (`homework.door`).
HOMEWORK_SIGNED_IN_DAYS = int(os.environ.get("HOMEWORK_SIGNED_IN_DAYS", "30"))

#: The disk the files are on: alert by email past the first, refuse new
#: uploads past the second, so Postgres never runs out of room.
FILES_DISK_WARN_PERCENT = float(os.environ.get("FILES_DISK_WARN_PERCENT", "70"))
FILES_DISK_REFUSE_PERCENT = float(os.environ.get("FILES_DISK_REFUSE_PERCENT", "90"))

#: Process an upload in the request instead of on the media queue. Never in
#: production. The test runner turns it on (`schools.tests.runner`), so a test
#: reads what it uploaded; a test of the queue turns it off again.
FILES_PROCESS_INLINE = os.environ.get("FILES_PROCESS_INLINE", "0") == "1"

#: Where an operational alert goes: the disk filling up, a media backup that
#: failed. Through the same email settings as everything else (EMAIL_HOST...).
#: hello@ the platform's own domain unless a deploy says otherwise, so on the
#: server it is hello@ the domain in production.env, which is named only there.
OPS_ALERT_EMAIL = os.environ.get("OPS_ALERT_EMAIL", "").strip() or (
    f"hello@{PLATFORM_DOMAIN}" if PLATFORM_DOMAIN else "hello@localhost"
)

#: Photo, PDF and video work has a queue of its own, served by the `media`
#: worker with one process at low priority (deploy/compose.yml), so a gallery
#: upload never delays a report card's PDF.
CELERY_TASK_ROUTES = {"files.tasks.*": {"queue": "media"}}
