"""The Ibadan and Oyo State pages: a hub at `/ibadan/` and three pages under it.

Drawn by one template, `website/local.html` (the solution pages' look with Ibadan
itself across the first screen, numbered callouts on a screenshot, one large
statement, a comparison table, an open list of questions and a sticky call to
action on a phone), from the list at the bottom of this file.
`website.views.local_page` is the one view.

Each page opens with a plain answer under its h1: two or three sentences that
say what Classnode is, who it is for in Ibadan and Oyo State, and the price,
written as facts an AI answer can quote. The same facts are on `/facts/`, in
`/llms.txt` and in the structured data, and `website/tests/test_local.py` holds
them equal.

**Only what is live.** Every feature named here is one `website.features` lists,
or a detail of one the code has today (`docs/cbt.md`, `docs/positions.md`,
`docs/broadsheet.md`, `docs/class-print.md`, `schoolsite/`). The owner's service
terms, not code: a school is set up within 48 hours of sending its student list,
and its staff are trained in person; in person setup and training are available
in Ibadan and across Oyo State. No school is named, and nothing says how many
schools use Classnode or what they think of it. The case study (`case_study`) is
drawn only when the owner turns it on, with a school's written permission.

The writing rules are the solution pages' (`website.landing`): no en or em dash,
no exclamation mark, a question mark only in a question, none of the banned
words. The price is `{figure}` and `{price}`, filled in on every request.
"""

from dataclasses import dataclass
from datetime import date

from django.conf import settings
from django.templatetags.static import static
from django.utils.safestring import mark_safe

from .landing import SHOTS as LANDING_SHOTS, Shot, art_file, fill

#: The day each page was first published, and the day its words last changed. A
#: page prints its `modified` as "Last updated", the WebPage gives both, and the
#: sitemap's `<lastmod>` is the same day (`website.views.LASTMOD`, which reads it).
#: `MODIFIED` is the day of a page that has not changed since; a page that has
#: changed gives its own.
PUBLISHED = "2026-12-06"
MODIFIED = "2026-12-15"
#: The day the result computation page said a school chooses what follows a tie.
TIE_CHOICE_ADDED = "2026-12-23"
#: The day the hub gave nursery and primary's own price beside secondary's.
PUPIL_PRICE_ADDED = "2026-12-24"

#: The places the pages name. Text only: there is no office in any of them.
CITIES = ("Ibadan", "Ogbomoso", "Oyo", "Iseyin", "Saki")
REGION = "Oyo State"

#: The screenshots these pages show beyond the solution pages' own (`website.landing.SHOTS`).
#: All from the Crestfield demo. The website's two are cut by `scripts/local_shots.py` from full-page
#: shots of the sales demo's website, keeping only sections with no photo and no address.
SHOTS = {
    **LANDING_SHOTS,
    "website-desk": Shot(
        "ibadan-website-desk",
        "The home page of Crestfield College (Demo), a demo school's website made with Classnode: its menu "
        "with Admissions and Sign in, the school's facts in its colours, the admissions panel and the Check a "
        "result button.",
        640, 378,
    ),
    "website-phone-top": Shot(
        "ibadan-website-phone",
        "The same demo school's website on a phone: its menu button, the school's facts, the admissions panel, "
        "and the Check a result button that opens the result checker.",
        300, 668, "phone",
    ),
}


@dataclass(frozen=True)
class Callout:
    """A numbered mark on a screenshot: where it sits (per cent across and down) and what it points at."""

    x: float
    y: float
    text: str


@dataclass(frozen=True)
class Part:
    """One h2 and what is under it, in the order drawn.

    `body` and `after` are paragraphs in HTML; `roles` and `cards` are h3s with a
    line and a small drawing each: (h3, line, drawing), and `cards` link to a page:
    (h3, href, line, drawing); `steps` is a numbered list of (title, line), and
    `features` the same with nothing numbered, because their order means nothing;
    `shot` and `callouts` are a screenshot with numbered marks and the list that
    explains them; `screen` is a screenshot with none; `table` is (header, rows)
    drawn as a comparison; `sources` are the news reports a fact rests on, linked
    and visible. `art` is a drawing beside the words (`website/parts/art/`): on a panel
    that runs off the side of the screen, or on a tile of its own (`tile`), or,
    with steps, under the heading.
    """

    heading: str
    body: tuple = ()
    roles: tuple = ()
    cards: tuple = ()
    steps: tuple = ()
    features: tuple = ()
    shot: str = ""
    callouts: tuple = ()
    screen: str = ""
    art: str = ""
    tile: bool = False
    table: tuple = ()
    sources: tuple = ()
    after: tuple = ()
    id: str = ""
    #: A blog post to read next: (slug, link words), linked only while it is published.
    post: tuple = ()


