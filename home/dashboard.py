"""What one login sees on the dashboard, built from the school's cached facts.

`home.facts` reads the whole school once and caches it. This module is the
door between those facts and a reader: every tile, attention item, drawing and
activity line is added only when the login holds a role that may open the
page it links to (a tile, a drawing) or take the step it asks for (an
attention item). The role sets are imported from the modules that gate those
pages, never written out again here, for `menu.py`'s reason: a second opinion
on who may do what would drift from the first.

## A teacher sees their own classes

A teacher's attendance, scores, attention items and activity cover the
classes they are class teacher of this term (`ClassTeacher`), not the school.
Subject assignments (`docs/subject-teachers.md`) narrow a teacher's marking,
not this page, so "the classes a teacher teaches" here is still the class they
form-teach. A teacher who also holds a school-wide role (a principal who
teaches) sees the school.

A teacher never sees a fee figure, a payment or a payer's name: those are
`fees.authority.READING_ROLES`', and a teacher is not in it.

## Copy

No em dashes or en dashes in anything a reader sees (`docs/design.md`). A
minus sign is U+2212, the sign, not a dash.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Optional

from django.utils import timezone

from academics.services import PLACEMENT_ROLES, SETUP_ROLES
from academics.sections import PLAIN
from accounts.models import MEMBERSHIP_GRANTING_ROLES, STAFF_ROLES, Role
from attendance.absences import VIEWING_ROLES as SCHOOL_ATTENDANCE_ROLES
from attendance.services import MARKING_ROLES as REGISTER_ROLES
from fees.authority import READING_ROLES as FEE_READING_ROLES
from fees.authority import WRITING_ROLES as FEE_KEEPING_ROLES
from files import service
from files.kinds import SUBMISSIONS_POOL
from gradebook.services import MARK_ENTERING_ROLES
from homework.uploads import nearly_full
from results import services as chain
from results.comments_api import VIEWING_ROLES as REMARK_ROLES
from schools.sections import ALL, NURSERY, SECONDARY, child_word, group_of, levels
from typography import NBSP, keep_together

from . import charts
from .facts import monday_of

#: Who may open the dashboard: every member of staff. What each sees on it is
#: decided item by item below.
HOME_ROLES = STAFF_ROLES

#: Who reads the roll: whoever may admit a child or place one, the set the
#: roll's own link carries (`menu.py`).
ROLL_ROLES = MEMBERSHIP_GRANTING_ROLES | PLACEMENT_ROLES

#: Roles that see the whole school's classes. Anyone else (a teacher) sees
#: the classes they form-teach.
WHOLE_SCHOOL_ROLES = STAFF_ROLES - {Role.TEACHER.value}

MINUS = "−"
MAX_ATTENTION = 5
MAX_ACTIVITY = 5


# -- money and numbers ---------------------------------------------------------


def naira(kobo: int) -> str:
    """"₦48,620,500": whole naira, as the fee book prints them."""
    return f"₦{round(kobo / 100):,}"


def figure(value) -> str:
    """Every number the dashboard prints: at most one decimal, and never a
    trailing ".0". "100", "94.2", "1,234". The one formatter, so no two
    tiles disagree about how a number looks."""
    rounded = round(float(value), 1)
    if rounded == int(rounded):
        return f"{int(rounded):,}"
    return f"{rounded:,.1f}"


def pct(part, whole) -> Optional[str]:
    """"94.2%", "100%"; None when there is nothing to divide by."""
    return f"{figure(part * 100 / whole)}%" if whole else None


def short_naira(kobo: int) -> str:
    """"₦48.6m": a tile's figure, short enough never to wrap. Whole numbers
    from 100 of a unit up, `figure()`'s one decimal below that."""
    value = abs(kobo) / 100
    for unit, suffix in ((1e9, "bn"), (1e6, "m"), (1e3, "k")):
        if value >= unit:
            scaled = value / unit
            return f"₦{figure(round(scaled) if scaled >= 100 else scaled)}{suffix}"
    return f"₦{figure(round(value))}"


def signed(n, unit: str = "") -> str:
    """"+14", "−2", "+1.3", with the true minus sign and `figure()`'s digits."""
    if not round(float(n), 1):
        return f"{unit}0"
    return f"{'+' if n > 0 else MINUS}{unit}{figure(abs(n))}"


def plural(n: int, one: str, many: str = "") -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def percent(part: int, whole: int) -> Optional[int]:
    return round(part * 100 / whole) if whole else None


def join_names(items: list, limit: int = 3) -> str:
    """"JSS 3A, SS 1C and SS 2B", or "... and 4 more"."""
    if len(items) > limit:
        return f"{', '.join(items[:limit])} and {len(items) - limit} more"
    if len(items) > 1:
        return f"{', '.join(items[:-1])} and {items[-1]}"
    return items[0] if items else ""


def _at(value: str) -> datetime:
    return timezone.localtime(datetime.fromisoformat(value))


