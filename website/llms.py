"""`/llms.txt` and `/llms-full.txt`: the public site, for AI search tools to read.

**`/llms.txt`** is short: the format is llmstxt.org's, a title, a one-paragraph
summary in a quote, then short sections of links. It says what Classnode is and
who it is for, the price, and links the key pages (the facts page first), the
solution pages, the Ibadan and Oyo State pages (under their own heading) and the free tools (the CBT practice's subjects on its one line), the latest blog posts and the contact details, plus the full
text below. Written for ChatGPT, Gemini, Perplexity, Claude and the like to read
in one go, and answered on `settings.SITE_HOST` only, like every page in
`urls_site.py`.

**`/llms-full.txt`** is the plain text of every public page and every published
post, in the sitemap's order (`website.plaintext`): each page is drawn by its own
view and its `<main>` turned into text, so it says what the page says and cannot
drift from it. Kept for a few minutes (`FULL_CACHE_SECONDS`), because it draws
every page.

Nothing in either is typed in twice. The price is `website.price`, from
the two settings it reads; the pages and what they say about themselves
are `website.views.pages()`, the privacy notice and the terms listed last and only
once they are no longer a draft (as the sitemap does); the blog's posts are the
published ones, never a draft; the contact details are `website.contact`. So the
files move when the pricing page does.
"""

import re

from django.core.cache import cache
from django.http import HttpResponse
from django.urls import reverse
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_http_methods

from practice import subjects as practice

from . import local, price
from .facts import AREAS_SERVED, IN_PERSON, SETUP_TIME
from .contact import contact
from .crawlers import site_url
from .plaintext import page_text
from .views import LASTMOD, LEGAL_IN_DRAFT, LEGAL_PAGES, pages, public_pages, sitemap_entries

#: How many of the newest blog posts `/llms.txt` lists. The blog has the rest.
POSTS = 10

#: How many of the newest posts `/llms-full.txt` carries in full.
FULL_POSTS = 50

_SPACE = re.compile(r"\s+")

#: The pages `/llms.txt` names first, as the site's key pages, with the words for each.
KEY_PAGES = ("site-facts", "site-pricing", "site-faq", "site-about", "site-blog", "site-home")


def _line(text):
    """`text` on one line, for a list item or a link's words."""
    return _SPACE.sub(" ", str(text)).strip()


def _link(title, url, about):
    title = _line(title).replace("[", "(").replace("]", ")")
    return f"- [{title}]({url}): {_line(about)}"