@dataclass(frozen=True)
class LocalPage:
    name: str
    path: str
    #: The breadcrumb's last step and the footer's name for the page.
    short: str
    keyword: str
    title: str
    description: str
    h1: str
    #: Two or three sentences under the h1: what Classnode is, who it is for here, the price.
    answer: str
    #: The first screen's drawing (`website/parts/art/`): Ibadan, with the page's own thing standing in it.
    art: str
    parts: tuple
    statement: str
    faq: tuple
    #: The national page this one is the local twin of, and the sibling it links to.
    twin: str = ""
    sibling: str = ""
    #: The Service the page offers (child pages only).
    service_type: str = ""
    #: Where it is for, in the words a school searches: it opens the date line under the buttons.
    where: str = "Ibadan and Oyo State"
    modified: str = MODIFIED


# The hub's three child pages, by route name, in the order the hub's cards draw them.
CHILDREN = ("site-ibadan-cbt", "site-ibadan-results", "site-ibadan-website")

#: The Oyo State report sheet (`docs/oyo-template.md`), on the hub and the results page.
OYO_SHEET = Part(
    "Oyo State report sheet",
    body=(
        "Classnode prints the Oyo State report sheet. A school chooses it in setup, and CA is six scores of 10 "
        "each: attendance, notebooks, Open Day, textbooks, school test and teacher test.",
        "The CA out of 60 is halved to 30, with half marks kept exactly, so 51 out of 60 is 25.5. The exam is "
        "out of 70.",
        "The class teacher enters the Open Day mark once for each student. A school can also choose to fill the "
        "attendance mark from the register.",
        "On the third term, the sheet shows the cumulative average and the promotion status, which the "
        "principal sets.",
    ),
    post=("oyo-state-continuous-assessment-ca-60-to-30", "How the Oyo State CA of 60 becomes 30"),
    art="oyo",
    id="oyo-state-report-sheet",
)

