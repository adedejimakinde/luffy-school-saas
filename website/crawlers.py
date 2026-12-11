"""What search engines are told, on every host the platform answers.

Only Classnode's public site (`settings.SITE_HOST`) is for a search engine.
Everything else is somebody's school or a door into one: the portal and its
sign-in pages, every school's host (demo schools and test schools are school
hosts too), `/platform/` and `/healthz/`. So the rule is written as default
deny: a response is marked `X-Robots-Tag: noindex, nofollow` unless it comes
from the site host, and every page drawn from `templates/design/head.html`
carries the same in a meta tag unless its view says it is the public site's.

**One exception is designed and not yet used: a school's own website**
(`docs/school-sites.md` §6). On a school's host, a response escapes the header
only when all three hold: its view marked it (`response.indexable = True`), its
path is one of the website's, and it was served for a school, never for the
portal (`schools.paths.is_public_site_request`). Only a published school
website's pages are marked (`schoolsite.views`), so a school that has not
published is noindex exactly as before. No one condition is enough: a marked response on
`/sit/` or any portal path is still noindex, and so is an unmarked root.

This middleware also answers `/robots.txt` for every host. The site's names the search and AI crawlers it welcomes, closes
the private paths even to them, and points to its sitemap. The portal's disallows everything but the icons (`ICONS`, which
are Classnode's mark and nobody's school). Every other host's, a school's or one
with no school behind it (this runs before the host is looked up), says the
same, and also names each path that must stay out of a search engine even once
a school's website is open (`schools.paths.NEVER_INDEXED`), ahead of the
`Disallow: /` that closes the rest. A school that has published its website
answers its own instead (`schoolsite.views.robots`): the same names, no
closing line, and its sitemap. It also sends the bare domain (and so plain
`http://` for it) to the site's one address, `https://www.` plus the domain, in one hop,
with the same path and query. It sits near the top of
the stack, under `/healthz/` alone, so it sees every response, the 404 of a
host nobody owns included, and `schools.health` marks its own answers.
"""

from django.conf import settings
from django.core.exceptions import DisallowedHost
from django.http import HttpResponse, HttpResponsePermanentRedirect
from django.http.request import split_domain_port

from schools.hosts import portal_host
from schools.paths import NEVER_INDEXED, is_public_site_request, robots_path

NOINDEX = "noindex, nofollow"

#: The files every host serves at its root (`WHITENOISE_ROOT` in settings.py),
#: which a search engine fetches for the icon beside a result.
ICONS = (
    "/favicon.ico",
    "/favicon.svg",
    "/apple-touch-icon.png",
    "/icon-192.png",
    "/icon-512.png",
    "/site.webmanifest",
)

#: The search and AI answer crawlers the public site names, so that no one
#: has to wonder whether they are welcome. Training and live fetches both:
#: Google's (`Googlebot` and its AI token `Google-Extended`), Bing's,
#: OpenAI's (`GPTBot`, `OAI-SearchBot`, `ChatGPT-User`), Anthropic's
#: (`ClaudeBot`, `Claude-SearchBot`, `Claude-User`), Perplexity's (`PerplexityBot`,
#: `Perplexity-User`) and Apple's (`Applebot`, `Applebot-Extended`). Only the site's robots.txt names them; every
#: other host's closes the rest to them as it does to everyone.
AI_CRAWLERS = (
    "Googlebot",
    "Bingbot",
    "Google-Extended",
    "GPTBot",
    "OAI-SearchBot",
    "ChatGPT-User",
    "ClaudeBot",
    "Claude-SearchBot",
    "Claude-User",
    "PerplexityBot",
    "Perplexity-User",
    "Applebot",
    "Applebot-Extended",
)

#: What the site's `robots.txt` closes to every crawler, the named ones too:
#: every portal path a school's host routes (`schools.paths.NEVER_INDEXED`: the
#: sign-in doors, password reset, the result checker, the CBT door `/sit/`, the
#: dashboards) and the platform's own doors. None of them is routed on the site's
#: host, so this is a second lock on a door that is already shut, and the pages
#: themselves say noindex as well. Files (a name with a dot) are left out: they
#: are not pages.
PRIVATE_PATHS = tuple(
    robots_path(name)
    for name in sorted(
        {name for name in NEVER_INDEXED if "." not in name}
        | {"admin", "dev", "healthz", "platform", "write"}
    )
)

