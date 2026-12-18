"""`/cbt-centre-setup/`: Classnode sets up a complete CBT and ICT centre in a secondary school.

One page, drawn by `website/templates/website/cbt_centre.html` from this file and
`website.views.cbt_centre_setup`. Everything the page says is written here, so the
owner edits words in one place: the six parts (`PACKAGE`), the three tiers
(`TIERS`, the one dict to change when a tier changes), the steps, the yearly plan,
the questions and the closing links.

**What is true today and what is not.** Classnode CBT is live (`docs/cbt.md`).
The centre service is new: there are no installs yet, so this page names no
school, quotes nobody, counts nothing and shows no photo. No price is written
anywhere: each tier says it is priced after a free site survey. The page states no
WAEC policy and no date for one: it points to WAEC's own site, and the owner adds
a link to a specific WAEC announcement in `WAEC_SOURCES` once it has been opened and
read. The tiers' contents, the yearly plan's cover and the answers about installation
time are drafts of the owner's service, for the owner to confirm and edit.

The writing rules are the site's (`website/tests/test_cbt_centre.py` holds them): no
en or em dash, no exclamation mark, a question mark only in a question, none of the
banned words.
"""

import re

from django.conf import settings
from django.templatetags.static import static

from . import price, schema

PATH = "/cbt-centre-setup/"
#: Where the form sends a reader once it is saved: the thank-you, in place of the form.
SENT_URL = PATH + "?sent=1#quote"
ROUTE = "site-cbt-centre"

#: The day the page was first published and the day its words last changed. The page prints
#: `MODIFIED` as "Last updated", the WebPage gives both, and the sitemap's `<lastmod>`
#: (`website.views.LASTMOD`) is the same day. Change it when the words change.
PUBLISHED = "2026-12-18"
MODIFIED = "2026-12-18"

TITLE = "CBT Centre Setup for Secondary Schools | Classnode"
DESCRIPTION = (
    "Classnode sets up complete CBT and ICT centres for secondary schools in Ibadan, Osun and Ekiti: "
    "computers, solar power, network, software and training."
)
H1 = "CBT centre setup for secondary schools"
LEAD = (
    "Classnode sets up a complete CBT and ICT centre in your school: computers, solar power and backup, "
    "a local network and exam server, Classnode CBT, staff training and a yearly maintenance plan, "
    "from one team."
)

#: Where Classnode installs. The states come first in the form's list (`website.forms.STATES_SERVED`).
STATES_SERVED = ("Oyo", "Osun", "Ekiti")
NEARBY_STATES = ("Ogun", "Ondo", "Kwara")

#: The problem section. WAEC's own site only, and no policy date: the page says so itself.
#: To cite a particular WAEC announcement, open it, read it, and add its address and a
#: plain name here; until then the one link is WAEC's home page.
WAEC_SOURCES = (
    ("WAEC Nigeria, the West African Examinations Council's own site", "https://www.waecnigeria.org/"),
)
PROBLEM = (
    (
        "WAEC is moving to computer based testing",
        "WAEC has been moving its examinations onto computers. A school that wants its candidates "
        "ready to sit on a screen needs a room built for it, and a room that is ready is also a "
        "room that students can use for mocks and practice long before the real paper.",
    ),
    (
        "Power cuts stop a room built without power",
        "A computer room is only as good as its power. When NEPA goes off in the middle of a paper, "
        "a room with no backup stops, and every candidate in it stops with it.",
    ),
    (
        "Buying piece by piece costs more than money",
        "A school that buys computers from one supplier, solar from another and a network from a third "
        "ends up running three suppliers, and the gaps between them become the school's problem when "
        "something fails.",
    ),
)
PROBLEM_NOTE = (
    "This page states no WAEC dates or rules. WAEC's own announcements say what applies to your "
    "candidates this year."
)

