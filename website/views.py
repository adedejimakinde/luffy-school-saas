"""Classnode's public site, on `settings.SITE_HOST` only: the homepage, the
solution pages (the pricing page among them, `website.landing`), the questions
and answers, the privacy notice, the terms and the sitemap (`website.llms`
answers `/llms.txt`).

All server-drawn, like a school's own page (`schools.views.school_site`): the
one inline script moves the homepage's slider, counts its figures up and closes
the phone menu, and is not needed to read anything or to send the form. The
homepage's other `<script>` is structured data for search engines, which no
browser runs.

The only host search engines are asked to index (`website/crawlers.py`), so
every page here carries its own title, description, canonical address, share
card and structured data (`site_page`, `website.schema`).
"""

import re
from datetime import date, timedelta

from django.conf import settings
from django.db import transaction
from django.shortcuts import redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_http_methods

from accounts.throttling import client_address
from schools.hosts import portal_host

from .contact import contact
from .crawlers import NOINDEX, site_url
from . import cbt_centre
from . import landing as solutions
from . import local
from . import price
from . import schema
from . import tool_comments, tool_sheet
from .features import HOME_FEATURES, MAIN_FEATURES, feature, groups
from practice import subjects as practice
from .facts import sections as facts_sections
from .forms import STATES_OTHER, STATES_SERVED, DemoRequestForm, QuoteRequestForm
from .models import DemoRequest, QuoteRequest
from .notify import demo_requested, quote_requested
from .related import posts_for as related_posts

#: The pricing page's one script, the calculator: no imports, so it is its own entry point
#: (`tests/test_pages.py` holds every module on disk to a page's list).
COST_MODULES = ("website/cost-app.js",)

#: Each public page's title and description, by route name, in the order the
#: sitemap lists them, as templates: `{price}` is the price's sentence and
#: `{figure}` its figure (`website.price.words`), filled in on every request by
#: `pages()` so the price is the setting's and nowhere else. Every title is the
#: page's own, starts or ends with the name, and is 60 characters or fewer, so a
#: search result shows all of it; every description is under 155. A page added
#: to `urls_site.py` is added here too, or its tests say so. The solution pages'
#: (`website.landing`, the pricing page among them) are written there, each with
#: its main search phrase first, and listed after these.
_PAGES = {
    "site-home": (
        "School Management Software in Nigeria | Classnode",
        "School management system for Nigerian schools: results, report cards, CBT, fees. {price}",
    ),
    "site-faq": (
        "Classnode FAQ: Nigerian school software questions",
        "Plain answers on what Classnode does, the price, weak networks, parents' "
        "results, your data, CBT and your school's website.",
    ),
    "site-about": (
        "About Classnode and how we protect your data",
        "Classnode Edtech Limited, RC 9926572: nightly off-site backups, separate school data, "
        "access by role, and how to reach us.",
    ),
    "site-facts": (
        "Classnode at a glance: facts for Nigerian schools",
        "Short facts about Classnode: who it is for, what is live today, the price, how data is "
        "kept, the company and what is not available yet.",
    ),
    "site-privacy": (
        "Privacy notice: Classnode",
        "What Classnode collects about schools, staff, students and parents, why we use it, "
        "who sees it, how long we keep it, and your rights.",
    ),
    "site-terms": (
        "Terms of use: Classnode",
        "The terms for schools using Classnode: what the service does, signing in, fees, "
        "our price, the school's data and ending the service.",
    ),
    "site-blog": (
        "Classnode blog: results, fees and registers",
        "Notes for principals, bursars and teachers on running a secondary school in Nigeria: "
        "results, fees, registers and the term in between.",
    ),
    # The free tools (`website.tools`). The calculator's title is the owner's own
    # wording and is longer than 60 characters, so the length tests name it.
    "site-tools": (
        "Free tools for Nigerian teachers | Classnode",
        "Free tools for teachers and schools in Nigeria. No sign in, and your files stay on your device.",
    ),
    "site-tool-class-position": (
        "Class Position and Grade Calculator for Nigerian Schools (Free) | Classnode",
        "Free class position and grade calculator. Upload or paste scores for totals, grades and "
        "positions. It runs in your browser, so scores stay private.",
    ),
    "site-tool-exam-paper-shuffler": (
        "Exam Paper Shuffler for Nigerian Schools: Type A and Type B (Free) | Classnode",
        "Free exam paper shuffler for Nigerian teachers: make Type A and Type B papers and answer keys from your "
        "objective questions, all in your browser.",
    ),
    # The free result sheets in Excel and the report sheet comments.
    "site-tool-result-sheet": (tool_sheet.TITLE, tool_sheet.DESCRIPTION),
    "site-tool-comments": (tool_comments.TITLE, tool_comments.DESCRIPTION),
    # The free CBT practice (`practice.subjects`): the choice, the mock and a page per subject.
    **practice.pages(),
    **solutions.pages(),
    # The CBT centre setup page (`website.cbt_centre`).
    "site-cbt-centre": (cbt_centre.TITLE, cbt_centre.DESCRIPTION),
    # The Ibadan and Oyo State pages (`website.local`): the hub and its three.
    **local.pages(),
}


