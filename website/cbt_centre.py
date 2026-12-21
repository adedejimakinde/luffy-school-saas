"""`/cbt-centre-setup/`: Classnode sets up a complete CBT and ICT centre in a secondary school.

One page, drawn by `website/templates/website/cbt_centre.html` from this file and
`website.views.cbt_centre_setup`. Everything the page says is written here, so the
owner edits words in one place: the reasons (`WHY`), the six parts (`PACKAGE`), the
requirements (`REQUIREMENTS`), the three tiers (`TIERS`, the one dict to change when a
tier changes), what drives the cost (`COST_DRIVERS`), the steps, the yearly plan, the
places (`AREAS`, the one list to change when a state or a town changes), the questions
and the closing links.

**What is true today and what is not.** Classnode CBT is live (`docs/cbt.md`).
The centre service is new: there are no installs yet, so this page names no
school, quotes nobody, counts nothing and shows no photo. No price is written
anywhere: each tier says it is priced for your school. The page states no
WAEC, NECO or JAMB rule and no date for one. The requirements are the standard
Classnode builds to, said as ours, and the page points to each body's own site for
what that body asks of a centre. JAMB alone accredits a JAMB CBT centre; the page
never promises accreditation. The tiers' contents, the yearly plan's cover and the
answers about installation time are drafts of the owner's service, for the owner to
confirm and edit.

The writing rules are the site's (`website/tests/test_cbt_centre.py` holds them): no
en or em dash, no exclamation mark, a question mark only in a question, none of the
banned words, no phone number, and the site written as www.classnode.co.
"""

import re

from django.conf import settings
from django.templatetags.static import static
from django.utils.safestring import mark_safe

from . import price, schema

PATH = "/cbt-centre-setup/"
#: Where the form sends a reader once it is saved: the thank-you, in place of the form.
SENT_URL = PATH + "?sent=1#quote"
ROUTE = "site-cbt-centre"

#: The day the page was first published and the day its words last changed. The page prints
#: `MODIFIED` as "Last updated", the WebPage gives both, and the sitemap's `<lastmod>`
#: (`website.views.LASTMOD`) is the same day. Change it when the words change.
PUBLISHED = "2026-12-18"
MODIFIED = "2026-12-21"

TITLE = "CBT Centre Setup in Nigeria for Schools | Classnode"
DESCRIPTION = (
    "CBT and ICT centre setup in Nigeria: computers, solar, network, exam server, CBT software "
    "and training for schools. Request a quote today."
)
H1 = "CBT and ICT centre setup in Nigeria"
LEAD = (
    "Complete CBT labs for secondary schools: computers, solar power, network, exam server, "
    "Classnode CBT software and staff training."
)
HERO_ALT = "CBT centre setup in Nigeria: school computer lab with solar power, network and exam server"

#: The exam bodies' own sites. The page links them for what each asks of a centre, and states
#: none of their rules itself. To cite a particular announcement, open it, read it, and add its
#: address and a plain name here.
WAEC = ("WAEC Nigeria's official site", "https://www.waecnigeria.org/")
NECO = ("NECO's official site", "https://neco.gov.ng/")
JAMB = ("JAMB's official site", "https://www.jamb.gov.ng/")
OFFICIAL_SOURCES = (WAEC, NECO, JAMB)

#: **The places: the one list to edit.** Each state, the main towns the page names in it, and the
#: towns that have a location page of their own on www.classnode.co (`TOWN_PAGES`), which are the
#: only towns linked. Text only: there is no office in any of them.
AREAS = [
    ("Lagos", ("Ikeja", "Lagos Island", "Lekki", "Surulere", "Ikorodu", "Badagry", "Epe")),
    ("Ogun", ("Abeokuta", "Ijebu Ode", "Sagamu", "Ota", "Ilaro")),
    ("Oyo", ("Ibadan", "Ogbomoso", "Oyo", "Iseyin", "Saki")),
    ("Osun", ("Osogbo", "Ile Ife", "Ilesa", "Ede", "Iwo")),
    ("Ekiti", ("Ado Ekiti", "Ikere Ekiti", "Ikole Ekiti", "Ijero Ekiti")),
    ("Ondo", ("Akure", "Ondo", "Owo", "Ikare")),
]
TOWN_PAGES = {"Ibadan": "/ibadan/"}
AREAS_LINE = "We set up CBT and ICT centres for schools across Nigeria, led from Lagos."
AREAS_NOTE = (
    "Outside these six states we set up centres on request. Put your town in the "
    "quote form and we reply with what is possible."
)