#: Six parts, one line icon each (`#cc-i-<icon>` in the template).
PACKAGE_INTRO = (
    "A CBT centre is not only for WAEC. The same room serves WAEC and NECO CBT readiness, mock exams, "
    "BECE preparation, your own internal exams and Classnode CBT, all through the year."
)
PACKAGE = (
    ("monitor", "Computers", "Computers for the number of seats you choose, installed and set up for exams."),
    ("sun", "Solar power and backup",
     "Solar panels and batteries sized for your room at the site survey, so the lab keeps running when NEPA goes off."),
    ("network", "Local network and exam server",
     "A local network and an exam server in the room that connect every seat."),
    ("check", "Classnode CBT software",
     "Classnode CBT, already live: question banks, exam slips and PINs, answers saved when the network drops, "
     "and scores that go into CA."),
    ("people", "Staff training",
     "Training in person for the staff who run the room: setting up a test, seating candidates and handling a fault."),
    ("wrench", "Yearly maintenance plan", "A yearly contract that keeps the room working after the install day."),
)

#: **The tiers: the one dict to edit.** Keys are the tier names the page draws, in order. `seats` is the
#: range as the page prints it; `summary` is one line; `includes` is the list. No price lives here: every
#: tier is "Priced after a free site survey" (`PRICE_LINE`). These are defaults for the owner to change.
PRICE_LINE = "Priced after a free site survey"
TIERS = {
    "Basic": {
        "seats": "Up to 20 seats",
        "summary": "A compact room for a school starting with computer based tests.",
        "includes": (
            "Computers for up to 20 seats",
            "Solar power and battery backup sized for the room",
            "Local network and an exam server",
            "Classnode CBT, set up for your school",
            "Training for the staff who run exams",
            "Yearly maintenance plan",
        ),
    },
    "Standard": {
        "seats": "21 to 50 seats",
        "summary": "A room for a full class to sit a mock or an internal exam together.",
        "includes": (
            "Everything in Basic, at the size of a full class sitting",
            "Power and network planned for the larger room",
            "Training for exam staff and subject teachers",
            "Yearly maintenance plan covering the larger room",
        ),
    },
    "Premium": {
        "seats": "51 seats and above",
        "summary": "Large rooms, or more than one, for a school with many candidates.",
        "includes": (
            "Everything in Standard, planned room by room",
            "Power and network for more than one room where the survey calls for it",
            "Training in rounds so every exam officer and teacher is covered",
            "Yearly maintenance plan covering every room",
        ),
    },
}

STEPS = (
    ("Site survey", "We visit your school, look at the room, the power and the connection, and count the seats you need. The survey is free."),
    ("Quote", "You receive a written quote for the tier that fits your school, with what is included."),
    ("Deposit", "You pay a deposit to confirm the work and let us order the equipment."),
    ("Installation", "We install the computers, the power, the network and the exam server, and set up Classnode CBT for your school."),
    ("Training and handover", "We train your staff in person and hand the room over to your school."),
)

MAINTENANCE_INTRO = (
    "Every centre comes with a yearly maintenance plan, so the room still works in its second year. "
    "Your written quote names exactly what the plan covers for your school."
)
MAINTENANCE = (
    "Scheduled checks of the computers, the solar and battery system, the network and the exam server",
    "Repair of faults in the equipment we installed",
    "Classnode CBT kept up to date for your school",
    "Refresher training for staff who are new to running the room",
    "A way to report a fault and have it looked at",
)

#: The questions and answers, plain text. Drawn as an open list and given to search engines as FAQPage.
FAQ = [
    (
        "How long does installation take?",
        "It depends on the tier and the state of your room, so we do not guess in advance. The free site survey "
        "fixes the dates, and your written quote states them before you pay a deposit.",
    ),
    (
        "What if NEPA is off during an exam?",
        "The package includes solar power and battery backup sized for your room, so the lab keeps running. If a "
        "computer does go off, Classnode CBT keeps the answers already saved, and the student signs in again "
        "and carries on with the time that was left.",
    ),
    (
        "Can we use the centre for internal exams?",
        "Yes. Classnode CBT is made for your own tests: teachers write the questions, the principal or vice "
        "principal approves each test, and students sit it in the room. The computer marks it and the scores "
        "go into CA. The room also serves mocks and BECE preparation.",
    ),
    (
        "Do we need internet on exam day?",
        "Students need a connection to sign in and to load the paper at the start. After that, Classnode CBT "
        "keeps answers on the computer if the network drops and sends them when the connection returns. The site "
        "survey checks the connection at your school, and the quote says what we recommend.",
    ),
    (
        "What happens if a computer fails?",
        "Faults in the equipment we installed are covered by the yearly maintenance plan, on the terms in your "
        "contract. Tell us and we look at it. A student whose computer fails during a test signs in on another "
        "computer and carries on.",
    ),
    (
        "Which towns do you cover?",
        "We install in Ibadan and across Oyo State, in Osun and in Ekiti, and in nearby states such as Ogun, "
        "Ondo and Kwara. Put your town in the quote form and our reply tells you whether we can install there.",
    ),
    (
        "Do we need to buy the computers ourselves?",
        "No. The computers are part of the package, for the number of seats you ask for. The quote lists "
        "what you receive, so you know what is included before you pay a deposit.",
    ),
    (
        "How much does a CBT centre cost?",
        "Every school's room is different, so there is no price list. The site survey is free, and the quote that "
        "follows is written for your room, your seats and your power.",
    ),
]

