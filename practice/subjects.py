"""The subjects of the free CBT practice, and what each page says about itself.

Pure data: no model, no request and nothing from a school. `website.views` reads
the titles and descriptions from here so the sitemap and `/llms.txt` list the
pages with the rest of the site, and `practice.views` draws the pages from it.

The counts and the pace are the UTME's: Use of English has 60 questions and every
other subject 40, four subjects make 180 questions in 2 hours, which is 40 seconds
a question. A practice test of one subject keeps that pace.
"""

from dataclasses import dataclass

#: The UTME's pace: 180 questions in 2 hours.
SECONDS_PER_QUESTION = 40
ENGLISH = "use-of-english"
ENGLISH_QUESTIONS = 60
OTHER_QUESTIONS = 40
#: A full mock: English and three more.
MOCK_CHOICES = 3
MOCK_QUESTIONS = ENGLISH_QUESTIONS + MOCK_CHOICES * OTHER_QUESTIONS
MOCK_SECONDS = MOCK_QUESTIONS * SECONDS_PER_QUESTION

#: The line every practice page shows, word for word.
NOT_AFFILIATED = "JAMB-style practice. Classnode is not affiliated with JAMB."

#: The call to action on the results screen, word for word.
CTA = (
    "Want this for your SSS 3 class? Classnode CBT lets teachers set timed tests, mark them "
    "automatically and send scores into CA, even when the network drops. First term free."
)


def duration_words(seconds):
    """`1600` as "26 minutes 40 seconds", `7200` as "2 hours"."""
    hours, rest = divmod(int(seconds), 3600)
    minutes, secs = divmod(rest, 60)
    parts = []
    for value, one in ((hours, "hour"), (minutes, "minute"), (secs, "second")):
        if value:
            parts.append(f"{value} {one}{'' if value == 1 else 's'}")
    return " ".join(parts) or "0 seconds"


@dataclass(frozen=True)
class Subject:
    slug: str
    name: str
    #: The page's `<title>`, under 60 characters.
    title: str
    #: Two or three sentences under the H1.
    intro: str
    #: What the subject's questions cover, as one sentence.
    covers: str
    #: Two more questions and answers of the subject's own; the page adds what it
    #: covers and how long it takes (`faq()`).
    more: tuple

    @property
    def questions(self):
        return ENGLISH_QUESTIONS if self.slug == ENGLISH else OTHER_QUESTIONS

    @property
    def seconds(self):
        return self.questions * SECONDS_PER_QUESTION

    @property
    def duration(self):
        return duration_words(self.seconds)

    @property
    def route(self):
        return f"site-cbt-practice-{self.slug}"

    @property
    def path(self):
        return f"/tools/cbt-practice/{self.slug}/"

    @property
    def h1(self):
        return f"Free JAMB {self.name} CBT practice test"

    @property
    def description(self):
        return (
            f"Free JAMB {self.name} CBT practice: {self.questions} timed questions at UTME pace, "
            "a score out of 100 and every answer explained. No sign in."
        )

    def faq(self):
        """Four questions and answers, all this subject's own."""
        return [
            (f"What does the {self.name} practice cover?", self.covers),
            (
                f"How long is the {self.name} practice test?",
                f"The {self.name} test has {self.questions} questions in {self.duration}. That is 40 seconds "
                "a question, the pace of the UTME, where 180 questions are answered in 2 hours. The test "
                "submits itself when the timer reaches zero, and your answers stay on your device if the "
                "network drops.",
            ),
            *self.more,
        ]


