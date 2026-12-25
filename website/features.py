"""What Classnode does today: the one list the public site draws from.

The homepage's price card, the pricing page, the FAQ's feature answers and
`/llms.txt` all read `GROUPS` and nothing else, so a feature is written once:
a name, one plain line and, where there is more to say, a detail.

**Only what is live.** A feature is added here the day a school can use it from its
own pages, and not before. Nothing here is labelled "coming soon", and a test refuses
the words anywhere on the public site. Custom domains and a school's own email domain
are not built yet and are not listed, and neither is anything the code can do and no
page of a school's can (`docs/website.md`, "The features").

The homepage's price card keeps to the features marked `home`, so its list stays the
length it was designed at, and the FAQ's one-paragraph answer to those marked `main`,
so it can be read in one breath. Every other reader of the list has them all, the
pricing page above all: it is where a school looks to see what the price covers.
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
    #: Whether "What does Classnode do" on `/faq/` names it (`website.views.faq_page`).
    main: bool = True


def _more(key, name, line, detail="", page=""):
    """A feature for the full list alone: the price card and that answer leave it out."""
    return Feature(key, name, line, detail, page, home=False, main=False)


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
        _more(
            "broadsheets", "Broadsheets",
            "Every student, subject, total, average and position in one table for each class, and a page that "
            "compares your classes.",
        ),
        _more(
            "grades", "Your own grades and positions",
            "Set the letters, the mark each one starts from and its remark, and choose what position follows "
            "a tie.",
        ),
        _more(
            "remarks", "Remarks and ratings",
            "The class teacher and the principal each write a remark, and you can switch on ratings for conduct "
            "and skills.",
        ),
        _more(
            "promotion", "End-of-year promotion",
            "Each student's average for the year is set against your school's pass mark.",
            "The principal decides who moves up, then every class moves in one step.",
        ),
        _more(
            "ca-files", "National CA, WAEC CASS and NECO BECE sheets",
            "Approved CA downloads in Excel or CSV for the national CA upload, after a check of what is missing.",
            "CA over three years comes out as one sheet, for WAEC CASS or NECO BECE entry.",
        ),
    ]),
    ("Tests and homework", [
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
        _more(
            "question-banks", "Question banks",
            "Questions are kept by subject and class, with pictures, maths and chemistry formulas.",
            "Pick them for a test by hand, by topic or at random.",
        ),
        _more(
            "invigilation", "Live invigilation",
            "See who is writing, who is offline and how long each student has left.",
            "Exam slips with each student's PIN print a class at a time.",
        ),
        _more(
            "assignments", "Assignments",
            "Teachers set work for a class, and students or their parents send in a photo, a PDF or a typed answer.",
            "The teacher marks it on Classnode, returns it, and can send the marks into CA.",
        ),
        _more(
            "notes", "Class notes",
            "A teacher posts a note to a class, with files or pictures, for students and parents to read at home.",
            "Nursery classes get home activities the same way.",
        ),
    ]),
    ("Fees, registers and parents", [
        Feature(
            "fees-and-registers", "Fees, attendance and registers",
            "Each child has their own fee account, you see what is still owed, and class teachers "
            "take the register on their phones.",
            page="site-fees",
        ),
        _more(
            "billing", "Bills, discounts and receipts",
            "Bill a whole class at once, give a discount child by child, and print or email a numbered receipt "
            "for every payment.",
        ),
        Feature(
            "money-reports", "Income and expenses",
            "The bursar records each expense with its receipt, and the proprietor sees money received, money "
            "spent and who still owes.",
            "Reports download as CSV files, and the debtor list prints one class to a page.",
            page="site-accounting", home=False,
        ),
        _more(
            "daily-summary", "Daily money summary",
            "An email each day, to the staff your school chooses, says what was collected and billed the day "
            "before.",
        ),
        _more(
            "absences", "Absences",
            "A list shows who is away too often, by the limit your school sets.",
            "Days present and absent are counted for the report card.",
            page="site-attendance",
        ),
        Feature(
            "parents", "Parents",
            "Parents see their children's released results and report cards online.",
            "A parent can also use the result checker, with the PIN on a paper slip.",
            page="site-school-result-checker",
        ),
        _more(
            "emails", "Emails to parents",
            "The receipt when a payment is recorded, and a message when a child is marked absent.",
            "Your school switches each one on.",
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
        _more(
            "records", "Class lists and student records",
            "Bring in a class or the whole school from an Excel or CSV file, with every row checked first.",
            "Each record holds the photo, guardians, date of birth and NIN, and a list shows what is missing.",
        ),
        _more(
            "staff", "Staff, and who teaches what",
            "Invite staff by email, or share one link and approve the teachers who join.",
            "The principal says who teaches what, and teachers then enter scores for those classes only.",
        ),
        _more(
            "dashboards", "A home page for each role",
            "The principal opens on fees, attendance and results to approve, a teacher on their own class, and "
            "the bursar on the money.",
        ),
        _more(
            "setup", "Guided setup",
            "Three steps make your term, classes and subjects, add your students and bring in your teachers.",
            "A school on the Oyo State report card can load the state's calendar too.",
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
        _more(
            "offline", "Works when the network drops",
            "The register and score entry keep working when the network drops, and send when it "
            "comes back.",
        ),
        Feature(
            "backups", "Nightly off-site backups",
            "The database is backed up every night, to a place away from the server.",
        ),
        _more(
            "roles", "Each person sees only their own part",
            "Teachers see nothing about fees, only the principal releases results, and a parent sees only "
            "their own children.",
        ),
        _more(
            "fee-log", "A record of every payment",
            "A payment is never edited or deleted, only reversed with a reason, and the fee log keeps who "
            "recorded it and when.",
        ),
    ]),
]

#: Every feature, in the order the pricing page draws them.
FEATURES = [feature for _, features in GROUPS for feature in features]

#: The homepage's price card.
HOME_FEATURES = [feature for feature in FEATURES if feature.home]

#: What the FAQ's one-paragraph answer names.
MAIN_FEATURES = [feature for feature in FEATURES if feature.main]

_BY_KEY = {feature.key: feature for feature in FEATURES}


def feature(key):
    """The feature called `key`. A typo is an error, not a blank on a public page."""
    return _BY_KEY[key]


def groups():
    """`GROUPS` as a template draws them: a heading and its features."""
    return [{"heading": heading, "items": items} for heading, items in GROUPS]