def when(at: datetime, today: date) -> str:
    """"11:42" today, "Yesterday", else "Tue 6 Oct"."""
    day = at.date()
    if day == today:
        return at.strftime("%H:%M")
    if day == today - timedelta(days=1):
        return "Yesterday"
    return short_day(day)


def short_day(day: date) -> str:
    """"Thu 1 Oct", held on one line."""
    return f"{day.strftime('%a')}{NBSP}{day.day}{NBSP}{day.strftime('%b')}"


def days_ago(at: datetime, today: date) -> str:
    n = (today - at.date()).days
    return "today" if n <= 0 else ("yesterday" if n == 1 else f"{n} days ago")


# -- the reader's scope ----------------------------------------------------------


@dataclass(frozen=True)
class Scope:
    roles: frozenset
    user_id: int
    #: Class ids this login sees: every active class, or a teacher's own.
    classes: frozenset
    whole_school: bool
    names: dict = field(default_factory=dict)
    #: "student", or "pupil" where the classes in view are nursery or primary.
    child: str = "student"

    def may(self, allowed) -> bool:
        return bool(self.roles & allowed)

    def label(self) -> str:
        """"JSS 1C", or "your 2 classes"."""
        if self.whole_school:
            return "the school"
        if len(self.classes) == 1:
            return self.names[next(iter(self.classes))]
        return f"your {len(self.classes)} classes"


def scope_for(facts: dict, roles, user_id: int, child: str = "student") -> Scope:
    people = facts["people"]
    names = {cid: name for cid, name, *_ in people["classes"]}
    whole = bool(set(roles) & WHOLE_SCHOOL_ROLES)
    if whole:
        classes = frozenset(names)
    else:
        classes = frozenset(cid for cid, uid in people["form"] if uid == user_id and cid in names)
    return Scope(frozenset(roles), user_id, classes, whole, names, child)


# -- the page -----------------------------------------------------------------


#: Words that are a role or a title, not a name: a demo login called
#: "Administrator Sunrise" is greeted "Good morning", not "Good morning,
#: Administrator".
_NOT_A_NAME = {
    "admin", "administrator", "principal", "vice", "vp", "teacher", "bursar",
    "parent", "guardian", "student", "staff", "head", "headteacher", "proprietor",
    "school", "office", "user", "demo",
}
#: Honorifics a Nigerian staff room is addressed by. Kept with the surname
#: after them: "Mrs Adeyemi", never "Mrs".
_TITLES = {"mr", "mrs", "ms", "miss", "dr", "prof", "chief", "alhaji", "alhaja", "pastor", "rev", "engr"}


def first_name(user) -> str:
    """The name to greet: `short_name` if set, else the first word of the full
    name, else nothing. Never a username, a role or a bare title."""
    if user.short_name:
        words = user.short_name.split()
    elif user.full_name:
        words = user.full_name.split()
    else:
        return ""
    if not words or words[0].lower().strip(".") in _NOT_A_NAME:
        return ""
    if words[0].lower().strip(".") in _TITLES:
        return f"{words[0]} {words[-1]}" if len(words) > 1 and words[-1].lower() not in _NOT_A_NAME else ""
    return words[0]


def greeting(now: datetime) -> str:
    if now.hour < 12:
        return "Good morning"
    return "Good afternoon" if now.hour < 17 else "Good evening"


def term_block(term: Optional[dict], today: date) -> Optional[dict]:
    if term is None:
        return None
    from academics.models import TermName

    start = monday_of(date.fromisoformat(term["starts_on"]))
    end = date.fromisoformat(term["ends_on"])
    weeks = (end - start).days // 7 + 1
    week = (today - start).days // 7 + 1
    return {
        "id": term["id"],
        "session": term["session"],
        "name": TermName(term["name"]).label,
        "week": week if 1 <= week <= weeks else None,
        "weeks": weeks,
        "start": start,
    }


def narrow(facts: dict, view) -> dict:
    """The same facts, for the section the reader is looking at (`docs/sections.md`).

    The classes first: everything counted by class is counted over `Scope.classes`, which
    is built from them. Then the money, which `home.facts` read for each section apart.
    """
    if view.plain:
        return facts
    classes = [row for row in facts["people"]["classes"] if group_of(row[3]) in view.looking_at]
    money = facts["money"]
    if view.chosen != ALL and money is not None:
        money = facts["money_in"].get(view.chosen, money)
    return {**facts, "people": {**facts["people"], "classes": classes}, "money": money}


def empty_section(school, view, may_add: bool) -> dict:
    """A section that is on and has no class: what to do next, with one button."""
    section = next(s for s in view.running if group_of(s) == view.chosen)
    first = next((lv.name for lv in levels(school, section) if lv.on), "")
    return {
        "title": f"No classes in {view.label} yet",
        "text": f"Add {first} and the rest of its classes. Registers, fees and {child_word(view.chosen, 2)} "
        "all belong to a class."
        if may_add
        else "The school office adds them. This page fills in once they are there.",
        "label": f"Add {first}" if may_add else "",
        "href": f"/setup/sections/{section}/#class",
    }