SUBJECTS = (
    Subject(
        ENGLISH,
        "Use of English",
        "Free JAMB Use of English CBT Practice Test | Classnode",
        "Use of English is the one paper every UTME candidate sits, and it has 60 questions where every "
        "other subject has 40. This practice gives you 60 questions in 40 minutes, the pace of the real "
        "exam, so you learn to read a passage and move on without losing time.",
        "Comprehension and summary passages, lexis and structure (words, sentences and what they mean), "
        "and oral forms such as vowels, consonants and stress. Each question is checked by a reviewer and "
        "comes with an explanation.",
        (
            ("Why does the English practice have 60 questions?",
             "Use of English is compulsory in the UTME and has 60 questions, while each of the other three "
             "subjects has 40. The practice keeps the same count, so your score out of 100 comes from 60 "
             "answers, as it would on the day."),
            ("How can I get faster at comprehension questions?",
             "Read the questions before the passage so you know what to look for, answer the ones you are "
             "sure of first, and flag the rest for review. The timer here gives you 40 seconds a question, "
             "so you feel the pace before the exam."),
        ),
    ),
    Subject(
        "mathematics",
        "Mathematics",
        "Free JAMB Mathematics CBT Practice Test | Classnode",
        "Mathematics rewards speed as much as knowledge: 40 questions in 26 minutes 40 seconds leaves no "
        "time to get stuck. Work through a timed set here, use the on-screen calculator as you would in "
        "the exam hall, then read how each answer is worked out.",
        "Number and numeration, algebra, geometry and trigonometry, calculus, and statistics. Each test "
        "draws its questions at random from the reviewed bank, so two attempts are rarely the same.",
        (
            ("Can I use a calculator in the Mathematics practice?",
             "Yes. Press Calculator for a simple on-screen calculator, like the one on a CBT exam screen. "
             "It adds, subtracts, multiplies and divides, so practise doing the rest of the working on paper."),
            ("What should I do with a question I cannot solve quickly?",
             "Flag it for review and move on. Every question carries the same mark, so a hard one is worth "
             "no more than an easy one. Come back to flagged questions from the question grid before you submit."),
        ),
    ),
    Subject(
        "physics",
        "Physics",
        "Free JAMB Physics CBT Practice Test | Classnode",
        "Physics questions mix calculation with ideas, and many candidates lose marks to the clock rather "
        "than to the physics. This free test gives you 40 Physics questions at UTME pace, then shows the "
        "right answer and the reason for each one.",
        "Measurement and units, motion and forces, work, energy and power, heat, waves and sound, light, "
        "electricity and magnetism, and modern physics. The mix changes with every attempt.",
        (
            ("Do I need to memorise formulas for the Physics test?",
             "Yes. No formula sheet is given, in this practice or in the exam. Where a question needs a "
             "formula, the explanation after the test names it and shows how it is used."),
            ("Is a calculator available for Physics?",
             "Yes. The on-screen calculator handles the arithmetic, so you can check a division or a "
             "product without leaving the question."),
        ),
    ),
    Subject(
        "chemistry",
        "Chemistry",
        "Free JAMB Chemistry CBT Practice Test | Classnode",
        "Chemistry in the UTME covers a wide syllabus, from atomic structure to organic compounds, in 40 "
        "questions. Practise under the clock here and use the explanations afterwards to find the topics "
        "you need to revise.",
        "Separation of mixtures, atomic structure and bonding, the gas laws, the mole concept, acids, bases "
        "and salts, electrolysis, rates of reaction and equilibrium, and organic chemistry.",
        (
            ("How should I use the explanations after a Chemistry test?",
             "Read the explanation for every question you got wrong, and for any you guessed. Note the "
             "topic shown with each question, and revise the topics that come up more than once."),
            ("Can I take the Chemistry test more than once?",
             "Yes, as often as you like. Each attempt draws a fresh set of 40 questions at random and "
             "shuffles the options, so you cannot simply remember the letters."),
        ),
    ),
    Subject(
        "biology",
        "Biology",
        "Free JAMB Biology CBT Practice Test | Classnode",
        "Biology is one of the most popular UTME subjects, and it tests a lot of facts in little time. Take "
        "40 timed questions here, see your score out of 100, and read a short explanation for every answer.",
        "Variety of organisms, form and function, ecology, heredity and variation, and evolution. Questions "
        "are written to the UTME syllabus and checked by a reviewer before they go live.",
        (
            ("How is my Biology score worked out?",
             "Each correct answer counts the same, and your score is the share you got right, out of 100. "
             "If you get 28 of 40 right, your score is 70."),
            ("Should I guess when I am not sure?",
             "Yes. A wrong answer loses nothing here, so never leave a question blank. Pick your best "
             "answer, flag it, and come back to it if time allows."),
        ),
    ),
    Subject(
        "economics",
        "Economics",
        "Free JAMB Economics CBT Practice Test | Classnode",
        "Economics questions test definitions, graphs described in words, and simple calculations. This "
        "practice gives you 40 timed questions at the pace of the UTME, with the right answer and a short "
        "reason for each one at the end.",
        "Basic economic ideas, demand and supply, production and costs, market structures, national income, "
        "money and banking, public finance, international trade, and the Nigerian economy.",
        (
            ("Are there calculation questions in Economics?",
             "Some, such as elasticity, costs and national income. The on-screen calculator is there for "
             "the arithmetic, and the explanation shows the working."),
            ("How do I get better at Economics definitions?",
             "Learn the exact wording of the key terms, because options often differ by one word. When you "
             "review your test, compare your choice with the right one and note what made it wrong."),
        ),
    ),
    Subject(
        "government",
        "Government",
        "Free JAMB Government CBT Practice Test | Classnode",
        "Government mixes political ideas with Nigerian history and the constitution. Sit 40 timed "
        "questions here, then read the explanation for each one to fix the dates, terms and institutions "
        "you mixed up.",
        "Elements of government, political ideologies, constitutions, the organs of government, parties and "
        "elections, Nigerian political development, foreign policy, and international organisations.",
        (
            ("Do I need to know dates for Government?",
             "Some. Key years in Nigeria's history come up, such as independence in 1960 and becoming a "
             "republic in 1963. The explanations give the date and why it matters."),
            ("Which constitution do the Government questions use?",
             "The 1999 Constitution of the Federal Republic of Nigeria, as amended, unless a question names "
             "an earlier one, such as the 1963 or the 1979 Constitution."),
        ),
    ),
    Subject(
        "literature-in-english",
        "Literature in English",
        "Free JAMB Literature in English CBT Practice | Classnode",
        "Literature in English tests how well you read drama, prose and poetry, and how well you know "
        "literary terms. These 40 timed questions focus on terms, devices and general appreciation, with an "
        "explanation for each answer.",
        "Literary terms and devices, the features of drama, prose and poetry, and the appreciation of short "
        "unseen extracts.",
        (
            ("How do I answer questions on an unseen poem?",
             "Read the extract twice: once for its meaning and once for its devices, such as imagery, tone "
             "and figures of speech. Then rule out any option the words of the extract do not support."),
            ("Are the set texts in this practice?",
             "Mostly not. Set texts change from year to year, so this practice keeps to what every year "
             "shares. Read your set texts alongside it, using the list in the current JAMB brochure."),
        ),
    ),
    Subject(
        "commerce",
        "Commerce",
        "Free JAMB Commerce CBT Practice Test | Classnode",
        "Commerce covers the everyday working of trade, from the market stall to the stock exchange. Take "
        "40 timed questions here and use the explanations to check the terms and processes that are easy "
        "to confuse.",
        "Occupations and production, home and foreign trade, aids to trade such as banking, insurance, "
        "transport and communication, business units, the stock exchange, and the elements of marketing.",
        (
            ("How is Commerce different from Principles of Accounts?",
             "Commerce is about how trade and business work. Principles of Accounts is about recording and "
             "reporting a business's money. Many candidates take both, and there is a practice test for each."),
            ("What is the best way to revise Commerce?",
             "Learn the documents of trade, such as invoices, receipts and bills of lading, and what each is "
             "for. Many questions ask which document or which kind of business fits a short situation."),
        ),
    ),
    Subject(
        "principles-of-accounts",
        "Principles of Accounts",
        "Free JAMB Principles of Accounts CBT Practice | Classnode",
        "Principles of Accounts questions test the rules of double entry and the layout of final accounts, "
        "often with a short calculation. Practise 40 questions under the clock here, with the working "
        "explained after you submit.",
        "Double entry, books of original entry, the trial balance, final accounts of sole traders, control "
        "accounts, partnership and company accounts, not-for-profit accounts, and public sector accounting.",
        (
            ("Can I use a calculator for Principles of Accounts?",
             "Yes. The on-screen calculator is there for totals and balances. Practise setting out the "
             "working on paper, as you would in the exam hall."),
            ("How do I check a debit or credit question quickly?",
             "Ask what the business receives and what it gives. The account that receives value is debited "
             "and the account that gives value is credited. The explanations after the test use the same rule."),
        ),
    ),
    Subject(
        "geography",
        "Geography",
        "Free JAMB Geography CBT Practice Test | Classnode",
        "Geography in the UTME runs from map reading to the regional geography of Nigeria. Sit 40 timed "
        "questions here and read the explanation for every answer, including the working for scale and "
        "distance questions.",
        "Practical geography (maps, scale and direction), physical geography (rocks, landforms, weather and "
        "climate), human geography (population, settlement and economic activity), and the geography of "
        "Nigeria and Africa.",
        (
            ("Are there map reading questions without a map?",
             "Yes. Some questions describe a scale, a bearing or a contour pattern in words. Work them out "
             "on paper, and use the on-screen calculator for scale and distance."),
            ("Which Nigerian topics come up in Geography?",
             "Relief and drainage, climate and vegetation, population, agriculture, minerals and industry, "
             "and transport. Learn where each is found on a map of Nigeria."),
        ),
    ),
    Subject(
        "christian-religious-studies",
        "Christian Religious Studies",
        "Free JAMB CRS CBT Practice Test | Classnode",
        "Christian Religious Studies questions draw on the Old and New Testaments and on what each passage "
        "teaches. Take 40 timed questions here and read a short explanation for each answer when you finish.",
        "Themes from the Old Testament, such as creation, leadership and the prophets, and from the New "
        "Testament, such as the life and teachings of Jesus, the early Church and the letters of the apostles.",
        (
            ("How should I revise for CRS?",
             "Read the passages on the syllabus, not only notes about them. Many questions name a person, a "
             "place or an event and ask what happened or what it teaches."),
            ("Why do the options change order each time?",
             "Each attempt shuffles the four options, so you learn the answer and not its letter. It also "
             "draws a fresh set of CRS questions from the reviewed bank."),
        ),
    ),
    Subject(
        "islamic-studies",
        "Islamic Studies",
        "Free JAMB Islamic Studies CBT Practice Test | Classnode",
        "Islamic Studies questions cover the Qur'an, the Hadith, the principles of faith and Islamic "
        "history. Sit 40 timed questions at UTME pace and read a short explanation for each answer when "
        "you finish.",
        "The Qur'an and its sciences, the Hadith, Tawhid and the articles of faith, Fiqh and the pillars of "
        "Islam, moral teachings, and the history of Islam, including its spread in West Africa and Nigeria.",
        (
            ("Are Arabic terms used in the questions?",
             "Yes, the common ones, such as Tawhid, Salat and Zakat, written in English letters as in most "
             "Nigerian textbooks. The explanation gives the meaning where it helps."),
            ("How should I revise for Islamic Studies?",
             "Learn the key terms and what each pillar and article of faith requires, then the main events "
             "and people of Islamic history. Use the topic shown with each question to see where to read again."),
        ),
    ),
    Subject(
        "agricultural-science",
        "Agricultural Science",
        "Free JAMB Agricultural Science CBT Practice | Classnode",
        "Agricultural Science links science to the farm, from soil and crops to animals and farm business. "
        "Practise 40 timed questions here and use the explanations to fill the gaps before the exam.",
        "General agriculture, agricultural ecology and soil, crop production and protection, animal "
        "production and health, forestry and fisheries, farm machines, and agricultural economics and extension.",
        (
            ("Are there questions on Nigerian crops and animals?",
             "Yes. Many questions name crops and breeds farmed in Nigeria, such as cassava, maize, cocoa and "
             "the West African Dwarf goat, and ask how they are grown, kept or protected."),
            ("How do I remember pests and diseases?",
             "Group them by crop or animal and learn the cause, the sign and the control for each. The "
             "explanations after the test follow the same pattern."),
        ),
    ),
)