#: One group for the named crawlers (a crawler obeys the group that names it and
#: no other, so each is told "allowed" in so many words), then everyone else.
#: The private paths come before `Allow: /`: a crawler that takes the first
#: matching line, as Python's own `urllib.robotparser` does, then agrees with one
#: that takes the longest, as Google does.
_RULES = "".join(f"Disallow: {path}\n" for path in PRIVATE_PATHS) + "Allow: /\n"
SITE_ROBOTS = (
    "".join(f"User-agent: {name}\n" for name in AI_CRAWLERS)
    + _RULES
    + "\nUser-agent: *\n"
    + _RULES
    + "\nSitemap: {site_url}/sitemap.xml\n"
    + "".join(f"Sitemap: {{site_url}}/sitemap-{group}.xml\n" for group in ("pages", "blog", "tools"))
)
#: The allowances first: a crawler that takes the first matching line, as
#: Python's own `urllib.robotparser` does, then agrees with one that takes the
#: longest, as Google does.
CLOSED_ROBOTS = "User-agent: *\n" + "".join(f"Allow: {path}\n" for path in ICONS) + "Disallow: /\n"
#: `CLOSED_ROBOTS` with the paths a school's host never lets in named before
#: the closing line. The same answer to every crawler today; what changes when
#: a school's website opens is the last line, and these stay.
SCHOOL_ROBOTS = (
    "User-agent: *\n"
    + "".join(f"Allow: {path}\n" for path in ICONS)
    + "".join(f"Disallow: {robots_path(name)}\n" for name in sorted(NEVER_INDEXED))
    + "Disallow: /\n"
)


def site_url():
    """The public site's own address, `settings.CANONICAL_ORIGIN`: `https://www.classnode.co`.

    The only source of an absolute address for the site. Never the request's
    Host header, which is whatever the client typed.
    """
    return settings.CANONICAL_ORIGIN or f"https://{settings.SITE_HOST}"


def alias_host(site):
    """The other spelling of the site's host, which is only ever sent to it.

    The bare domain for `www.classnode.co`; a deployment whose site host is the
    bare domain has `www.` as its alias, as it always did.
    """
    return site.removeprefix("www.") if site.startswith("www.") else f"www.{site}"


def _host(request):
    """The request's hostname, lower case and without a port; `""` if refused."""
    try:
        return split_domain_port(request.get_host())[0]
    except DisallowedHost:
        return ""


class CrawlerMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        site = getattr(settings, "SITE_HOST", None)
        host = _host(request)
        on_site = bool(site) and host == site

        # One hop, to the final address: the scheme is https and the host the
        # site's, whatever the request came in on. Caddy does the same for plain
        # HTTP (`deploy/caddy/Caddyfile`), so this is for whatever reaches the
        # app, and it runs before the security middleware's own HTTPS redirect,
        # so `http://classnode.co/x` is never sent to `https://classnode.co/x` first.
        if site and host == alias_host(site):
            return HttpResponsePermanentRedirect(f"{site_url()}{request.get_full_path()}")

        if request.path == "/robots.txt":
            if on_site:
                response = _robots(SITE_ROBOTS.format(site_url=site_url()))
            elif host == portal_host():
                response = _robots(CLOSED_ROBOTS)
            else:
                # A school's host answers its own (`schoolsite.views.robots`),
                # open once the school has published; a host with no school
                # behind it, or one that cannot answer, gets the closed one.
                response = self.get_response(request)
                if response.status_code != 200:
                    response = _robots(SCHOOL_ROBOTS)
        else:
            response = self.get_response(request)

        if not on_site and not _a_school_website_page(request, response):
            response["X-Robots-Tag"] = NOINDEX
        return response


def _robots(body):
    return HttpResponse(body, content_type="text/plain; charset=utf-8")


def _a_school_website_page(request, response):
    """Whether this is a page of a school's own website its view let be indexed.

    Asked after the response, when the request has been served for a school or
    for nobody: a marked response, on one of the website's paths, served for a
    school (`schools.paths.is_public_site_request`), never for the portal.
    """
    return getattr(response, "indexable", False) is True and is_public_site_request(request)


__all__ = [
    "AI_CRAWLERS",
    "CLOSED_ROBOTS",
    "ICONS",
    "PRIVATE_PATHS",
    "SCHOOL_ROBOTS",
    "CrawlerMiddleware",
    "NOINDEX",
    "alias_host",
    "site_url",
]