FORM_INTRO = "Tell us about your school. We reply to arrange your free site survey."
SENT_HEADING = "Your request is in."
SENT_BODY = "Thank you. We will contact you to arrange the free site survey."

CLOSING_HEADING = "Try it before you build it."
CLOSING_BODY = (
    "Students can practise on a screen today with the free CBT practice tool, and your teachers can see "
    "how Classnode CBT works."
)
CLOSING_LINKS = (
    ("/tools/cbt-practice/", "Free CBT practice tool"),
    ("/cbt-software-for-schools/", "See Classnode CBT"),
)


def whatsapp_link():
    """The WhatsApp click to chat address for `settings.WHATSAPP_NUMBER`, or "" when it is not set.

    Digits only after the country code. The number never appears in the page's words, only in this link.
    """
    digits = re.sub(r"\D", "", getattr(settings, "WHATSAPP_NUMBER", "") or "")
    return f"https://wa.me/{digits}" if len(digits) >= 8 else ""


def tiers():
    """`TIERS` as a list of dicts, in order, each with its name and the price line."""
    return [{"name": name, "price": PRICE_LINE, **tier} for name, tier in TIERS.items()]


def service_node(site):
    """Service: Classnode Edtech Limited sets up a CBT centre. No `offers`: the price follows a site survey."""
    return {
        "@type": "Service",
        "@id": f"{site}{PATH}#service",
        "name": "CBT centre setup for secondary schools",
        "serviceType": "CBT and ICT centre setup",
        "description": LEAD,
        "url": site + PATH,
        "provider": {"@id": schema.organization_id(site)},
        "areaServed": [
            {"@type": "AdministrativeArea", "name": f"{state} State"} for state in STATES_SERVED
        ] + [{"@type": "Country", "name": "Nigeria"}],
        "hasOfferCatalog": {
            "@type": "OfferCatalog",
            "name": "CBT centre tiers",
            "itemListElement": [
                {
                    "@type": "Offer",
                    "name": f"{tier['name']}: {tier['seats']}",
                    "description": f"{tier['summary']} {PRICE_LINE}.",
                    "itemOffered": {"@type": "Service", "name": f"{tier['name']} CBT centre"},
                }
                for tier in tiers()
            ],
        },
    }


def local_business_node(site):
    """LocalBusiness for the service area. No address and no phone: there is no public office to name,
    and nothing here is made up. The areas are the places Classnode installs in, and the business is
    part of the Organization."""
    return {
        "@type": "LocalBusiness",
        "@id": f"{site}{PATH}#localbusiness",
        "name": "Classnode CBT centre setup",
        "url": site + PATH,
        "image": site + static("website/share/site-cbt-centre.png"),
        "email": price.CONTACT_EMAIL,
        "parentOrganization": {"@id": schema.organization_id(site)},
        "areaServed": [
            {"@type": "City", "name": "Ibadan"},
            *({"@type": "AdministrativeArea", "name": f"{state} State"} for state in STATES_SERVED),
        ],
        "makesOffer": {"@id": f"{site}{PATH}#service"},
    }


def nodes(site, *, title, description, faq):
    """The page's JSON-LD nodes: WebPage, BreadcrumbList, FAQPage, Service and LocalBusiness."""
    return [
        schema.webpage(
            site, path=PATH, name=title, description=description,
            published=PUBLISHED, modified=MODIFIED, breadcrumb=True,
        ),
        schema.breadcrumbs(site, [("Home", "/"), ("CBT centre setup", PATH)]),
        schema.faq_page(faq),
        service_node(site),
        local_business_node(site),
    ]

