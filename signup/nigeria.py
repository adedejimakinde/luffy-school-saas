"""What setup step 1 knows about a Nigerian secondary school before it is told.

The states, the term a date falls in, the classes a choice of arms makes, and
the usual subjects. All plain data and pure functions, so every rule is tested
alone (`signup/tests/test_nigeria.py`). `docs/signup.md` says where each came
from and what a school can change afterwards.
"""

from dataclasses import dataclass
from datetime import date, timedelta

#: The 36 states and the Federal Capital Territory, as a school writes them.
STATES = (
    "Abia", "Adamawa", "Akwa Ibom", "Anambra", "Bauchi", "Bayelsa", "Benue", "Borno",
    "Cross River", "Delta", "Ebonyi", "Edo", "Ekiti", "Enugu", "FCT Abuja", "Gombe",
    "Imo", "Jigawa", "Kaduna", "Kano", "Katsina", "Kebbi", "Kogi", "Kwara", "Lagos",
    "Nasarawa", "Niger", "Ogun", "Ondo", "Osun", "Oyo", "Plateau", "Rivers", "Sokoto",
    "Taraba", "Yobe", "Zamfara",
)

#: The state whose own report sheet Classnode prints (`results.ogun`). Every
#: other state starts on the Standard card.
OGUN = "Ogun"

#: The Nigerian language a state's secondary schools usually teach.
_YORUBA = {"Lagos", "Ogun", "Oyo", "Osun", "Ondo", "Ekiti"}
_IGBO = {"Abia", "Anambra", "Ebonyi", "Enugu", "Imo"}
_HAUSA = {
    "Bauchi", "Gombe", "Jigawa", "Kaduna", "Kano", "Katsina", "Kebbi", "Sokoto",
    "Zamfara", "Yobe", "Borno", "Adamawa", "Taraba",
}


def language_of(state: str) -> str:
    if state in _YORUBA:
        return "Yoruba"
    if state in _IGBO:
        return "Igbo"
    if state in _HAUSA:
        return "Hausa"
    return ""


# -- the calendar ----------------------------------------------------------------

FIRST, SECOND, THIRD = "first", "second", "third"
TERM_NAMES = {FIRST: "First term", SECOND: "Second term", THIRD: "Third term"}


def _nth_weekday(year, month, weekday, n):
    """The `n`th `weekday` (Monday 0) of a month."""
    day = date(year, month, 1)
    day += timedelta(days=(weekday - day.weekday()) % 7)
    return day + timedelta(weeks=n - 1)


def _last_weekday(year, month, weekday):
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    day = nxt - timedelta(days=1)
    return day - timedelta(days=(day.weekday() - weekday) % 7)


MONDAY, FRIDAY = 0, 4


@dataclass(frozen=True)
class TermDates:
    session: str
    name: str
    starts_on: date
    ends_on: date

    @property
    def label(self):
        return f"{self.session} session, {TERM_NAMES[self.name]}"


def dates_of(session: str, name: str) -> TermDates:
    """A term's usual dates: the second Monday of September to the third Friday
    of December; the second Monday of January to the first Friday of April; the
    last Monday of April to the third Friday of July. The school changes its own
    dates under Setup; these only start it off."""
    first_year = int(session[:4])
    if name == FIRST:
        return TermDates(session, name, _nth_weekday(first_year, 9, MONDAY, 2), _nth_weekday(first_year, 12, FRIDAY, 3))
    year = first_year + 1
    if name == SECOND:
        return TermDates(session, name, _nth_weekday(year, 1, MONDAY, 2), _nth_weekday(year, 4, FRIDAY, 1))
    return TermDates(session, name, _last_weekday(year, 4, MONDAY), _nth_weekday(year, 7, FRIDAY, 3))


def session_of(first_year: int) -> str:
    return f"{first_year}/{first_year + 1}"


def term_for(today: date) -> TermDates:
    """The term a school signing up on `today` is in, or about to start.

    August to December is the first term of the session starting that year
    (August is the long holiday, and the next thing is first term). January to
    the middle of April is the second term, and after that the third, of the
    session that started the year before."""
    if today.month >= 8:
        return dates_of(session_of(today.year), FIRST)
    if today < date(today.year, 4, 16):
        return dates_of(session_of(today.year - 1), SECOND)
    return dates_of(session_of(today.year - 1), THIRD)


def session_choices(today: date) -> list:
    """The sessions step 1 offers: the one `today` is in, and either side."""
    current = int(term_for(today).session[:4])
    return [session_of(y) for y in (current - 1, current, current + 1)]