#: The day the public pages were first published, as the WebPage's `datePublished`:
#: the day the solution pages and the homepage were all first dated (`LASTMOD`).
PUBLISHED = "2026-11-30"


def updated(name):
    """The month and year a page last changed, as its "Last updated" line prints it: "December 2026".

    From `LASTMOD`, the same date the sitemap's `<lastmod>` and the page's WebPage
    `dateModified` give, so the three cannot differ.
    """
    return f"{date.fromisoformat(LASTMOD[name]):%B %Y}"


def webpage_node(name, path=None):
    """The WebPage structured data for the page `name`: its dates are `PUBLISHED` and `LASTMOD`."""
    title, description = pages()[name]
    return schema.webpage(
        site_url(), path=path or reverse(name, urlconf=settings.SITE_URLCONF), name=title,
        description=description, published=PUBLISHED, modified=LASTMOD[name],
    )


def pages():
    """`_PAGES` with today's price in it: route name to (title, description)."""
    fill = price.words()
    return {
        name: (title.format(**fill), description.format(**fill))
        for name, (title, description) in _PAGES.items()
    }


#: The homepage's questions and answers, drawn on the page and given to search
#: engines as FAQPage structured data from this one list, so the two cannot
#: differ. Answers are HTML written here; the structured data carries their text.
FAQ = [
    ("Do our teachers need laptops?",
     "No. Classnode works in the browser on the phones your teachers already carry. "
     "There is nothing to install."),
    ("What happens when the network is bad?",
     "Scores and registers stay on the phone and send when the connection comes back. "
     "Teachers can keep working in the meantime."),
    ("Can we use the Ogun State report sheet?",
     "Yes. Switch on the Ogun State template in setup and your report cards follow the "
     "sheet the Ministry asks for."),
    ("Can we bring our current student list?",
     "Yes. Send it as an Excel or CSV file and it is imported into your classes. We help "
     "you with it during setup."),
    ("How do parents pay school fees?",
     "By bank transfer, the way they already do. Each child has their own account number, "
     "so the payment shows on that child's record."),
    ("Who can see our school's records?",
     "Only your staff, each according to their role, and parents for their own children. "
     "Your records are kept apart from every other school's. Our "
     '<a href="/privacy/">privacy notice</a> has the details.'),
]


def _text(*parts):
    """`parts` joined as one paragraph."""
    return " ".join(part for part in parts if part)