def build(facts: dict, *, school, user, roles, now: Optional[datetime] = None, view=PLAIN) -> dict:
    """The template's `dash`: everything this login may see, and nothing else.

    `view` is the section being looked at (`academics.sections.view_for()`)."""
    from menu import initials

    child = "student" if view.plain or view.chosen == SECONDARY else "pupil"

    now = timezone.localtime(now) if now else timezone.localtime()
    today = date.fromisoformat(facts["today"])
    facts = narrow(facts, view)
    scope = scope_for(facts, roles, user.pk, child)
    term = term_block(facts["people"]["term"], today)
    dash = {
        "school": {"name": school.name, "initials": initials(school.name), "crest_url": facts["crest"]},
        "greeting": greeting(now),
        "name": first_name(user),
        "term": term,
        "today": today,
        "setup": None,
        "waiting": None,
        "tiles": [],
        "attention": [],
        "fees": None,
        "week": None,
        "activity": [],
        # A section switched on that has no class yet.
        "empty": None,
        # "All sections": three totals and nothing else.
        "totals_only": False,
    }
    if facts["setting_up"]:
        dash["greeting"] = "Welcome"
        # The steps themselves are `onboarding.progress`'s: the administrator
        # gets the next one as a card above this, and the principal how far
        # the administrator has got (`home/views.py`).
        if scope.may(SETUP_ROLES | MEMBERSHIP_GRANTING_ROLES):
            dash["setup"] = True
        else:
            dash["waiting"] = True
        return dash

    if not view.plain and not facts["people"]["classes"]:
        dash["empty"] = empty_section(school, view, scope.may(SETUP_ROLES))
        return dash

    week = attendance(facts, scope, today, term)
    if view.chosen == ALL:
        dash["totals_only"] = True
        dash["tiles"] = totals(facts, scope, today, term, week)
        return dash
    dash["tiles"] = tiles(facts, scope, today, term, week)
    dash["attention"] = attention(facts, scope, school, user, today, term, week)[:MAX_ATTENTION]
    if scope.may(FEE_READING_ROLES) and facts["money"] is not None:
        dash["fees"] = fee_card(facts, term, today, child)
    if week is not None:
        dash["week"] = week["card"]
    dash["activity"] = activity(facts, scope, today)[:MAX_ACTIVITY]
    return dash


# -- attendance ------------------------------------------------------------------


def attendance(facts: dict, scope: Scope, today: date, term) -> Optional[dict]:
    """Attendance over the classes this login sees, as one story told three
    ways (the tile, the week's chart, the activity line), so they agree.

    - **The day shown** is today if any register was taken today, whatever
      day of the week it is. Otherwise it is the last day a register was
      taken, and the tile says so ("Last register: Fri 9 Oct"); it never
      calls a day with no register "today".
    - **The chart** is Monday to Friday of this week, plus a Saturday or a
      Sunday only if a register was taken on it.
    - **The change** is today's figure against the average of the earlier
      school days of this term that have a register (`attendance_change()`).
      Only when today has a register: a day carried over from before says
      "Last register" and nothing else.

    Out of the children marked, never out of the roll (`summary.present()`'s
    reason): a class nobody has taken a register for has had nobody absent.
    """
    school_wide = scope.may(SCHOOL_ATTENDANCE_ROLES)
    if not school_wide and not (scope.may(REGISTER_ROLES) and scope.classes):
        return None
    monday = monday_of(today)
    by_day, taken_today = {}, set()
    for cid, on, marked, present, created, taken_by, taken_name in facts["people"]["registers"]:
        if cid not in scope.classes:
            continue
        on = date.fromisoformat(on)
        day = by_day.setdefault(on, [0, 0])
        day[0] += present
        day[1] += marked
        if on == today:
            taken_today.add(cid)
    placed = {cid for cid, _, n, *_ in facts["people"]["classes"] if n and cid in scope.classes}

    shown = today if today in by_day else max((d for d in by_day if d < today), default=None)
    # The term's earlier school days that have a register, as daily rates. The
    # facts read the term's registers and no others, so "earlier" is this term's.
    earlier = [
        day[0] * 100 / day[1] for on, day in by_day.items() if shown is not None and on < shown and day[1]
    ]

    days = [monday + timedelta(days=i) for i in range(5)]
    days += [d for d in (monday + timedelta(days=5), monday + timedelta(days=6)) if d in by_day and d <= today]
    bars = []
    for day in days:
        present, marked = by_day.get(day, (0, 0))
        exact = present * 100 / marked if marked else None
        pending = day >= today
        text = f"{figure(exact)}%" if exact is not None else ("Not yet" if pending else "None")
        bars.append((day.strftime("%a"), exact, day == today, pending, text))

    # A weekend is named as one only while nobody has taken a register on it.
    weekend = today.weekday() >= 5 and not taken_today
    if school_wide:
        foot = (
            "No registers on a weekend"
            if weekend
            else f"{len(taken_today & placed)} of {plural(len(placed), 'class', 'classes')} "
            "have taken today's register"
        )
        href, link = "/absences/", "Absences"
    else:
        label = scope.label()
        if weekend:
            foot = "No registers on a weekend"
        elif not placed - taken_today:
            foot = f"Today's register for {label} is taken"
        else:
            foot = f"Today's register for {label} is not taken yet"
        href, link = "/register/", "Register"
    return {
        "school_wide": school_wide,
        "shown": shown,
        "present": by_day[shown][0] if shown else 0,
        "marked": by_day[shown][1] if shown else 0,
        "earlier": earlier,
        "weekend": weekend,
        "placed": placed,
        "taken_today": taken_today,
        "card": {"bars": charts.bars(bars), "foot": foot, "href": href, "link": link},
    }


