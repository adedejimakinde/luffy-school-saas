"""What a few posts carry besides their own words, by slug.

A post is written on the portal and lives in the database, so anything that is
the site's rather than the writer's (a buyer's block, screenshots, questions
with their structured data) is drawn by the template from here.
"""

from django.templatetags.static import static

from website.landing import SHOTS

#: Posts a proprietor reads: "Still working this out by hand every term?" under the answer.
PROPRIETOR = frozenset({
    "sss-waec-grading-broadsheet-nigerian-secondary-schools",
    "ogun-state-ministry-report-card-template-secondary-schools",
})

BEST_SOFTWARE = "best-school-management-software-nigeria"


def shots(slug):
    """The demo school's screenshots under a post, as the solution pages draw them."""
    if slug != BEST_SOFTWARE:
        return []
    pictures = []
    for name in ("broadsheet", "chain"):
        shot = SHOTS[name]
        (small, small_width), (large, large_width) = shot.files
        pictures.append({
            "src": static(small),
            "srcset": f"{static(small)} {small_width}w, {static(large)} {large_width}w",
            "width": shot.width,
            "height": shot.height,
            "alt": shot.alt,
        })
    return pictures


def faq(slug, price):
    """A post's questions, drawn on the page and given as FAQPage data from this one list. Plain text.

    `price` is what a school pays after its first term (`website.price.both`).
    """
    if slug != BEST_SOFTWARE:
        return []
    return [
        ("How much does school management software cost in Nigeria?",
         "Prices differ from one product to another. Classnode's price is this: the first term is free, "
         f"then {price}, with no setup fee."),
        ("Can teachers enter scores on their phones?",
         "Yes. Teachers enter CA and exam scores in the browser on a phone. If the network drops, the "
         "scores stay on the phone and send when the connection comes back."),
        ("Can we try it for a full term before paying?",
         "Yes. A school's first term on Classnode is free, and there is no setup fee."),
        ("Can we use our own grading scale?",
         "Yes. Classnode starts with the WAEC nine point scale from A1 to F9. If your school grades "
         "differently, tell us when we set up your school and we will set your own bands."),
    ]
