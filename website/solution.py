"""What a solution page is made of: its sections, its screenshots, and the page itself.

The pages are data. `website.landing` holds the first eight and draws them all; the school
office's and the whole school's are in `website.landing_office` and `website.landing_school`.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Shot:
    """A screenshot: its two files (1x and 2x), its size at 1x, and what it shows."""

    name: str
    alt: str
    width: int
    height: int
    #: "desk" is drawn in the browser frame, "phone" in the phone frame.
    frame: str = "desk"

    @property
    def files(self):
        small, large = (self.width, self.width * 2)
        return (f"website/shots/{self.name}-{small}.webp", small), (f"website/shots/{self.name}-{large}.webp", large)


@dataclass(frozen=True)
class Section:
    """One h2 and what is under it.

    `body` is paragraphs, written in HTML (a link or a `<b>` at most). `points`
    is a list drawn after them, `table` a comparison drawn after that as
    (header, rows), and `shot` a key of `SHOTS` drawn beside the words.
    """

    heading: str
    body: tuple = ()
    points: tuple = ()
    table: tuple = ()
    shot: str = ""
    after: tuple = ()
    #: A drawing beside the words (`website/parts/art/`, `scripts/site_art.py`), in place of a screen: on a
    #: panel that runs off the side of the screen, or on a tile of its own (`tile`).
    art: str = ""
    tile: bool = False
    #: Whether the points are steps, in order, down a line, or faults, marked with a cross and not a tick.
    steps: bool = False
    faults: bool = False


@dataclass(frozen=True)
class Note:
    """A plain heading and words under the hero, and a link to a blog post.

    The link is drawn only while the post is published (`website.views.landing`),
    so the page never points at an address that answers 404.
    """

    heading: str
    text: str
    link: str
    slug: str


@dataclass(frozen=True)
class Landing:
    name: str
    path: str
    keyword: str
    title: str
    description: str
    h1: str
    lead: str
    sections: tuple
    faq: tuple
    related: tuple
    #: The last band's heading and line.
    closing: str = "Start your free first term."
    closing_line: str = "Leave your details and we will call you within two working days to set up your school."
    #: The pricing page also draws the price card and everything in the price.
    pricing: bool = False
    nav: str = ""
    #: A short block under the hero for a reader who is not the school: `Note`, or None.
    note: object = None
    #: The first screen's drawing (`website/parts/art/`), and whether it is a place, drawn across the whole
    #: width under the words rather than beside them.
    art: str = ""
    place: bool = False
    #: Who the page is for, in the small line under its buttons, and the price they pay, in the line above it:
    #: `{price}` is secondary's, `{pupil_price}` nursery and primary's, `{prices}` both.
    audience: str = "For Nigerian secondary schools"
    price: str = "{price}"

    @property
    def art_file(self):
        return art_file(self.art)


def art_file(name):
    """The template part of the drawing `name` (`scripts/site_art.py` writes them)."""
    return f"website/parts/art/{name}.html" if name else ""
