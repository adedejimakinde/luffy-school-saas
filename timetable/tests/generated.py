"""A made-up secondary school for the auto-fill: 30 class arms and 40 teachers.

Five arms in each of six years, a week of 40 periods, and every class asking for all
but two of them. Not a test module: `test_fill` reads it as plain data and
`test_filling` writes it into a school.
"""

from timetable.fill import Want

DAYS = {day: list(range(1, 9)) for day in range(1, 6)}

#: Subject, periods a week in a junior class, in a senior one. 38 of 40 in each.
LOADS = (
    ("English Language", 5, 5), ("Mathematics", 5, 5), ("Civic Education", 2, 2),
    ("Basic Science", 4, 0), ("Basic Technology", 3, 0), ("Social Studies", 3, 0),
    ("Yoruba", 3, 0), ("Business Studies", 3, 0), ("Computer Studies", 2, 2),
    ("Agricultural Science", 3, 0), ("Home Economics", 2, 0), ("Physical Education", 1, 1),
    ("Fine Art", 2, 0), ("Biology", 0, 4), ("Chemistry", 0, 4), ("Physics", 0, 4),
    ("Economics", 0, 4), ("Geography", 0, 3), ("Further Mathematics", 0, 4),
)
ARMS, TEACHERS = 30, 40


def class_names():
    return [f"{stage} {year}{arm}" for stage in ("JSS", "SS") for year in (1, 2, 3) for arm in "ABCDE"]


def loads_of(name):
    """`[(subject index, periods)]` for one class."""
    column = 1 if name.startswith("JSS") else 2
    return [(s, load[column]) for s, load in enumerate(LOADS) if load[column]]


def deal_teachers():
    """`{(class index, subject index): teacher index}`, forty teachers, the busiest teaching all 40 periods.

    Each subject gets teachers in proportion to its periods, and its classes go to
    whichever of them has the least so far.
    """
    names = class_names()
    demand = {}
    for c, name in enumerate(names):
        for s, periods in loads_of(name):
            demand.setdefault(s, []).append((c, periods))
    totals = {s: sum(p for _, p in rows) for s, rows in demand.items()}
    count = {s: 1 for s in demand}
    while sum(count.values()) < TEACHERS:
        count[max(count, key=lambda s: totals[s] / count[s])] += 1
    teaches, first = {}, 0
    for s in sorted(demand):
        load = {first + n: 0 for n in range(count[s])}
        first += count[s]
        for c, periods in sorted(demand[s], key=lambda row: -row[1]):
            teacher = min(load, key=lambda t: (load[t], t))
            load[teacher] += periods
            teaches[(c, s)] = teacher
    return teaches


def wants():
    teaches = deal_teachers()
    return [
        Want(class_id=c, subject_id=s, teacher_id=1000 + teaches[(c, s)], periods=periods)
        for c, name in enumerate(class_names())
        for s, periods in loads_of(name)
    ]