# -- the tiles ----------------------------------------------------------------------


def _children_tile(placed: int, classes: int, scope: Scope) -> dict:
    return {
        "key": "students",
        "label": f"{scope.child.capitalize()}s",
        "icon": "i-people",
        "href": "/roll/",
        "value": f"{placed:,}",
        "third": _third(students_line(classes)),
    }


def totals(facts, scope: Scope, today, term, week) -> list:
    """The three figures of "All sections": pupils, fees received, attendance today."""
    placed = [n for _, _, n, *_ in facts["people"]["classes"] if n]
    out = [_children_tile(sum(placed), len(placed), scope)]
    if scope.may(FEE_READING_ROLES) and facts["money"] is not None:
        this_week = _collected_in_week(facts["money"], term, today)
        out.append({
            "key": "fees",
            "label": "Fees received",
            "icon": "i-fees",
            "href": "/fees/",
            "value": short_naira(_collected(facts["money"])),
            "exact": f"{naira(_collected(facts['money']))} this term",
            "third": _third(f"{_signed_naira(this_week)} this week"),
        })
    if week is not None:
        out.append(_attendance_tile(week, scope, today))
    return out


def tiles(facts, scope: Scope, today, term, week) -> list:
    out = []
    people = facts["people"]
    if scope.may(ROLL_ROLES):
        placed = sum(n for _, _, n, *_ in people["classes"])
        classes = sum(1 for _, _, n, *_ in people["classes"] if n)
        out.append(_children_tile(placed, classes, scope))
    # Fees collected is not a tile: it is the hero card above them (`fee_card()`),
    # shown on the same terms, to `FEE_READING_ROLES` alone.
    if week is not None and (week["school_wide"] or scope.classes):
        out.append(_attendance_tile(week, scope, today))
    if scope.may(chain.APPROVING_ROLES | chain.CHECKING_ROLES | {Role.ADMIN.value}) and facts["work"] is not None:
        out.append(_results_tile(facts, scope))
    if not scope.whole_school and scope.may(MARK_ENTERING_ROLES) and scope.classes and facts["work"] is not None:
        out.append(_scores_tile(facts, scope, today))
    return out


def _signed_naira(kobo: int) -> str:
    if not kobo:
        return "₦0"
    return f"{'+' if kobo > 0 else MINUS}{short_naira(kobo)}"


# -- the three stat tiles' third line --------------------------------------------------
#
# Each of Students, Present and To approve ends in a line of its own, drawn from
# `_third()`: the words, a tone (`muted`, `warn`, `ok`) and, for a change, an
# arrow. The meaning is in the words; the tone and the arrow only back them up.


def _third(text: str, tone: str = "muted", icon: Optional[str] = None, date: str = "") -> dict:
    """`date`, when given, is drawn after the text and never split across lines."""
    return {"text": text, "tone": tone, "icon": icon, "date": date}


def students_line(classes: int) -> str:
    """"12 classes", "1 class": classes with at least one student this term."""
    return plural(classes, "class", "classes")


#: A change smaller than this many points is "Same as usual".
SAME_BELOW = 0.5


def attendance_change(rate: float, earlier: list) -> Optional[tuple]:
    """How a day's attendance compares with the average of the earlier school
    days that have a register, as `("up" | "down" | "same", points)`; `None`
    when there is no earlier day to compare with.

    `rate` and each of `earlier` are percentages, one per school day, so each
    day counts once however many children were marked. Points are unrounded;
    `present_line()` rounds them for the page, and a change under half a point
    is "same" whatever its sign."""
    if not earlier:
        return None
    points = rate - sum(earlier) / len(earlier)
    if abs(points) < SAME_BELOW:
        return "same", points
    return ("up" if points > 0 else "down"), points