PAGES = (
    LocalPage(
        name="site-ibadan",
        path="/ibadan/",
        short="Ibadan",
        keyword="school management software in Ibadan",
        title="School management software in Ibadan | Classnode",
        description="School management software in Ibadan and Oyo State: results, CBT, fees and a school "
                    "website, set up in 48 hours. First term free. Classnode.",
        h1="School management software in Ibadan and across Oyo State",
        answer="Classnode is school management software for private secondary schools in Ibadan and across "
               "Oyo State, made by Classnode Edtech Limited. It runs results and report cards, CBT, fees, "
               "registers and the school's own website, and an Ibadan school is set up within 48 hours of "
               "sending its student list, with staff trained in person. The first term is free, then "
               "{figure} per student, per term, with no setup fee.",
        art="ibadan",
        modified=PUPIL_PRICE_ADDED,
        parts=(
            Part(
                "What Classnode does for a secondary school in Ibadan",
                body=(
                    "Classnode puts the work that fills a term in one place: CA and exam scores, broadsheets "
                    "and class positions, report cards, CBT tests, fee records, the daily register and the "
                    "school's own website. Teachers use the phones they already carry, in the browser, with "
                    "nothing to install.",
                    "It is built for JSS 1 to SSS 3, for the three terms of a session, and for the way a school "
                    "in Oyo State runs its results: subject teachers enter scores, the class teacher checks the "
                    "class, and the principal approves before anything goes home.",
                ),
                roles=(
                    ("For proprietors",
                     "See what has been collected against what is expected this term, how many students owe, "
                     "and which classes are still waiting for results, without a phone call.", "role-proprietor"),
                    ("For principals",
                     "Approve each class's result, or send it back with a reason. Nothing reaches a parent "
                     "until you release it, and released results are locked.", "role-principal"),
                    ("For bursars",
                     "Every child has their own fee account. Record each payment against it, print receipts, "
                     "and see at a glance who still owes.", "role-bursar"),
                ),
                screen="home",
            ),
            Part(
                "Classnode for Ibadan schools, one job at a time",
                body=("Most schools start with the job that costs them the most evenings. Each page below says "
                      "how that job works in Classnode, in plain words.",),
                cards=(
                    ("CBT software for schools in Ibadan", "/ibadan/cbt-software-for-schools/",
                     "How a CBT test runs, the devices it needs, and where WAEC's move to computer-based "
                     "exams fits.", "mini-cbt"),
                    ("Result computation software in Ibadan", "/ibadan/result-computation-software/",
                     "From CA and exam scores to the broadsheet, class positions and a printed report card "
                     "for every student.", "mini-results"),
                    ("School website design in Ibadan", "/ibadan/school-website-design/",
                     "A website for your school with the portal, the result checker and an admissions page "
                     "built in.", "mini-website"),
                ),
            ),
            Part(
                "The principal's view of a term's results",
                body=("This is the results page of Crestfield Demo College, a demo school with made-up students. "
                      "Every class is on one list, with where its result has got to.",),
                shot="chain",
                callouts=(
                    Callout(72.5, 25, "Each class shows where its result is: checked by the vice principal, "
                                    "waiting for you, or released."),
                    Callout(27, 34, "Approve a class, or send it back to the class teacher with a reason."),
                    Callout(54, 29, "Print the whole class's report cards as one PDF."),
                    Callout(76, 75, "Released results are locked, and parents can check them with a PIN slip."),
                ),
            ),
            OYO_SHEET,
            Part(
                "How an Ibadan school starts on Classnode",
                art="two-days",
                steps=(
                    ("Send your student list",
                     "Send your class lists, staff and fee items, as an Excel or CSV file if you have one."),
                    ("Set up within 48 hours",
                     "Within 48 hours of receiving your student list, your classes, students and staff are in, "
                     "with your papers for the term, your grading scale, your report card and your fee items. "
                     "You check it before anyone is trained."),
                    ("Staff trained in person",
                     "At your school, in small groups, on the phones teachers already carry: registers and "
                     "scores for teachers, approvals for the principal, fees for the bursar and PIN slips for "
                     "the office."),
                    ("Your first term is free",
                     "You use everything for a whole term before you pay anything. From the second term it is "
                     "{figure} per student, per term."),
                ),
            ),
            Part(
                "What Classnode costs a school in Oyo State",
                body=(
                    "The first term is free. After that Classnode is {both}, and there "
                    "is no setup fee. Staff and parent logins are not charged, and CBT, the result checker and "
                    "the school website are in the same price.",
                    "For a secondary school of 300 students that is {term300} a term, or {first300} for the whole "
                    "first session, because its first term is free. The full tables are on the "
                    '<a href="/pricing/">Classnode pricing page</a>.',
                ),
            ),
            Part(
                "Schools across Oyo State",
                art="oyo-towns",
                tile=True,
                body=(
                    "Classnode works for secondary schools anywhere in Oyo State with a phone signal. A school "
                    "in Ibadan, Ogbomoso, Oyo, Iseyin or Saki gets the same software, the same price, and the "
                    "same support by WhatsApp and email, Monday to Friday.",
                    "Setup and staff training in person are available in Ibadan and across Oyo State. "
                    "Classnode Edtech Limited is based in {location}.",
                ),
                id="oyo",
            ),
        ),
        statement="Results day should be a printing job, not a week of arithmetic in the staff room.",
        faq=(
            ("What is the best school management software for schools in Ibadan?",
             "The best choice is the one your teachers will use every day. For a private secondary school in "
             "Ibadan that usually means software that works on a phone, copes with a weak network and prints "
             "the report card your school uses. Classnode is built for that: results and report cards, CBT, "
             "fees, registers and a school website, for {figure} per student, per term after a free first term."),
            ("How much does Classnode cost for a school in Oyo State?",
             "The first term is free. After that Classnode is {both}, with no setup fee. "
             "The price is the same in Ibadan, Ogbomoso, Oyo, Iseyin, Saki and everywhere else in Nigeria."),
            ("How long does it take to set up Classnode in an Ibadan school?",
             "Classnode sets up an Ibadan school within 48 hours of receiving its student list, then trains the "
             "staff in person at the school."),
            ("Does Classnode work for schools outside Ibadan?",
             "Yes. Classnode works for secondary schools across Oyo State and the rest of Nigeria. In person "
             "setup and training are available in Ibadan and across Oyo State, and support is by WhatsApp and "
             "email, Monday to Friday."),
            ("Who makes Classnode?",
             "Classnode is made by Classnode Edtech Limited, based in {location}. Its email address is "
             "{email}."),
        ),
    ),
    LocalPage(
        name="site-ibadan-cbt",
        path="/ibadan/cbt-software-for-schools/",
        short="CBT software",
        keyword="CBT software for schools in Ibadan",
        title="CBT software for schools in Ibadan | Classnode",
        description="CBT software for schools in Ibadan and Oyo State: your own tests on phones or computers, "
                    "marked for you and sent to CA. First term free. Classnode.",
        h1="CBT software for schools in Ibadan, ready for computer-based exams",
        answer="Classnode is school management software with CBT built in, for private secondary schools in "
               "Ibadan and across Oyo State. Teachers set tests from their own question banks, students sit "
               "them on a phone or a computer, and the computer marks them and can send the scores into CA. "
               "The first term is free, then {figure} per student, per term, with no setup fee.",
        art="ibadan-cbt",
        twin="site-cbt",
        sibling="site-ibadan-results",
        service_type="Computer-based test (CBT) software for secondary schools",
        parts=(
            Part(
                "Why schools in Ibadan are looking at CBT now",
                art="utme",
                body=(
                    "WAEC has been moving the WASSCE for school candidates to computer-based testing. In 2026 "
                    "schools could still choose between computer-based and paper papers, and WAEC has said the "
                    "full move to CBT is where it is going.",
                    "In Oyo State, the government announced in February 2026 plans to procure more than 60,000 "
                    "laptops for public senior secondary schools, to prepare for WAEC's computer-based exams. "
                    "The reports said the cost was still being worked out.",
                    "For a private school in Ibadan, it helps if a timed test on a screen is not new to your "
                    "students on the day. Classnode lets you run your own class tests and CA tests that way, "
                    "every term, from JSS 1. Classnode's tests are your school's own: Classnode does not supply "
                    "WAEC questions and is not connected to WAEC.",
                ),
                sources=(
                    ("Oyo to procure 60,000 laptops for WAEC CBT transition", "Leadership",
                     "https://leadership.ng/oyo-to-procure-60000-laptops-for-waec-cbt-transition/"),
                    ("WASSCE: WAEC assures inclusive full computer-based exam, sets 2026 deadline", "ThisDay",
                     "https://www.thisdaylive.com/2025/11/21/wassce-waec-assures-inclusive-full-computer-based-exam-sets-2026-deadline"),
                ),
            ),
            Part(
                "How a CBT exam runs in Classnode, step by step",
                art="slips-exam",
                steps=(
                    ("Teachers write the questions",
                     "Each subject teacher keeps a question bank for their subject and class: multiple choice "
                     "questions with options A to D, and pictures where a question needs one."),
                    ("The test is set and approved",
                     "The teacher sets the length, when it opens and closes, and whether questions and options "
                     "are shuffled for each student. The principal or vice principal approves it before it opens."),
                    ("Students get exam PIN slips",
                     "The principal, an exam officer or the administrator prints PIN slips for a class. A student "
                     "signs in with the test code, their admission number and their PIN."),
                    ("Students sit the test",
                     "On a JAMB-style screen with a timer, a question grid, flag for review and a calculator. "
                     "Each answer is saved the moment it is chosen."),
                    ("The computer marks it",
                     "Scores are ready when the test closes. Teachers get item analysis, to see which questions "
                     "most of the class missed."),
                    ("Scores go into CA",
                     "The teacher sends the scores into a CA column, and they reach report cards through your "
                     "school's normal approval chain. A student who did not sit gets no mark, never a zero."),
                ),
            ),
            Part(
                "The screen a student sees",
                body=("A JSS 2 Mathematics test at Crestfield College (Demo), a demo school. Every name on it is "
                      "made up.",),
                shot="sit",
                callouts=(
                    Callout(44, 6, "The time left. The server keeps the time, so changing the computer's clock "
                                   "adds nothing."),
                    Callout(54.5, 20, "Flag a question to come back to it before submitting."),
                    Callout(71, 17, "The question grid shows what is answered, not answered and flagged."),
                    Callout(71, 51.5, "A calculator, for the tests where the teacher allows one."),
                    Callout(29.5, 75, "Each answer is kept on the device and sent to the server, so a network drop "
                                    "does not lose it."),
                ),
            ),
            Part(
                "What you need to run CBT, honestly",
                screen="sit-phone",
                body=("CBT does not need a new computer lab, but it does need devices and a little planning. "
                      "This is what Classnode asks of an Ibadan school.",),
                table=(
                    ("What Classnode needs",),
                    (
                        ("Devices", "One phone or computer for each student sitting at the same time. A class "
                                    "can sit in turns if you have fewer."),
                        ("Browser", "Chrome, on Android or a computer. On Safari, Classnode shows a warning first."),
                        ("Internet", "A connection to start the test and to submit it. If the network drops in "
                                     "between, the student keeps answering and the answers send when it is back."),
                        ("Power", "If a computer goes off, the student signs in again, on the same or another "
                                  "computer, and carries on with the time left."),
                        ("A late answer", "Answers saved before time are accepted for 2 minutes after the end, "
                                          "or up to 5 if your school sets it. Later than that they are refused."),
                        ("A lab", "Not required. A class can sit on phones in its own classroom."),
                    ),
                ),
                after=(
                    "What Classnode does not do: it does not set WAEC, NECO or JAMB papers. A teacher can set a test "
                    "as UTME-style practice, of up to four subjects on one timer, or as WASSCE-style objectives, "
                    "of one subject, with a calculator only if the teacher allows it. Students can also practise on the free "
                    '<a href="/tools/cbt-practice/">Classnode CBT practice</a>.',
                    "Read the national guide to "
                    '<a href="/cbt-software-for-schools/">CBT software for schools in Nigeria</a>, or see how '
                    '<a href="/ibadan/result-computation-software/">result computation for Ibadan schools</a> '
                    "takes CBT scores on to report cards.",
                ),
            ),
        ),
        statement="A student who has sat ten timed tests on a screen walks into a computer-based exam with one "
                  "thing less to worry about.",
        faq=(
            ("What is the best CBT software for secondary schools in Ibadan?",
             "Look for software that runs your own tests on the devices you have, keeps answers through network "
             "drops and power cuts, and puts scores into CA without retyping. Classnode does those things, and "
             "CBT is in the same price as results, fees and registers: {figure} per student, per term after a "
             "free first term."),
            ("Can Classnode prepare our students for WAEC CBT?",
             "Classnode lets students sit your school's own timed tests on a screen with a timer, a question "
             "grid and a calculator, every term. A teacher can set a test as WASSCE-style objectives, of one "
             "subject, or as UTME-style practice, of up to four subjects on one timer. Classnode does not "
             "supply WAEC questions and is not connected to WAEC."),
            ("Do we need a computer lab for CBT in Classnode?",
             "No. Students can sit a Classnode test on a phone or a computer with Chrome. You need one device "
             "for each student sitting at the same time."),
            ("What happens if there is a power cut during a Classnode CBT test?",
             "Answers already chosen are saved. The student signs in again on the same or another computer and "
             "carries on with the time left."),
            ("Does CBT cost extra in Classnode?",
             "No. CBT is in the price: the first term free, then {figure} per student, per term, with no setup "
             "fee."),
        ),
    ),
    LocalPage(
        name="site-ibadan-results",
        path="/ibadan/result-computation-software/",
        short="Result computation",
        keyword="result computation software in Ibadan",
        title="Result computation software in Ibadan | Classnode",
        description="Result computation software in Ibadan: CA and exam scores to broadsheets, class positions "
                    "and report cards. First term free. Classnode.",
        h1="Result computation software in Ibadan for CA, broadsheets and report cards",
        answer="Classnode is result computation software for private secondary schools in Ibadan and Oyo State: "
               "teachers enter CA and exam scores once, and Classnode works out totals, averages, grades, class "
               "positions and the broadsheet, then prints every report card. It is made by Classnode Edtech "
               "Limited. The first term is free, then {figure} per student, per term, with no setup fee.",
        art="ibadan-results",
        modified=TIE_CHOICE_ADDED,
        twin="site-result-computation",
        sibling="site-ibadan-cbt",
        service_type="Result computation and report card software for secondary schools",
        parts=(
            Part(
                "The results day problem in an Ibadan school",
                art="wrong",
                body=(
                    "Every term ends the same way. Subject teachers hand in CA and exam scores on paper or in "
                    "their own spreadsheets. The class teacher copies them into one broadsheet, adds them up, "
                    "works out averages and positions, and writes the report cards by hand or types them one "
                    "by one.",
                    "One wrong formula, one score in the wrong row, or one paper still unmarked, and the whole "
                    "class has to be checked again. Report cards go home late, parents ask why, and the "
                    "principal signs a pile of cards with no time to read them. Classnode takes the arithmetic "
                    "off the staff room table and leaves the checking to people.",
                ),
            ),
            Part(
                "How Classnode computes results and prints report cards",
                art="printer",
                screen="report",
                steps=(
                    ("Scores go in once",
                     "Each subject teacher enters CA and exam scores for their own classes, on a phone or a "
                     "computer, out of the totals your school sets. Score entry keeps working when the network "
                     "drops."),
                    ("Classnode does the arithmetic",
                     "Totals, averages, grades from your grading scale, subject positions and class positions. "
                     "Students on the same average share a position, and your school chooses what follows. A "
                     "paper not yet marked shows as \"-\", never as zero."),
                    ("The broadsheet builds itself",
                     "The master broadsheet for each class opens on screen, and downloads as an A3 or A4 PDF "
                     "and as an Excel file, with every subject, total, average and position."),
                    ("The class is checked and approved",
                     "The class teacher submits, the vice principal checks, and the principal approves or sends "
                     "it back with a reason."),
                    ("Report cards print as one PDF",
                     "Print the whole class's report cards as one PDF, with the class teacher's and the "
                     "principal's remarks. A preview stamp shows on every card until the results are released."),
                    ("Released and locked",
                     "Once the principal releases a class its results are locked. Parents see them online, or "
                     "with the result checker and a PIN slip."),
                ),
            ),
            OYO_SHEET,
            Part(
                "Reading a Classnode broadsheet",
                body=("The broadsheet for JSS 2A at Crestfield Demo College, a demo school. The students and "
                      "their scores are made up.",),
                shot="broadsheet",
                callouts=(
                    Callout(20.5, 31.6, "Released: these are the figures that went home, and they do not change."),
                    Callout(32.5, 37.6, "How many students are ranked, so a missing score is seen before results go "
                                    "out."),
                    Callout(23.5, 53, "Class position. Two students on the same average share 2nd, and the next is "
                                    "3rd."),
                    Callout(53.5, 53, "Each subject's score, with the student's position in that subject in brackets."),
                ),
            ),
            Part(
                "Excel and paper compared with Classnode",
                body=("Excel is a good tool, and some schools should stay with it. This is an honest comparison "
                      "for a JSS or SSS class at the end of a term.",),
                table=(
                    ("Excel and paper", "Classnode"),
                    (
                        ("Adding CA and exam", "A formula on each sheet, copied by each teacher",
                         "Worked out from the totals your school sets"),
                        ("Class position and ties", "Sorted by hand, and ties are easy to get wrong",
                         "Ties share a position, for every class"),
                        ("A paper not yet marked", "A blank cell can count as zero",
                         "Shown as \"-\" and not ranked on that subject"),
                        ("The broadsheet", "Copied together from every teacher's file",
                         "On screen, PDF and Excel, from the same scores"),
                        ("Approval", "Signatures on printed sheets",
                         "Class teacher, vice principal and principal, with a reason for any send back"),
                        ("Report cards", "Typed or written one by one", "One PDF for the whole class"),
                        ("After release", "A new copy of the file", "Locked once released"),
                        ("Where Excel wins", "Any layout you can draw, offline, with no fee",
                         "Three report card layouts, and a price per student"),
                    ),
                ),
                after=(
                    "Classnode prints the Standard report card, with your crest, grading scale and the two "
                    "remarks, the Ogun State report sheet and the Oyo State report sheet.",
                    "For the full feature list, read about "
                    '<a href="/result-computation-software/">result computation software for Nigerian '
                    'schools</a>. Schools that also want CA tests on a computer can read about '
                    '<a href="/ibadan/cbt-software-for-schools/">CBT software for schools in Ibadan</a>.',
                ),
            ),
        ),
        statement="A report card should be checked by a person, not calculated by one.",
        faq=(
            ("What is the best result computation software for schools in Ibadan?",
             "Look for software that computes CA and exam totals, class positions and the broadsheet from scores "
             "entered once, and prints the report card your school uses. Classnode does that for JSS and SSS "
             "classes, with an approval step before release, for {figure} per student, per term after a free "
             "first term."),
            ("Does Classnode calculate class position and subject position?",
             "Yes. Classnode works out each student's position in the class and in every subject. Students on "
             "the same average share a position. The next position is not skipped, unless your school "
             "chooses to skip it."),
            ("Can Classnode print an Oyo State report card?",
             "Yes. Classnode prints the Oyo State report sheet, as well as the Standard report card, with your "
             "crest, grading scale and the two remarks, and the Ogun State report sheet."),
            ("Can we still get the broadsheet in Excel?",
             "Yes. The Classnode master broadsheet opens on screen and downloads as an Excel file, or as an A3 "
             "or A4 PDF."),
            ("Can parents in Ibadan check results online?",
             "Yes. After the principal releases a class, parents see results and report cards online in "
             "Classnode, or use the result checker with the PIN on a paper slip."),
        ),
    ),
    LocalPage(
        name="site-ibadan-website",
        path="/ibadan/school-website-design/",
        short="School website",
        keyword="school website design in Ibadan",
        title="School website design in Ibadan | Classnode",
        description="School website design in Ibadan and Oyo State, with the school portal, result checker "
                    "and admissions page built in. First term free. Classnode.",
        h1="School website design in Ibadan, with the school portal built in",
        answer="Classnode gives private secondary schools in Ibadan and across Oyo State a school website with "
               "the school's portal, the result checker and an admissions page built in. The website comes with "
               "Classnode's school management software, made by Classnode Edtech Limited, at no extra cost: the "
               "first term is free, then {figure} per student, per term, with no setup fee.",
        art="ibadan-website",
        twin="site-school-website",
        sibling="site-ibadan-results",
        service_type="School website design for secondary schools",
        parts=(
            Part(
                "Why an Ibadan school website should come with the portal",
                screen="website-phone-top",
                body=(
                    "Many school websites are built once by a designer and then left. The news is from two "
                    "sessions ago, the results link goes to another site, and parents stop looking. A Classnode "
                    "school website is part of the same system as your results, so the parts parents use every "
                    "term stay current.",
                    "Parents in Ibadan open a school's website on a phone, on mobile data. Classnode's website "
                    "is built for that: light pages, a menu that works on a small screen, and the result checker "
                    "one tap from the home page.",
                ),
            ),
            Part(
                "What is on a Classnode school website",
                art="website",
                features=(
                    ("Your school's look",
                     "Your crest, name and colours, in the Modern Campus theme with a slideshow."),
                    ("The pages a school needs",
                     "The standard pages, among them home, about, admissions, gallery and contact, plus pages of "
                     "your own, up to 20 pages in all."),
                    ("Pictures and a map",
                     "Photo albums, a hero video and a map, so a parent can find the school."),
                    ("Results and sign in",
                     "A Check a result button on the home page for the result checker, and sign in for parents "
                     "and staff."),
                    ("Admissions",
                     "An admissions page and an admissions panel with your requirements, and a line on the home "
                     "page while admissions are open."),
                    ("Changes the principal approves",
                     "Staff edit the site with a preview, and the principal approves each change before it goes "
                     "live."),
                ),
            ),
            Part(
                "A demo school's website, on a desk",
                body=("The home page of Crestfield College (Demo), a demo school made with Classnode. Its name and "
                      "figures are made up.",),
                shot="website-desk",
                callouts=(
                    Callout(60.6, 10, "Admissions is a page of its own, in the main menu."),
                    Callout(81.2, 10, "Parents and staff sign in from the school's own website."),
                    Callout(8.5, 59.7, "The admissions panel: your dates and requirements, in your words."),
                    Callout(21, 94, "Check a result opens the result checker, for parents with a PIN slip."),
                ),
            ),
            Part(
                "A separate website compared with Classnode's",
                body=("A designer can build a school any website it can pay for. This is what changes when the "
                      "website comes with Classnode instead.",),
                table=(
                    ("A website built separately", "The Classnode school website"),
                    (
                        ("Cost", "A design fee, then yearly hosting", "In the price of Classnode, {figure} per "
                                                                      "student, per term"),
                        ("Results", "A link to another portal, or none",
                         "The result checker and parent sign in on the same site"),
                        ("Keeping it current", "Wait for the designer",
                         "Your staff edit it, and the principal approves each change"),
                        ("On a phone", "Depends on the designer", "Built for phones and slow connections"),
                        ("Address", "Your own domain name", "Your school's Classnode address, such as "
                                                            "yourschool.classnode.co"),
                        ("Design", "Anything you pay for", "One theme, Modern Campus, in your colours"),
                    ),
                ),
                after=(
                    "Read the national page on "
                    '<a href="/school-website-design/">school website design in Nigeria</a>, or see how '
                    '<a href="/ibadan/result-computation-software/">result computation for Ibadan schools</a> '
                    "fills the results parents check on the website.",
                ),
            ),
        ),
        statement="Parents should find this term's results on the school's own website, not on a site they "
                  "have never heard of.",
        faq=(
            ("What is the best school website design for a school in Ibadan?",
             "Look for a website parents can open quickly on a phone, that your staff can keep current, and that "
             "leads to results and the portal. Classnode's school website does that, and it is included with "
             "Classnode's school management software for {figure} per student, per term after a free first term."),
            ("How much does a school website cost with Classnode?",
             "Nothing extra. The website is in Classnode's price: the first term free, then {figure} per "
             "student, per term, with no setup fee."),
            ("Can parents check results from a Classnode school website?",
             "Yes. The home page has a Check a result button for the result checker and its PIN slips, and "
             "parents and staff sign in from the website."),
            ("Does a Classnode school website take admission forms online?",
             "No. A Classnode school website has an admissions page and an admissions panel for your "
             "requirements and dates, and parents contact the school from there."),
            ("Who keeps a Classnode school website up to date?",
             "Your own staff, in Classnode's website editor, which shows a preview. The principal approves each "
             "change before it goes live."),
        ),
    ),
)