def faq_page():
    """The questions on `/faq/`, as (question, answer) with the answer written in HTML.

    Drawn on the page and given to search engines as FAQPage structured data
    from this one list, as the homepage's `FAQ` is. Every answer about a feature
    is that feature's own line and detail (`website.features`), and every answer
    about the price is `website.price`, so none of them can say what the product
    does not.
    """
    results, cards, cbt = feature("results"), feature("report-cards"), feature("cbt")
    parents, backups, fast = feature("parents"), feature("backups"), feature("fast")
    portal, app, site = feature("portal"), feature("app"), feature("school-website")
    names = [f.name if f.name.isupper() else f.name[0].lower() + f.name[1:] for f in MAIN_FEATURES]
    # Three short sentences, so none runs on.
    third = -(-len(names) // 3)
    listed = [", ".join(names[at:at + third]) for at in range(0, len(names), third)]
    return [
        ("What is the best school management software for Nigerian secondary schools?",
         "The best one is the one your teachers will really use every day. For a Nigerian secondary "
         "school, that means software that works on a phone, copes with a poor network, and follows "
         "the report sheet your state asks for. Classnode is built for exactly that. It covers results "
         "and report cards, fees, registers, CBT, your school's own website and parent result checks. "
         'Book a <a href="/#demo">demo</a> and try it with your own classes.'),
        ("What does Classnode do?",
         "Classnode is school management software for secondary schools across Nigeria, made by Classnode "
         f"Edtech Limited. It includes: {listed[0]}. It also has: {listed[1]}. And: {listed[2]}. That covers CBT, "
         "with tests set by your teachers and marked by the computer, and a website for your school. See everything "
         'in the price on the <a href="/pricing/">pricing page</a>.'),
        ("Does it support the Ogun State report card?",
         _text("Yes.", cards.line, cards.detail)),
        ("How much does it cost?",
         price.sentences() + " Everything on the "
         '<a href="/pricing/">pricing page</a> is in the price.'),
        ("Is there a free trial?",
         f"Yes. Your school's first term is free, with no setup fee. After that it is {price.both()}. "
         "If you would like to see it first, book a demo and we will call you within two working days."),
        ("Does it work on weak networks and cheap phones?",
         _text("Yes.", fast.line, "Classnode works in the browser on the phones your teachers already "
               "carry, and nothing needs installing.", feature("offline").line)),
        ("Can parents check results on their phones?",
         _text("Yes.", parents.line, parents.detail, "Parents see a result only after you have "
               "approved the class and released it.")),
        ("Is our school's data safe and private?",
         "Your school's records are kept apart from every other school's. Only your staff, each "
         "according to their role, and parents for their own children can see them. A payment "
         f"cannot be edited or deleted, only reversed with a reason. {backups.line} "
         'Our <a href="/privacy/">privacy notice</a> has the details.'),
        ("How fast can we start?",
         "Book a demo and we will call you within two working days. To set up, send us your class "
         "lists and fee items, as an Excel or CSV file if you have one. We add your classes, "
         "students and staff, then walk your team through it. There is no setup fee."),
        ("Does it have CBT?", _text("Yes.", cbt.line, cbt.detail)),
        ("Does Classnode include a website and app for our school?",
         _text("Yes.", "Your school gets its own website on Classnode, in the Modern Campus theme "
               "with your colours and a slideshow.", site.detail, "The school's portal installs on a "
               "phone or a computer from the browser, so staff and parents can add it to the home "
               "screen. No app store is needed.")),
    ]


def site_page(request, template, context=None, status=200):
    """A page of the public site: the one kind of page search engines are asked to index.

    Every view below draws through here, so each page carries its title and
    description from `pages()`, its canonical address (`www.` and the domain
    over https, no query), the site's address for the share image and its
    structured data (`website.schema.graph`: Organization and WebSite, then the
    `nodes` the view gives), and says it is `indexable`, which is what keeps
    `templates/design/head.html` from writing its noindex.

    A page that is not one of `pages()` (a blog post, the blog's later pages)
    passes its own `title`, `description` and `canonical` in `context`, which
    is read last.
    """
    match = request.resolver_match
    title, description = pages().get(match.url_name if match else "", ("", ""))
    url = lambda name: reverse(name, urlconf=settings.SITE_URLCONF)  # noqa: E731
    context = dict(context or {})
    nodes = list(context.pop("nodes", ()))
    nodes += _breadcrumb_for(request, context.get("title") or title, context.get("indexable", True), nodes)
    return render(
        request,
        template,
        {
            "indexable": True,
            "title": title,
            "description": description,
            "site_url": site_url(),
            "canonical": site_url() + request.path,
            "portal_host": portal_host(),
            "price": price.context(),
            "contact_email": price.CONTACT_EMAIL,
            "contact": contact(),
            "registered_address": settings.SITE_REGISTERED_ADDRESS,
            "foot_groups": solutions.footer(url),
            "structured_data": schema.graph(site_url(), nodes),
            **context,
        },
        status=status,
    )


def _breadcrumb_for(request, title, indexable, nodes):
    """The BreadcrumbList an inner page gets when its view did not give one: Home, then the page.

    Every inner page that search engines may index carries one (the homepage has no
    trail, and a 404 or a draft legal page is not indexable). A view with a deeper
    trail (a blog post, a tool, a practice subject, an Ibadan page) passes its own,
    and this adds nothing beside it.
    """
    if not indexable or request.path == "/" or any(node.get("@type") == "BreadcrumbList" for node in nodes):
        return []
    return [schema.breadcrumbs(site_url(), [("Home", "/"), (title.split(" | ")[0], request.path)])]


#: The sheet of the pages that are mostly read: the questions, the facts, About, the legal pages, the 404.
READER = ("website/reader.css",)


def not_found(request, exception=None):
    """The public site's 404: its own header and footer, and the links a lost reader wants.

    Not indexable (a 404 never is), no canonical address and no structured
    data. `urls_site.handler404`; every other host keeps `accounts`' page.
    """
    return site_page(
        request,
        "website/not_found.html",
        {
            "indexable": False,
            "title": "Page not found: Classnode",
            "description": "That page is not on Classnode. These links go to the pages that are.",
            "canonical": "",
            "structured_data": "",
            "main_links": main_links(),
            "solutions": [
                (reverse(name, urlconf=settings.SITE_URLCONF), label) for name, label, _ in solutions.HOME_SOLUTIONS
            ],
            "stylesheets": READER,
        },
        status=404,
    )


def main_links():
    """The site's main pages as (address, name, one line), for a reader who is lost."""
    titles = pages()
    return [
        (reverse(name, urlconf=settings.SITE_URLCONF), label, line)
        for name, label, line in MAIN_PAGES
        if name in titles
    ]


#: The pages the 404 sends a reader to, with a word for each.
MAIN_PAGES = (
    ("site-home", "Home", "What Classnode does for a Nigerian secondary school."),
    ("site-pricing", "Pricing", "The first term is free, then a price per student, per term."),
    ("site-faq", "Questions and answers", "Plain answers to what schools ask first."),
    ("site-facts", "Classnode at a glance", "Short facts: what is live, the price and the company."),
    ("site-blog", "Blog", "Notes on results, fees and registers for school teams."),
    ("site-about", "About and security", "Who runs Classnode and how your data is kept."),
)


#: Whether the privacy notice and the terms are kept from search engines. `False` since
#: 25 December 2026, the owner's decision: both are public pages like the rest, while the
#: lawyer's notes in them stay open (`docs/handover.md`) and unseen. Set to `True`, each asks
#: not to be indexed (the page and the `X-Robots-Tag` header, which says it for a reader that
#: is not a browser), and is left out of the sitemap, `/llms.txt` and `/llms-full.txt`.
LEGAL_IN_DRAFT = False

#: The routes of the pages `LEGAL_IN_DRAFT` governs.
LEGAL_PAGES = frozenset({"site-privacy", "site-terms"})

#: A fact or a claim still to be settled, drawn on the legal pages as a box
#: (`.todo`). Only `settings.SHOW_LEGAL_TODOS` shows them; a public reader gets
#: the text without them. The notes stay in the templates, so nothing is lost.
_TODO_NOTE = re.compile(r'[ \t]*<span class="todo">.*?</span>', re.S)

#: What a stripped note can leave behind: a paragraph with nothing in it, and a
#: section with a heading and nothing under it (with its line in the contents).
_EMPTY_PARAGRAPH = re.compile(r"[ \t]*<p>\s*</p>\n?")
_EMPTY_SECTION = re.compile(r'<section id="([a-z-]+)">\s*<h2>[^<]*</h2>\s*</section>\n?')


def _without_todo_notes(page):
    """The page as a public reader gets it: no note, no empty paragraph or section."""
    page = _EMPTY_PARAGRAPH.sub("", _TODO_NOTE.sub("", page))
    for section in _EMPTY_SECTION.findall(page):
        page = re.sub(rf'[ \t]*<li><a href="#{section}">[^<]*</a></li>\n?', "", page)
    return _EMPTY_SECTION.sub("", page)


#: When each legal page was last changed, as the page prints it. Change it with the wording.
TERMS_UPDATED = "24 December 2026"
PRIVACY_UPDATED = "25 December 2026"


def legal_page(request, template):
    """A legal page: its TODO notes only where the setting asks, and closed to search engines while it is a draft."""
    response = site_page(
        request,
        template,
        {"indexable": not LEGAL_IN_DRAFT, "terms_updated": TERMS_UPDATED, "privacy_updated": PRIVACY_UPDATED,
         "stylesheets": READER},
    )
    if not settings.SHOW_LEGAL_TODOS:
        response.content = _without_todo_notes(response.content.decode())
    if LEGAL_IN_DRAFT:
        response["X-Robots-Tag"] = NOINDEX
    return response


#: Where the form sends a reader back to once it is saved: the thank-you, in
#: place of the form, and the browser's back and reload do not post it twice.
SENT = "/?sent=1#demo"


def too_many_from(address):
    """Whether this address has left its hour's worth of requests already."""
    since = timezone.now() - timedelta(hours=1)
    return (
        DemoRequest.objects.filter(address=address, created_at__gte=since).count()
        >= settings.DEMO_REQUESTS_PER_HOUR
    )


@require_http_methods(["GET", "HEAD", "POST"])
def homepage(request):
    form = DemoRequestForm()
    status = 200
    refused = ""
    if request.method == "POST":
        form = DemoRequestForm(request.POST)
        if form.is_bait_taken():
            # Answered as if it worked, so a script learns nothing from it.
            return redirect(SENT)
        if not form.is_valid():
            refused, status = "invalid", 400
        else:
            address = client_address(request)
            if too_many_from(address):
                refused, status = "limited", 429
            else:
                demo = form.save(commit=False)
                demo.address = address
                demo.save()
                transaction.on_commit(lambda: demo_requested(demo.pk))
                return redirect(SENT)
    return site_page(
        request,
        "website/home.html",
        {
            "form": form,
            "refused": refused,
            "sent": request.method == "GET" and request.GET.get("sent") == "1",
            "faq": [(question, mark_safe(answer)) for question, answer in FAQ],
            "features": HOME_FEATURES,
            "solution_cards": [
                (reverse(name, urlconf=settings.SITE_URLCONF), label, solutions.fill(line))
                for name, label, line in solutions.HOME_SOLUTIONS
            ],
            "nodes": [webpage_node("site-home", "/"), schema.faq_page(FAQ)],
            "updated": updated("site-home"),
            "modified": LASTMOD["site-home"],
            "stylesheets": ["website/home.css"],
        },
        status=status,
    )


@require_http_methods(["GET", "HEAD"])
def landing(request):
    """A solution page (`website.landing`), the pricing page among them: its words,
    its screenshots, its questions with their FAQPage structured data, and the
    pages it links to. One view and one template for all of them."""
    page = solutions.BY_NAME[request.resolver_match.url_name]
    fill = solutions.fill
    faq = solutions.faq(page)
    titles = pages()
    note_link = ""
    if page.note:
        from blog.models import Post

        if Post.objects.published().filter(slug=page.note.slug).exists():
            note_link = reverse("blog-post", args=[page.note.slug])
    return site_page(
        request,
        "website/landing.html",
        {
            "page": page,
            "note_link": note_link,
            "h1": fill(page.h1),
            "lead": fill(page.lead),
            "price_line": fill(page.price),
            "sections": [solutions.drawn(section, index) for index, section in enumerate(page.sections)],
            "faq": [(question, mark_safe(answer)) for question, answer in faq],
            "nodes": [webpage_node(page.name), schema.faq_page(faq)],
            "updated": updated(page.name),
            "modified": LASTMOD[page.name],
            "related": [
                (reverse(name, urlconf=settings.SITE_URLCONF), titles[name][0].split(" | ")[0])
                for name in page.related
            ],
            "blog_posts": related_posts(page.name),
            "groups": groups() if page.pricing else None,
            "stylesheets": ["website/landing.css", *(["website/cost.css"] if page.pricing else [])],
            "whatsapp": solutions.whatsapp(),
            f"nav_{page.nav}": bool(page.nav),
        },
    )


@require_http_methods(["GET", "HEAD"])
def local_page(request):
    """An Ibadan and Oyo State page (`website.local`): the hub or one of its three.

    One view and one template (`website/local.html`). Its structured data is the
    page's WebPage, its BreadcrumbList (Home, Ibadan, the page), its FAQPage from
    the same list the page draws, and on a child page the Service it offers.
    """
    page = local.BY_NAME[request.resolver_match.url_name]
    site = site_url()
    titles = pages()
    faq = local.faq(page)
    hub = local.BY_NAME["site-ibadan"]
    trail = [("Home", "/"), ("Ibadan", hub.path)]
    if page is not hub:
        trail.append((page.short, page.path))
    description = titles[page.name][1]
    nodes = [
        schema.webpage(site, path=page.path, name=titles[page.name][0], description=description,
                       published=local.PUBLISHED, modified=page.modified, breadcrumb=True),
        schema.breadcrumbs(site, trail),
        schema.faq_page(faq),
    ]
    if page.service_type:
        nodes.append(schema.service(
            site, path=page.path, name=f"{page.short} for schools in Ibadan and Oyo State",
            service_type=page.service_type, description=local.answer(page),
            cities=("Ibadan",), regions=(local.REGION,),
        ))
    links = [
        (path, label)
        for path, label in (
            *((local.BY_NAME[name].path, titles[name][0].split(" | ")[0]) for name in local.CHILDREN
              if page is hub),
            *(((hub.path, "School management software in Ibadan and Oyo State"),) if page is not hub else ()),
            *(((reverse(page.twin, urlconf=settings.SITE_URLCONF),
                titles[page.twin][0].split(" | ")[0] + " (all of Nigeria)"),) if page.twin else ()),
            *(((local.BY_NAME[page.sibling].path, titles[page.sibling][0].split(" | ")[0]),)
              if page.sibling else ()),
            ("/pricing/", "Classnode pricing: the first term free, then a price per student"),
        )
    ]
    parts = [local.drawn(part, index) for index, part in enumerate(page.parts)]
    for part, shown in zip(page.parts, parts):
        if part.post:
            from blog.models import Post

            slug, words = part.post
            if Post.objects.published().filter(slug=slug).exists():
                shown["post"] = (reverse("blog-post", args=[slug]), words)
    return site_page(
        request,
        "website/local.html",
        {
            "page": page,
            "answer": local.answer(page),
            "art": solutions.art_file(page.art),
            "parts": parts,
            "statement": page.statement.split(),
            "faq": faq,
            "case_study": local.case_study(),
            "trail": trail,
            "updated": local.updated(page),
            "modified": page.modified,
            "links": links,
            "whatsapp": solutions.whatsapp(),
            "stylesheets": ["website/landing.css", "website/local.css"],
            "og_image": site + static(f"website/share/{page.name}.png"),
            "og_image_type": "image/png",
            "og_image_alt": f"{page.h1}. Classnode, for secondary schools in Ibadan and Oyo State.",
            "nodes": nodes,
            "nav_ibadan": page is hub,
        },
    )


def too_many_quotes_from(address):
    """Whether this address has left its hour's worth of quote requests already."""
    since = timezone.now() - timedelta(hours=1)
    return (
        QuoteRequest.objects.filter(address=address, created_at__gte=since).count()
        >= settings.QUOTE_REQUESTS_PER_HOUR
    )


@require_http_methods(["GET", "HEAD", "POST"])
def cbt_centre_setup(request):
    """The CBT centre setup page and its quote form (`website.cbt_centre`).

    One page with a plain form post: CSRF checked, validated here (the page's own `required` is
    a convenience), saved and then emailed after the row commits, and answered by sending the
    reader back to the form on the same page with the thank-you drawn in place (`?sent=1`), so
    a reload never posts twice. The honeypot is answered exactly like a success and saves
    nothing; too many from one address is a 429; a form with errors is a 400 that shows each
    one beside its field and keeps what was typed.
    """
    form = QuoteRequestForm()
    status = 200
    refused = ""
    if request.method == "POST":
        form = QuoteRequestForm(request.POST)
        if form.is_bait_taken():
            return redirect(cbt_centre.SENT_URL)
        if not form.is_valid():
            refused, status = "invalid", 400
        else:
            address = client_address(request)
            if too_many_quotes_from(address):
                refused, status = "limited", 429
            else:
                with transaction.atomic():
                    quote = form.save(commit=False)
                    quote.address = address
                    quote.save()
                    transaction.on_commit(lambda: quote_requested(quote.pk))
                return redirect(cbt_centre.SENT_URL)
    site = site_url()
    faq = cbt_centre.FAQ
    title, description = pages()["site-cbt-centre"]
    return site_page(
        request,
        "website/cbt_centre.html",
        {
            "c": cbt_centre,
            "form": form,
            "refused": refused,
            "states_served": STATES_SERVED,
            "states_other": STATES_OTHER,
            "sent": request.method == "GET" and request.GET.get("sent") == "1",
            "tiers": cbt_centre.tiers(),
            "areas": cbt_centre.areas(),
            "faq": faq,
            "whatsapp": cbt_centre.whatsapp_link(),
            "updated": f"{date.fromisoformat(cbt_centre.MODIFIED):%B %Y}",
            "modified": cbt_centre.MODIFIED,
            "stylesheets": ["website/centre.css"],
            "nav_cbt_centre": True,
            "og_image": site + static("website/share/site-cbt-centre.png"),
            "og_image_type": "image/png",
            "og_image_alt": cbt_centre.HERO_ALT,
            "nodes": cbt_centre.nodes(site, title=title, description=description, faq=faq),
        },
        status=status,
    )


@require_http_methods(["GET", "HEAD"])
def faq(request):
    """Eleven plain questions and answers, also given to search engines as FAQPage structured data."""
    questions = faq_page()
    return site_page(
        request,
        "website/faq.html",
        {
            "faq": [(question, mark_safe(answer)) for question, answer in questions],
            "nodes": [schema.faq_page(questions)],
            "nav_faq": True,
            "stylesheets": READER,
        },
    )


@require_http_methods(["GET", "HEAD"])
def about(request):
    """Who runs Classnode, how a school's data is kept, and how to reach us."""
    return site_page(request, "website/about.html", {
        "nav_about": True,
        "backups": feature("backups"),
        # The city it is run from, where there is a drawing of it.
        "place": solutions.art_file("lagos" if settings.SITE_LOCATION.startswith("Lagos") else "compound"),
        "stylesheets": ["website/landing.css", *READER],
    })


@require_http_methods(["GET", "HEAD"])
def facts(request):
    """"Classnode at a glance": short, quotable statements of what is live today (`website.facts`)."""
    return site_page(request, "website/facts.html", {
        "sections": facts_sections(), "nav_facts": True, "stylesheets": READER,
    })


@require_http_methods(["GET", "HEAD"])
def privacy(request):
    """The privacy notice. Plain words, every legal claim marked for the lawyer."""
    return legal_page(request, "website/privacy.html")


@require_http_methods(["GET", "HEAD"])
def terms(request):
    """The terms of use, on the same terms as `privacy`."""
    return legal_page(request, "website/terms.html")


#: When each public page's content last changed, as the sitemap's `<lastmod>`: a
#: date, by route name. **Change a page's date in the same commit that changes
#: what it says** (its words, its structured data or its links), and not
#: otherwise: a date that moves with every deploy tells a crawler nothing.
#: Every page in `pages()` has one, which `website/tests/test_sitemap.py` holds.
#: A page whose content is the blog's (`site-blog`) is dated by its newest post
#: when that is later.
LASTMOD = {
    "site-home": "2026-12-24",
    "site-faq": "2026-12-24",
    "site-about": "2026-12-11",
    "site-facts": "2026-12-25",
    "site-privacy": "2026-12-25",
    "site-terms": "2026-12-24",
    "site-blog": "2026-12-11",
    "site-tools": "2026-12-24",
    "site-tool-class-position": "2026-12-24",
    "site-tool-result-sheet": "2026-12-24",
    "site-tool-comments": "2026-12-24",
    "site-tool-exam-paper-shuffler": "2026-12-11",  # `website.tools.SHUFFLER_UPDATED`, which a test holds equal (this module cannot import it)
    "site-cbt-practice": "2026-12-11",
    "site-cbt-practice-mock": "2026-12-11",
    **{subject.route: "2026-12-11" for subject in practice.SUBJECTS},
    "site-pricing": "2026-12-25",
    "site-result-computation": "2026-12-24",
    "site-cbt": "2026-12-24",
    "site-school-result-checker": "2026-12-24",
    "site-fees": "2026-12-24",
    "site-school-website": "2026-12-24",
    "site-lagos": "2026-12-24",
    "site-excel-vs-software": "2026-12-24",
    "site-accounting": "2026-12-24",
    "site-admissions": "2026-12-24",
    "site-timetable": "2026-12-24",
    "site-attendance": "2026-12-24",
    "site-id-cards": "2026-12-24",
    "site-app": "2026-12-24",
    "site-nursery-primary": "2026-12-24",
    "site-best-software": "2026-12-24",
    "site-cbt-centre": cbt_centre.MODIFIED,
    # The day each page's "Last updated" line and its WebPage's `dateModified` say.
    **{page.name: page.modified for page in local.PAGES},
}


def public_pages():
    """The route names of the pages search engines may index, in the sitemap's order.

    `pages()` less the privacy notice and the terms while `LEGAL_IN_DRAFT`.
    """
    return [name for name in pages() if not (LEGAL_IN_DRAFT and name in LEGAL_PAGES)]


def _site_date(post):
    """The day a post last changed, by the site's own clock (`settings.TIME_ZONE`, Lagos), as `2026-11-30`."""
    return timezone.localtime(max(post.updated_at, post.published_at)).date().isoformat()


#: The sitemap's three files, in the order the index lists them: the pages, the blog and the free tools.
SITEMAP_GROUPS = ("pages", "blog", "tools")


def sitemap_group(name):
    """Which sitemap file the page `name` is in: the tools' (`/tools/` and everything under it), the blog's or the pages'."""
    if name == "site-tools" or name.startswith(("site-tool-", "site-cbt-practice")):
        return "tools"
    return "blog" if name == "site-blog" else "pages"


def _sitemap_rows():
    """`(group, address, lastmod date)` for every public page, then every published post, newest first.

    Addresses are the site's (`settings.SITE_URLCONF`) whatever urlconf is in force, so
    a management command, which has none of a request's, draws the same ones.

    A post is listed while it is published and not a moment longer: a draft, a
    post in review and an unpublished one are never here (`blog.models.PostQuerySet.published`),
    and its date is the later of when it was last saved and when it was published.
    """
    from blog.models import Post

    posts = list(
        Post.objects.published().order_by("-published_at").only("slug", "updated_at", "published_at")
    )
    newest = max((_site_date(post) for post in posts), default="")
    rows = []
    for name in public_pages():
        modified = LASTMOD[name]
        if name == "site-blog":
            modified = max(modified, newest)
        rows.append((sitemap_group(name), site_url() + reverse(name, urlconf=settings.SITE_URLCONF), modified))
    rows += [
        ("blog", site_url() + reverse("blog-post", args=[post.slug], urlconf=settings.SITE_URLCONF), _site_date(post))
        for post in posts
    ]
    return rows


def sitemap_entries():
    """`(address, lastmod date)` for every public page, then every published post: all three files in one list."""
    return [(address, modified) for _, address, modified in _sitemap_rows()]


def sitemap_files():
    """`{group: [(address, lastmod), ...]}` for the three sitemap files, each in the list's own order."""
    files = {group: [] for group in SITEMAP_GROUPS}
    for group, address, modified in _sitemap_rows():
        files[group].append((address, modified))
    return files


def sitemap_file_address(group):
    return f"{site_url()}/sitemap-{group}.xml"


@require_http_methods(["GET", "HEAD"])
def sitemap(request):
    """The sitemap index: the three files, each with the date of its newest page. Robots.txt names it and them.

    The privacy notice and the terms are left out while `LEGAL_IN_DRAFT`. Nothing
    behind a login is ever listed: the portal, the sign-in pages, the result
    checker, `/sit/` and a school's own host answer on other hosts.
    """
    files = sitemap_files()
    return render(
        request,
        "website/sitemap_index.xml",
        {"files": [(sitemap_file_address(group), max(m for _, m in files[group])) for group in SITEMAP_GROUPS]},
        content_type="application/xml; charset=utf-8",
    )


@require_http_methods(["GET", "HEAD"])
def sitemap_part(request, group):
    """One of the three sitemap files: every address in it with the day it last changed."""
    return render(
        request,
        "website/sitemap.xml",
        {"entries": sitemap_files()[group]},
        content_type="application/xml; charset=utf-8",
    )
