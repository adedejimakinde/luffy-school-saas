"""The price and the contact email: settings, read by every public page.

`settings.PRICE_PER_STUDENT_NAIRA` (secondary) and `settings.PRICE_PER_PUPIL_NAIRA`
(nursery and primary) are the only place the numbers are written. The homepage, the
pricing page, the FAQ, the terms, `/llms.txt`, every page's description and the
structured data all read them through here, on every request.

A page for secondary schools gives the secondary price (`sentence`), as the homepage
does. A page for any school gives both (`sentences`), and the nursery and primary page
its own (`pupil_sentence`). In words, secondary has students and nursery and primary
have pupils, so a figure is never read against the wrong section.
"""

from django.conf import settings

CONTACT_EMAIL = "hello@classnode.co"

#: School sizes the pricing page's cost tables show.
SIZES = (100, 200, 300, 500, 1000)
PUPIL_SIZES = (100, 200, 300, 500)
#: A school's first term is free, so its first session has two paid terms and every
#: session after that has three.
FIRST_SESSION_TERMS = 2
FULL_SESSION_TERMS = 3


def naira(amount):
    return f"₦{amount:,}"


def figure():
    """"₦1,500", for a student in secondary: the naira sign and the comma, never "₦1500"."""
    return naira(settings.PRICE_PER_STUDENT_NAIRA)


def pupil_figure():
    """"₦400", for a pupil in nursery or primary."""
    return naira(settings.PRICE_PER_PUPIL_NAIRA)


def cost(students=0, pupils=0):
    """What a school pays, from the settings: (per term, first session, later sessions).

    `students` are the ones in secondary and `pupils` the ones in nursery and primary.
    """
    term = students * settings.PRICE_PER_STUDENT_NAIRA + pupils * settings.PRICE_PER_PUPIL_NAIRA
    return term, term * FIRST_SESSION_TERMS, term * FULL_SESSION_TERMS


def table():
    """The secondary table's rows: (students, per term, first session, later sessions), all as text."""
    return [(f"{size:,}", *map(naira, cost(students=size))) for size in SIZES]


def pupil_table():
    """The nursery and primary table's rows, in the same shape."""
    return [(f"{size:,}", *map(naira, cost(pupils=size))) for size in PUPIL_SIZES]


def sections():
    """The pricing page's two prices, in the order it gives them: what is drawn on the card, in
    the tables and beside the calculator's fields. `example` is what its field starts at: a
    secondary of 300, so the sum is a school's own until it adds its nursery and primary."""
    return [
        {"key": "students", "name": "Secondary", "one": "student", "many": "students", "example": 300,
         "figure": figure(), "amount": settings.PRICE_PER_STUDENT_NAIRA, "rows": table()},
        {"key": "pupils", "name": "Nursery and primary", "one": "pupil", "many": "pupils", "example": 0,
         "figure": pupil_figure(), "amount": settings.PRICE_PER_PUPIL_NAIRA, "rows": pupil_table()},
    ]


def both():
    """"₦1,500 per student in secondary and ₦400 per pupil in nursery and primary, per term"."""
    return (
        f"{figure()} per student in secondary and {pupil_figure()} per pupil in nursery and primary, per term"
    )


def sentence():
    """The secondary price, which the homepage and every page for secondary schools gives."""
    return f"The first term is free, then {figure()} per student, per term. No setup fee."


def pupil_sentence():
    """The nursery and primary price alone."""
    return f"The first term is free, then {pupil_figure()} per pupil, per term. No setup fee."


def sentences():
    """Both prices, for a page any school may read."""
    return f"The first term is free, then {both()}. No setup fee."


def terms_sentence():
    """The terms of service give both, because a school may run any of its sections."""
    return (
        f"A school's first term is free. After that, schools pay {figure()} per student, per term, in secondary "
        f"classes and {pupil_figure()} per pupil, per term, in nursery and primary classes. There is no setup fee."
    )


def words():
    """What the pages' own words may name, by placeholder: `{figure}`, `{both}`, `{pupils200}`.

    `{price}`, `{pupil_price}` and `{prices}` are the three sentences. `{term300}`, `{first300}`
    and `{later300}` are what 300 students in secondary come to for a term, a first session and
    every session after; `{pupils200}` and `{pupils300}` are a term for so many pupils.
    """
    term, first, later = map(naira, cost(students=300))
    return {
        "figure": figure(),
        "pupil_figure": pupil_figure(),
        "both": both(),
        "price": sentence(),
        "pupil_price": pupil_sentence(),
        "prices": sentences(),
        "term300": term,
        "first300": first,
        "later300": later,
        "pupils200": naira(cost(pupils=200)[0]),
        "pupils300": naira(cost(pupils=300)[0]),
    }


def context():
    """What a template reads: `{{ price.figure }}`, `{{ price.sentence }}`."""
    return {
        "figure": figure(),
        "pupil_figure": pupil_figure(),
        "both": both(),
        "table": table(),
        "sections": sections(),
        "sentence": sentence(),
        "sentences": sentences(),
        "terms": terms_sentence(),
    }