def llms_text():
    """The short file, as it should read now."""
    from blog.models import Post

    site = site_url()
    details = contact()
    where = details["location"] or "Nigeria"
    lines = [
        "# Classnode",
        "",
        "> Classnode is school management software in Nigeria, for secondary schools from JSS 1 to SSS 3, made by "
        f"Classnode Edtech Limited (RC 9926572), based in {where}. Teachers enter scores and "
        "take registers on their phones. The school approves results, prints report cards, tracks "
        "fees and lets parents check results online. " + price.sentences(),
        "",
        "## Who it is for",
        "",
        "Private secondary schools across Nigeria: their principals, bursars, exam officers and "
        "teachers, and the parents of their students. A school can run its nursery and primary on "
        "Classnode as well, on the same login. Report cards are the standard report card, "
        "or your state's format such as the Ogun State report sheet.",
        "",
        "Classnode CBT is CBT software for secondary schools in Nigeria. Teachers set the tests, students sit "
        "them on a phone or a computer, and the computer marks them and sends the scores into CA. "
        f"Read more at {site}{reverse('site-cbt')}.",
        "",
        "## Price",
        "",
        price.sentences(),
        "",
        "## Key pages",
        "",
    ]
    meta = pages()
    for name in KEY_PAGES:
        title, about = meta[name]
        lines.append(_link(title, site + reverse(name), about))
    lines += [
        _link("Classnode in full", f"{site}/llms-full.txt",
              "The plain text of every public page and post, in one file."),
        "",
        "## Solutions",
        "",
    ]
    practice_home, practice_more = practice.HOME[0], set(practice.pages()) - {practice.HOME[0]}
    for name, (title, about) in meta.items():
        if name in LEGAL_PAGES or name in KEY_PAGES or name in practice_more or name in local.BY_NAME:
            continue
        line = _link(title, site + reverse(name), about)
        if name == practice_home:
            # The CBT practice's mock and fourteen subjects ride on its one line, so the file
            # stays short; each is in full in `/llms-full.txt`.
            line += (
                f" Full UTME mock: [{practice.MOCK[1]}]({site}{reverse(practice.MOCK[0])}). By subject: "
                + ", ".join(f"[{s.name}]({site}{reverse(s.route)})" for s in practice.SUBJECTS)
                + "."
            )
        lines.append(line)
    # The Ibadan and Oyo State pages, under their own heading, in the words `/facts/` uses.
    lines += ["", "## Ibadan and Oyo State", "", f"{AREAS_SERVED} {IN_PERSON} {SETUP_TIME}", ""]
    lines += [
        _link(meta[page.name][0], site + page.path, meta[page.name][1])
        for page in local.PAGES
    ]
    posts = list(
        Post.objects.published()
        .order_by("-published_at")
        .only("slug", "title", "seo_title", "summary", "seo_description")[:POSTS]
    )
    if posts:
        lines += ["", "## Blog", ""]
        lines += [
            _link(post.page_title, site + reverse("blog-post", args=[post.slug]), post.page_description)
            for post in posts
        ]
    if not LEGAL_IN_DRAFT:
        lines += ["", "## Optional", ""]
        lines += [
            _link(meta[name][0], site + reverse(name), meta[name][1])
            for name in sorted(LEGAL_PAGES)
        ]
    lines += [
        "",
        "## Contact",
        "",
        f"- Email: {details['email']}",
        f"- Book a demo: {site}/#demo",
    ]
    if details["location"]:
        lines.append(f"- Location: {details['location']}")
    if details["phone"]:
        lines.append(f"- Support phone: {details['phone']}")
    if details["linkedin"]:
        lines.append(f"- LinkedIn: {details['linkedin']}")
    if details["google"]:
        lines.append(f"- Google Business Profile: {details['google']}")
    if details["youtube"]:
        lines.append(f"- YouTube: {details['youtube']}")
    if details["saashub"]:
        lines.append(f"- SaaSHub: {details['saashub']}")
    lines.append("")
    return "\n".join(lines)


#: How long `/llms-full.txt` is kept before every page is drawn again.
FULL_CACHE_SECONDS = 300


def llms_full_text():
    """The plain text of every public page and published post, one after the other."""
    site = site_url()
    entries = sitemap_entries()
    pages_listed = len(public_pages())
    # The posts are the entries after the pages; the newest `FULL_POSTS` of them.
    entries = entries[: pages_listed + FULL_POSTS]
    key = "llms-full:" + site + ":" + price.figure() + price.pupil_figure() + ":" + ",".join(f"{u}@{m}" for u, m in entries)
    key += ":" + max(LASTMOD.values())
    cached = cache.get(key)
    if cached is not None:
        return cached
    details = contact()
    lines = [
        "# Classnode: the public site in full",
        "",
        "> The plain text of every public page and blog post on "
        f"{site}, one after the other. Each part starts with its address. "
        "Classnode is made by Classnode Edtech Limited (RC 9926572), based in "
        f"{details['location'] or 'Nigeria'}. A shorter summary is at {site}/llms.txt.",
        "",
    ]
    for url, modified in entries:
        title, body = page_text(url)
        lines += ["---", "", f"Source: {url}", f"Updated: {modified}", "", f"# {title}", "", body, ""]
    text = "\n".join(lines)
    cache.set(key, text, FULL_CACHE_SECONDS)
    return text


#: How long a reader may keep the files. An hour: a post published or a price changed shows
#: within it, and a crawler fetching the file does not reach the database every time.
CACHE_SECONDS = 3600


@require_http_methods(["GET", "HEAD"])
@cache_control(public=True, max_age=CACHE_SECONDS)
def llms(request):
    return HttpResponse(llms_text(), content_type="text/markdown; charset=utf-8")


@require_http_methods(["GET", "HEAD"])
@cache_control(public=True, max_age=CACHE_SECONDS)
def llms_full(request):
    return HttpResponse(llms_full_text(), content_type="text/markdown; charset=utf-8")