# -- classes ---------------------------------------------------------------------

#: The two sections a secondary school runs, in order: (key, name, years).
SECTIONS = (
    ("jss", "Junior secondary", ("JSS 1", "JSS 2", "JSS 3")),
    ("ss", "Senior secondary", ("SS 1", "SS 2", "SS 3")),
)
MAX_ARMS = 8
ARM_LETTERS = "ABCDEFGH"


def class_names(arms: dict) -> list:
    """`[(name, level)]` for `{"jss": 3, "ss": 2}`: JSS 1A, JSS 1B, JSS 1C, ...

    One arm is the year's own name ("JSS 1"); two or more take letters. The
    level orders the years, JSS 1 first, so the roll and the registers list the
    classes as a school reads them."""
    out = []
    level = 0
    for key, _name, years in SECTIONS:
        n = int(arms.get(key) or 0)
        for year in years:
            level += 1
            if n <= 0:
                continue
            if n == 1:
                out.append((year, level))
            else:
                out.extend((f"{year}{ARM_LETTERS[i]}", level) for i in range(min(n, MAX_ARMS)))
    return out


def class_range(arms: dict) -> str:
    """"JSS 1A to SS 3B", the first and last class, or "" for none."""
    names = [name for name, _ in class_names(arms)]
    if not names:
        return ""
    return names[0] if len(names) == 1 else f"{names[0]} to {names[-1]}"


# -- subjects --------------------------------------------------------------------

#: (name, code, department, sections). Department is the Ogun senior sheet's
#: column heading (`gradebook.models.Department`). The core subjects of the
#: national curriculum for JSS and SS; a school adds, renames or retires any of
#: them under Subjects.
SUBJECTS = (
    ("English Language", "ENG", "general", {"jss", "ss"}),
    ("Mathematics", "MTH", "general", {"jss", "ss"}),
    ("Civic Education", "CVE", "general", {"jss", "ss"}),
    ("Basic Science", "BSC", "science", {"jss"}),
    ("Basic Technology", "BTE", "technology", {"jss"}),
    ("Social Studies", "SOS", "humanities", {"jss"}),
    ("Business Studies", "BUS", "business", {"jss"}),
    ("Cultural and Creative Arts", "CCA", "humanities", {"jss"}),
    ("Physical and Health Education", "PHE", "general", {"jss"}),
    ("Computer Studies", "CMP", "technology", {"jss", "ss"}),
    ("Agricultural Science", "AGR", "science", {"jss", "ss"}),
    ("Christian Religious Studies", "CRS", "humanities", {"jss", "ss"}),
    ("Islamic Religious Studies", "IRS", "humanities", {"jss", "ss"}),
    ("Physics", "PHY", "science", {"ss"}),
    ("Chemistry", "CHM", "science", {"ss"}),
    ("Biology", "BIO", "science", {"ss"}),
    ("Further Mathematics", "FMT", "science", {"ss"}),
    ("Economics", "ECO", "business", {"ss"}),
    ("Financial Accounting", "ACC", "business", {"ss"}),
    ("Government", "GOV", "humanities", {"ss"}),
    ("Literature in English", "LIT", "humanities", {"ss"}),
    ("Geography", "GEO", "humanities", {"ss"}),
)
_LANGUAGE_CODES = {"Yoruba": "YOR", "Igbo": "IGB", "Hausa": "HAU"}


def subjects_for(arms: dict, state: str) -> list:
    """`[(name, code, department)]` for the sections chosen, with the state's language."""
    chosen = {key for key, _n, _y in SECTIONS if int(arms.get(key) or 0) > 0}
    out = [(n, c, d) for n, c, d, sections in SUBJECTS if sections & chosen]
    language = language_of(state)
    if chosen and language:
        out.append((language, _LANGUAGE_CODES[language], "humanities"))
    return out


#: The Standard card's papers for a new school: two tests and the exam, the
#: 40 and 60 most Nigerian secondary schools use. The Ogun card brings its own
#: four (`results.ogun.ASSESSMENTS`). A school changes either under Teaching.
STANDARD_PAPERS = (("1st Test", 20), ("2nd Test", 20), ("Exam", 60))


__all__ = [
    "OGUN",
    "SECTIONS",
    "STANDARD_PAPERS",
    "STATES",
    "SUBJECTS",
    "TERM_NAMES",
    "TermDates",
    "class_names",
    "class_range",
    "dates_of",
    "language_of",
    "session_choices",
    "subjects_for",
    "term_for",
]