#: The states first in the form's list (`website.forms.STATES_SERVED` reads it).
STATES_SERVED = tuple(state for state, _ in AREAS)

#: Why schools are building rooms now. One small drawing each (`cc-why-<key>` in the template).
WHY = (
    (
        "exams", "Exams are moving onto computers",
        "JAMB's UTME is already sat on a screen, and WAEC has been moving its examinations onto computers. "
        "Candidates who practise in a real CBT room arrive ready for the format.",
    ),
    (
        "power", "Power cuts stop a room without backup",
        "When NEPA goes off in the middle of a paper, a room with no backup stops, and every candidate in it "
        "stops with it.",
    ),
    (
        "pieces", "Buying piece by piece leaves gaps",
        "Computers from one supplier, solar from another and a network from a third means three suppliers, and "
        "the gaps between them become the school's problem when something fails.",
    ),
)

#: Six parts, one small moving drawing each (`cc-part-<key>` in the template).
PACKAGE_HEADING = "What a complete CBT centre setup includes"
PACKAGE_INTRO = (
    "One team plans and builds the whole room, so a computer lab setup for schools arrives working "
    "as one system. The same room serves WAEC and NECO CBT readiness, JAMB practice, mocks, BECE "
    "preparation and your own internal exams all through the year."
)
PACKAGE = (
    ("screen", "Computers", "One computer for every seat, set up the same way and locked down for exams."),
    ("solar", "Solar power and backup",
     "Panels, batteries and an inverter sized for your room, so it keeps running when NEPA goes off."),
    ("network", "Local network and exam server",
     "A wired network from every desk to a dedicated exam server in the room."),
    ("marking", "Classnode CBT software",
     "Question banks, exam slips and PINs, answers saved when the network drops, and scores that go into CA."),
    ("training", "Staff training",
     "Training in person for the staff who run the room: setting a test, seating candidates and handling a fault."),
    ("service", "Yearly maintenance plan", "A yearly contract that keeps the room working after the install day."),
)

#: The room, part by part: the standard every Classnode centre is built to. These are ours, not an
#: exam body's rules: `OFFICIAL_SOURCES` is where each body says what it asks of a centre. `mark` is
#: the number on the exploded drawing (`cc-room` in the template).
REQUIREMENTS_HEADING = "CBT centre requirements and equipment"
REQUIREMENTS_INTRO = (
    "Every Classnode centre is built to one standard, part by part. This is the standard we build to, "
    "not an exam body's rules."
)
REQUIREMENTS = (
    ("Computers", "One computer per seat, each set up the same way, with spare machines on site to swap in."),
    ("Wired local network", "Every seat on its own network cable. No wireless: a cable is steadier and harder to interfere with."),
    ("Gigabit switches with backups", "Gigabit switches in a closed cabinet, with a spare switch kept ready so one failure does not stop a paper."),
    ("Exam server", "A dedicated server in the room that every seat connects through, on its own protected power."),
    ("Power backup", "Solar, batteries and an inverter that carry the whole room, sized for your seats and your hours."),
    ("Seating and spacing", "Desks set apart so no candidate can read a neighbour's screen, with a clear walkway for the invigilator."),
    ("Security", "A lockable room, burglar proofing on doors and windows, a locked server cabinet, and cameras where the room needs them."),
)
REQUIREMENTS_NOTE = (
    "WAEC, NECO and JAMB each decide what they ask of a centre they use. For their current requirements, see"
)