def present_line(rate: float, earlier: list) -> dict:
    """The third line under a day's attendance: "2.9 pts down" in amber with a
    down arrow, "1.4 pts up" in green with an up arrow, "Same as usual" in
    grey, and "First register this term" while there is nothing to compare."""
    change = attendance_change(rate, earlier)
    if change is None:
        return _third("First register this term")
    kind, points = change
    if kind == "same":
        return _third("Same as usual")
    words = f"{figure(abs(points))} pts {kind}"
    return _third(words, "warn", "i-down") if kind == "down" else _third(words, "ok", "i-up")


def _attendance_tile(week, scope: Scope, today: date) -> dict:
    where = "" if week["school_wide"] else f" in {scope.label()}"
    shown = week["shown"]
    tile = {
        "key": "attendance",
        # "Present today" only for a day a register was taken today; else the
        # day shown is named in the line under it ("Last register: ...").
        "label": "Present today" if shown == today else "Present",
        "icon": "i-register",
        "href": "/absences/" if week["school_wide"] else "/register/",
    }
    if shown is None:
        # "0%" would say nobody came; no register says nothing happened yet.
        return {**tile, "value": "Not taken", "word": True, "third": _third("No registers yet")}
    present, marked = week["present"], week["marked"]
    exact = present * 100 / marked
    third = (
        present_line(exact, week["earlier"])
        if shown == today
        else _third("Last register:", date=short_day(shown).replace(NBSP, " "))
    )
    return {
        **tile,
        "value": f"{figure(exact)}%",
        "exact": f"{present:,} of {marked:,} present{where}",
        "third": third,
    }


def results_line(waiting: int) -> str:
    """"3 classes waiting", "1 class waiting"; the figure is the tile's number,
    so the line carries only the words."""
    return "class waiting" if waiting == 1 else "classes waiting"


def _results_tile(facts, scope: Scope) -> dict:
    """"To approve" (the principal), "To check" (the vice principal): the
    classes whose results wait on this login, and the page that clears them,
    the same as the "results waiting" row in Needs your attention. The
    administrator's is the principal's count told as "with the principal", and
    keeps its older lines: nothing waits on the administrator."""
    sheets = [s for s in facts["work"]["sheets"] if s[0] in scope.classes]
    if scope.may(chain.APPROVING_ROLES):
        state, label = "checked", "To approve"
    elif scope.may(chain.CHECKING_ROLES):
        state, label = "submitted", "To check"
    else:
        now = sum(1 for s in sheets if s[1] == "checked")
        before = sum(1 for s in sheets if s[5] == "checked")
        return {
            "key": "results",
            "label": "To approve",
            "icon": "i-results",
            "href": "/results/",
            "value": str(now),
            "unit": "class" if now == 1 else "classes",
            "meta": "Results checked, with the principal",
            "change": f"{signed(now - before)} this week",
        }
    waiting = sorted((s for s in sheets if s[1] == state), key=lambda s: s[2])
    n = len(waiting)
    return {
        "key": "results",
        "label": label,
        "icon": "i-results",
        # The row's own target: the one class when it is one, else the queue.
        "href": f"/results/?class={waiting[0][0]}" if n == 1 else "/results/",
        "value": str(n),
        "needs_action": n > 0,
        "third": _third(results_line(n)) if n else _third("All caught up", "ok"),
    }


def _papers(facts, scope: Scope) -> list:
    return [p for p in facts["work"]["papers"] if p[0] in scope.classes]


def _scores_tile(facts, scope: Scope, today: date) -> dict:
    papers = _papers(facts, scope)
    complete = [p for p in papers if p[4] >= p[3]]
    monday = monday_of(today)
    this_week = sum(1 for p in complete if _at(p[5]).date() >= monday)
    tile = {"key": "scores", "label": "Scores entered", "icon": "i-marks", "href": "/marking/"}
    if not papers:
        return {**tile, "value": "-", "meta": f"No marks entered yet in {scope.label()}", "change": None}
    return {
        **tile,
        "value": pct(len(complete), len(papers)),
        "meta": f"{len(complete)} of {plural(len(papers), 'paper')} complete in {scope.label()}",
        "change": f"{signed(this_week)} this week",
    }


# -- money ---------------------------------------------------------------------------


def _collected(money) -> int:
    kinds = money["kinds"]
    return -(kinds.get("payment", 0) + kinds.get("refund", 0))


def _billed(money) -> int:
    kinds = money["kinds"]
    return kinds.get("charge", 0) + kinds.get("discount", 0)


def _collected_in_week(money, term, today) -> int:
    if term is None:
        return 0
    week = (monday_of(today) - term["start"]).days // 7
    return -sum(total for wk, total in money["weekly"] if wk == week)


