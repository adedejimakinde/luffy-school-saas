"""The whole school's solution pages: the app, nursery and primary, and the buyer's guide.

**The guide** (`site-best-software`) is for a proprietor comparing products. Classnode makes one
of them, so the page says so in its first words, ranks nobody, and holds itself to facts: a
price is there only if the company shows it on its own website, read on `CHECKED`, and the page
gives that date. `SURVEY` is the whole of what it says about anybody else. To bring it up to
date, open each address in it, change what has changed, and move `CHECKED` with it.
"""

from dataclasses import dataclass
from datetime import date

from .solution import Landing, Section


@dataclass(frozen=True)
class Priced:
    """A product whose company shows its price on its own website, in that website's own figures."""

    name: str
    #: Where the price was read, printed so a reader can check it.
    site: str
    #: Each plan's price for one student, one term, in naira, and whether that plan lists CBT. The
    #: page's drawing (`scripts/site_art.py`, `compare`) is drawn from these too.
    plans: tuple = ()
    start: str = "Not shown"
    #: What the price does not say by itself.
    note: str = ""
    #: In place of "the first plan that lists CBT".
    cbt_words: str = ""

    @property
    def price(self):
        figures = [f"₦{naira:,}" for naira, _ in self.plans]
        words = " or ".join(part for part in (", ".join(figures[:-1]), *figures[-1:]) if part)
        return ", ".join(part for part in (words, self.note) if part)

    @property
    def cbt(self):
        return self.cbt_words or next(f"₦{naira:,}" for naira, tests in self.plans if tests)


#: The day every price below was read.
CHECKED = date(2026, 12, 24)

#: Every product found that day with a naira price on its own website, in the order of the alphabet.
SURVEY = (
    Priced("CloudNotte", "cloudnotte.com", ((149, True), (499, True), (999, True), (1_999, True)),
           cbt_words="₦149, with a limit; ₦499 without"),
    Priced("EasySchoolApp", "easyschoolapp.com", ((1_100, False), (1_900, True), (3_000, True)), "First 60 students free"),
    Priced("Edunile", "edunile.ng", (), "Free to 150 students, without PDF report cards",
           note="₦100,000 to ₦800,000 a term for the whole school, by its size", cbt_words="Not on its price list"),
    Priced("SAFSIMS", "safsims.com", ((1_000, False), (2_000, True), (3_000, True)), "Free to 50 students"),
    Priced("Schoolsio", "schoolsio.com", ((500, True),), "Free trial", note="with extras billed apart"),
    Priced("SchoolsPortal", "schoolsportal.com.ng", ((500, False), (1_000, False), (1_500, True))),
    Priced("Skoolrithm", "skoolrithm.tech", ((1_500, False), (2_500, False), (3_500, True)), "First term free"),
)


def _survey_rows():
    """The survey as the page's table, Classnode in its own place in the alphabet."""
    ours = ("Classnode", "{figure} in secondary, {pupil_figure} in nursery and primary", "In both prices",
            "First term free")
    rows = [(f"{p.name} ({p.site})", p.price, p.cbt, p.start) for p in SURVEY]
    at = sum(1 for p in SURVEY if p.name.lower() < "classnode")
    return (*rows[:at], ours, *rows[at:])


