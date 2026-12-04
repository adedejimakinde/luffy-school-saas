"""The price and the contact email: one setting, read by every public page.

`settings.PRICE_PER_STUDENT_NAIRA` is the only place the number is written. The
homepage, the pricing page, the FAQ, the terms, `/llms.txt`, every page's
description and the structured data all read it through here, on every request.
"""

from django.conf import settings

CONTACT_EMAIL = "hello@classnode.co"


def figure():
    """"₦1,500": the naira sign and the comma, never "₦1500"."""
    return f"₦{settings.PRICE_PER_STUDENT_NAIRA:,}"


#: Class sizes the pricing page's cost table shows.
SIZES = (100, 200, 300, 500, 1000)
#: A school's first term is free, so its first session has two paid terms and every
#: session after that has three.
FIRST_SESSION_TERMS = 2
FULL_SESSION_TERMS = 3


def naira(amount):
    return f"₦{amount:,}"


def cost(students):
    """What a school of `students` pays, from the setting: (per term, first session, later sessions)."""
    term = students * settings.PRICE_PER_STUDENT_NAIRA
    return term, term * FIRST_SESSION_TERMS, term * FULL_SESSION_TERMS


def table():
    """The pricing page's rows: (students, per term, first session, later sessions), all as text."""
    return [(f"{students:,}", *(naira(amount) for amount in cost(students))) for students in SIZES]


def sentence():
    return f"The first term is free, then {figure()} per student, per term. No setup fee."


def terms_sentence():
    return (
        f"A school's first term is free. After that, schools pay {figure()} per student, per term. "
        "There is no setup fee."
    )


def context():
    """What a template reads: `{{ price.figure }}`, `{{ price.sentence }}`."""
    return {
        "figure": figure(),
        "amount": settings.PRICE_PER_STUDENT_NAIRA,
        "table": table(),
        "sentence": sentence(),
        "terms": terms_sentence(),
    }
