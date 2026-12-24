"""The school office's solution pages: accounting, admissions, the timetable, attendance and ID cards.

Each is one search a Nigerian school makes when it is looking for software, and is written the
way `website.landing` says: only what the code does today (`docs/money-reports.md`,
`docs/admissions.md`, `docs/timetable.md`, `docs/attendance.md`, `docs/id-cards.md`), what it does
not do said in plain words on the same page, and no price but ours (`{both}`, since every section uses them).
"""

from .solution import Landing, Section

PAGES = (
    Landing(
        name="site-accounting",
        path="/school-accounting-software/",
        keyword="school accounting software",
        title="School Accounting Software in Nigeria | Classnode",
        description="School accounting software for Nigerian schools: fees received, expenses with their receipts, "
                    "a debtor list and an income report. Classnode.",
        h1="School accounting software that shows what came in and what went out",
        lead="The bursar records each payment and each expense once. The proprietor opens one page and sees fees "
             "received, money spent, what is still owed and which classes owe most.",
        art="accounts",
        audience="For Nigerian schools",
        price="{prices}",
        sections=(
            Section(
                "The proprietor's three questions, on one page",
                body=(
                    "Most proprietors ask the same three things. How much came in, how much went out, and who still "
                    "owes. In many schools the answer takes a meeting, a ledger book and a bank statement.",
                    "In Classnode it is one screen. Received this term, spent this term and still owed sit at the "
                    "top, and the five classes owing most are under them. The figures come from what the bursar has "
                    "already recorded, so nobody spends a Sunday preparing a report for Monday.",
                ),
                shot="money",
            ),
            Section(
                "School expenses, kept with their receipts",
                body=("Diesel, repairs, chalk, the borehole pump: each one goes in as it is paid.",),
                points=(
                    "Every expense has a date, a category, an amount, who was paid and how: cash, transfer or POS.",
                    "A photo of the receipt, or a PDF, is kept with it.",
                    "The categories start with salaries, diesel and power, repairs, teaching materials and transport. "
                    "Rename them or add your own.",
                    "Salaries go in as one total for the month, with nobody's name on it.",
                    "An expense is never edited or deleted. A mistake is reversed with a reason, and both lines stay.",
                ),
                after=(
                    "If your school switches it on, an expense waits until an administrator who did not record it "
                    "has approved it. Until then it counts in no report, and the report says how much is waiting.",
                ),
                art="expense",
            ),
            Section(
                "Income and expenses, term by term",
                body=(
                    "The income and expenses report sets fees received against money spent, category by category, for "
                    "a term or between any two dates, with the term before it in the next column. It counts money "
                    "that really moved. What was billed and what is still owed are shown apart, underneath.",
                    "A term's money runs until the day before the next term starts, so December salaries and holiday "
                    "repairs stay with the term they belong to.",
                ),
                shot="income",
            ),
            Section(
                "A debtor list that adds up",
                body=("For each child who owes, the debtor list shows how the figure was reached:",),
                table=(
                    ("On the list", "What it tells you"),
                    (
                        ("Brought forward", "What the child already owed from earlier terms"),
                        ("Billed", "This term's fees for that child"),
                        ("Discounts", "What the school took off, and nothing hidden in the bill"),
                        ("Paid", "Payments this term, less any that were reversed"),
                        ("Total owed", "Brought forward plus billed, less discounts and payments"),
                        ("Last payment", "The day the family last paid"),
                        ("Guardian", "The name and phone number to call"),
                    ),
                ),
                after=(
                    "It prints one class to a page. Students who left while owing have a section of their own, so an "
                    "old debt does not disappear when the child does. The payments themselves, the receipts and the "
                    'reminders are on our <a href="/school-fees-management-software/">school fees management</a> page.',
                ),
            ),
            Section(
                "What it does not do",
                body=(
                    "Classnode keeps a school's money book. It is not a company accounts package. It has no payroll, "
                    "no budgets, no bank reconciliation and no balance sheet, and it counts school fees as income, "
                    "not hall hire or uniform sales.",
                    "Payments, expenses, debtors and the income report all download as CSV files, so your accountant "
                    "can take the figures into the package they already use.",
                ),
            ),
            Section(
                "Who can see the school's money",
                body=(
                    "The bursar records. The administrator, who is usually the proprietor, sees everything and "
                    "approves. The principal can read the reports and cannot change them. The vice principal, teachers "
                    "and parents cannot open these pages at all. Every file somebody downloads is written down, with "
                    "who and when.",
                    'Accounting is in the same <a href="/pricing/">price</a> as results, CBT and your website: the '
                    "first term free, then {both}.",
                ),
            ),
        ),
        faq=(
            ("What is the best accounting software for a school in Nigeria?",
             "One that starts from your fee records, so nobody types the same payment twice. If you need payroll, "
             "a balance sheet or bank reconciliation as well, keep an accounts package for those and give your "
             "accountant the CSV files Classnode makes."),
            ("Can the proprietor approve expenses?",
             "Yes. Switch approval on and each expense waits for an administrator who did not record it. Nobody can "
             "approve their own, and a waiting expense counts in no report."),
            ("Can we attach a receipt to an expense?",
             "Yes. Add a photo or a PDF of the receipt as you record the expense, and it stays with that line."),
            ("Does Classnode do payroll?",
             "No. Salaries are recorded as one total for each month, with no staff names or amounts for one person."),
            ("Can we download the reports in Excel?",
             "Payments, the debtor list, expenses and the income report download as CSV files, which Excel opens. "
             "The debtor list also prints as a PDF, one class to a page."),
        ),
        related=("site-fees", "site-pricing", "site-best-software"),
    ),
    Landing(
        name="site-admissions",
        path="/school-admission-software/",
        keyword="school admission software",
        title="School Admission Software and Online Form | Classnode",
        description="School admission software for Nigerian schools: parents apply online from a phone, you invite, "
                    "offer and print the letter, then accept. Classnode.",
        h1="School admission software that takes a child from the online form to the class list",
        lead="Parents apply on your school's own address, from a phone. Your office invites them to the test, makes "
             "the offer, prints the letter and turns an accepted child into a student without typing the form again.",
        art="admission",
        audience="For Nigerian schools",
        price="{prices}",
        sections=(
            Section(
                "An online admission form on your school's address",
                body=(
                    "The form lives at <b>yourschool.classnode.co/apply</b>, so it fits on a banner, a flyer or a "
                    "WhatsApp status. A parent fills it on a phone, with no account and no app to install.",
                    "They can add a photo of the birth certificate, the last report card and a passport photograph. "
                    "When the form is sent, the parent gets a reference number to quote, and a confirmation if they "
                    "gave an email address.",
                ),
                shot="apply",
            ),
            Section(
                "Open the classes that have space",
                points=(
                    "Choose which classes are open, from Nursery 1 to SS 3, and leave the full ones shut.",
                    "Set the last day. The form closes itself when that day has passed.",
                    "Say what the form fee is and how to pay it. The office ticks it when the money comes. Classnode "
                    "does not collect the form fee online.",
                    "Save your privacy notice first. The form asks about children, so it stays shut until parents can "
                    "read how your school will use what they send.",
                ),
            ),
            Section(
                "Every applicant in one list",
                body=(
                    "Instead of a file of loose forms, the office has one list, with a count beside each stage: new, "
                    "invited for the test, test scored, offered, accepted, declined, withdrawn and not admitted. "
                    "Search it by name, phone number or reference.",
                    "Before a child is accepted, Classnode looks through your roll and warns you if that child, or a "
                    "brother or sister, seems to be at your school already. The whole list downloads as a CSV file.",
                ),
                shot="applicants",
            ),
            Section(
                "From the entrance test to the first day",
                body=("The school decides each step. Classnode keeps the record and prints the paper:",),
                points=(
                    "<b>Invite.</b> Set the test date. The parent is told by email if they gave an address.",
                    "<b>Score.</b> Type the test score beside the child's name.",
                    "<b>Offer.</b> Offer the class they applied for, or another one, and print a one page offer "
                    "letter with your crest.",
                    "<b>Accept.</b> When the family says yes, the administrator picks the class arm and accepts. The "
                    "child joins the roll with the parent linked and the passport photograph in place.",
                ),
                steps=True,
                art="offer",
            ),
            Section(
                "What to ask on a school admission form",
                body=(
                    "If your school is still on paper this session, this is a fair list for any school admission form "
                    "in Nigeria. It is the list our own form keeps to.",
                ),
                table=(
                    ("Ask for", "Why the school needs it"),
                    (
                        ("The child's names, as on the birth certificate", "They follow the child to BECE and WASSCE"),
                        ("Date of birth and sex", "The right class for the age, and the student record"),
                        ("Class applying for", "To know where there is space"),
                        ("Previous school (optional)", "A nursery child has none"),
                        ("State and LGA of origin", "State report sheets print both"),
                        ("Parent's name, relationship, phone, address, and email if they have one", "Who the school will deal with"),
                        ("Birth certificate, last report card, passport photo (optional)", "For the office to check"),
                    ),
                ),
            ),
            Section(
                "Children's papers stay private",
                body=(
                    "Only the principal, the vice principal and the administrator can open an application or its "
                    "documents. An applicant is not a student: nothing about them is on the roll, in a class or on a "
                    "bill until the administrator accepts.",
                    'Admissions comes with your <a href="/school-website-design/">school website</a> and everything '
                    'else in the <a href="/pricing/">price</a>: the first term free, then {both}. '
                    "Applicants are not counted.",
                ),
            ),
        ),
        faq=(
            ("How does online school admission work?",
             "The parent opens your school's address on a phone, fills the form and sends it. The office sees it in "
             "the applicants list, invites the child to a test, makes an offer and accepts. The child then joins "
             "the class list."),
            ("Do parents need an account to apply?",
             "No. They open the form, fill it and send it. They get a reference number to quote when they call."),
            ("Can parents pay for the admission form online?",
             "No. The form says what the fee is and how your school wants it paid, and the office ticks it when the "
             "money arrives."),
            ("Can Classnode print an admission letter?",
             "Yes. Each offer prints as a one page letter with your crest, the child's name and the class offered."),
            ("Does it work for nursery and primary schools?",
             "Yes. Open any class in the sections your school runs, from nursery to senior secondary."),
        ),
        related=("site-school-website", "site-nursery-primary", "site-id-cards"),
    ),
    Landing(
        name="site-timetable",
        path="/school-timetable-software/",
        keyword="school timetable software",
        title="School Timetable Software and Generator | Classnode",
        description="School timetable software for Nigerian schools: set the bells, fix the key lessons, fill the "
                    "rest, then publish to teachers and parents. Classnode.",
        h1="School timetable software that never books a teacher twice",
        lead="Set your bells, place the lessons that cannot move, and let Classnode fill in the rest. No teacher, "
             "class or room is ever in two lessons at once, and each teacher gets their own week on a phone.",
        art="timetable",
        audience="For Nigerian schools",
        price="{prices}",
        sections=(
            Section(
                "Why the timetable takes a whole weekend",
                body=(
                    "Somebody, usually the vice principal, sits down with a cardboard sheet, a pencil and an eraser. "
                    "The Mathematics teacher has six classes. The laboratory holds one of them. Friday closes early. "
                    "Move one lesson and three others have to follow it. Then a teacher resigns in week four, and it "
                    "starts again.",
                ),
            ),
            Section(
                "A clash is refused, with the reason",
                body=(
                    "If the teacher, the class or the room already has a lesson in that period, the new lesson is "
                    "refused and the screen names the one in the way. Two people can work on the timetable at the "
                    "same time and still cannot book one teacher twice.",
                ),
                points=(
                    "double periods for practicals, which never run across a break;",
                    "two class arms combined for one lesson;",
                    "a class split between electives, such as Literature and Government;",
                    "rooms you name yourself, such as the Laboratory and the ICT Room;",
                    "a different set of bells for each day, so Friday can end early.",
                ),
                art="clash",
            ),
            Section(
                "A timetable generator that shows its work",
                body=(
                    "Say how many periods a week each class has of each subject. Place the doubles, the combined "
                    "lessons and the rooms by hand, then press <b>Fill the rest</b>. The generator puts in what is "
                    "missing and never moves a lesson you placed.",
                    "You see a preview before anything is saved. A lesson it could not place is listed with the "
                    "reason, such as a teacher with no free period left that week. If you do not like the result, one "
                    "press takes it all out again.",
                ),
                shot="timetable",
            ),
            Section(
                "Published to every teacher and parent",
                body=(
                    "You work on a draft that only the principal, the vice principal and the administrator can see. "
                    "When you publish, each teacher opens <b>My timetable</b> and finds today's lessons first, then "
                    "the week. Parents see their own child's class.",
                    "The office prints an A4 sheet for each class to pin on the door, and one for each teacher. "
                    "Earlier versions are kept, so nobody argues about what the timetable used to say.",
                ),
                shot="my-week",
            ),
            Section(
                "How to make a school timetable, in order",
                body=("With software or with cardboard, this order saves the most rubbing out:",),
                points=(
                    "Write down the bells for each day: assembly, periods, breaks and closing.",
                    "List how many periods a week each class needs of each subject, and who teaches it.",
                    "Place the lessons that cannot move: laboratory doubles, combined classes, electives.",
                    "Place teachers who come only on some days, then the subjects with the most periods.",
                    "Fill in the rest, spreading each subject over the week.",
                    "Check three things: every teacher, every room, and every class's total.",
                ),
                steps=True,
            ),
            Section(
                "What it does not do",
                body=(
                    "The timetable covers Monday to Friday. It does not make exam timetables, Saturday lessons or a "
                    "cover list for a teacher who is absent today. It warns when a teacher has more than six periods "
                    "in a day, and you can change that number.",
                    'It is in the Classnode <a href="/pricing/">price</a> with everything else: the first term free, '
                    "then {both}.",
                ),
            ),
        ),
        faq=(
            ("Is there a free school timetable generator?",
             "Classnode's is free for your school's first term, with everything else in Classnode. After that it is "
             "part of the price: {both}."),
            ("Can the timetable handle double periods and laboratories?",
             "Yes. A double is one lesson across two periods that follow each other, and a room such as the "
             "Laboratory holds one lesson at a time."),
            ("What happens when one teacher has too many classes?",
             "The generator lists the lessons it could not place and says why, so you can see that the teacher has "
             "no free period left before the term starts, not after."),
            ("Can teachers see their timetable on a phone?",
             "Yes. My timetable shows today's lessons first, then the whole week. Parents see their own child's "
             "class timetable."),
            ("Can we print the timetable?",
             "Yes. Print one class, all classes or all teachers, on A4, with your school's name and crest."),
        ),
        related=("site-app", "site-attendance", "site-result-computation"),
    ),
    Landing(
        name="site-attendance",
        path="/school-attendance-software/",
        keyword="school attendance software",
        title="School Attendance Software and Register App | Classnode",
        description="School attendance software for Nigerian schools: the daily register on a phone, network or not, "
                    "with the totals on the report card. Classnode.",
        h1="School attendance software that works when the network does not",
        lead="The class teacher takes the register on a phone. The totals go onto the report card by themselves, and "
             "the school can see who has missed too many days while there is still time to call home.",
        art="attendance",
        audience="For Nigerian schools",
        price="{prices}",
        sections=(
            Section(
                "What the paper register does not tell you",
                body=(
                    "The attendance register is marked every morning and then goes back in the drawer. Nobody adds "
                    "it up until the last week of term, when each class teacher counts strokes for the report card. "
                    "By then a child who has been missing every Friday has missed twelve of them.",
                ),
            ),
            Section(
                "The register on a teacher's phone",
                body=(
                    "The teacher opens the class and taps the children who are not there. Everybody else is present. "
                    "Then one press saves it.",
                    "A day is present or absent, once a day, the way a class register works. If your school switches "
                    "it on, the family of an absent child gets an email that day.",
                ),
                shot="register-day",
            ),
            Section(
                "Taken with no network, sent when it is back",
                body=(
                    "If the connection drops, the register waits on the phone and is sent when the network returns. "
                    "The teacher does not have to stay online or do it twice. It works best in Chrome on an Android "
                    "phone.",
                    "A day when no register was taken is never counted as an absence. It shows as a register still to "
                    "be taken, on the teacher's page and on the principal's.",
                ),
                art="offline",
            ),
            Section(
                "How to calculate attendance percentage",
                body=(
                    "For one child: days present, divided by the days the register was taken, times 100. A child "
                    "present on 54 of 60 days has 90%. If your register is marked morning and afternoon, count each "
                    "marking as one: a full week is ten.",
                    "For a class, add up the children present each day, then divide by the number on roll times the "
                    "days. For a class of 30 over one week:",
                ),
                table=(
                    ("Day", "Present", "Absent"),
                    (
                        ("Monday", "28", "2"), ("Tuesday", "30", "0"), ("Wednesday", "27", "3"),
                        ("Thursday", "29", "1"), ("Friday", "26", "4"),
                        ("Total attendance", "140", "10"),
                        ("Average attendance", "28 a day", "140 divided by 5"),
                        ("Attendance percentage", "93.3%", "140 divided by 150, times 100"),
                    ),
                ),
                after=(
                    "Classnode works this out as the registers come in, and prints days present and days open on "
                    "every report card.",
                ),
            ),
            Section(
                "Children who are absent too often",
                body=(
                    "One page lists every child who has missed more than their share: 10% of the days to begin with, "
                    "or the figure your school sets, once ten days have been marked. The list is ready in week three, "
                    "not at the end of term.",
                    "On the dashboard, the principal sees the day's attendance beside the term's usual figure, and "
                    "which classes still have a register to take.",
                ),
                shot="absences",
            ),
            Section(
                "What it does not do",
                body=(
                    "There is no fingerprint machine, no card reader and no camera, so there is nothing to buy and "
                    "nothing to repair. It does not record lateness, and it is a register for students, not a clock "
                    "for staff.",
                    'Attendance is in the Classnode <a href="/pricing/">price</a>: the first term free, then '
                    "{both}.",
                ),
            ),
        ),
        faq=(
            ("How do you calculate attendance percentage in a school register?",
             "Divide the days the child was present by the days the register was taken, and multiply by 100. "
             "Present on 54 of 60 days is 90%."),
            ("Can teachers take the register without internet?",
             "Yes. The register waits on the phone and is sent when the connection comes back. It works best in "
             "Chrome on an Android phone."),
            ("Are parents told when a child is absent?",
             "Yes, if your school switches it on. The family gets an email on the day, at the address the school "
             "has checked with them."),
            ("Does attendance show on the report card?",
             "Yes. The days present and the days the school was open are counted from the registers and printed on "
             "the card."),
            ("Do we need a fingerprint or card machine?",
             "No. The class teacher takes the register on the phone they already have."),
        ),
        related=("site-app", "site-nursery-primary", "site-result-computation"),
    ),
    Landing(
        name="site-id-cards",
        path="/student-id-card-maker/",
        keyword="student ID card maker",
        title="Student ID Card Maker for Schools | Classnode",
        description="Student ID card maker for Nigerian schools: photo, crest, front and back, and a QR code that "
                    "checks the card, ten to an A4 sheet. Classnode.",
        h1="A student ID card maker that prints the whole class at once",
        lead="Classnode makes a card for each child from the records your school already keeps: photo, name, class, "
             "admission number and your crest, front and back, with a code that shows the card is real.",
        art="id-card",
        audience="For Nigerian schools",
        price="{prices}",
        sections=(
            Section(
                "What is on a student ID card",
                body=(
                    "The design follows your school: your crest, your name and your colour. There is no template to "
                    "fill in child by child, and no spelling to check twice, because the card reads the same record "
                    "as the report card.",
                ),
                table=(
                    ("Front", "Back"),
                    (
                        ("Your school's crest, name and colour", "Your school's name and address"),
                        ("The child's photo, or their initials", "A QR code that checks the card"),
                        ("Full name, admission number, class and session", "The school's phone number, for an emergency"),
                        ("How long it is valid", "The same again, and whose card it is"),
                    ),
                ),
            ),
            Section(
                "Ten cards to an A4 sheet, with cut marks",
                body=("An ordinary colour printer is enough. There is no card machine to buy.",),
                points=(
                    "Choose a class, or tick the children who need one.",
                    "Classnode makes one PDF: a sheet of fronts, then the sheet of backs that matches it.",
                    "Print both sides at 100%, flipping on the long edge. Each child's back lands behind their front.",
                    "Cut along the marks and laminate. Each card is the size of a bank card, so it fits an ordinary "
                    "pouch and lanyard.",
                ),
                steps=True,
                shot="id-cards",
            ),
            Section(
                "A QR code that tells the gate the truth",
                body=(
                    "Anybody with a phone can scan the back of the card. A page on your school's own address opens "
                    "and says <b>Valid</b>, with the child's name, class and photo, so the security man can see that "
                    "the card and the child match.",
                    "When the session ends, or the child leaves the school, the same card says <b>Expired</b> and "
                    "shows no photo and no class. A card your school never made is not confirmed at all.",
                ),
                art="verify",
            ),
            Section(
                "A lost card gives nothing away",
                body=(
                    "Children lose ID cards, and a stranger may find one. So the number on the back is the school's, "
                    "never a parent's, and the page behind the code shows no address, no date of birth and no phone "
                    "number.",
                    "Printing a new card for the same session keeps the same code, so the one in the child's bag goes "
                    "on working.",
                ),
            ),
            Section(
                "Before you print: a short checklist",
                points=(
                    "Take the passport photographs in one place, against a plain wall, in daylight.",
                    "Check names against the birth certificate, because the card and the report card share them.",
                    "Add your school's phone number, so the back can print it.",
                    "Print one sheet, cut it and check the backs before you print the school.",
                ),
                after=(
                    'New students arrive with their photo already in place when they apply through your <a '
                    'href="/school-admission-software/">online admission form</a>. ID cards are in the Classnode '
                    '<a href="/pricing/">price</a>: the first term free, then {both}.',
                ),
            ),
        ),
        faq=(
            ("How do I make ID cards for my students?",
             "Add each child's photo to their record, choose the class and press Print ID cards. Classnode makes a "
             "PDF with ten cards to an A4 sheet, fronts and backs, ready to print, cut and laminate."),
            ("Do we need a plastic card printer?",
             "No. A colour printer, A4 paper and a laminator are enough. The cards are credit card size, 85.6 by 54 "
             "millimetres."),
            ("What does the QR code show?",
             "Whether the card is valid, with the child's name, class and photo. It never shows a phone number, an "
             "address or a date of birth."),
            ("Can we print one card for a child who lost theirs?",
             "Yes. Tick that child and print. The new card has the same code as the old one."),
            ("Can we make staff ID cards?",
             "No. Classnode makes student ID cards only."),
        ),
        related=("site-admissions", "site-nursery-primary", "site-pricing"),
    ),
)