def fee_card(facts, term, today, child: str = "student") -> dict:
    """The hero card: fees collected this term, for `FEE_READING_ROLES` only.

    The amount in full, its share of what was billed with a green bar, this
    week's takings as a pill (green when money came in, amber when refunds
    outweighed it, grey for a quiet week), then what is outstanding and what is
    expected this term, each a link to the fee book.

    "Outstanding" is `fees.outstanding`'s one meaning (G-12): the whole account
    of every child placed this term who owes, labelled "(all terms)", with "of
    which this term" beneath it. Collected and expected are this term's.
    """
    money = facts["money"]
    collected, billed = _collected(money), _billed(money)
    share = percent(collected, billed)
    this_week = _collected_in_week(money, term, today)
    owing = money["owing"]["n"]
    card = {
        "key": "fees",
        "collected": naira(collected),
        "expected": naira(billed),
        "expected_short": short_naira(billed),
        "percent": min(share or 0, 100),
        "percent_text": pct(collected, billed) or "0%",
        "of_total": f"{pct(collected, billed)} of {naira(billed)} total" if billed else "Nothing billed this term yet",
        "week": {
            "text": f"{_signed_naira(this_week)} this week",
            "tone": "ok" if this_week > 0 else ("warn" if this_week < 0 else ""),
            "icon": "i-up" if this_week > 0 else ("i-down" if this_week < 0 else ""),
        },
        # G-12: the whole account of each child placed this term who owes
        # (`fees.outstanding`), with this term's part as the smaller line.
        "outstanding": short_naira(money["owing"]["kobo"]),
        "outstanding_exact": naira(money["owing"]["kobo"]),
        "outstanding_this_term": naira(money["owing"].get("this_term", 0)),
        "owing": owing,
        "owing_text": f"{plural(owing, child)} {'owes' if owing == 1 else 'owe'}" if owing else "Nobody owes",
        "spark": None,
        "weeks": term["weeks"] if term else None,
        "weeks_so_far": None,
    }
    if term is not None:
        so_far = max(1, min(term["week"] or term["weeks"], term["weeks"]))
        weekly = {wk: -total for wk, total in money["weekly"]}
        running, points = 0, []
        for wk in range(so_far):
            running += weekly.get(wk, 0)
            points.append(running)
        # Anything before the term's first week (paid early) counts from week 1.
        early = sum(v for wk, v in weekly.items() if wk < 0)
        points = [p + early for p in points]
        card["spark"] = charts.sparkline(points, term["weeks"], ceiling=max(billed, 1))
        card["weeks_so_far"] = so_far
    return card


# -- needs your attention ----------------------------------------------------------


def _chip(tone, icon, text):
    return {"tone": tone, "icon": icon, "text": text}


def attention(facts, scope: Scope, school, user, today, term, week) -> list:
    """What this login can act on, most pressing first, each linked to where
    it is done. Never more than five."""
    items = []
    names = scope.names
    work = facts["work"]

    # A teacher's own register, on a school day in term, not yet taken.
    if (
        week is not None
        and not week["school_wide"]
        and today.weekday() < 5
        and term is not None
        and term["week"] is not None
    ):
        missing = sorted(week["placed"] - week["taken_today"], key=lambda c: names[c])
        if missing:
            items.append({
                "key": "register",
                "icon": "i-register",
                "href": "/register/",
                "title": f"Take today's register for {join_names([names[c] for c in missing])}",
                "detail": "Not taken yet today",
                "chip": _chip("warn", "i-clock", "Due today"),
            })

    money = facts["money"]
    if scope.may(FEE_KEEPING_ROLES) and money is not None and money["owing"]["n"]:
        n = money["owing"]["n"]
        when_ = f" in week {term['week']} of {term['weeks']}" if term and term["week"] else ""
        items.append({
            "key": "fees",
            "icon": "i-fees",
            "href": "/fees/",
            "title": f"{plural(n, scope.child)} {'owes' if n == 1 else 'owe'} fees",
            "detail": (
                f"{short_naira(money['owing']['kobo'])} outstanding (all terms), of which this "
                f"term: {short_naira(money['owing'].get('this_term', 0))}{when_}"
            ),
            "chip": _chip("stop", "i-alert", "Unpaid"),
        })

    if work is not None:
        items.extend(_results_waiting(work, scope, user, today))
        if scope.may(MARK_ENTERING_ROLES):
            item = _missing_scores(facts, scope)
            if item:
                items.append(item)
        if scope.may(REMARK_ROLES):
            item = _missing_remarks(facts, scope)
            if item:
                items.append(item)

    # Teachers who asked through the join link (`signup.join`) and wait for the
    # administrator: nobody gets in until they are approved.
    joining = facts["people"].get("joining") or {"n": 0}
    if scope.may(MEMBERSHIP_GRANTING_ROLES) and joining["n"]:
        items.append({
            "key": "joining",
            "icon": "i-staff",
            "href": "/staff/join/",
            "title": f"{plural(joining['n'], 'teacher')} waiting for you to approve",
            "detail": f"Asked to join {days_ago(_at(joining['oldest']), today)}",
            "chip": _chip("warn", "i-clock", "Waiting"),
        })

    invited = facts["people"]["invited"]
    if scope.may(MEMBERSHIP_GRANTING_ROLES) and invited["n"]:
        items.append({
            "key": "invites",
            "icon": "i-mail",
            "href": "/staff/",
            "title": f"{plural(invited['n'], 'staff invitation')} not accepted",
            "detail": f"Oldest sent {days_ago(_at(invited['oldest']), today)}",
            "chip": _chip("brand", "i-clock", "Pending"),
        })

    # Told to the principal from 80% (`homework.uploads`): nothing of theirs is lost, but new
    # photos are refused once it is full.
    used, quota = facts["people"].get("pupils_work_bytes") or 0, service.quota_for(school, SUBMISSIONS_POOL)
    if scope.may({Role.PRINCIPAL}) and nearly_full(used, quota):
        full = used >= quota
        items.append({
            "key": "pupils-work",
            "icon": "i-marks",
            "href": "/assignments/",
            "title": f"The space for pupils' work is {min(100, used * 100 // quota)}% full",
            "detail": (
                "New photos of work are being refused. Typed answers still come in" if full
                else "Photos go 30 days after work is returned, so ask teachers to return what is marked"
            ),
            "chip": _chip("stop", "i-alert", "Full") if full else _chip("warn", "i-clock", "Nearly full"),
        })

    if not school.contact_email and scope.may(SETUP_ROLES):
        items.append({
            "key": "contact",
            "icon": "i-settings",
            "href": "/setup/#contact-email",
            "title": "Add your school's contact email",
            "detail": "So replies from parents reach your office",
            "chip": _chip("brand", "i-todo", "To do"),
        })
    # The crest is optional, so it is asked for only once the office has said
    # it will add it later (`onboarding.later`).
    if not facts["crest"] and school.crest_later_at is not None and scope.may(SETUP_ROLES):
        items.append({
            "key": "crest",
            "icon": "i-settings",
            "href": "/setup/#report-card",
            "title": "Add your school's crest",
            "detail": "It heads every report card. Until then the card prints your initials",
            "chip": _chip("brand", "i-todo", "To do"),
        })
    for item in items:
        item["title"] = keep_together(item["title"])
        item["detail"] = keep_together(item["detail"])
    return items


