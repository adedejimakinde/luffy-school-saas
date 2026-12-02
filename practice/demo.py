"""A few demo questions per subject, for tests and a fresh demo server, and never live.

Each is plainly marked: its stem starts `DEMO:`, its topic is `Demo`, and it is saved as
a **draft**, with no reviewer, so it is never served (`practice.paper` draws live
questions only) until somebody reviews it and puts it live in the admin. Real questions
come through the admin, one at a time or as a CSV (`practice.importing`).
`python manage.py seed_practice_demo` adds them; running it again adds nothing.
"""

from .models import PracticeQuestion

MARK = "DEMO: "
TOPIC = "Demo"

#: subject: [(stem, A, B, C, D, answer, explanation)]
QUESTIONS = {
    "use-of-english": [
        ("Choose the option nearest in meaning to the word in capitals: The manager was CANDID about the problems.",
         "frank", "secretive", "angry", "careless", "A", "Candid means open and honest, so frank is nearest in meaning."),
        ("Choose the word with a different vowel sound from the others.", "seat", "meet", "sit", "heat", "C",
         "Sit has a short vowel. Seat, meet and heat share the same long vowel."),
        ("Choose the option that best completes the sentence: Neither the teacher nor the students ___ in the hall.",
         "was", "is", "were", "has been", "C",
         "With neither and nor, the verb agrees with the nearer subject. Students is plural, so were is right."),
    ],
    "mathematics": [
        ("Simplify 2³ × 2².", "10", "32", "64", "1024", "B",
         "Multiply powers of the same base by adding the indices: 2 to the power 5 is 32."),
        ("Solve for x: 3x + 5 = 20.", "3", "5", "15", "25", "B", "Take 5 from both sides to get 3x = 15, then divide by 3: x = 5."),
        ("Find the mean of 4, 7, 9 and 12.", "7", "8", "9", "32", "B", "The sum is 32 and there are 4 numbers, so the mean is 32 ÷ 4 = 8."),
    ],
    "physics": [
        ("What is the SI unit of force?", "joule", "watt", "newton", "pascal", "C",
         "Force is measured in newtons. The joule is energy, the watt is power and the pascal is pressure."),
        ("A car travels 120 m in 8 s at a steady speed. What is its speed?", "15 m/s", "960 m/s", "0.07 m/s", "112 m/s", "A",
         "Speed is distance divided by time: 120 ÷ 8 = 15 m/s."),
        ("Which of these is a vector quantity?", "mass", "speed", "displacement", "energy", "C",
         "A vector has size and direction. Displacement has both; the others have size only."),
    ],
    "chemistry": [
        ("What is the atomic number of an element?", "the number of neutrons", "the number of protons",
         "the number of protons and neutrons", "the number of electron shells", "B",
         "The atomic number is the number of protons in the nucleus of each atom."),
        ("Which method best gets salt back from salt water?", "filtration", "evaporation", "decantation", "sieving", "B",
         "The salt is dissolved, so filtering will not hold it back. Evaporating the water leaves the salt."),
        ("What is the pH of a neutral solution at 25 °C?", "0", "1", "7", "14", "C",
         "A neutral solution has a pH of 7. Below 7 is acidic and above 7 is alkaline."),
    ],
    "biology": [
        ("Which organelle is the site of aerobic respiration in a cell?", "nucleus", "ribosome", "mitochondrion", "cell wall", "C",
         "Aerobic respiration releases energy in the mitochondria."),
        ("What is the main function of red blood cells?", "to fight infection", "to carry oxygen", "to clot blood",
         "to make antibodies", "B", "Red blood cells carry oxygen, held by the haemoglobin in them."),
        ("In the food chain grass, grasshopper, lizard, hawk, which is the primary consumer?", "grass", "grasshopper",
         "lizard", "hawk", "B", "The primary consumer eats the producer. The grasshopper eats the grass."),
    ],
    "economics": [
        ("What is opportunity cost?", "the money price of a good", "the alternative given up when a choice is made",
         "the cost of production", "the cost of imports", "B",
         "Opportunity cost is the next best alternative given up when a choice is made."),
        ("When the price of a normal good rises, other things being equal, the quantity demanded", "rises", "falls",
         "stays the same", "doubles", "B", "By the law of demand, a higher price means a smaller quantity demanded."),
        ("Which of these is a function of money?", "a medium of exchange", "a factor of production", "a type of tax",
         "a market structure", "A", "Money is a medium of exchange, a measure of value, a store of value and a standard of deferred payment."),
    ],
    "government": [
        ("In which year did Nigeria become independent?", "1914", "1960", "1963", "1999", "B",
         "Nigeria became independent on 1 October 1960, and a republic in 1963."),
        ("Which organ of government makes laws?", "the executive", "the judiciary", "the legislature", "the civil service", "C",
         "The legislature makes laws, the executive carries them out and the judiciary interprets them."),
        ("The theory of separation of powers is most associated with", "Montesquieu", "Karl Marx", "Adam Smith", "Plato", "A",
         "Montesquieu set out the separation of powers in The Spirit of the Laws."),
    ],
    "literature-in-english": [
        ("A story in which characters and events stand for ideas or moral qualities is", "an allegory", "an elegy",
         "a sonnet", "a farce", "A", "In an allegory the characters and events stand for ideas beyond themselves."),
        ("A poem of fourteen lines is called", "a ballad", "a sonnet", "an ode", "a limerick", "B", "A sonnet has fourteen lines."),
        ("The wind whispered through the trees. This line is an example of", "simile", "personification", "hyperbole",
         "alliteration", "B", "Whispering is a human action given to the wind, which is personification."),
    ],
    "commerce": [
        ("Which of these is an aid to trade?", "farming", "insurance", "mining", "fishing", "B",
         "Insurance helps trade happen by covering risk. The others are kinds of production."),
        ("A business owned and run by one person is", "a sole proprietorship", "a partnership", "a public company",
         "a cooperative", "A", "A sole proprietor owns the business alone and takes all its profit and risk."),
        ("The document a seller sends a buyer showing the goods supplied and the amount owed is", "a receipt", "an invoice",
         "a quotation", "an order", "B", "An invoice shows what was supplied and what the buyer owes."),
    ],
    "principles-of-accounts": [
        ("In double entry, every transaction is recorded", "once", "twice, as a debit and a credit", "only as a debit",
         "only in the cash book", "B", "Each transaction has a debit entry in one account and an equal credit entry in another."),
        ("Which of these is a current asset?", "land", "buildings", "inventory", "a motor van", "C",
         "Inventory is expected to be sold within the year, so it is a current asset. The others are non-current."),
        ("Opening capital is ₦50,000, profit is ₦20,000 and drawings are ₦5,000. What is the closing capital?",
         "₦65,000", "₦75,000", "₦45,000", "₦70,000", "A",
         "Closing capital is opening capital plus profit less drawings: 50,000 + 20,000 less 5,000 is 65,000."),
    ],
    "geography": [
        ("On a map with a scale of 1:50,000, 4 cm on the map stands for", "2 km", "20 km", "200 m", "0.5 km", "A",
         "4 × 50,000 = 200,000 cm, which is 2,000 m or 2 km."),
        ("Which is the longest river in Nigeria?", "Benue", "Niger", "Kaduna", "Ogun", "B",
         "The Niger is the longest river in Nigeria. The Benue is its largest tributary."),
        ("Rocks formed when magma cools are", "sedimentary", "metamorphic", "igneous", "organic", "C",
         "Igneous rocks, such as granite and basalt, form from cooled magma or lava."),
    ],
    "christian-religious-studies": [
        ("Who led the Israelites out of Egypt?", "Abraham", "Moses", "David", "Joshua", "B",
         "God called Moses to lead the Israelites out of slavery in Egypt (Exodus 3)."),
        ("In which town was Jesus born?", "Nazareth", "Jerusalem", "Bethlehem", "Capernaum", "C",
         "Matthew and Luke both say Jesus was born in Bethlehem of Judea."),
        ("Who was the first king of Israel?", "Saul", "David", "Solomon", "Samuel", "A",
         "Samuel anointed Saul as the first king of Israel (1 Samuel 10)."),
    ],
    "islamic-studies": [
        ("How many pillars of Islam are there?", "three", "four", "five", "six", "C",
         "The five pillars are the Shahadah, Salat, Zakat, Sawm and Hajj."),
        ("Zakat is", "fasting in Ramadan", "obligatory almsgiving", "the pilgrimage to Makkah", "the five daily prayers", "B",
         "Zakat is the obligatory giving of a share of wealth to those entitled to it."),
        ("The opening chapter of the Qur'an is", "Surah al-Baqarah", "Surah al-Fatihah", "Surah al-Ikhlas", "Surah Yasin", "B",
         "Al-Fatihah, the Opening, is the first surah of the Qur'an."),
    ],
    "agricultural-science": [
        ("Which soil holds the most water?", "sandy soil", "loamy soil", "clay soil", "gravel", "C",
         "Clay has the finest particles and the smallest pores, so it holds the most water."),
        ("Which of these animals is a ruminant?", "pig", "goat", "chicken", "rabbit", "B",
         "A goat chews the cud and has a stomach with four parts, so it is a ruminant."),
        ("Urea is a fertiliser that mainly supplies", "nitrogen", "phosphorus", "potassium", "calcium", "A",
         "Urea is rich in nitrogen, which plants need for leafy growth."),
    ],
}


def seed():
    """Add every demo question not already there, as a draft. Answers how many were added."""
    have = set(PracticeQuestion.objects.filter(topic=TOPIC).values_list("subject", "stem"))
    new = [
        PracticeQuestion(
            subject=subject, topic=TOPIC, stem=MARK + stem, option_a=a, option_b=b, option_c=c, option_d=d,
            answer=answer, explanation=explanation, status=PracticeQuestion.Status.DRAFT,
        )
        for subject, rows in QUESTIONS.items()
        for stem, a, b, c, d, answer, explanation in rows
        if (subject, MARK + stem) not in have
    ]
    PracticeQuestion.objects.bulk_create(new)
    return len(new)
