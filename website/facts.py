"""`/facts/`: "Classnode at a glance", short statements an AI answer can quote.

Each statement stands on its own: it names Classnode (or the thing it is about),
says one fact, and needs no sentence before or after it to make sense. Nothing
here is typed twice. The features that are live are `website.features` (the same
list as the homepage, the pricing page and `/llms.txt`), the price is
`website.price`, and the company and contact details are `website.contact`.

**Only what is live today.** What is not built is listed once, under "Not
available yet", and nowhere else on the page: `NOT_AVAILABLE`. A feature moves
from that list to `website.features` the day it ships, in the same change.

The writing rules are the site's (`website/tests/test_facts.py` holds them): no
en or em dash, no exclamation mark, no question mark, none of the banned words,
plain sentences.
"""

from django.utils.html import format_html

from .contact import contact
from .features import FEATURES
from . import local, price

#: Where Classnode works, said once here and in the same words on the Ibadan and Oyo
#: State pages (`website.local`) and in `/llms.txt`.
AREAS_SERVED = "Classnode serves secondary schools across Nigeria."
IN_PERSON = "In person setup and training are available in Ibadan and Oyo State."
SETUP_TIME = (
    "A school in Ibadan or Oyo State is set up within 48 hours of sending its student list, "
    "and its staff are trained in person."
)

#: What Classnode does not do today. Written as plain facts, not as promises:
#: no dates, no "soon".
NOT_AVAILABLE = [
    "Custom domains: a school's portal and website answer at a Classnode address such as school.classnode.co, "
    "and a school cannot use its own domain name today.",
    "Third-term cumulative average: the Standard report card does not show a cumulative average for the "
    "third term today. The Ogun State and Oyo State templates do.",
    "SSS electives switch: Classnode has no switch for changing a student's electives on the move to SSS today.",
]

#: One statement for each live feature, where the feature's own line says more than a
#: single fact or says it in the second person. The rest are the feature's line.
_OWN_WORDS = {
    "fees-and-registers": (
        "Fees, attendance and registers: each child has a fee record, the school sees what is still owed, "
        "and class teachers take the register on their phones."
    ),
}


def _live_today():
    """One statement for each feature in `website.features`, in the pricing page's order."""
    return [
        _OWN_WORDS.get(item.key) or f"{item.name}: {item.line}"
        for item in FEATURES
    ]


def sections():
    """The page's sections as (id, heading, statements), in the order they are drawn."""
    details = contact()
    where = details["location"] or "Nigeria"
    return [
        ("what", "What Classnode is", [
            "Classnode is school management software for secondary schools in Nigeria.",
            "Classnode is school management software in Nigeria that covers results, report cards, fees, "
            "registers, CBT and a school website.",
            "Classnode CBT is CBT software for secondary schools in Nigeria: teachers set the tests, students sit "
            "them on a phone or a computer, and the computer marks them and sends the scores into CA.",
            "Classnode CBT has three test modes: a class test, UTME-style practice of up to four subjects on one "
            "timer with each subject scored out of 100, and WASSCE-style objectives scored in marks and a percentage.",
            "Classnode is for Nigerian secondary schools, from JSS 1 to SSS 3.",
            "A school can run its nursery and primary on Classnode as well, on the same login as its secondary.",
            "Classnode is used by a school's principal, bursar, exam officer and teachers, "
            "and its parents check results on it.",
            f"Classnode is made by Classnode Edtech Limited, based in {where}.",
        ]),
        ("live", "Live today", _live_today()),
        ("price", "Price", [
            price.sentences(),
            "Classnode is priced in naira, per student, per term.",
            "Everything listed under Live today is in the price.",
        ]),
        ("works", "Where it works", [
            "Classnode works in the browser on any phone, and on a computer. There is nothing to install.",
            "Registers and score entry keep working offline on the phone, and send when the connection comes back.",
            "A CBT test saves each answer through a network drop or a power cut.",
            "Classnode keeps its pages light, so they open quickly on a cheap phone and a slow connection.",
        ]),
        ("areas", "Areas served", [
            AREAS_SERVED,
            IN_PERSON,
            SETUP_TIME,
            *(
                format_html('{}: <a href="{}">{}</a>.', label, page.path, page.title.split(" | ")[0])
                for label, page in zip(
                    ("Classnode for schools in Ibadan and Oyo State", "CBT in Ibadan", "Results in Ibadan",
                     "School websites in Ibadan"),
                    local.PAGES,
                )
            ),
        ]),
        ("data", "Data protection and backups", [
            "Each school's records are kept apart from every other school's.",
            "Staff see only their own part of a school's records, by role.",
            "Parents see only their own children, and only results the school has approved and released.",
            "A recorded payment cannot be edited or deleted, only reversed with a reason.",
            "Classnode's database is backed up every night, to a place away from the server.",
        ]),
        ("company", "The company", [
            "Classnode Edtech Limited is the company behind Classnode.",
            "Classnode Edtech Limited's registration number is RC 9926572.",
            f"Classnode Edtech Limited is based in {where}.",
            "Classnode was founded by Adedeji Makinde.",
        ]),
        ("contact", "Contact", [
            format_html('Classnode\'s email address is <a href="mailto:{0}">{0}</a>.', details["email"]),
            *([format_html('Classnode\'s support line is <a href="{}">{}</a>.', details["tel"], details["phone"])]
              if details["phone"] else []),
            *([format_html('Classnode is on <a href="{}" rel="noopener">LinkedIn</a>.', details["linkedin"])]
              if details["linkedin"] else []),
            *([format_html('Classnode is on <a href="{}" rel="noopener">YouTube</a>.', details["youtube"])]
              if details["youtube"] else []),
            format_html(
                'A school can <a href="/#demo">book a demo</a>, and Classnode calls within two working days.'
            ),
        ]),
        ("not-available", "Not available yet", NOT_AVAILABLE),
    ]


__all__ = ["AREAS_SERVED", "IN_PERSON", "NOT_AVAILABLE", "SETUP_TIME", "sections"]