#: **The tiers: the one dict to edit.** Keys are the tier names the page draws, in order. `seats` is the
#: range as the page prints it; `summary` is one line; `includes` is the list; `grid` is the seat drawing
#: (columns, rows, and whether it runs on past its last row). No price lives here: every tier is "Priced
#: for your school" (`PRICE_LINE`). These are defaults for the owner to change.
PRICE_LINE = "Priced for your school"
TIERS = {
    "Basic": {
        "seats": "Up to 20 seats",
        "summary": "A compact room for a school starting with computer based tests.",
        "grid": (5, 4, False),
        "includes": (
            "Computers for up to 20 seats",
            "Solar power and battery backup sized for the room",
            "Wired network and an exam server",
            "Classnode CBT, set up for your school",
            "Training for the staff who run exams",
            "Yearly maintenance plan",
        ),
    },
    "Standard": {
        "seats": "21 to 50 seats",
        "summary": "A room for a full class to sit a mock or an internal exam together.",
        "grid": (10, 5, False),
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
        "grid": (12, 6, True),
        "includes": (
            "Everything in Standard, planned room by room",
            "Power and network for more than one room where your school needs it",
            "Training in rounds so every exam officer and teacher is covered",
            "Yearly maintenance plan covering every room",
        ),
    },
}
#: The tier drawn with the brand blue border.
FEATURED_TIER = "Standard"

COST_HEADING = "Cost of setting up a CBT centre in Nigeria"
COST_INTRO = (
    "There is no price list, because no two rooms are the same. The cost of setting up a CBT centre "
    "comes from six things, and your written quote prices each one for your room."
)
COST_DRIVERS = (
    ("Number of seats", "The biggest part of the cost. Every seat is a computer, a desk, a cable and a share of the power."),
    ("New or existing computers", "Computers you already own can stay if they pass our checks, which lowers the cost."),
    ("Your current power", "A school on steady grid power needs less backup than one that runs on a generator."),
    ("Solar size", "Panels and batteries are sized to your seats and to how many hours a day the room runs."),
    ("Building work", "Wiring, burglar proofing, ventilation and any repairs the room needs before the computers go in."),
    ("Network", "How far the cables run, how many switches the room needs, and whether there is more than one room."),
)
COST_CTA = "Request a quote"

STEPS_HEADING = "How CBT centre installation works"
STEPS = (
    ("school", "Tell us about your school", "Send the quote form or message us with your room, the number of seats and your power situation."),
    ("quote", "Quote", "You receive a written quote for the tier that fits your school, with what is included."),
    ("deposit", "Deposit", "You pay a deposit to confirm the work and let us order the equipment."),
    ("install", "Installation", "We install the computers, the power, the network and the exam server, and set up Classnode CBT for your school."),
    ("handover", "Training and handover", "We train your staff in person and hand the room over to your school."),
)

MAINTENANCE_HEADING = "CBT centre maintenance plan"
MAINTENANCE_INTRO = (
    "Every centre comes with a yearly maintenance plan, so the room still works in its second year. "
    "Your written quote names exactly what the plan covers for your school."
)
MAINTENANCE = (
    "Scheduled checks of every computer in the room",
    "Checks of the solar panels, batteries and inverter",
    "Checks of the network, the switches and the exam server",
    "Repair of faults in the equipment we installed",
    "Classnode CBT kept up to date for your school",
    "Refresher training for staff new to running the room",
    "A way to report a fault and have it looked at",
    "A written report after each scheduled visit",
)