def _results_waiting(work, scope: Scope, user, today) -> list:
    """The chain's steps that wait on this login, as `summary.waiting()` reads
    them: release and approve for the principal, check for the vice principal."""
    out = []
    sheets = [s for s in work["sheets"] if s[0] in scope.classes]
    for state, roles, what, tone, icon, chip, verb in (
        ("approved", chain.RELEASING_ROLES, "approved and ready to release", "ok", "i-check", "Ready", "approved"),
        ("checked", chain.APPROVING_ROLES, "waiting for your approval", "warn", "i-clock", "Waiting", "checked"),
        ("submitted", chain.CHECKING_ROLES, "waiting for your check", "warn", "i-clock", "Waiting", "submitted"),
    ):
        if not scope.may(roles):
            continue
        waiting = sorted((s for s in sheets if s[1] == state), key=lambda s: s[2])
        if not waiting:
            continue
        oldest = waiting[0]
        n = len(waiting)
        title = (
            f"{scope.names[oldest[0]]} results {what}"
            if n == 1
            else f"{n} classes' results {what}"
        )
        out.append({
            "key": f"results-{state}",
            "icon": "i-results",
            "href": "/results/" if n > 1 else f"/results/?class={oldest[0]}",
            "title": title,
            "detail": (
                f"Oldest is {scope.names[oldest[0]]}, {verb} {days_ago(_at(oldest[2]), today)}"
                if n > 1
                else f"{verb.capitalize()} {days_ago(_at(oldest[2]), today)}"
            ),
            "chip": _chip(tone, icon, chip),
        })
    return out


def _missing_scores(facts, scope: Scope) -> Optional[dict]:
    """Papers started in a class and not finished: some children have a mark
    and some do not. A paper nobody has started is not flagged, because
    nothing records which classes sit which subject (`docs/teaching.md`)."""
    partial = [p for p in _papers(facts, scope) if p[4] < p[3]]
    if not partial:
        return None
    names = scope.names
    classes = sorted({p[0] for p in partial}, key=lambda c: names[c])
    if len(partial) == 1:
        cid, subject, paper, placed, scored, _ = partial[0]
        title = f"{paper} scores missing for {names[cid]}"
        detail = f"{subject}: {placed - scored} of {placed} {scope.child}s without a score"
    elif len(classes) == 1:
        title = f"{len(partial)} papers have missing scores in {names[classes[0]]}"
        detail = join_names(sorted({f"{p[1]} {p[2]}" for p in partial}))
    else:
        title = f"{len(classes)} classes have missing scores"
        detail = f"{join_names([names[c] for c in classes])}: {plural(len(partial), 'paper')} unfinished"
    return {
        "key": "scores",
        "icon": "i-marks",
        "href": "/marking/",
        "title": title,
        "detail": detail,
        "chip": _chip("warn", "i-clock", "Incomplete"),
    }


