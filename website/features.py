"""What Classnode does today: the one list the public site draws from.

The homepage's price card, the pricing page, the FAQ's feature answers and
`/llms.txt` all read `GROUPS` and nothing else, so a feature is written once:
a name, one plain line and, where there is more to say, a detail.

**Only what is live.** A feature is added here the day it ships and not before.
Nothing here is labelled "coming soon", and a test refuses the words anywhere on
the public site. Custom domains and a school's own email domain are not built yet
and are not listed (`docs/website.md`).

The homepage's price card keeps to the features marked `home`, so its list stays the
length it was designed at; every other reader of the list has them all.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Feature:
    key: str
    name: str
    line: str
    detail: str = ""
    #: The solution page that says more, by route name (`website.landing`). The pricing page links it.
    page: str = ""
    #: Whether the homepage's price card names it.
    home: bool = True


#: (heading, features). The headings are the pricing page's groups, in its order.
GROUPS = [
    ("Results and report cards", [
        Feature(
            "results", "Results",
            "CA and exam scores go in once. Totals, averages, grades and class positions are "
            "worked out for you.",
            "Class positions follow your school's tie rule. A paper that has not been marked shows as \"-\", "
            "never as zero. Results go through the school's approval chain before release, and are "
            "locked after release.",
            page="site-result-computation",
        ),
        Feature(
            "report-cards", "Report cards",
            "Standard, Ogun State and Oyo State report cards, with a whole class printed as one PDF.",
            "A preview stamp shows on every card until release. The master "
            "broadsheet opens on screen, as a PDF and in Excel.",
        ),
    ]),
    ("Tests", [
        Feature(
            "cbt", "CBT",
            "Computer-based tests, set by your teachers and marked by the computer.",
            "Teachers keep question banks for each subject and class. The principal or vice "
            "principal approves a test before it opens. Students sit it on a phone or a computer, "
            "on a JAMB-style screen with a timer, a question grid, flag for review and a "
            "calculator. A test can be UTME-style practice or WASSCE-style objectives. "
            "Answers survive a network drop or a power cut. Scores are sent into CA, "
            "and results are released to students and parents. Teachers get item analysis.",
            page="site-cbt",
        ),
    ]),
    ("Fees, registers and parents", [
        Feature(
            "fees-and-registers", "Fees, attendance and registers",
            "Each child has their own fee account, you see what is still owed, and class teachers "
            "take the register on their phones.",
            "The register and score entry keep working when the network drops, and send when it "
            "comes back.",
            page="site-fees",
        ),
        Feature(
            "money-reports", "Income and expenses",
            "The bursar records each expense with its receipt, and the proprietor sees money received, money "
            "spent and who still owes.",
            "Reports download as CSV files, and the debtor list prints one class to a page.",
            page="site-accounting", home=False,
        ),
        Feature(
            "parents", "Parents",
            "Parents see their children's released results and report cards online.",
            "A parent can also use the result checker, with the PIN on a paper slip.",
            page="site-school-result-checker",
        ),
        Feature(
            "file-share", "Files for staff and parents",
            "Send a circular, a scheme of work or holiday work to staff or to a class's parents, and see who "
            "has opened it.",
            home=False,
        ),
    ]),
    ("The school office", [
        Feature(
            "admissions", "Online admissions",
            "Parents apply on your school's address from a phone, and an accepted child joins the class list "
            "without being typed in again.",
            "The office invites, offers and prints the offer letter.",
            page="site-admissions", home=False,
        ),
        Feature(
            "timetable", "Timetable",
            "No teacher, class or room is booked twice, and the lessons you do not place by hand are filled in "
            "for you.",
            "Teachers see their own week on a phone, and parents see their child's class.",
            page="site-timetable", home=False,
        ),
        Feature(
            "id-cards", "Student ID cards",
            "A class's cards print ten to an A4 sheet, front and back.",
            "A code on each card shows whether it is still valid.",
            page="site-id-cards", home=False,
        ),
    ]),
    ("Your school, under its own name", [
        Feature(
            "portal", "Your school's own portal",
            "The school's crest, name and colours are on the sign-in and on every page.",
            "Your school signs in at its own address, such as school.classnode.co.",
        ),
        Feature(
            "app", "Installable app",
            "Staff and parents add the school's own app to the home screen of a phone or "
            "computer.",
            "No app store is needed.",
            page="site-app",
        ),
        Feature(
            "school-website", "School website",
            "The school's own website, in the Modern Campus theme with the school's colours and "
            "a slideshow.",
            "Up to 20 pages in all, the six standard ones and 14 of your own, with pictures, albums, "
            "a hero video and a map. The editor shows a preview, and the principal approves a "
            "change before it goes live.",
            page="site-school-website",
        ),
        Feature(
            "sections", "Nursery, primary and secondary",
            "One login for every section your school runs, each with its own classes and subjects.",
            "Primary prints the Standard report card, filled in by the class teacher. Nursery has no report card.",
            page="site-nursery-primary", home=False,
        ),
    ]),
    ("Fast and safe", [
        Feature(
            "fast", "Fast on slow networks and phones",
            "Pages are kept light, so they open quickly on a cheap phone and a slow connection.",
        ),
        Feature(
            "backups", "Nightly off-site backups",
            "The database is backed up every night, to a place away from the server.",
        ),
    ]),
]

#: Every feature, in the order the pricing page draws them.
FEATURES = [feature for _, features in GROUPS for feature in features]

#: The homepage's price card.
HOME_FEATURES = [feature for feature in FEATURES if feature.home]

_BY_KEY = {feature.key: feature for feature in FEATURES}


def feature(key):
    """The feature called `key`. A typo is an error, not a blank on a public page."""
    return _BY_KEY[key]


def groups():
    """`GROUPS` as a template draws them: a heading and its features."""
    return [{"heading": heading, "items": items} for heading, items in GROUPS]