PAGES = (
    Landing(
        name="site-app",
        path="/school-management-app/",
        keyword="school management app",
        title="School Management App for Nigerian Schools | Classnode",
        description="A school management app in your school's own name, for staff and parents on Android, iPhone and "
                    "computers, with no app store. Classnode.",
        h1="A school management app in your school's own name",
        lead="Teachers take registers and enter scores, the bursar sees who has paid, and parents read report cards, "
             "all in one app with your crest on it. It installs from the browser, on Android, iPhone and computers.",
        art="app",
        audience="For Nigerian schools",
        price="{prices}",
        sections=(
            Section(
                "One app, and each person sees their own part",
                body=(
                    "A school does not need one app for results, another for fees and a WhatsApp group for the rest. "
                    "Classnode opens on what the person holding the phone has to do today.",
                ),
                points=(
                    "<b>Teachers</b> take the register, enter scores for their own subjects, write remarks and check "
                    "their timetable.",
                    "<b>The principal</b> sees attendance, scores still missing and the classes waiting for approval.",
                    "<b>The bursar</b> bills classes, records payments and sees who owes.",
                    "<b>Parents</b> see their own children, and nobody else's.",
                ),
                shot="app-home",
            ),
            Section(
                "How to install the school app",
                body=(
                    "There is nothing to search for in the Play Store or the App Store. The app comes from your "
                    "school's own address, so no parent installs the wrong one.",
                ),
                points=(
                    "Open your school's address in the browser, such as <b>yourschool.classnode.co</b>, and sign in.",
                    "On Android or a computer, open the menu and choose <b>Install app</b>. On an iPhone, tap Share, "
                    "then <b>Add to Home Screen</b>.",
                    "Your school's crest appears beside your other apps. Tap it, and you are in.",
                ),
                steps=True,
                art="install",
            ),
            Section(
                "Made for the phones your teachers have",
                body=(
                    "A school app is usually shown on a new phone in an office with good internet. Yours will be used "
                    "on an old Android in a classroom at the back of the compound.",
                    "So the pages are light, there is no download to make room for, and there are no updates to chase. "
                    "The register and the score sheet go on working when the network drops. What the teacher entered "
                    "waits on the phone and is sent when the connection comes back.",
                ),
            ),
            Section(
                "What parents get",
                body=(
                    "A parent signs in with a code sent to the email address your school has on record, so there is no "
                    "password to forget. They see each of their children: released report cards, test scores you have "
                    "released, the class timetable, and files the school has sent, such as a circular or holiday "
                    "work. The sender can see who has opened a file.",
                    "Some parents have no email and will never install anything, and they are not left out. The "
                    '<a href="/school-result-checker/">result checker</a> opens a report card with the PIN on a paper '
                    "slip.",
                ),
                shot="parent-home",
            ),
            Section(
                "What to ask before you choose any school app",
                points=(
                    "Whose name will parents see on the home screen, yours or the software company's.",
                    "What happens to a register when the network drops halfway through it.",
                    "Whether every parent must have an account before they can see a result.",
                    "Whether signing out clears what the app kept on a shared phone. In Classnode it does.",
                    "Whether parents and teachers cost extra. In Classnode they do not.",
                ),
            ),
            Section(
                "What the app costs",
                body=(
                    'The app is Classnode itself, so it is in the same <a href="/pricing/">price</a>: the first term '
                    "free, then {both}, with no setup fee. Your "
                    '<a href="/school-website-design/">school website</a> sits at the same address.',
                ),
            ),
        ),
        faq=(
            ("Where do we download the school management app?",
             "From your school's own Classnode address, in the browser. It installs on Android, iPhone, iPad and "
             "computers, and there is no Play Store or App Store download."),
            ("Does the app work without internet?",
             "The register and score entry go on working when the network drops, and send when it comes back. The "
             "other pages need a connection, and say so when there is none."),
            ("Is there a separate app for parents?",
             "No. Parents and staff use the same app. A parent who signs in sees only their own children."),
            ("Is the school management app free?",
             "It is free for your school's first term, then {both}. Staff and parent logins are not charged."),
            ("Can the app carry our school's name and crest?",
             "Yes. It installs with your school's name, crest and colour, and your staff and parents see those on "
             "every page."),
        ),
        related=("site-school-website", "site-attendance", "site-school-result-checker"),
    ),
    Landing(
        name="site-nursery-primary",
        path="/nursery-primary-school-management-software/",
        keyword="nursery and primary school management software",
        title="Nursery and Primary School Management Software | Classnode",
        description="Nursery and primary school management software for Nigeria, {pupil_figure} per pupil, per term. "
                    "Registers, fees, report cards, and a free first term. Classnode.",
        h1="Nursery and primary school management software, on one login with your secondary",
        lead="Switch on the sections your school runs, from Creche to SS 3. Each keeps its own classes and subjects, "
             "and the proprietor sees one section or the whole school.",
        art="primary",
        audience="For Nigerian nursery and primary schools",
        price="{pupil_price}",
        sections=(
            Section(
                "One school, up to four sections, one login",
                body=(
                    "Many Nigerian schools begin with a nursery class, grow a primary, then open a secondary. The "
                    "records grow the other way: a notebook for nursery, a spreadsheet for primary, and a portal for "
                    "secondary that nobody downstairs uses.",
                    "In Classnode a school has nursery, primary, junior secondary and senior secondary, and switches "
                    "on the ones it runs. At the top of the screen the head of school moves between them, or looks at "
                    "all of them together: pupils, fees received and attendance today.",
                ),
                shot="home-primary",
            ),
            Section(
                "Primary school result sheets, filled in by the class teacher",
                body=(
                    "In primary, one teacher usually has the class for everything. So the class teacher enters every "
                    "subject for their own class, and for no other. A specialist who takes French or music can be "
                    "given that one subject.",
                    "Primary 1 to Primary 6, or Basic 1 to Basic 6 if that is what you say, print the Standard report "
                    "card: test and exam scores, totals, grades, conduct, skills, attendance and both remarks, with "
                    "your crest at the top.",
                    "Positions are off for primary, because many schools no longer rank young children. If yours "
                    "does, switch them on.",
                ),
                shot="primary-card",
            ),
            Section(
                "What nursery has, and what it does not",
                body=(
                    "Creche, Pre-nursery, Nursery 1 and Nursery 2 are there to start with. Rename them, or add "
                    "Kindergarten or Reception. Nursery classes have the register, fees, parents, admissions, the "
                    "timetable and ID cards.",
                    "They have no marks and no report card. Classnode does not print a nursery report today, so keep "
                    "the one your school uses. We would rather you read that here than find it out in the last week "
                    "of term.",
                ),
            ),
            Section(
                "One child, from Nursery 1 to SS 3",
                body=("A pupil has one record for all their years with you, so the school stops starting again:",),
                points=(
                    "Parents apply for Nursery 1 or Primary 3 on a phone, through your "
                    '<a href="/school-admission-software/">online admission form</a>.',
                    "Each class has its own bill, so a nursery child and an SS 2 student are charged what you set "
                    "for them.",
                    "The class teacher takes the register on a phone, and the days are counted for the report card.",
                    "At the end of the session the principal is shown the next class for each pupil: Nursery 2 to "
                    "Primary 1, and Primary 6 to JSS 1 if you run a secondary.",
                    "Primary classes can sit class tests on a computer or a tablet, marked at once.",
                ),
                art="sections",
            ),
            Section(
                "A primary school with no secondary",
                body=(
                    "Leave secondary switched off and it does not appear anywhere: no JSS, no subject teachers to "
                    "assign, no state template to choose. If you open JSS 1 later, switch it on, and your Primary 6 "
                    "pupils move up with their records.",
                ),
            ),
            Section(
                "Nursery and primary school software price",
                body=(
                    "The first term is free. From the second term it is {pupil_figure} per pupil, per term, and "
                    "everything on this page is in it. There is no setup fee, and staff and parent logins are not "
                    "charged.",
                    "A school of 200 pupils pays {pupils200} a term, and a school of 300 pays {pupils300}. If you run "
                    "a secondary as well, its students are {figure} each, per term. The "
                    '<a href="/pricing/">pricing page</a> has a calculator that adds the two for you.',
                ),
            ),
        ),
        faq=(
            ("What is the best software for a nursery and primary school?",
             "One where the class teacher enters every subject, young children are not ranked unless you want it, "
             "and the fees and the register are in the same place. Try it with one class for a term before you "
             "pay for the school."),
            ("Does Classnode print primary school result sheets?",
             "Yes. Primary 1 to Primary 6 print the Standard report card, with scores, totals, grades, conduct, "
             "skills, attendance and remarks, one class at a time as a PDF."),
            ("Does it print a nursery report card?",
             "No. Nursery classes have registers, fees, parents, admissions, the timetable and ID cards, and no "
             "marks or report card."),
            ("Can we show positions for primary pupils?",
             "Yes. Positions are off for primary to begin with, and your school can switch them on. The setting for "
             "secondary is separate."),
            ("How much is nursery and primary school software in Nigeria?",
             "Classnode is {pupil_figure} per pupil, per term, after a free first term, with no setup fee. A school of "
             "200 pupils pays {pupils200} a term. Prices from other companies are in our "
             '<a href="/best-school-management-software-nigeria/">comparison</a>.'),
            ("Can one school run primary and secondary together?",
             "Yes. They share one address, one set of parents and one fee record for the school, and staff see "
             "only the classes they teach."),
        ),
        related=("site-admissions", "site-attendance", "site-pricing"),
    ),
    Landing(
        name="site-best-software",
        path="/best-school-management-software-nigeria/",
        keyword="best school management software in Nigeria",
        title="Best School Management Software in Nigeria: Prices Compared",
        description="How to choose the best school management software in Nigeria: what eight products charge, what "
                    "free leaves out, and what to test. By Classnode.",
        h1="The best school management software in Nigeria: prices compared, and how to choose",
        lead="We make Classnode, one of the products on this page, so we will not pretend to rank the others. Here "
             "is what eight companies charge, what free plans leave out, and what to test before you pay.",
        art="compare",
        audience="For Nigerian schools",
        price="{prices}",
        sections=(
            Section(
                "What school management software costs in Nigeria",
                body=(
                    f"These are the prices we found on each company's own website on {CHECKED.day} {CHECKED:%B %Y}, "
                    "in the order of the alphabet. Unless the row says otherwise, a price is for each student, each "
                    "term. Prices change, so check with the company.",
                ),
                table=(
                    ("Software", "Published price", "With CBT exams", "To start"),
                    _survey_rows(),
                ),
                after=(
                    "Read the CBT column first. The lowest price a company shows is often for a plan without "
                    "computer based tests. Some companies show no price on their websites and give one when you ask.",
                    "Classnode is not the cheapest product here. It has one price for secondary and one for nursery "
                    "and primary, each with everything in it, and the first term is free.",
                ),
            ),
            Section(
                "Work out your own bill",
                body=(
                    "Take the plan that has what you need and multiply by the students on your roll. A secondary "
                    "school of 300 pays ₦150,000 a term at ₦500 each, {term300} at Classnode's {figure}, and ₦900,000 "
                    "at ₦3,000. A primary school of 300 pays {pupils300} at Classnode's {pupil_figure}. Then add what "
                    "the price leaves out: setup, training, SMS, extra logins, a website.",
                    "Ask what happens when a child leaves in week three, and what the price will be in your second "
                    "session.",
                ),
            ),
            Section(
                "Free school management software, and what free leaves out",
                body=(
                    "There are honest free plans in Nigeria. They suit a small school with one person in the office. "
                    "They come in three kinds:",
                ),
                points=(
                    "<b>Free up to a number of students.</b> Look at what is missing. One free plan in the table "
                    "leaves out PDF report cards.",
                    "<b>Free to the school, paid by parents.</b> The software charges each family for a result PIN. "
                    "Ask how much, and who a parent calls when it does not work.",
                    "<b>Free for a term.</b> Everything works, and you pay from the second term. This is ours.",
                ),
                after=(
                    "If you only need to add up one class, you do not need any of these. A good "
                    '<a href="/tools/school-result-sheet-template/">Excel result sheet</a> will do it.',
                ),
            ),
            Section(
                "Eight things to test before you pay",
                body=("Ask for a week with a real class, and do these yourself, on your own phone:",),
                points=(
                    "Enter one class's scores for a subject, then switch off your data halfway.",
                    "Leave one paper blank, and see whether the child is given zero.",
                    "Give two children the same average, and look at their positions.",
                    "Print the report card. Put it beside the one your state or your parents expect.",
                    "Record a payment wrongly, then correct it. See whether the mistake can be hidden.",
                    "Check a result as a parent who has no email address.",
                    "Ask how to take your records out, and in what kind of file.",
                    "Call support at four o'clock on a Friday.",
                ),
                steps=True,
            ),
            Section(
                "Where Classnode fits, and where it does not",
                body=(
                    "Classnode suits a private school that wants results, report cards, CBT, fees, admissions and a "
                    "website in one place, used on phones. It prints the Standard, Ogun State and Oyo State report "
                    "cards.",
                    "It is the wrong choice if you need payroll, hostel, library or school bus records, a nursery "
                    "report card, or bulk SMS. Classnode does not have those today, and some of the others do.",
                ),
                shot="home",
            ),
        ),
        faq=(
            ("What is the best school management software in Nigeria?",
             "The one your teachers will still be using in week ten. Shortlist two or three that show their price, "
             "test each with one real class, and print a report card from each before you decide."),
            ("How much does a school management system cost in Nigeria?",
             f"On {CHECKED.day} {CHECKED:%B %Y}, published prices ran from ₦149 to ₦3,500 for each student, each "
             "term, or from ₦100,000 a term for a whole school. Classnode is {both}, after a free first term."),
            ("Is there free school management software in Nigeria?",
             "Yes. Some products are free for a small number of students, some are free to the school because "
             "parents pay for result PINs, and some, Classnode included, are free for the first term."),
            ("What is a school management system?",
             "It is one place for a school's records: students, registers, scores, report cards, fees and messages "
             "to parents. School management system, school management software and school portal are used for the "
             "same thing in Nigeria."),
            ("What should a small school look for?",
             "A price for each student with no setup fee, a report card parents accept, and something the class "
             "teacher can use on a phone. Leave the rest until you need it."),
        ),
        related=("site-pricing", "site-excel-vs-software", "site-result-computation"),
        closing="Test it with your own classes.",
        closing_line="Your first term is free, with everything switched on. Leave your details and we will call you "
                     "within two working days.",
    ),
)