def _missing_remarks(facts, scope: Scope) -> Optional[dict]:
    """Children still without this reader's remark, in classes whose results
    are still open (no sheet, or a draft): the only time a remark can be
    written (`home.summary.waiting()` gives the reason)."""
    from results.models import CommentAuthor

    if scope.may(chain.APPROVING_ROLES):
        author, whose = CommentAuthor.PRINCIPAL.value, "your remark"
        classes = scope.classes
    elif scope.may({Role.TEACHER.value}):
        author, whose = CommentAuthor.CLASS_TEACHER.value, "a remark"
        classes = {cid for cid, uid in facts["people"]["form"] if uid == scope.user_id}
    else:
        return None
    # Nursery has no report card to write one on yet.
    nursery = {row[0] for row in facts["people"]["classes"] if row[3:] == [NURSERY]}
    closed = {s[0] for s in facts["work"]["sheets"] if s[1] != "draft"} | nursery
    placed = {cid: n for cid, _, n, *_ in facts["people"]["classes"]}
    written = {cid: n for cid, who, n in facts["work"]["remarks"] if who == author}
    missing = {
        cid: placed.get(cid, 0) - written.get(cid, 0)
        for cid in classes
        if cid not in closed and placed.get(cid, 0) > written.get(cid, 0)
    }
    if not missing:
        return None
    names = scope.names
    total = sum(missing.values())
    if len(missing) == 1:
        (cid,) = missing
        title = f"Remarks missing for {plural(total, scope.child)} in {names[cid]}"
        detail = "Write them before the results are submitted"
        href = f"/comments/?class={cid}"
    else:
        title = f"Remarks missing in {len(missing)} classes"
        detail = f"{plural(total, scope.child)} without {whose}"
        href = "/comments/"
    return {
        "key": "remarks",
        "icon": "i-comments",
        "href": href,
        "title": title,
        "detail": detail,
        "chip": _chip("brand", "i-todo", "To do"),
    }


# -- recent activity ---------------------------------------------------------------

_DID = {
    "submitted": "submitted",
    "checked": "checked",
    "approved": "approved",
    "released": "released to families",
    "draft": "sent back",
}


def activity(facts, scope: Scope, today: date) -> list:
    """The latest things the school's own logs recorded, as this login may
    read them. No table of its own: results steps (`ResultSheetTransition`),
    payments (`FeeLedgerEntry`), registers (`Register`) and accepted staff
    invitations (`Invitation`), all append-only or stamped when written."""
    events = []

    def by(actor_id, name):
        return "you" if actor_id == scope.user_id else (name or "a member of staff")

    work = facts["work"]
    if work is not None and scope.may(chain.OPENING_ROLES):
        for cid, to_state, actor_id, actor, at in work["steps"]:
            if cid in scope.classes:
                events.append((_at(at), "results", "i-results", f"{scope.names[cid]} results {_DID[to_state]} by {by(actor_id, actor)}"))

    money = facts["money"]
    if money is not None and scope.may(FEE_READING_ROLES):
        for paid in money["paid"]:
            events.append((_at(paid["at"]), "payment", "i-fees", f"{naira(paid['kobo'])} payment recorded for {paid['name']}"))

    registers = [r for r in facts["people"]["registers"] if r[0] in scope.classes]
    if scope.whole_school and scope.may(SCHOOL_ATTENDANCE_ROLES):
        todays = [r for r in registers if r[1] == today.isoformat()]
        if todays:
            placed = sum(1 for _, _, n, *_ in facts["people"]["classes"] if n)
            latest = max(_at(r[4]) for r in todays)
            events.append((latest, "registers", "i-register", f"Registers taken for {len(todays)} of {plural(placed, 'class', 'classes')} today"))
    elif not scope.whole_school:
        for cid, on, _, _, created, taken_by, taken_name in registers:
            at, on = _at(created), date.fromisoformat(on)
            # A register entered on a later day says which day it was for.
            day = "" if on == at.date() else f" for {short_day(on)}"
            events.append((at, "register", "i-register", f"{scope.names[cid]} register{day} taken by {by(taken_by, taken_name)}"))

    if scope.may(MEMBERSHIP_GRANTING_ROLES):
        for joined in facts["people"]["joined"]:
            role = Role(joined["role"]).label
            events.append((_at(joined["at"]), "joined", "i-people", f"{joined['name']} joined as {role}"))

    events.sort(key=lambda e: e[0], reverse=True)
    return [
        {"kind": kind, "icon": icon, "text": keep_together(text), "at": at, "when": when(at, today)}
        for at, kind, icon, text in events[:MAX_ACTIVITY]
    ]


__all__ = ["HOME_ROLES", "build", "naira", "short_naira", "signed"]
