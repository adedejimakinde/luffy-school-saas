"""The Oyo State school calendar the setup page offers: data only.

**Next session, change this file and nothing else.** `academics.calendar_preset`
reads it, and the button's label is drawn from `SESSION`. The `name` of each
term is a `TermName` value. `mid_term_break` is the days off inside a term; it
is only used to suggest the number of days opened, and no field holds it.
"""

from datetime import date

SESSION = "2026/2027"

SOURCES = (
    "Oyo State Ministry of Education, Science and Technology calendar, as reported by MySchoolGist",
    "Oyo State Ministry of Education, Science and Technology calendar, as reported by Legit",
)

TERMS = (
    {
        "name": "second",
        "starts_on": date(2027, 1, 4),
        "ends_on": date(2027, 4, 2),
        "open_day": date(2027, 2, 17),
        "mid_term_break": (date(2027, 2, 18), date(2027, 2, 19)),
    },
    {
        "name": "third",
        "starts_on": date(2027, 4, 26),
        "ends_on": date(2027, 7, 30),
        "open_day": date(2027, 6, 9),
        "mid_term_break": (),
    },
)