#: The questions and answers. Drawn as an open list and given to search engines as FAQPage. An answer
#: may carry a link, so each is HTML.
FAQ_HEADING = "CBT centre setup questions"
FAQ = [
    (
        "How much does it cost to set up a CBT centre in Nigeria?",
        "Every school's room is different, so there is no price list. Send the quote form and we reply with a "
        "written quote for your room, your seats and your power.",
    ),
    (
        "What equipment is needed for a CBT centre?",
        "A computer for every seat, a wired local network with gigabit switches, an exam server, power backup such "
        "as solar with batteries and an inverter, desks spaced for exams, a lockable room and CBT software. Our "
        "package includes all of it.",
    ),
    (
        "How do you set up a CBT centre?",
        "In five steps: you tell us about your school, we send a written quote, you pay a deposit, we install the "
        "computers, power, network and exam server, and then we train your staff and hand over the room.",
    ),
    (
        "Is a CBT center the same as an ICT centre?",
        "Nearly. An ICT center is any room of computers a school uses for teaching. A CBT centre is an ICT centre "
        "built for exams: wired, spaced, secured and backed up so a paper is not stopped halfway. The room we build "
        "serves both.",
    ),
    (
        "Can our school become a JAMB CBT centre?",
        mark_safe(
            "We build to a standard meant for exams, but JAMB alone decides which centres it accredits, and we "
            "cannot promise that it will choose yours. For JAMB's current requirements, see "
            f'<a href="{JAMB[1]}" rel="noopener">{JAMB[0]}</a>.'
        ),
    ),
    (
        "Do you set up CBT centres outside the South West?",
        "Yes, on request. Tell us your town in the quote form.",
    ),
    (
        "How long does installation take?",
        "It depends on the tier and the state of your room. Your written quote states the dates before you pay a "
        "deposit.",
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
        "keeps answers on the computer if the network drops and sends them when the connection returns. Your "
        "quote says what we recommend for your school.",
    ),
    (
        "What happens if a computer fails?",
        "Faults in the equipment we installed are covered by the yearly maintenance plan, on the terms in your "
        "contract. Tell us and we look at it. A student whose computer fails during a test signs in on another "
        "computer and carries on.",
    ),
    (
        "Which towns do you cover?",
        "We set up centres across Lagos, Ogun, Oyo, Osun, Ekiti and Ondo, in towns such as Ikeja, Abeokuta, "
        "Ibadan, Osogbo, Ado Ekiti and Akure, and elsewhere in Nigeria on request. Put your town in the quote "
        "form and our reply tells you whether we can install there.",
    ),
    (
        "Do we need to buy the computers ourselves?",
        "No. The computers are part of the package, for the number of seats you ask for. Computers you already "
        "own can stay if they pass our checks. The quote lists what you receive before you pay a deposit.",
    ),
]

FORM_HEADING = "Request a CBT centre setup quote"
FORM_INTRO = "Tell us about your school. We reply with next steps and your quote."
FORM_POINTS = (
    "A reply with the next steps for your school",
    "A written quote for your room and your seats",
    "No payment until you accept the quote",
)
SENT_HEADING = "Your request is in."
SENT_BODY = "Thank you. We will contact you with the next steps and your quote."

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


def seat_grid(cols, rows, more):
    """The seat drawing of one tier: its size on a 14px grid of 10px seats, with an aisle after every
    fifth seat (the template's pattern draws the seats). `more` marks a grid that runs on past its
    last row, the tier with no upper limit: a line under it says the room goes on."""
    width = (cols - 1) * 14 + ((cols - 1) // 5) * 8 + 10
    return {"width": width, "height": rows * 14 - 4, "rows": rows, "more": more, "count": cols * rows}


def tiers():
    """`TIERS` as a list of dicts, in order, each with its name, the price line and its seat drawing."""
    return [
        {"name": name, "price": PRICE_LINE, "featured": name == FEATURED_TIER, **tier, "grid": seat_grid(*tier["grid"])}
        for name, tier in TIERS.items()
    ]


def areas():
    """`AREAS` for the template: each state with its towns, and the link of each town that has a page."""
    return [
        {"state": state, "towns": [{"name": t, "href": TOWN_PAGES.get(t, "")} for t in towns]}
        for state, towns in AREAS
    ]


def service_node(site):
    """Service: Classnode Edtech Limited sets up a CBT centre. No `offers`: the price is in the written quote."""
    return {
        "@type": "Service",
        "@id": f"{site}{PATH}#service",
        "name": "CBT and ICT centre setup in Nigeria",
        "serviceType": "CBT centre setup",
        "alternateName": ["ICT centre setup", "CBT center setup", "CBT lab installation", "Computer lab setup for schools"],
        "description": LEAD,
        "url": site + PATH,
        "provider": {"@id": schema.organization_id(site)},
        "areaServed": [{"@type": "Country", "name": "Nigeria"}] + [
            {"@type": "AdministrativeArea", "name": f"{state} State"} for state in STATES_SERVED
        ],
        "hasOfferCatalog": {
            "@type": "OfferCatalog",
            "name": "CBT centre setup packages",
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
        "areaServed": [{"@type": "Country", "name": "Nigeria"}] + [
            {"@type": "AdministrativeArea", "name": f"{state} State"} for state in STATES_SERVED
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
        schema.breadcrumbs(site, [("Home", "/"), ("CBT centre setup in Nigeria", PATH)]),
        schema.faq_page(faq),
        service_node(site),
        local_business_node(site),
    ]