BY_SLUG = {subject.slug: subject for subject in SUBJECTS}
CHOICES = [(subject.slug, subject.name) for subject in SUBJECTS]
#: The subjects a mock may add to English.
MOCK_OPTIONS = tuple(subject for subject in SUBJECTS if subject.slug != ENGLISH)


#: The choose-a-mode page and the full mock: their titles and descriptions, by route name.
HOME = (
    "site-cbt-practice",
    "Free JAMB CBT Practice Tests Online | Classnode",
    "Free JAMB-style CBT practice for SSS 3 students: timed tests in 14 UTME subjects or a full "
    "180-question mock, with every answer explained. No sign in.",
)
MOCK = (
    "site-cbt-practice-mock",
    "Free JAMB UTME Mock Exam: 180 Questions | Classnode",
    "A free full UTME mock on a CBT screen: Use of English and three subjects you choose, 180 questions "
    "in 2 hours, scored out of 400 with answers explained.",
)


def pages():
    """Route name to (title, description), for `website.views._PAGES`, in the sitemap's order."""
    return {
        HOME[0]: HOME[1:],
        MOCK[0]: MOCK[1:],
        **{subject.route: (subject.title, subject.description) for subject in SUBJECTS},
    }


HOME_FAQ = [
    ("Is the CBT practice free?",
     "Yes. Every test is free and needs no account and no sign in. Pick a subject or a full mock and start."),
    ("Is this the real JAMB CBT?",
     "No. It is JAMB-style practice made by Classnode, and Classnode is not affiliated with JAMB. The screen "
     "works like a CBT exam: a timer, a question grid, flag for review and an on-screen calculator."),
    ("How is the score worked out?",
     "Each subject is scored out of 100, from the share of its questions you answered correctly. A full mock "
     "adds your four subject scores into a total out of 400."),
    ("What happens if my network drops during a test?",
     "Nothing is lost. All the questions load when you press Start, and your answers are kept in your "
     "browser, so you can carry on and submit without a connection."),
    ("Who writes the questions?",
     "Classnode writes them to the UTME syllabus, and a reviewer checks each one, with its answer and "
     "explanation, before it goes live."),
    ("Do you keep my answers or my score?",
     "No. Your answers and your score stay in your browser. Classnode only counts how many tests are started "
     "and finished in each subject, with no name, address or other detail about you."),
]

MOCK_FAQ = [
    ("How long is the full mock?",
     "2 hours for 180 questions: 60 in Use of English and 40 in each of your three other subjects. It "
     "submits itself when the timer reaches zero."),
    ("Which subjects can I choose?",
     f"Use of English is always included. Choose any three of the other {len(MOCK_OPTIONS)} subjects, to "
     "match the combination for the course you want."),
    ("Can I move between subjects during the mock?",
     "Yes. Use the subject tabs above the question to switch at any time, and the question grid to jump to "
     "any question in that subject."),
    ("How is the total out of 400 worked out?",
     "Each subject is scored out of 100 from the share of its questions you got right, and the four scores "
     "are added together."),
]