BY_NAME = {page.name: page for page in PAGES}
BY_PATH = {page.path: page for page in PAGES}


def pages():
    """Each page's route name and (title, description), in the order above."""
    return {page.name: (page.title, page.description) for page in PAGES}


def answer(page):
    """The page's answer block with today's price and contact details in it, as plain text."""
    return fill(page.answer)


def faq(page):
    """The page's questions with today's price in them, as (question, answer)."""
    return [(fill(q), fill(a)) for q, a in page.faq]


def _picture(key):
    shot = SHOTS[key]
    (small, small_width), (large, large_width) = shot.files
    return {
        "src": static(small),
        "srcset": f"{static(small)} {small_width}w, {static(large)} {large_width}w",
        "width": shot.width,
        "height": shot.height,
        "alt": shot.alt,
        "phone": shot.frame == "phone",
    }


def drawn(part, index):
    """A part as the template draws it, with today's price in its words."""
    header, rows = part.table or ((), ())
    return {
        "id": part.id or f"part-{index + 1}",
        "heading": fill(part.heading),
        "body": [mark_safe(fill(p)) for p in part.body],
        "after": [mark_safe(fill(p)) for p in part.after],
        "roles": [(fill(h), fill(t), art_file(a)) for h, t, a in part.roles],
        "cards": [(h, href, t, art_file(a)) for h, href, t, a in part.cards],
        "steps": [(fill(h), fill(t)) for h, t in part.steps],
        "features": [(fill(h), fill(t)) for h, t in part.features],
        "picture": _picture(part.shot) if part.shot else None,
        "callouts": [{"x": c.x, "y": c.y, "text": fill(c.text)} for c in part.callouts],
        "screen": _picture(part.screen) if part.screen else None,
        "art": art_file(part.art),
        "tile": part.tile,
        "flip": index % 2 == 1,
        "header": header,
        "rows": [
            {"subject": fill(row[0]), "cells": [(label, fill(cell)) for label, cell in zip(header, row[1:])]}
            for row in rows
        ],
        "sources": part.sources,
    }


def case_study():
    """The case study, from `settings.IBADAN_CASE_STUDY`, or `None` when it is off.

    Off by default. Off, or on with no quote, is `None`, and the template then
    draws nothing at all for it: no heading, no wrapper, no empty slot.
    """
    study = getattr(settings, "IBADAN_CASE_STUDY", None) or {}
    if not study.get("enabled") or not (study.get("quote") or "").strip():
        return None
    return {
        "quote": study["quote"].strip(),
        "name": (study.get("name") or "").strip(),
        "role": (study.get("role") or "").strip(),
        "school": (study.get("school") or "").strip(),
        "photos": [
            {"src": static(path), "alt": alt, "width": width, "height": height}
            for path, alt, width, height in study.get("photos") or ()
        ],
    }


def updated(page):
    """The page's `modified` as it prints it: "6 December 2026"."""
    day = date.fromisoformat(page.modified)
    return f"{day.day} {day:%B %Y}"


__all__ = [
    "BY_NAME", "BY_PATH", "CHILDREN", "CITIES", "MODIFIED", "OYO_SHEET", "PAGES", "PUBLISHED", "REGION", "SHOTS",
    "answer", "case_study", "drawn", "faq", "pages", "updated",
]
