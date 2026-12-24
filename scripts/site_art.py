"""Draw the marketing pages' animated drawings (`website/templates/website/parts/art/`).

    python scripts/site_art.py            # every drawing
    python scripts/site_art.py results    # one

Each drawing is a template part: one inline SVG, classes only. The colours, type and motion are
`static/website/art.css`'s; the page's own script (`website/base.html`) plays each while it is on
screen. Nothing served imports this file: run it again after changing a shape.

**The idea.** Classnode's mark is three points joined by a line. A solution page opens on that mark,
drawn very large and pale, with three things from a school standing on its points; a bright line runs
from one to the next, and each does its job when the line reaches it. The Lagos and Ibadan pages draw
the place instead, with the same line through it.

**Motion.** An element that moves carries `m`, its kind (`m-in`, `m-draw`, `m-move` and the rest in
`art.css`), when it starts (`--a`) and how long it takes (`--f`). Drawn with no motion at all (reduced
motion, no script, a printed page) every drawing is finished: that is its resting state, and what each
of these functions draws. What moves sits in a `.live` group, which fades before the drawing plays again.

Figures are made up and add up: marks, averages, positions and balances are worked out here, by the
product's own rules (a tie shares its position and the next follows on), never typed twice.
"""

import re
import sys
from contextlib import contextmanager
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "website/templates/website/parts/art"
SHEETS = ROOT / "static/website"
FONTS = ROOT / "static/web/fonts"

#: A first screen's drawing starts with the page. The same one further down (`{% include … with below=True %}`)
#: waits for the script, like every other.
PLAY = "{% if not below %} play{% endif %}"

_faces = {}


def measure(text, size, bold=False):
    """How wide `text` is in the site's own font, so a box can fit its words."""
    from fontTools.ttLib import TTFont

    weight = 700 if bold else 400
    if weight not in _faces:
        font = TTFont(FONTS / f"hanken-grotesk-{weight}.woff2")
        _faces[weight] = (font.getBestCmap(), font["hmtx"].metrics, font["head"].unitsPerEm)
    cmap, metrics, em = _faces[weight]
    return sum(metrics[cmap[ord(c)]][0] for c in text) * size / em


def n(v):
    """A number, short."""
    s = f"{round(v, 1):g}"
    return s.replace("0.", ".", 1) if s.startswith(("0.", "-0.")) else s


def moves(m):
    """`"in 1.2"` or `"draw 1.2 .8 linear"` as the class and style that play it."""
    if not m:
        return "", ""
    kind, at, *rest = m.split()
    style = f"--a:{at}s"
    if rest:
        style += f";--f:{rest[0]}s"
    if len(rest) > 1:
        style += f";--e:{rest[1]}"
    return f"m m-{kind}", style


class Art:
    def __init__(self, name, label, w=480, h=500, cycle=11, hero=False, cls="", strict=False):
        self.name, self.label, self.w, self.h, self.cycle = name, label, w, h, cycle
        self.hero, self.cls, self.strict, self.out, self.defs = hero, cls, strict, [], set()

    # -- drawing -----------------------------------------------------------------------------

    def add(self, s):
        self.out.append(s)

    def _attrs(self, c="", m="", s="", **extra):
        cls, style = moves(m)
        cls = " ".join(x for x in (c, cls) if x)
        style = ";".join(x for x in (style, s) if x)
        out = f' class="{cls}"' if cls else ""
        out += f' style="{style}"' if style else ""
        for key, value in extra.items():
            out += f' {key.replace("_", "-")}="{n(value) if isinstance(value, (int, float)) else value}"'
        return out

    def rect(self, x, y, w, h, r=0, c="", m="", s="", **k):
        rx = f' rx="{n(r)}"' if r else ""
        self.add(f'<rect x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(h)}"{rx}{self._attrs(c, m, s, **k)}/>')

    def circle(self, x, y, r, c="", m="", s="", **k):
        self.add(f'<circle cx="{n(x)}" cy="{n(y)}" r="{n(r)}"{self._attrs(c, m, s, **k)}/>')

    def path(self, d, c="", m="", s="", **k):
        if m.startswith(("draw", "go", "erase")):
            k["pathLength"] = 1
        self.add(f'<path d="{d}"{self._attrs(c, m, s, **k)}/>')

    def line(self, *pts, c="", m="", close=False, **k):
        d = "M" + "L".join(f"{n(x)} {n(y)}" for x, y in pts) + ("z" if close else "")
        self.path(d, c, m, **k)

    def text(self, x, y, words, c="", m="", s="", **k):
        self.add(f'<text x="{n(x)}" y="{n(y)}"{self._attrs(("t " + c).strip(), m, s, **k)}>{escape(str(words), quote=False)}</text>')

    def count(self, x, y, figure, c="", at=0, unit="", **k):
        """A figure that counts up to itself, starting `at` seconds in. Its `unit` stands after it and does not count."""
        if not unit:
            return self.text(x, y, figure, c, f"in {at} .3", data_n=str(figure), **k)
        self.add(f'<text x="{n(x)}" y="{n(y)}"{self._attrs(f"t {c}", f"in {at} .3", **k)}><tspan data-n="{figure}">{figure}</tspan>{unit}</text>')

    @contextmanager
    def g(self, c="", m="", s="", **k):
        self.add(f"<g{self._attrs(c, m, s, **k)}>")
        yield
        self.add("</g>")

    def live(self):
        return self.g("live")

    def at(self, x, y, **k):
        return self.g(transform=f"translate({n(x)} {n(y)})", **k)

    # -- things from a school ------------------------------------------------------------------

    def paper(self, x, y, w, h, r=10, c="f0", dx=7, dy=9):
        """A sheet of paper with the shadow it casts, the light from the top left."""
        self.rect(x + dx, y + dy, w, h, r, "sh")
        self.rect(x, y, w, h, r, c)

    def phone(self, x, y, w, h):
        """A phone, its screen white; what is on it is drawn after."""
        self.rect(x + 8, y + 10, w, h, 24, "sh")
        self.rect(x, y, w, h, 24, "fb")
        self.rect(x + 7, y + 7, w - 14, h - 14, 18, "f0")
        self.rect(x + w / 2 - 18, y + 13, 36, 7, 3.5, "fb")

    def crest(self, x, y, s=1.0, c="fb", ring="f0"):
        """A school crest: a shield with an open book under three points."""
        with self.g(transform=f"translate({n(x)} {n(y)}) scale({n(s)})"):
            self.path("M0 0h26v15c0 8-6 13-13 16C6 28 0 23 0 15z", c)
            self.path("M5 15c3-1.5 6-1.5 8 .5 2-2 5-2 8-.5v6c-3-1.5-6-1.5-8 .5-2-2-5-2-8-.5z", ring)
            self.path("M7 9h12", "ln " + ("sb" if ring != "f0" else "s0"), stroke_width=2)
            for cx in (7, 13, 19):
                self.circle(cx, 9, 2, ring)

    def tick(self, x, y, s=1.0, c="sh2", m="", w=2.6):
        """A tick, written by hand."""
        self.path(f"M{n(x)} {n(y)}l{n(4 * s)} {n(4.4 * s)}l{n(8.4 * s)} {n(-9.8 * s)}", f"ln {c}", m, stroke_width=w)

    def mark(self, top=100, left=8, right=472, foot=(240, 518), wide=92, r=110):
        """Classnode's mark, very large and pale: the ground a solution page's things stand on.
        It runs past the drawing's own edges, and the first screen crops it."""
        points = (left, top), (right, top), foot
        with self.g("mark"):
            self.line(*points, c="mk", close=True, stroke_width=wide)
            for x, y in points:
                self.circle(x, y, r, "f2")

    def stamp(self, x, y, words, at, tilt=-7):
        """A rubber stamp in the office's ink, landing a little crooked."""
        w = measure(words, 15, True) + 24
        with self.g(transform=f"rotate({tilt} {n(x + w / 2)} {n(y + 15)})"), self.g(m=f"land {at} .45"):
            self.rect(x, y, w, 31, 6, "f0 sh2", stroke_width=2.4)
            self.rect(x + 4, y + 4, w - 8, 23, 3, "ln sh2", stroke_width=1)
            self.text(x + w / 2, y + 20.5, words, "tb thi tc")

    def g_scissors(self):
        """Scissors, open, pointing right."""
        with self.g(transform="scale(1.15)"):
            self.path("M-3-1L20-9M-3 1L20 9", "ln sb", stroke_width=3)
            self.circle(-8, -6, 5.5, "f0 sb", stroke_width=3)
            self.circle(-8, 6, 5.5, "f0 sb", stroke_width=3)

    def link(self, points, at, dur=0.6, r=22, ends=(True, True)):
        """Classnode's line: from one thing to the next, round at its corners, a point at each end."""
        d = f"M{n(points[0][0])} {n(points[0][1])}"
        for i, (x, y) in enumerate(points[1:-1], 1):
            (ax, ay), (bx, by) = points[i - 1], points[i + 1]
            before = ((ax - x) ** 2 + (ay - y) ** 2) ** 0.5
            after = ((bx - x) ** 2 + (by - y) ** 2) ** 0.5
            k, j = min(r, before / 2) / before, min(r, after / 2) / after
            d += (f"L{n(x + (ax - x) * k)} {n(y + (ay - y) * k)}Q{n(x)} {n(y)} "
                  f"{n(x + (bx - x) * j)} {n(y + (by - y) * j)}")
        d += f"L{n(points[-1][0])} {n(points[-1][1])}"
        self.path(d, "ln sh2", f"draw {at} {dur} cubic-bezier(.5,.1,.3,1)", stroke_width=5)
        for (x, y), show, when in zip((points[0], points[-1]), ends, (at - 0.2, at + dur - 0.1)):
            if show:
                self.circle(x, y, 7.5, "node", f"pop {max(0, when):.2f} .4")

    # -- out ---------------------------------------------------------------------------------

    def with_a_sheet(self, body):
        """The drawing with no `style` attribute, for a page that must run under a strict
        Content-Security-Policy: each timing is a class, in a sheet of the drawing's own."""
        kinds = {}

        def swap(tag):
            tag = tag.group(0)
            style = re.search(r' style="([^"]*)"', tag)
            if not style:
                return tag
            kind = kinds.setdefault(style.group(1), f"{self.name}-{len(kinds)}")
            tag = tag.replace(style.group(0), "", 1)
            return tag.replace(' class="', f' class="{kind} ', 1) if ' class="' in tag else re.sub(r"^<\w+", rf'\g<0> class="{kind}"', tag)

        body = re.sub(r"<\w[^>]*>", swap, body)
        rules = "\n".join(f".{kind} {{ {style.rstrip(';').replace(':', ': ').replace(';', '; ')}; }}" for style, kind in kinds.items())
        (SHEETS / f"art-{self.name}.css").write_text(
            f"/* When each part of the `{self.name}` drawing starts and how long it takes. Generated by\n"
            f"   scripts/site_art.py: do not edit by hand. */\n{rules}\n"
        )
        return body

    def write(self):
        cls = " ".join(x for x in ("art", f"art-{self.name}", self.cls) if x) + (PLAY if self.hero else "")
        body = "".join(self.out)
        if self.strict:
            body = self.with_a_sheet(body)
        # A picture beside the words that say the same is left out of what a page says.
        said = f'role="img" aria-label="{escape(self.label)}"' if self.label else 'aria-hidden="true"'
        # A place fills its band: a phone is shown its middle.
        fit = ' preserveAspectRatio="xMidYMax slice"' if "art-place" in cls else ""
        text = (
            "{% comment %}Generated by scripts/site_art.py: do not edit by hand.{% endcomment %}\n"
            f'<div class="{cls}" data-cycle="{self.cycle}" data-nosnippet {said}>'
            f'<svg viewBox="0 0 {self.w} {self.h}"{fit} aria-hidden="true">{body}</svg></div>\n'
        )
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / f"{self.name}.html").write_text(text)
        print(f"{self.name}: {len(text) / 1024:.1f} KB")


# ---------------------------------------------------------------------------------------------
# The class every results drawing is about: four students and their averages, by the product's
# default rule (a tie shares its position, the next follows on).
# ---------------------------------------------------------------------------------------------

MARKS = [("Mathematics", 26, 52), ("English Language", 24, 55), ("Basic Science", 28, 54), ("Civic Education", 27, 53)]
BOLU = round(sum(ca + exam for _, ca, exam in MARKS) / len(MARKS), 1)  # 79.8
CLASS = [("Damilola Ojo", 81.2), ("Bolu Adeleke", BOLU), ("Emeka Nwosu", BOLU), ("Adaeze Obi", 77.6)]


def positions(rows):
    """1st, 2nd, 2nd, 3rd."""
    order = sorted({average for _, average in rows}, reverse=True)
    return [{1: "1st", 2: "2nd", 3: "3rd"}.get(order.index(a) + 1, f"{order.index(a) + 1}th") for _, a in rows]


def grade(total):
    return next(letter for floor, letter in ((75, "A1"), (70, "B2"), (65, "B3"), (60, "C4"), (55, "C5"), (50, "C6"),
                                             (45, "D7"), (40, "E8"), (0, "F9")) if total >= floor)


def results():
    a = Art("results", "A mark goes in on a teacher's phone, the broadsheet works out the average and the "
            "position, and the report card is filled in and signed.", h=520, cycle=12, hero=True)
    a.mark()

    # 1. The subject teacher's phone.
    x, y, w, h = 18, 20, 170, 262
    a.phone(x, y, w, h)
    a.text(x + 20, y + 50, "Mathematics", "tb")
    a.text(x + 20, y + 69, "JSS 2A", "tm t14")
    a.text(x + 112, y + 98, "CA", "tm t13 tc")
    a.text(x + 142, y + 98, "Exam", "tm t13 tc")
    for i, (name, ca, exam) in enumerate((("Damilola", 28, 55), ("Bolu", 26, 52), ("Emeka", 25, 54))):
        ry = y + 106 + i * 35
        a.text(x + 20, ry + 19, name)
        a.rect(x + 98, ry, 28, 28, 7, "f1")
        a.text(x + 112, ry + 19.5, ca, "tb tc")
        a.rect(x + 129, ry, 28, 28, 7, "f1")
        if name != "Bolu":
            a.text(x + 143, ry + 19.5, exam, "tb tc")
        else:
            a.rect(x + 129, ry, 28, 28, 7, "ln sh2", stroke_width=2.5)
            with a.live():
                a.text(x + 143, ry + 19.5, exam, "tb tc", "type 1 .5")
                a.rect(x + 153, ry + 7, 2, 14, 1, "fh", "blink 0 1.1")
    with a.live():
        a.tick(x + 22, y + 224, 0.9, m="draw 1.6 .3")
        a.text(x + 40, y + 229, "Saved", "tb thi", "in 1.7 .4")

    # 2. The broadsheet: a mark arrives, the average is worked out, the class sorts itself.
    x, y, w, h = 226, 36, 240, 212
    a.paper(x, y, w, h)
    a.text(x + 18, y + 31, "JSS 2A broadsheet", "tb")
    a.text(x + 172, y + 58, "Average", "tm t13 te")
    a.text(x + 224, y + 58, "Position", "tm t13 te")
    a.line((x + 18, y + 67), (x + 224, y + 67), c="ln s3", stroke_width=1.5)
    pitch = 34
    start = {"Damilola Ojo": 0, "Bolu Adeleke": 2, "Emeka Nwosu": -1, "Adaeze Obi": -1}
    rows = list(enumerate(zip(CLASS, positions(CLASS))))
    with a.live():
        for i, ((name, average), place) in sorted(rows, key=lambda row: row[1][0][0] == "Bolu Adeleke"):
            ry, us, shift = y + 95 + i * pitch, name == "Bolu Adeleke", start[name] * pitch
            with a.g(m="move 3.2 .7" if shift else "", s=f"--y:{shift}px" if shift else ""):
                if us:
                    a.rect(x + 10, ry - 21, w - 20, pitch - 3, 8, "f1")
                a.text(x + 18, ry, name, "tb" if us else "")
                if us:
                    a.count(x + 172, ry, average, "tb th te", 2.4)
                else:
                    a.text(x + 172, ry, average, "te")
            a.text(x + 224, ry, place, "tb te" + (" th" if us else ""), f"in {4 + i * 0.12:.2f} .4")

    # 3. The report card, written, signed and stamped.
    x, y, w, h = 84, 262, 312, 248
    a.paper(x, y, w, h, 12, dx=8, dy=10)
    a.crest(x + 20, y + 16)
    a.text(x + 58, y + 30, "Crestfield College", "tb")
    a.text(x + 58, y + 48, "Bolu Adeleke, JSS 2A", "tm t14")
    a.line((x + 20, y + 60), (x + w - 20, y + 60), c="ln sb", stroke_width=2)
    cols = (x + 20, x + 162, x + 204, x + 244, x + w - 20)
    for cx, words in zip(cols, ("Subject", "CA", "Exam", "Total", "Grade")):
        a.text(cx, y + 80, words, "tm t13" + ("" if cx == cols[0] else " te"))
    for i, (subject, ca, exam) in enumerate(MARKS):
        ry, at = y + 102 + i * 23, 5.6 + i * 0.28
        a.text(cols[0], ry, subject)
        with a.live():
            a.text(cols[1], ry, ca, "te", f"in {at:.2f} .3")
            a.text(cols[2], ry, exam, "te", f"in {at + .08:.2f} .3")
            a.text(cols[3], ry, ca + exam, "tb te", f"in {at + .16:.2f} .3")
            a.text(cols[4], ry, grade(ca + exam), "te", f"in {at + .24:.2f} .3")
    a.line((x + 20, y + 184), (x + w - 20, y + 184), c="ln s3", stroke_width=1.5)
    a.text(cols[0], y + 208, "Average")
    a.text(cols[0], y + 231, "Position")
    with a.live():
        a.count(cols[0] + 72, y + 208, BOLU, "tb", 6.9)
        a.text(cols[0] + 72, y + 231, "2nd", "tb", "in 7.4 .4")
    a.line((x + 176, y + 226), (x + w - 20, y + 226), c="ln s3", stroke_width=1.5)
    a.text(x + w - 20, y + 241, "Principal", "tm t13 te")
    with a.live():
        a.path(f"M{x + 182} {y + 216}c7-15 13-25 17-23 5 2-8 25-3 26 6 1 9-19 15-18 5 1-5 15 0 16 5 0 7-11 12-10 "
               "4 1-3 9 2 9 5 1 7-9 12-8 4 1-1 7 3 7 9 1 17-5 29-10", "ln sh2", "draw 7.9 1.1 linear", stroke_width=2.2)

        a.stamp(x + w - 104, y + 15, "Approved", 9.1)

    # The line through it all.
    with a.live():
        a.link([(188, 160), (226, 160)], 1.9, .4)
        a.link([(440, 248), (440, 330), (396, 330)], 4.6, .6)
    a.write()


def monitor(a, x, y, w, h):
    """A school computer: its screen white, its stand under it."""
    a.path(f"M{n(x + w / 2 - 34)} {n(y + h)}h68l9 34h-86z", "f5")
    a.rect(x + w / 2 - 70, y + h + 32, 140, 9, 4.5, "f4")
    a.rect(x + 9, y + 11, w, h, 16, "sh")
    a.rect(x, y, w, h, 16, "fb")
    a.rect(x + 8, y + 8, w - 16, h - 16, 9, "f0")


def signal(a, x, y, down, up):
    """The network: three arcs, struck out from `down` until `up` seconds."""
    with a.at(x, y):
        a.path("M-10 -7a14.5 14.5 0 0 1 20 0M-6 -2.5a8.5 8.5 0 0 1 12 0", "ln sb", stroke_width=2.4)
        a.circle(0, 2.5, 2, "fb")
        with a.g("gone", f"show {down} {up - down}"):
            a.path("M-12 -12L11 6", "ln s0", stroke_width=6)
            a.path("M-12 -12L11 6", "ln ss", stroke_width=2.4)


def cbt():
    a = Art("cbt", "A teacher's approved questions reach a student's screen. The network drops, the answer is kept "
            "on the computer and sent when it returns, and the score goes into the CA column.", h=520, cycle=13, hero=True)
    a.mark()

    # 1. The teacher's question bank.
    x, y, w, h = 14, 26, 200, 162
    a.paper(x, y, w, h)
    a.text(x + 18, y + 31, "JSS 2 Mathematics", "tb")
    a.text(x + 18, y + 50, "Question bank", "tm t14")
    a.line((x + 18, y + 62), (x + w - 18, y + 62), c="ln s3", stroke_width=1.5)
    for i, words in enumerate(("Simplify 3x + 5x", "Find 3/4 of 120", "Find 15% of 80")):
        a.text(x + 18, y + 84 + i * 22, i + 4, "tm")
        a.text(x + 38, y + 84 + i * 22, words)
    with a.live():
        a.stamp(x + w - 84, y + h - 22, "Approved", 0.4)

    # 3. The CA column its score goes into.
    x, y, w, h = 270, 40, 196, 148
    a.paper(x, y, w, h)
    a.text(x + 18, y + 31, "CA 2", "tb")
    a.text(x + w - 18, y + 31, "out of 20", "tm t14 te")
    a.line((x + 18, y + 44), (x + w - 18, y + 44), c="ln s3", stroke_width=1.5)
    for i, (name, mark) in enumerate((("Adaeze Obi", 18), ("Bolu Adeleke", 16), ("Emeka Nwosu", 15))):
        ry = y + 71 + i * 31
        if not i:
            a.rect(x + 10, ry - 20, w - 20, 29, 8, "f1")
        a.text(x + 18, ry, name, "tb" if not i else "")
        if i:
            a.text(x + w - 18, ry, mark, "te")
        else:
            with a.live():
                a.count(x + w - 18, ry, mark, "tb th te", 9)

    # 2. The student's screen.
    x, y, w, h = 36, 234, 344, 238
    monitor(a, x, y, w, h)
    a.path(f"M{x + 8} {y + 48}v-31a9 9 0 0 1 9-9h{w - 34}a9 9 0 0 1 9 9v31z", "f1")
    a.text(x + 26, y + 34, "Adaeze Obi", "tb")
    signal(a, x + w - 96, y + 32, 4.6, 6.6)
    a.text(x + w - 26, y + 34, "18:04", "tb th te")
    a.rect(x + 8, y + 48, w - 16, 3, 0, "f3")
    a.rect(x + 8, y + 48, (w - 16) * 0.6, 3, 0, "fh", "drain 0 13 linear")
    a.text(x + 26, y + 76, "Question 5 of 10", "tm t14")
    a.text(x + 26, y + 100, "Find 3/4 of 120", "tb t18")
    for i, (letter, answer) in enumerate(zip("ABCD", (30, 60, 90, 100))):
        ox, oy = x + 26 + (i % 2) * 150, y + 114 + (i // 2) * 42
        a.rect(ox, oy, 142, 34, 8, "f0 s3", stroke_width=1.5)
        if letter == "C":
            with a.live():
                a.rect(ox, oy, 142, 34, 8, "f2 sh2", "in 3 .25", stroke_width=2.5)
        a.text(ox + 14, oy + 22.5, letter, "tm")
        a.text(ox + 36, oy + 22.5, answer, "tb")
    sy = y + h - 23
    with a.live():
        a.text(x + 26, sy, "Answer saved", "t14 tb thi gone", "show 3.4 1.2")
        a.text(x + 26, sy, "No network. Answer kept on this computer.", "t14 tb ts gone", "show 4.7 1.9")
        a.tick(x + 26, sy - 5, 0.8, m="draw 6.8 .3", w=2.4)
        a.text(x + 44, sy, "Back online. Answer sent.", "t14 tb thi", "in 6.9 .4")
        a.link([(100, 188), (100, 234)], 1.4, .4)
        a.link([(380, 330), (424, 330), (424, 188)], 8, .8)
    a.write()


def checker():
    a = Art("checker", "A result PIN slip goes home. The parent types the admission number and the PIN on a phone, "
            "and the released report card opens.", h=520, cycle=12, hero=True)
    a.mark()

    # 1. The slip, cut from the class's sheet.
    x, y, w, h = 14, 44, 218, 140
    with a.g(m="move .1 .7", s="--y:-26px"):
        a.paper(x, y, w, h, 4)
        a.crest(x + 16, y + 14, .8)
        a.text(x + 46, y + 32, "Crestfield College", "tb")
        a.line((x + 16, y + 48), (x + w - 16, y + 48), c="ln s3", stroke_width=1.5)
        a.text(x + 16, y + 70, "Adaeze Obi")
        a.text(x + w - 16, y + 70, "CFC/033", "te")
        a.text(x + 16, y + 96, "Result PIN", "tm t13")
        a.text(x + 16, y + 121, "4207 1129 8840", "tb t22")
    for ly in (y - 9, y + h + 12):
        a.line((x - 6, ly), (x + w + 8, ly), c="ln s5", stroke_width=2, stroke_dasharray="1 8")

    # 3. The report card it opens.
    cx, cy, cw, ch = 24, 266, 312, 236
    a.paper(cx, cy, cw, ch, 12, dx=8, dy=10)
    a.crest(cx + 20, cy + 16)
    a.text(cx + 58, cy + 30, "Adaeze Obi, JSS 2A", "tb")
    a.text(cx + 58, cy + 48, "First term report", "tm t14")
    a.line((cx + 20, cy + 60), (cx + cw - 20, cy + 60), c="ln sb", stroke_width=2)
    marks = [("Mathematics", 79), ("English Language", 74), ("Basic Science", 81), ("Civic Education", 76), ("Computer Studies", 78)]
    for i, (subject, total) in enumerate(marks):
        ry, at = cy + 84 + i * 23, 5.8 + i * 0.2
        with a.live():
            with a.g(m=f"in {at:.1f} .4"):
                a.text(cx + 20, ry, subject)
                a.text(cx + 236, ry, total, "tb te")
                a.text(cx + cw - 20, ry, grade(total), "te")
    a.line((cx + 20, cy + 190), (cx + cw - 20, cy + 190), c="ln s3", stroke_width=1.5)
    with a.live():
        with a.g(m="in 6.9 .4"):
            a.text(cx + 20, cy + 216, "Average", "tb")
            a.text(cx + 88, cy + 216, round(sum(t for _, t in marks) / len(marks), 1), "tb th")
        a.stamp(cx + cw - 108, cy + 196, "Released", 7.5)

    # 2. The parent's phone.
    x, y, w, h = 278, 14, 188, 300
    a.phone(x, y, w, h)
    a.text(x + 20, y + 52, "Check a report card", "tb")
    fields = (("Admission number", y + 82, [("CFC/033", 0, 1.8)]),
              ("PIN from the slip", y + 150, [("4207", 0, 2.6), ("1129", 42, 3), ("8840", 80, 3.4)]))
    for label, fy, typed in fields:
        a.text(x + 20, fy, label, "tm t13")
        a.rect(x + 20, fy + 9, w - 40, 34, 8, "f1 s4", stroke_width=1.5)
        with a.live():
            for words, dx, at in typed:
                a.text(x + 31 + dx, fy + 31, words, "tb", f"type {at} .2")
    with a.g(m="press 4.2 .5"):
        a.rect(x + 20, y + 222, w - 40, 40, 10, "fb")
        a.text(x + w / 2, y + 247, "Open the card", "tb tw tc")
    with a.live():
        a.link([(232, 110), (278, 110)], 1.2, .4)
        a.link([(410, 314), (410, 390), (336, 390)], 4.8, .6)
    a.write()


def zigzag(x, y, w, h, teeth=16):
    """A till roll's paper: square at the top, torn along the bottom."""
    step = w / teeth
    d = f"M{n(x)} {n(y)}h{n(w)}v{n(h)}"
    return d + "".join(f"l{n(-step / 2)} {n(-7 if i % 2 == 0 else 7)}" for i in range(teeth * 2)) + "z"


def fees():
    billed, paid = 120_000, 85_000
    naira = lambda v: f"\u20a6{v:,}"
    a = Art("fees", "A parent's transfer lands on their own child's account, the balance falls, and a numbered "
            "receipt is printed and emailed.", h=520, cycle=12, hero=True)
    a.mark()

    # 1. The parent's phone.
    x, y, w, h = 18, 16, 172, 240
    a.phone(x, y, w, h)
    mid = x + w / 2
    a.circle(mid, y + 78, 27, "f2")
    with a.live():
        a.circle(mid, y + 78, 27, "fh", "pop .5 .5")
        a.path(f"M{mid - 11} {y + 79}l8 8.5 14.5-17", "ln s0", "draw .8 .35", stroke_width=4)
    a.text(mid, y + 134, "Transfer sent", "tb tc")
    a.text(mid, y + 168, naira(paid), "tb t26 tc")
    a.text(mid, y + 194, "to Crestfield College", "tm t13 tc")
    a.text(mid, y + 213, "for Tobi Okeke", "tm t13 tc")

    # 2. The child's own account.
    x, y, w, h = 228, 36, 238, 206
    a.paper(x, y, w, h)
    a.text(x + 18, y + 31, "Tobi Okeke", "tb")
    a.text(x + w - 18, y + 31, "JSS 1A", "tm t14 te")
    a.line((x + 18, y + 44), (x + w - 18, y + 44), c="ln s3", stroke_width=1.5)
    a.text(x + 18, y + 71, "Billed")
    a.text(x + w - 18, y + 71, naira(billed), "te")
    a.text(x + 18, y + 98, "Paid")
    with a.live():
        a.text(x + w - 18, y + 98, naira(paid), "te", "in 2.5 .4")
    a.rect(x + 10, y + 112, w - 20, 36, 8, "f1")
    a.text(x + 18, y + 135, "Still owed", "tb")
    with a.live():
        a.text(x + w - 18, y + 135, naira(billed), "tb te gone", "out 3 .25")
        a.text(x + w - 18, y + 135, naira(billed - paid), "tb th te", "in 3.2 .4")
    a.rect(x + 18, y + 168, w - 36, 12, 6, "f2")
    with a.live():
        a.rect(x + 18, y + 168, (w - 36) * paid / billed, 12, 6, "fh", "grow 2.7 .9")

    # 3. The receipt, printed.
    x, y, w, h = 74, 290, 308, 208
    a.add(f'<clipPath id="fees-slot"><rect x="{x - 20}" y="{y}" width="{w + 60}" height="{h + 60}"/></clipPath>')
    a.rect(x - 14, y - 12, w + 28, 22, 11, "fb")
    with a.g(clip_path="url(#fees-slot)"), a.g(m="print 5 1.6", s=f"--y:-{h + 14}px"):
        a.path(zigzag(x + 8, y + 8, w, h), "sh")
        a.path(zigzag(x, y - 2, w, h), "f0")
        a.crest(x + 20, y + 20, .9)
        a.text(x + 56, y + 41, "Receipt", "tb t18")
        a.text(x + w - 20, y + 41, "No. 000412", "tm t14 te")
        a.line((x + 20, y + 60), (x + w - 20, y + 60), c="ln sb", stroke_width=2)
        for i, (label, value) in enumerate((("Student", "Tobi Okeke, JSS 1A"), ("Paid by", "Bank transfer"), ("Amount", naira(paid)))):
            a.text(x + 20, y + 85 + i * 25, label, "tm")
            a.text(x + w - 20, y + 85 + i * 25, value, "te" + (" tb" if i == 2 else ""))
        a.line((x + 20, y + 149), (x + w - 20, y + 149), c="ln s3", stroke_width=1.5)
    with a.live():
        a.tick(x + 20, y + 171, 0.95, m="draw 7.2 .3")
        a.text(x + 42, y + 176, "Emailed to the parent", "tb thi", "in 7.3 .4")
        a.link([(190, 134), (228, 134)], 1.7, .4)
        a.link([(440, 242), (440, 289), (396, 289)], 4.2, .5, r=18)
    a.write()


def building(a, x, y, w, windows, c="fs", door=True):
    """A classroom block, front on: a wide roof, a row of windows, a door."""
    a.path(f"M{n(x - 8)} {n(y)}l10-16h{n(w - 4)}l10 16z", "f4")
    a.rect(x, y, w, 34, 0, "f0")
    step = w / windows
    for i in range(windows):
        wide = step - 9
        if door and i == windows // 2:
            a.rect(x + i * step + step / 2 - 6, y + 10, 12, 24, 1, "fs")
        else:
            a.rect(x + i * step + 4.5, y + 9, wide, 13, 1.5, "f3")


def website():
    a = Art("website", "A school's crest and colours become its website, the principal approves a change, and it goes "
            "live. The colours change to show another school's.", h=520, cycle=12, hero=True)
    a.mark()

    # 1. The crest and the school's colour.
    x, y, w, h = 14, 26, 172, 158
    a.paper(x, y, w, h)
    a.crest(x + 62, y + 20, 1.85, "fs")
    a.text(x + w / 2, y + 104, "Crest and colours", "tb tc")
    for i, c in enumerate(("fb", "f-teal", "f-coral")):
        a.circle(x + w / 2 - 34 + i * 34, y + 128, 10, c)
    a.circle(x + w / 2 - 34, y + 128, 14.5, "ln sfs swatch", stroke_width=2.5)

    # 2. The principal approves the change.
    x, y, w, h = 264, 38, 202, 146
    a.paper(x, y, w, h)
    a.text(x + 18, y + 31, "Homepage change", "tb")
    a.text(x + 18, y + 51, "New photos, by the office", "tm t13")
    a.line((x + 18, y + 65), (x + w - 18, y + 65), c="ln s3", stroke_width=1.5)
    with a.g(m="press 3.6 .5"):
        a.rect(x + 18, y + 80, w - 36, 42, 10, "fb")
        with a.live():
            a.text(x + w / 2, y + 106, "Approve", "tb tw tc gone", "out 3.9 .2")
            with a.g(m="in 4.1 .4"):
                a.tick(x + w / 2 - 44, y + 101, 1, "s0")
                a.text(x + w / 2 - 22, y + 106, "Approved", "tb tw")

    # 3. The website.
    x, y, w, h = 18, 226, 420, 276
    a.paper(x, y, w, h, 14, dx=8, dy=11)
    for i in range(3):
        a.circle(x + 20 + i * 13, y + 18, 4, "f3")
    a.rect(x + 74, y + 8, 236, 20, 10, "f1")
    a.text(x + 92, y + 22.5, "crestfield.classnode.co", "t13")
    a.crest(x + 20, y + 45, .8, "fs")
    a.text(x + 50, y + 62, "Crestfield College", "tb")
    for i, words in enumerate(("About", "Admissions", "Results")):
        a.text(x + 214 + (0, 56, 140)[i], y + 62, words, "t14")
    a.rect(x, y + 82, w, 118, 0, "fs")
    a.text(x + 20, y + 118, "Welcome to", "tb t22 tw")
    a.text(x + 20, y + 144, "Crestfield", "tb t22 tw")
    a.rect(x + 20, y + 158, 110, 28, 8, "f0")
    a.text(x + 75, y + 176.5, "Admissions", "tb tc t14 tfs")
    # the photo: the school, with its flag
    a.add(f'<clipPath id="web-photo"><rect x="{x + 206}" y="{y + 82}" width="214" height="118"/></clipPath>')
    a.rect(x + 206, y + 82, 214, 118, 0, "f3")
    with a.g(clip_path="url(#web-photo)"), a.live(), a.g(m="move 5 .8", s="--x:216px"):
        a.rect(x + 206, y + 82, 214, 118, 0, "f2")
        a.circle(x + 372, y + 112, 15, "f0")
        a.path(f"M{x + 200} {y + 170}q50-34 110-14t120-8v60h-230z", "f3")
        building(a, x + 236, y + 144, 156, 6)
        a.rect(x + 200, y + 178, 230, 30, 0, "f4")
        a.line((x + 224, y + 178), (x + 224, y + 106), c="ln s0", stroke_width=3)
        with a.at(x + 225, y + 108):
            flag(a, 30, 20)
    for i, words in enumerate(("Check results", "Fees", "Calendar")):
        cx = x + 20 + i * 130
        a.rect(cx, y + 214, 120, 44, 8, "f1")
        a.rect(cx, y + 214, 4, 44, 2, "fs")
        a.text(cx + 16, y + 241, words, "tb t14")
    with a.live():
        a.link([(100, 184), (100, 226)], .9, .4)
        a.link([(410, 184), (410, 226)], 4.5, .4)
    a.write()


def flag(a, w, h, bands=("f-ok", "f0", "f-ok")):
    """The national flag's three bands, waving: strips that rise and fall one after another."""
    strips = 9
    step = w / strips
    for i in range(strips):
        band = bands[i * len(bands) // strips]
        a.rect(i * step, 0, step + .6, h, 0, band + " wave", s=f"--i:{i}")


def pricing():
    a = Art("pricing", "The three terms of a school's first session on Classnode: the first is free, and the second "
            "and third are charged for each student in secondary and each pupil in nursery and primary.",
            h=520, cycle=14, hero=True)
    a.mark()
    w, h = 204, 158
    for x, y, words, at in ((14, 30, "First term", .2), (262, 30, "Second term", 1.6), (138, 246, "Third term", 3)):
        free = words == "First term"
        a.paper(x, y, w, h, 14, "fb" if free else "f0", 8, 10)
        a.text(x + 22, y + 37, words, "tb" + (" tw" if free else ""))
        if free:
            with a.live():
                a.text(x + 21, y + 91, "Free", "tb t44 tw", f"in {at + .1:.1f} .5")
            a.text(x + 22, y + 125, "Every feature is on", "tl")
            continue
        for k, (figure, whose) in enumerate((("{{ price.figure }}", "secondary"), ("{{ price.pupil_figure }}", "primary"))):
            with a.live():
                a.text(x + 21, y + 84 + k * 44, figure, "tb t26", f"in {at + .1 + k * .3:.1f} .5")
            a.text(x + w - 20, y + 83 + k * 44, whose, "tm te t14")
    with a.live():
        a.link([(218, 109), (262, 109)], 1, .4)
        a.link([(404, 188), (404, 325), (342, 325)], 2.2, .7)
    # What it comes to, for schools of the sizes in the table under it.
    x, y, w, h = 38, 444, 404, 60
    a.paper(x, y, w, h, 14)
    a.add('{% for students, term, first, later in price.table %}'
          '<g class="{% if forloop.counter != 3 %}gone {% endif %}m m-swap" style="--a:{{ forloop.counter0 }}">'
          f'<text x="{x + 24}" y="{y + 36}" class="t tb t18">{{{{ students }}}} students</text>'
          f'<text x="{x + w - 24}" y="{y + 36}" class="t te t18"><tspan class="tb th">{{{{ term }}}}</tspan> a term</text></g>{{% endfor %}}')
    a.write()


# -- Excel beside Classnode, one class, one mark still to come ---------------------------------

def excel():
    """Two sheets of the same class, one over the other, and a handle between them."""
    rows = [("Damilola Ojo", 84, 78, 82), ("Bolu Adeleke", 78, 79, 82), ("Emeka Nwosu", 77, 80, 82), ("Adaeze Obi", 83, 81, None)]
    label = ("One class, twice. In the Excel template the science mark still to come counts as zero, so Adaeze Obi falls "
             "to 4th. In Classnode it stays a dash and she is ranked once it is marked.")
    x, y, w = 14, 74, 452
    cols = (x + 44, x + 226, x + 282, x + 338, x + 394, x + 438)
    ry = lambda i: y + 120 + i * 44

    e = Art("excel-a", "")
    e.paper(x, y, w, 330, 4)
    e.path(f"M{x} {y + 4}a4 4 0 0 1 4-4h{w - 8}a4 4 0 0 1 4 4v36h{-w}z", "f2")
    e.text(x + 14, y + 26, "fx", "tm")
    e.rect(x + 44, y + 8, w - 56, 26, 3, "f0")
    e.text(x + 54, y + 26, "=SUM(B5:D5)/3", "")
    e.rect(x, y + 40, w, 28, 0, "f1")
    e.rect(x, y + 40, 34, 290, 0, "f1")
    edges = (x + 34, x + 190, x + 246, x + 302, x + 358, x + 410)
    for i, letter in enumerate("ABCDEF"):
        right = edges[i + 1] if i < 5 else x + w
        e.text((edges[i] + right) / 2, y + 59, letter, "tm tc t14")
    e.path("".join(f"M{gx} {y + 40}v290" for gx in edges) + "".join(f"M{x} {gy}h{w}" for gy in (y + 68, *(y + 98 + 44 * i for i in range(5)))),
           "ln s3", stroke_width=1.2)
    for words, cx in zip(("Name", "Maths", "Eng", "Sci", "Avg", "Pos"), cols):
        e.text(cx, y + 88, words, "tb" + ("" if words == "Name" else " te"))
    e.text(x + 17, y + 88, 1, "tm tc t14")
    wrong = [round(sum(m or 0 for m in r[1:]) / 3, 1) for r in rows]
    for i, (name, *marks) in enumerate(rows):
        e.text(x + 17, ry(i) + 5, i + 2, "tm tc t14")
        e.text(cols[0], ry(i) + 5, name)
        for cx, mark in zip(cols[1:4], marks):
            if mark is not None:
                e.text(cx, ry(i) + 5, mark, "te")
        e.text(cols[4], ry(i) + 5, f"{wrong[i]:.1f}", "te" + (" tb ts" if marks[2] is None else ""))
        e.text(cols[5], ry(i) + 5, 1 + sum(v > wrong[i] for v in wrong), "te" + (" tb ts" if marks[2] is None else ""))
    e.rect(edges[3], ry(3) - 22, 56, 44, 0, "ln ss", stroke_width=2.4)
    e.text(x + 44, y + 299, "A blank counts as zero.", "tb ts")
    e.text(x + 44, y + 318, "Adaeze is 4th.", "ts")

    c = Art("excel-b", "")
    c.paper(x, y, w, 330, 12)
    c.crest(x + 20, y + 14, .8)
    c.text(x + 50, y + 32, "JSS 2A broadsheet", "tb")
    c.line((x + 20, y + 50), (x + w - 20, y + 50), c="ln sb", stroke_width=2)
    for words, cx in zip(("Name", "Maths", "Eng", "Sci", "Avg", "Pos"), cols):
        c.text(cx if words != "Name" else x + 20, y + 84, words, "tm" + ("" if words == "Name" else " te"))
    right = [round(sum(r[1:]) / 3, 1) if None not in r else None for r in rows]
    ranked = sorted({v for v in right if v is not None}, reverse=True)
    for i, (name, *marks) in enumerate(rows):
        if marks[2] is None:
            c.rect(x + 10, ry(i) - 20, w - 20, 40, 8, "f1")
        c.text(x + 20, ry(i) + 5, name, "tb" if marks[2] is None else "")
        for cx, mark in zip(cols[1:4], marks):
            c.text(cx, ry(i) + 5, "-" if mark is None else mark, "te" + (" tb thi" if mark is None else ""))
        c.text(cols[4], ry(i) + 5, "-" if right[i] is None else f"{right[i]:.1f}", "te" + (" tb thi" if right[i] is None else ""))
        place = "-" if right[i] is None else ("1st", "2nd", "3rd")[ranked.index(right[i])]
        c.text(cols[5], ry(i) + 5, place, "te tb" + (" thi" if right[i] is None else ""))
    c.text(x + w - 20, y + 299, "A blank stays blank.", "tb thi te")
    c.text(x + w - 20, y + 318, "Ranked once it is marked.", "thi te")

    ground = Art("ground", "")
    ground.mark()
    svg = lambda art, cls: f'<svg class="{cls}" viewBox="0 0 480 440">{"".join(art.out)}</svg>'
    text = (
        "{% comment %}Generated by scripts/site_art.py: do not edit by hand.{% endcomment %}\n"
        f'<div class="art art-excel{PLAY}" data-cycle="0" data-nosnippet><div class="cmp" role="img" aria-label="{escape(label)}">'
        f'{svg(ground, "cmp-g")}{svg(c, "cmp-b")}{svg(e, "cmp-a")}'
        '<b class="cmp-l">Excel template</b><b class="cmp-r">Classnode</b><i class="cmp-h"></i></div>'
        '<input type="range" min="0" max="100" value="51" aria-label="Slide between the Excel template and Classnode"></div>\n'
    )
    (OUT / "excel.html").write_text(text)
    print(f"excel: {len(text) / 1024:.1f} KB")


# -- places ---------------------------------------------------------------------------------------
# Wide scenes, 1440 across, with what matters in the middle 600 so a phone's crop keeps it.

def tree(a, x, y, s=1.0, c="f4"):
    a.rect(x - 2 * s, y - 14 * s, 4 * s, 16 * s, 0, "f5")
    a.path(f"M{n(x - 22 * s)} {n(y - 22 * s)}a{n(13 * s)} {n(13 * s)} 0 0 1 {n(8 * s)} {n(-20 * s)}a{n(15 * s)} {n(15 * s)} 0 0 1 "
           f"{n(28 * s)} 0a{n(13 * s)} {n(13 * s)} 0 0 1 {n(8 * s)} {n(20 * s)}a{n(10 * s)} {n(10 * s)} 0 0 1 {n(-9 * s)} {n(9 * s)}"
           f"h{n(-26 * s)}a{n(10 * s)} {n(10 * s)} 0 0 1 {n(-9 * s)} {n(-9 * s)}z", c)


def palm(a, x, y, h, lean=8, c="f5"):
    """A palm, its fronds moving a little."""
    tx, ty = x + lean, y - h
    a.path(f"M{n(x)} {n(y)}Q{n(x + lean * .2)} {n(y - h * .6)} {n(tx)} {n(ty)}", "ln s5", stroke_width=4)
    with a.at(tx, ty), a.g("sway"):
        a.path("M0 0q-10-16-30-10 16 0 24 14zM0 0q8-18 30-12-16 2-24 14zM0 0q-18-4-28 14 12-12 26-8zM0 0q18-4 28 14-12-12-26-8z"
               "M0 0q-3-18-14-24 10 12 10 26zM0 0q4-18 15-23-10 12-11 25z", c)


def cloud(a, x, y, s=1.0, i=0):
    a.path(f"M{n(x)} {n(y)}h{n(74 * s)}a{n(13 * s)} {n(13 * s)} 0 0 0 0-{n(26 * s)}a{n(20 * s)} {n(20 * s)} 0 0 0-{n(37 * s)}-{n(9 * s)}"
           f"a{n(15 * s)} {n(15 * s)} 0 0 0-{n(28 * s)} {n(9 * s)}a{n(13 * s)} {n(13 * s)} 0 0 0-{n(9 * s)} {n(26 * s)}z", "f0 drift", s=f"--i:{i}")


def tower(a, x, base, w, h, c="f3", glass="f2", cols=3, crown=0, mast=0):
    """An office tower in strips of glass."""
    a.rect(x, base - h, w, h, 0, c)
    if crown:
        a.rect(x + w * .2, base - h - crown, w * .6, crown, 0, c)
    if mast:
        a.line((x + w / 2, base - h - crown), (x + w / 2, base - h - crown - mast), c="ln " + c.replace("f", "s"), stroke_width=2.5)
    if glass:
        gap = w / (cols * 2 + 1)
        a.path("".join(f"M{n(x + gap * (2 * i + 1))} {n(base - h + 10)}h{n(gap)}v{n(h - 22)}h{n(-gap)}z" for i in range(cols)), glass)


def van(a, dur=16, delay=0):
    """Classnode's van, on its way to a school."""
    a.path("M-34-26q0-6 6-6h40q5 0 8 4l11 14q3 3 3 7v7h-68z", "f0")
    a.path("M14-28h-3v13h19l-9-11q-2-2-7-2z", "f4")
    a.rect(-34, -8, 68, 5, 0, "fb")
    with a.g(transform="translate(-24 -27)"):
        a.rect(0, 0, 16, 16, 4, "fb")
        a.path("M4.5 5h7L8 11.5z", "ln s0", stroke_width=1.2)
        for cx, cy in ((4.5, 5), (11.5, 5), (8, 11.3)):
            a.circle(cx, cy, 1.6, "f0")
    for cx in (-20, 19):
        a.circle(cx, 0, 7, "fi")
        a.circle(cx, 0, 2.6, "f0")


def lagos():
    a = Art("lagos", "A cable-stayed bridge over the Lagos lagoon with the city behind it. Its cables are drawn one by one, "
            "and Classnode's van drives across it.", w=1440, h=470, cycle=0, hero=True, cls="art-place")
    water = 344
    a.circle(1010, 112, 58, "f0 sun")
    cloud(a, 250, 120, 1.2, 0), cloud(a, 560, 70, .8, 1), cloud(a, 1180, 150, 1, 2)

    # the far shore, then the near one
    far = [(30, 60, 90), (100, 44, 140), (150, 70, 70), (230, 50, 170), (288, 60, 110), (356, 40, 80), (404, 64, 128), (478, 46, 96),
           (530, 58, 70), (596, 40, 118), (642, 52, 84), (780, 50, 78), (838, 44, 132), (890, 64, 88), (962, 40, 110), (1010, 58, 150),
           (1076, 50, 92), (1134, 70, 120), (1212, 44, 178), (1264, 62, 100), (1334, 50, 134), (1392, 60, 80)]
    a.path("".join(f"M{x} {water}v-{h}h{w}v{h}z" for x, w, h in far), "f2")
    tower(a, 60, water, 66, 176, "f3", "f2", 3, 14)
    tower(a, 140, water, 86, 118, "f3", "f2", 4)
    tower(a, 330, water, 54, 206, "f3", "f2", 2, 18, 34)
    tower(a, 398, water, 74, 132, "f3", "f2", 3)
    tower(a, 1000, water, 78, 148, "f3", "f2", 3)
    tower(a, 1090, water, 56, 226, "f3", "f2", 2, 0, 46)
    tower(a, 1160, water, 92, 124, "f3", "f2", 4)
    tower(a, 1290, water, 70, 184, "f3", "f2", 3, 16)
    for x, h in ((36, 40), (262, 46), (300, 34), (520, 38), (930, 42), (976, 32), (1270, 40), (1400, 46)):
        palm(a, x, water, h, 6 if x % 4 else -6, "f4")

    # the lagoon
    a.rect(-400, water, 2240, 140, 0, "f3")
    for i, (x, y, w) in enumerate(((120, 372, 120), (420, 396, 90), (560, 424, 150), (820, 380, 110), (960, 410, 170), (1240, 376, 90),
                                   (240, 430, 130), (1130, 440, 120), (700, 452, 90))):
        a.line((x, y), (x + w, y), c="ln s0 ripple", s=f"--i:{i}", stroke_width=3)

    # the bridge: its piers, its deck, its tower and its stays
    deck = lambda x: 300 - 26 * (1 - ((x - 720) / 760) ** 2)
    for x in (40, 170, 300, 1140, 1270, 1400):
        a.path(f"M{x - 7} {n(deck(x))}h14l5 {n(water + 26 - deck(x))}h-24z", "fb")
        a.rect(x - 20, water + 22, 40, 9, 4.5, "f5")
    top, foot = 34, water + 22
    a.path(f"M716 {top}h8l4 70 34 {foot - top - 70}h-16l-26-{foot - top - 122}-26 {foot - top - 122}h-16l34-{foot - top - 70}z", "fb")
    a.rect(674, foot, 92, 11, 5.5, "f5")
    anchors = []
    for k in range(11):
        reach, hang = 58 + k * 33, 150 - k * 9.5
        for side in (-1, 1):
            x = 720 + side * reach
            anchors.append((x, deck(x)))
            a.line((720 + side * 3, top + hang), (x, deck(x) - 2), c="ln sh2", m=f"draw {.3 + k * .13:.2f} .7", stroke_width=2.2)
    a.path("M-400 " + n(deck(-40)) + "L" + "L".join(f"{x} {n(deck(x))}" for x in range(0, 1441, 60)) + f"L1840 {n(deck(1480))}", "ln sb", stroke_width=11)
    for k, (x, y) in enumerate(anchors):
        a.circle(x, y, 4.2, "f0", f"pop {.7 + (k // 2) * .13:.2f} .4")
    # The van goes along, up and over: three moves, each one the browser can make without redrawing
    # the city. The deck is a parabola, so the height is by the square and the tilt is even (`art.css`).
    with a.g("drive"), a.g("climb"), a.g("tilt"):
        van(a)
    a.circle(720, top - 2, 7.5, "node", "pop .2 .4")
    a.write()


def cocoa_house(a, x, base, h=262):
    """Ibadan's Cocoa House: a slim slab in rows of windows, a narrow crown, a mast."""
    w = 74
    a.add('<pattern id="cocoa" width="13" height="11.5" patternUnits="userSpaceOnUse" '
          f'x="{x + 7}" y="{base - h + 12}"><rect width="8.5" height="6" class="f1"/></pattern>')
    a.rect(x + 9, base - h + 8, w, h - 8, 0, "sh")
    a.rect(x, base - h, w, h, 0, "f5")
    a.rect(x + 7, base - h + 12, 52, h - 40, 0, fill="url(#cocoa)")
    a.rect(x + w - 13, base - h, 13, h, 0, "fb")
    a.rect(x + 12, base - h - 16, w - 32, 16, 0, "f4")
    a.line((x + 33, base - h - 16), (x + 33, base - h - 46), c="ln sb", stroke_width=2.5)


def mapo(a, x, y):
    """Mapo Hall: columns and a pediment, on its hill."""
    a.path(f"M{x - 98} {y}h196v-58h-196z", "f0")
    a.path(f"M{x - 60} {y - 58}h120l-60-34z", "f0")
    a.path(f"M{x - 60} {y - 58}h120l-60-34z", "ln s4", stroke_width=2)
    a.rect(x - 104, y - 64, 208, 8, 0, "f4")
    for i in range(7):
        a.rect(x - 58 + i * 17.7, y - 56, 7, 50, 0, "f3")
    for side in (-1, 1):
        for i in range(2):
            a.rect(x + side * (76 + i * 16) - 5, y - 44, 10, 18, 5, "f4")
    a.path(f"M{x - 70} {y}h140l12 8h-164z", "f4")
    a.circle(x, y - 71, 6, "f3")


#: Four houses as they are seen across the city: roof, wall and roof line. Every other one is a copy.
HOUSES = (("f4", "f0", "M-3 28L9 10h32l12 18z"), ("f5", "f1", "M-3 28L25 6l28 22z"), ("f3", "f0", "M-3 28L8 12h34l11 16z"),
          ("fb", "f0", "M-3 28L9 10h32l12 18z"))
ROWS = ((276, .42, 25), (292, .54, 31), (312, .7, 40), (338, .9, 50), (370, 1.15, 63))


def city(a, r, thing=None):
    """Ibadan across its hills, its roofs back to front. With a `thing`, that is drawn at the middle of the
    city, a storey behind the nearest roofs, and the hall and the tower make room for it."""
    a.add("<defs>")
    for k, (roof, wall, d) in enumerate(HOUSES):
        with a.g(id=f"h{k}"):
            a.rect(1, 27, 48, 19, 0, wall)
            a.path("M10 32h7v9h-7zM22 32h7v14h-7zM34 32h7v9h-7z", "f4")
            a.path(d, roof)
    a.add("</defs>")
    hall, tower = (596, 872) if not thing else (262, 1100)
    a.circle(1060 if not thing else 420, 104, 56, "f0 sun")
    cloud(a, 210, 110, 1.1, 0), cloud(a, 640 if not thing else 1010, 64, .8, 1), cloud(a, 1210, 160, .9, 2)
    a.path("M-400 300C-100 210 90 200 300 240S640 180 860 214s340-60 980 40v300H-400z", "f2")
    far = "M-400 340C-60 252 200 296 380 262c110-20 170-48 262-42 90 6 120 60 240 74 170 20 250-50 450-32 180 16 300 50 508 50v220H-400z"
    a.path(far, "f3", **({"transform": "translate(-334 0)"} if thing else {}))
    mapo(a, hall, 222)
    trees = ((468, 256, 1), (724, 248, .9), (300, 276, 1), (1120, 288, 1.1), (1390, 282, 1))
    for x, y, s in trees if not thing else ((134, 256, 1), (390, 248, .9), (1290, 268, 1.1)):
        tree(a, x, y, s, "f4")
    for y0, scale, step in ROWS:
        if scale == .7:
            cocoa_house(a, tower, 366)
        if thing and scale == 1.15:
            thing()
        x, row = -330 + r.random() * 20, ""
        while x < 1770:
            near_hall = scale < .6 and hall - 156 < x < hall + 164
            behind = thing and scale < 1 and 520 < x < 900
            if not near_hall and not behind and (not thing or -60 < x < 1440) and r.random() > .12:
                k = r.choice((0, 0, 0, 1, 1, 2, 2, 2, 3))
                row += f'<use href="#h{k}" x="{x / scale:.0f}" y="{r.random() * 9 / scale:.0f}"/>'
            x += step * (.94 + r.random() * .22)
        a.add(f'<g transform="translate(0 {y0}) scale({scale})">{row}</g>')
    for x, y, s in ((120, 414, 1.1), (440, 418, 1), (1010, 416, 1.1), (1290, 418, 1)):
        tree(a, x, y, s, "f4")
    a.rect(-400, 424, 2240, 90, 0, "f4")


def ibadan():
    from random import Random

    a = Art("ibadan", "Ibadan across its hills: Mapo Hall, Cocoa House and the city's roofs, with a bright line joining one school "
            "to the next.", w=1440, h=470, cycle=0, hero=True, cls="art-place")
    city(a, Random(11))
    # one school in front, its flag up
    block(a, 600, 446, 250, 6)
    a.line((574, 448), (574, 340), c="ln s0", stroke_width=4)
    with a.at(576, 342):
        flag(a, 40, 26)
    for x, y, s in ((536, 452, 1.4), (892, 452, 1.5), (330, 456, 1.5), (1090, 456, 1.6), (1240, 452, 1.3), (190, 452, 1.2)):
        tree(a, x, y, s, "f5")
    # the line, from school to school
    stops = [(236, 338), (450, 296), (725, 388), (1004, 318), (1206, 352)]
    for k in range(len(stops) - 1):
        a.line(stops[k], stops[k + 1], c="ln sh2", m=f"draw {.6 + k * .7:.1f} .7 cubic-bezier(.5,.1,.3,1)", stroke_width=5)
    for k, (x, y) in enumerate(stops):
        a.circle(x, y, 9, "node", f"pop {.4 + k * .7:.1f} .4")
    a.write()


def big_test(a, x, y):
    """A test on a school computer as tall as the buildings round it."""
    monitor(a, x, y, 400, 296)
    a.path(f"M{x + 8} {y + 66}v-49a9 9 0 0 1 9-9h366a9 9 0 0 1 9 9v49z", "f1")
    a.text(x + 28, y + 44, "JSS 2 Mathematics", "tb t18")
    a.text(x + 372, y + 46, "18:04", "tb t22 te th")
    a.text(x + 28, y + 106, "Find 3/4 of 120", "tb t26")
    for i, (letter, value) in enumerate(zip("ABCD", (30, 60, 90, 100))):
        bx, by = x + 28 + (i % 2) * 176, y + 128 + (i // 2) * 60
        a.rect(bx, by, 166, 50, 9, "f0 s3", stroke_width=2)
        if letter == "C":
            with a.live():
                a.rect(bx, by, 166, 50, 9, "f2 sh2", "in 1.5 .3", stroke_width=3)
        a.text(bx + 18, by + 33, letter, "tm t22")
        a.text(bx + 52, by + 33, value, "tb t22")
    with a.live(), a.g(m="in 2.3 .4"):
        a.tick(x + 30, y + 270, 1.3, w=3.4)
        a.text(x + 54, y + 276, "Answer saved", "tb t18 thi")


def big_card(a, x, y):
    """A report card as tall as the buildings round it."""
    a.paper(x, y, 340, 420, 10, dx=9, dy=11)
    a.crest(x + 24, y + 22, 1.7)
    a.text(x + 82, y + 44, "Crestfield College", "tb t22")
    a.text(x + 82, y + 68, "Bolu Adeleke, JSS 2A", "tm t17")
    a.line((x + 24, y + 92), (x + 316, y + 92), c="ln sb", stroke_width=3)
    for i, (subject, ca, exam) in enumerate(MARKS):
        ry = y + 126 + i * 38
        a.text(x + 24, ry, subject, "t18")
        with a.live():
            a.count(x + 262, ry, ca + exam, "tb t22 te", round(.8 + i * .35, 2))
            a.text(x + 316, ry, grade(ca + exam), "t18 te", f"in {1.1 + i * .35:.2f} .3")
    a.line((x + 24, y + 262), (x + 316, y + 262), c="ln s3", stroke_width=2)
    a.text(x + 24, y + 298, "Position", "t18")
    with a.live():
        a.text(x + 24, y + 334, "2nd", "tb t26 th", "in 2.5 .4")
        with a.g(transform=f"translate({x + 150} {y + 276}) scale(1.5)"):
            a.stamp(0, 0, "Approved", 3.1)


def big_site(a, x, y):
    """A school's website, as tall as the buildings round it."""
    a.paper(x, y, 440, 360, 14, dx=9, dy=11)
    for i in range(3):
        a.circle(x + 24 + i * 18, y + 22, 5, "f3")
    a.rect(x + 88, y + 9, 262, 26, 13, "f1")
    a.text(x + 104, y + 27.5, "yourschool.classnode.co", "t17")
    a.crest(x + 24, y + 52, 1.15)
    a.text(x + 64, y + 76, "Your School", "tb t22")
    a.text(x + 416, y + 75, "Admissions", "t18 te")
    a.path(f"M{x} {y + 98}h440v176h-440z", "f2")
    a.path(f"M{x + 214} {y + 98}h226v176h-226z", "f3")
    a.circle(x + 392, y + 136, 20, "f0")
    a.rect(x + 214, y + 246, 226, 28, 0, "f4")
    building(a, x + 238, y + 178, 178, 5, "fb")
    a.path(f"M{x} {y + 98}h214v176h-214z", "fb")
    a.text(x + 24, y + 144, "Welcome", "tb t26 tw")
    a.text(x + 24, y + 176, "JSS 1 to SS 3", "t18 tl")
    with a.live(), a.g(m="press 2 .5"):
        a.rect(x + 24, y + 200, 166, 46, 10, "f0")
        a.text(x + 107, y + 229, "Check a result", "tb t18 tc")
    for i, words in enumerate(("Results", "Fees", "Calendar")):
        a.rect(x + 24 + i * 134, y + 292, 124, 60, 8, "f1")
        a.text(x + 40 + i * 134, y + 322, words, "tb t18")


def in_ibadan(name, label, thing, x, y, left, right, seed):
    """A page's own thing standing in Ibadan, the bright line running from it to the homes round it."""
    from random import Random

    a = Art(name, label, w=1440, h=470, cycle=13, hero=True, cls="art-place")
    city(a, Random(seed), lambda: thing(a, x, y))
    for tx, ty, s in ((466, 450, 1.4), (958, 452, 1.5), (300, 456, 1.5), (1130, 456, 1.6), (1270, 452, 1.3), (150, 452, 1.2)):
        tree(a, tx, ty, s, "f5")
    with a.live():
        for side, stops in ((left[0], left[1:]), (right[0], right[1:])):
            was, at = side, 3.6
            for stop in stops:
                a.line(was, stop, c="ln sh2", m=f"draw {at:.1f} .6 cubic-bezier(.5,.1,.3,1)", stroke_width=5)
                was, at = stop, at + .6
            for k, (px, py) in enumerate((side, *stops)):
                a.circle(px, py, 9, "node", f"pop {3.4 + k * .6:.1f} .4")
    a.write()


def ibadan_cbt():
    in_ibadan("ibadan-cbt", "A school computer as tall as the city stands among the roofs of Ibadan, a Mathematics test on its screen, "
              "with a bright line running out to the homes round it.", big_test, 520, 34,
              [(520, 250), (404, 330), (222, 344)], [(920, 230), (1030, 322), (1236, 338)], 5)


def ibadan_results():
    in_ibadan("ibadan-results", "A report card as tall as the city stands among the roofs of Ibadan, filled in and approved, with a bright "
              "line running out to the homes round it.", big_card, 550, 26,
              [(550, 236), (404, 330), (222, 344)], [(890, 236), (1030, 322), (1236, 338)], 5)


def ibadan_website():
    in_ibadan("ibadan-website", "A school's website as tall as the city stands among the roofs of Ibadan, with a bright line running out to "
              "the homes round it.", big_site, 500, 30,
              [(500, 256), (396, 330), (222, 344)], [(940, 236), (1044, 322), (1236, 338)], 5)


def mini(name, thing, w):
    a = Art(name, "", w=440, h=250, cycle=0, cls="art-crop")
    thing(a, (440 - w) / 2, 30)
    a.write()


def mini_cbt():
    mini("mini-cbt", big_test, 400)


def mini_results():
    mini("mini-results", big_card, 340)


def mini_website():
    a = Art("mini-website", "", w=528, h=300, cycle=0, cls="art-crop")
    big_site(a, 44, 36)
    a.write()


# -- what each person in a school sees --------------------------------------------------------------

def role_proprietor():
    a = Art("role-proprietor", "48.6 million naira collected of 71.2 million expected this term, and 367 students who owe.", w=400, h=230,
            cycle=8)
    a.paper(28, 24, 340, 180, 12)
    a.text(50, 58, "Collected this term", "t17")
    with a.live():
        a.add('<text x="50" y="106" class="t tb t44 th">\u20a6<tspan class="m m-in" style="--a:.3s;--f:.3s" data-n="48.6">48.6</tspan>m</text>')
    a.text(346, 104, "of \u20a671.2m", "t17 te tm")
    a.rect(50, 126, 296, 14, 7, "f2")
    with a.live():
        a.rect(50, 126, 202, 14, 7, "fh", "grow .3 1.2")
    a.text(50, 176, "Still owing", "t17")
    with a.live():
        a.text(346, 176, "367 students", "tb t17 te", "in 1.6 .4")
    a.write()


def role_principal():
    a = Art("role-principal", "JSS 2A, checked by the vice principal: the principal presses Approve and the result is stamped Released.",
            w=400, h=230, cycle=8)
    a.paper(28, 24, 340, 180, 12)
    a.text(50, 60, "JSS 2A, first term", "tb t18")
    a.text(50, 86, "Checked by the vice principal", "tm t17")
    a.line((50, 106), (346, 106), c="ln s3", stroke_width=1.5)
    a.rect(206, 130, 140, 48, 10, "f0 s4", stroke_width=2)
    a.text(276, 160, "Send back", "tb t17 tc")
    with a.live(), a.g(m="press 1.2 .5"):
        a.rect(50, 130, 140, 48, 10, "fb")
        a.text(120, 160, "Approve", "tb t17 tc tw")
    with a.live(), a.g(transform="translate(236 26) scale(1.25)"):
        a.stamp(0, 0, "Released", 2)
    a.write()


def role_bursar():
    a = Art("role-bursar", "A payment of 85,000 naira is recorded for Tobi Okeke in JSS 1A and its receipt is printed.", w=400, h=230,
            cycle=8)
    a.paper(28, 24, 340, 180, 12)
    a.text(50, 60, "Tobi Okeke, JSS 1A", "tb t18")
    a.text(50, 86, "Receipt No. 000412", "tm t17")
    a.line((50, 106), (346, 106), c="ln sb", stroke_width=2.5)
    a.text(50, 142, "Paid", "t18")
    with a.live():
        a.text(346, 144, "\u20a685,000", "tb t26 te th", "in .6 .4")
    a.text(50, 180, "Still owes", "t18")
    with a.live():
        a.text(346, 180, "\u20a635,000", "tb t18 te", "in 1.2 .4")
    a.write()


#: Oyo State's outline, simplified from @svg-maps/nigeria 2.0.0, based on MapSVG's map of Nigeria
#: (mapsvg.com/maps/nigeria), CC BY 4.0: the credit is in the drawing.
OYO_STATE = ((5.4, 335.9), (5.8, 339.0), (2.7, 342.9), (2.0, 348.8), (5.7, 355.9), (1.0, 375.4), (6.9, 371.1), (12.3, 371.8), (16.0, 386.0),
             (18.3, 379.4), (21.1, 379.5), (19.3, 394.3), (28.7, 406.9), (34.0, 410.4), (39.8, 410.1), (45.4, 400.5), (48.0, 400.7),
             (51.3, 406.2), (55.9, 404.2), (62.1, 404.5), (63.6, 412.0), (67.7, 415.0), (69.1, 422.8), (64.8, 428.0), (77.0, 427.6),
             (87.6, 424.1), (92.0, 400.2), (84.7, 391.6), (87.4, 378.6), (94.6, 378.9), (99.4, 371.7), (106.0, 379.1), (116.4, 372.7),
             (117.7, 370.1), (111.4, 356.2), (105.0, 349.7), (94.2, 322.9), (95.2, 318.4), (103.5, 308.1), (92.3, 308.2), (84.2, 304.9),
             (78.7, 298.0), (72.6, 295.6), (68.7, 297.7), (66.6, 305.2), (62.2, 308.6), (36.1, 322.5), (30.0, 321.0), (17.3, 331.6),
             (8.6, 333.1))
#: The five towns the page names, on the same map (their latitude and longitude, Mercator).
TOWNS = {"Ibadan": (79.5, 407.6), "Oyo": (78.7, 378.3), "Ogbomoso": (98.3, 360.7), "Iseyin": (58.0, 371.1), "Saki": (44.6, 327.6)}


def oyo_towns():
    a = Art("oyo-towns", "A map of Oyo State with Ibadan, Oyo, Ogbomoso, Iseyin and Saki joined by a bright line.", h=460, cycle=10)
    at = lambda p, dx=0, dy=0: (40 + p[0] * 3.15 + dx, 26 + (p[1] - 295.6) * 3.15 + dy)
    a.add("<!-- Outline from @svg-maps/nigeria, based on MapSVG (mapsvg.com/maps/nigeria), CC BY 4.0 -->")
    shape = "M" + "L".join(f"{x:.0f} {y:.0f}" for x, y in map(at, OYO_STATE)) + "z"
    a.path(shape, "sh", transform="translate(9 12)")
    a.path(shape, "f0 s0", stroke_width=6, stroke_linejoin="round")
    roads = (("Ibadan", "Oyo"), ("Oyo", "Ogbomoso"), ("Oyo", "Iseyin"), ("Iseyin", "Saki"))
    with a.live():
        for k, (one, two) in enumerate(roads):
            a.line(at(TOWNS[one]), at(TOWNS[two]), c="ln sh2", m=f"draw {.6 + k * .7:.1f} .7 cubic-bezier(.5,.1,.3,1)", stroke_width=5)
        for k, town in enumerate(("Ibadan", "Oyo", "Ogbomoso", "Iseyin", "Saki")):
            x, y = at(TOWNS[town])
            a.circle(x, y, 11 if town == "Ibadan" else 8, "node", f"pop {.4 + k * .7:.1f} .4")
            side = -1 if town in ("Iseyin",) else 1
            dx, dy = side * (20 if town == "Ibadan" else 17), 6
            a.text(x + dx, y + dy, town, ("tb t22" if town == "Ibadan" else "tb t18") + (" te" if side < 0 else ""), f"in {.6 + k * .7:.1f} .4")
    a.write()


def compound():
    """The school at the foot of every marketing page."""
    a = Art("compound", "A Nigerian secondary school in the morning: classroom blocks, a flag, trees and the gate.",
            w=1440, h=300, cycle=0, cls="art-place")
    a.circle(430, 92, 40, "f0 sun")
    cloud(a, 160, 96, .9, 0), cloud(a, 900, 60, .8, 1), cloud(a, 1240, 104, 1, 2)
    a.path("M-400 230c200-50 380-40 560-22s360-44 560-30 330-26 500-8 400-20 620 30v100H-400z", "f2")
    for x, s in ((-60, 1.4), (40, 1.1), (180, 1.3), (1030, 1.2), (1250, 1.4), (1400, 1.1), (1500, 1.5)):
        tree(a, x, 246, s, "f3")
    # the long block
    block(a, 520, 246, 400, 9)
    # the two storey block
    block(a, 230, 246, 236, 5, storeys=2)
    block(a, 974, 246, 210, 5)
    a.rect(-400, 244, 2240, 60, 0, "f3")
    a.path("M690 246h60l70 58H620z", "f1")
    a.line((488, 246), (488, 116), c="ln s0", stroke_width=4)
    with a.at(490, 118):
        flag(a, 46, 30)
    for x, s in ((206, 1.5), (946, 1.4), (1222, 1.6), (-120, 1.7), (1560, 1.7)):
        tree(a, x, 262, s, "f5")
    palm(a, 84, 262, 84, 12, "f5"), palm(a, 1330, 262, 96, -12, "f5"), palm(a, 122, 262, 62, -8, "f5")
    # the school's board by the drive
    for px in (812, 884):
        a.line((px, 226), (px, 282), c="ln s5", stroke_width=5)
    a.rect(800, 216, 96, 46, 4, "fb")
    a.crest(810, 225, .85, "f0", "fb")
    a.line((842, 230), (884, 230), c="ln s0", stroke_width=4)
    a.line((842, 240), (884, 240), c="ln s4", stroke_width=3)
    a.line((842, 249), (870, 249), c="ln s4", stroke_width=3)
    a.write()


def block(a, x, base, w, rooms, storeys=1):
    """A classroom block: its long roof, a veranda on pillars, a window and a door to each room."""
    level, step = 50, w / rooms
    top = base - level * storeys
    name = f"r{n(step).replace('.', '-')}"
    if name not in a.defs:
        a.defs.add(name)
        a.add("<defs>")
        with a.g(id=name):
            a.rect(0, 0, step, level - 4, 0, "f0")
            a.rect(7, 9, step * .46, 17, 1.5, "f3")
            a.rect(step * .62, 7, step * .25, level - 11, 1, "f5")
            a.rect(-2.5, 0, 5, level - 4, 0, "f4")
        a.add("</defs>")
    a.path(f"M{x - 16} {top}l16-24h{w}l16 24z", "f5")
    a.path(f"M{x + 8} {top - 12}h{w - 16}", "ln s4", stroke_width=20, stroke_dasharray="1.2 12.8", s="stroke-linecap:butt")
    a.rect(x - 16, top - 1, w + 32, 5, 0, "fb")
    for floor in range(storeys):
        y = top + level * floor + 4
        for i in range(rooms):
            a.add(f'<use href="#{name}" x="{n(x + i * step)}" y="{n(y)}"/>')
        a.rect(x + w - 2.5, y, 5, level - 4, 0, "f4")
        a.rect(x - 4, y + level - (18 if floor < storeys - 1 else 8), w + 8, 4, 0, "f4")


# -- beside a section's words ----------------------------------------------------------------------

def wrong():
    """One figure copied wrongly, and what it does to everybody's position."""
    a = Art("wrong", "A score of 68 is copied onto the broadsheet as 86. The student moves from 4th to 1st and every "
            "other position in the class changes.", h=400, cycle=9)
    x, y, w, h = 30, 22, 410, 344
    a.paper(x, y, w, h, 6)
    a.line((x + 46, y), (x + 46, y + h), c="ln s3", stroke_width=1.5)
    a.text(x + 64, y + 36, "Broadsheet, JSS 2A", "tb")
    a.text(x + 262, y + 36, "Score", "tm te")
    a.text(x + w - 22, y + 36, "Position", "tm te")
    rows = [("Damilola", 84, 84), ("Bolu", 79, 79), ("Emeka", 74, 74), ("Chika", 68, 86), ("Adaeze", 61, 61)]
    before = positions([(n_, b) for n_, b, _ in rows])
    after = positions([(n_, f) for n_, _, f in rows])
    for i, (name, was, now) in enumerate(rows):
        ry = y + 84 + i * 54
        a.line((x, ry - 34), (x + w, ry - 34), c="ln s3", stroke_width=1.2)
        a.text(x + 23, ry, i + 1, "tm tc")
        a.text(x + 64, ry, name, "t18")
        if was == now:
            a.text(x + 262, ry, was, "t18 te")
        else:
            a.text(x + 226, ry, was, "t18 te tm")
            with a.live():
                a.path(f"M{x + 200} {ry + 1}l31-13", "ln ss", "draw 1 .3", stroke_width=2.6)
                a.text(x + 264, ry, now, "t18 tb te ts", "in 1.4 .3")
                a.path(f"M{x + 268} {ry - 7}m-49-13h52a7 7 0 0 1 7 7v14a7 7 0 0 1-7 7h-52", "ln s1", stroke_width=0)
        if before[i] == after[i]:
            a.text(x + w - 22, ry, after[i], "t18 te")
        else:
            at = 2.1 + (0 if name == "Chika" else (i + 1) * .35)
            a.text(x + 324, ry, before[i], "t18 te tm")
            with a.live():
                a.path(f"M{x + 290} {ry + 1}l38-13", "ln ss", f"draw {at:.2f} .3", stroke_width=2.6)
                a.text(x + w - 22, ry, after[i], "t18 tb te" + (" ts" if name == "Chika" else ""), f"in {at + .25:.2f} .35")
    a.write()


def chain():
    """Who took each step of a class's result, and when."""
    a = Art("chain", "The record of one class's result: the class teacher submits it, the vice principal sends it back with a "
            "reason and then checks it, the principal approves it, and it is locked.", h=440, cycle=12)
    x, y, w = 24, 20, 424
    a.paper(x, y, w, 390, 14)
    a.text(x + 24, y + 38, "JSS 2A, first term", "tb t18")
    a.line((x + 24, y + 56), (x + w - 24, y + 56), c="ln s3", stroke_width=1.5)
    steps = [("Mrs Alabi, class teacher", "Submitted", "Mon 9:14", ""), ("Mr Okoro, vice principal", "Sent back: one Civic score", "Mon 13:40", "ts"),
             ("Mrs Alabi, class teacher", "Corrected and submitted", "Mon 15:02", ""), ("Mr Okoro, vice principal", "Checked", "Tue 8:20", ""),
             ("Dr Adeyemi, principal", "Approved and released", "Wed 10:05", "")]
    gx, top, pitch = x + 38, y + 92, 60
    a.line((gx, top), (gx, top + pitch * 4), c="ln s1", stroke_width=5)
    for i in range(5):
        a.circle(gx, top + i * pitch, 9, "f3")
    with a.live():
        for i in range(4):
            a.line((gx, top + i * pitch), (gx, top + (i + 1) * pitch), c="ln sh2", m=f"draw {1.1 + i * 1.3:.1f} .5", stroke_width=5)
        for i, (who, what, when, tone) in enumerate(steps):
            at = .4 + i * 1.3
            a.circle(gx, top + i * pitch, 10, "node" + (" node-stop" if tone else ""), f"pop {at:.1f} .4")
            with a.g(m=f"in {at + .1:.1f} .4"):
                a.text(gx + 28, top + i * pitch - 2, what, "tb " + (tone or ("thi" if i == 4 else "")))
                a.text(gx + 28, top + i * pitch + 17, who, "tm t14")
                a.text(x + w - 24, top + i * pitch - 2, when, "tm t14 te")
        # the lock
        with a.at(x + w - 58, y + 14):
            a.path("M9 14V9a8 8 0 0 1 16 0v5", "ln sh2", "move 6.8 .35", s="--y:-6px", stroke_width=3.4)
            a.rect(4, 14, 26, 20, 5, "fh")
            a.circle(17, 24, 2.8, "f0")
    a.write()


def formats():
    """One broadsheet, three ways out, the same figure on each."""
    a = Art("formats", "The same broadsheet on screen, as a PDF and as an Excel file, each marked as a preview until the class "
            "is released.", h=420, cycle=9)
    x, y, w, h = 116, 14, 248, 140
    a.paper(x, y, w, h)
    a.text(x + 18, y + 31, "JSS 2A broadsheet", "tb")
    a.line((x + 18, y + 44), (x + w - 18, y + 44), c="ln s3", stroke_width=1.5)
    for i, ((name, average), place) in enumerate(zip(CLASS[:3], positions(CLASS))):
        a.text(x + 18, y + 69 + i * 25, name)
        a.text(x + 176, y + 69 + i * 25, average, "te" + (" tb th" if i == 1 else ""))
        a.text(x + w - 18, y + 69 + i * 25, place, "te")
    with a.live():
        a.stamp(x + w - 74, y - 10, "Released", 4.4)
    for i, label in enumerate(("On screen", "PDF", "Excel")):
        dx, dy, dw, dh = 14 + i * 158, 214, 138, 168
        if i == 0:
            a.rect(dx + 7, dy + 9, dw, dh, 12, "sh")
            a.rect(dx, dy, dw, dh, 12, "fb")
            a.rect(dx + 6, dy + 6, dw - 12, dh - 12, 7, "f0")
        elif i == 1:
            a.path(f"M{dx + 7} {dy + 9}h{dw - 26}l26 26v{dh - 26}h-{dw}z", "sh")
            a.path(f"M{dx} {dy}h{dw - 26}l26 26v{dh - 26}h-{dw}z", "f0")
            a.path(f"M{dx + dw - 26} {dy}v26h26z", "f3")
        else:
            a.paper(dx, dy, dw, dh, 3)
            a.path(f"M{dx} {dy + 22}h{dw}M{dx} {dy + 52}h{dw}M{dx} {dy + 82}h{dw}M{dx} {dy + 112}h{dw}M{dx + 24} {dy}v112M{dx + 82} {dy}v112", "ln s3", stroke_width=1.2)
        rows = ((dy + 43, "Bolu A."), (dy + 73, "Emeka N."), (dy + 103, "Adaeze O."))
        for (ty, name), figure in zip(rows, (79.8, 79.8, 77.6)):
            a.text(dx + (32 if i == 2 else 16), ty, name if i < 2 else name.split()[0], "t13")
            a.text(dx + dw - 14, ty, figure, "t13 te tb" + (" th" if ty == dy + 43 else ""))
        a.text(dx + 16, dy + 150, label, "tb")
        with a.live(), a.g("gone", "out 4.8 .4"):
            a.rect(dx + 6, dy + 113, dw - 12, 20, 4, "f3")
            a.text(dx + dw / 2, dy + 127.5, "Preview", "t13 tb tc th")
    with a.live():
        a.link([(240, 154), (240, 214)], .7, .4)
        a.link([(240, 184), (80, 184), (80, 214)], .7, .5, ends=(False, True))
        a.link([(240, 184), (400, 184), (400, 214)], .7, .5, ends=(False, True))
    a.write()


def printer():
    """A class's report cards, printed in one go."""
    names = ("Adaeze Obi", "Bolu Adeleke", "Damilola Ojo", "Emeka Nwosu")
    a = Art("printer", "A printer turns out a whole class's report cards, one after another, onto a pile.", h=440, cycle=9)
    a.add('<clipPath id="tray"><rect x="0" y="126" width="480" height="330"/></clipPath>')
    a.rect(100, 58, 300, 92, 14, "sh")
    a.rect(136, 12, 208, 60, 6, "f3")
    a.rect(92, 48, 300, 90, 14, "fb")
    a.rect(120, 118, 244, 12, 6, "fi")
    a.rect(114, 68, 116, 34, 7, "f0")
    with a.live():
        a.text(126, 90, "JSS 2A", "t14 tb")
        a.text(218, 90, "25", "t14 tb te th", "in .2 .3", data_n="25")
    a.circle(356, 82, 7, "fh")
    a.circle(334, 82, 5, "f4")
    with a.g(clip_path="url(#tray)"):
        for i, name in enumerate(names):
            dx, dy = (i - 1.5) * 9, 158 + i * 12
            with a.live(), a.g(m=f"feed {.5 + i * 1.3:.1f} 1.1"):
                x, y, w, h = 132 + dx, dy, 220, 216
                a.paper(x, y, w, h, 6, dx=5, dy=6)
                a.rect(x, y, w, h, 6, "ln s3", stroke_width=1.5)
                a.crest(x + 16, y + 14, .85)
                a.text(x + 48, y + 28, name, "tb")
                a.text(x + 48, y + 45, "First term report", "tm t13")
                a.line((x + 16, y + 56), (x + w - 16, y + 56), c="ln sb", stroke_width=2)
                if i == len(names) - 1:
                    for k, (subject, total) in enumerate((("Mathematics", 79), ("English", 81), ("Basic Science", 82), ("Civic Education", 77))):
                        a.text(x + 16, y + 80 + k * 24, subject)
                        a.text(x + w - 16, y + 80 + k * 24, total, "tb te")
                    a.line((x + 16, y + 168), (x + w - 16, y + 168), c="ln s3", stroke_width=1.5)
                    a.text(x + 16, y + 193, "Average")
                    a.text(x + w - 16, y + 193, "79.8", "tb te th")
    a.write()


def utme():
    """Four subjects on one timer, a score each, and the total."""
    a = Art("utme", "A UTME-style practice screen with four subject tabs, a score out of 100 for each and a total out of 400.",
            h=400, cycle=9)
    subjects = (("English", 62), ("Maths", 71), ("Physics", 66), ("Chemistry", 69))
    x, y, w, h = 22, 18, 428, 316
    monitor(a, x, y, w, h)
    a.path(f"M{x + 8} {y + 54}v-37a9 9 0 0 1 9-9h{w - 34}a9 9 0 0 1 9 9v37z", "f1")
    for i, (name, _) in enumerate(subjects):
        tx = x + 22 + i * 82
        if not i:
            a.rect(tx, y + 18, 76, 28, 8, "f0")
        a.text(tx + 38, y + 37, name, "t14 tc" + (" tb th" if not i else ""))
    a.text(x + w - 24, y + 37, "1:42:08", "tb te")
    for i, (name, score) in enumerate(subjects):
        ry, at = y + 88 + i * 38, .5 + i * .35
        a.text(x + 26, ry, name)
        a.rect(x + 116, ry - 12, 216, 13, 6.5, "f2")
        with a.live():
            a.rect(x + 116, ry - 12, 216 * score / 100, 13, 6.5, "fh", f"grow {at:.2f} .9")
            a.count(x + w - 26, ry, score, "tb te", at)
    a.line((x + 26, y + 226), (x + w - 26, y + 226), c="ln s3", stroke_width=1.5)
    a.text(x + 26, y + 272, "Total", "tb t18")
    with a.live():
        a.count(x + w - 92, y + 274, sum(s_ for _, s_ in subjects), "tb t44 te th", 2.2)
    a.text(x + w - 26, y + 272, "of 400", "tm te")
    a.write()


def slips(name="slips", heading="Result PIN", pins=("4207 1129 8840", "7731 0482 1956", "1569 3308 7724"), label=""):
    """A class's slips on one sheet, cut apart."""
    a = Art(name, label or "A sheet of result PIN slips for a class is cut apart, one slip for each child.", h=420, cycle=8)
    x, y, w, pitch = 60, 18, 330, 118
    people = (("Adaeze Obi", "CFC/033"), ("Bolu Adeleke", "CFC/034"), ("Chika Eze", "CFC/035"))
    a.rect(x + 8, y + 10, w, pitch * 3 + 8, 6, "sh")
    for i, ((who, number), pin) in enumerate(zip(people, pins)):
        sy = y + i * pitch
        with a.live(), a.g(m=f"slip {2.9 + .0 * i:.1f} .7", s=f"--x:{(0, 0, 0)[i]}px;--y:{(-10, 0, 10)[i]}px"):
            a.rect(x, sy, w, pitch, 0 if i == 1 else 5, "f0")
            a.crest(x + 18, sy + 18, .85)
            a.text(x + 52, sy + 36, who, "tb")
            a.text(x + w - 18, sy + 36, number, "tm te")
            a.text(x + 18, sy + 74, heading, "tm t13")
            a.text(x + 18, sy + 99, pin, "tb t22")
    for i in (1, 2):
        cy, at = y + i * pitch, .4 + (i - 1) * 1.1
        a.line((x - 24, cy), (x + w + 24, cy), c="ln s5", stroke_width=2, stroke_dasharray="1 8")
        with a.live(), a.g("gone", f"cut {at:.1f} 1.1 linear", s=f"--x:{w + 56}px"):
            with a.at(x - 30, cy):
                a.g_scissors()
    a.write()


def slips_exam():
    slips("slips-exam", "Exam PIN", ("4207 1129", "7731 0482", "1569 3308"),
          "A sheet of exam slips for a class is cut apart, each with a student's name, admission number and exam PIN.")


def bank():
    """Who a question bank opens for."""
    a = Art("bank", "A question bank opens for its subject teacher, the vice principal and the principal, and stays shut for the "
            "administrator.", h=430, cycle=9)
    x, y, w = 24, 18, 420
    people = (("Subject teacher", True), ("Vice principal", True), ("Principal", True), ("Administrator", False))
    a.rect(x + 10, y + 12, w, 376, 16, "sh")
    a.rect(x, y, w, 376, 16, "fb")
    for i, (who, opens) in enumerate(people):
        dy = y + 16 + i * 88
        a.rect(x + 16, dy, w - 32, 78, 8, "f5" if opens else "f4")
        if opens:
            # the papers inside, and the drawer's front sliding down off them
            for k in range(3):
                a.rect(x + 34 + k * 10, dy + 5 + k * 5, w - 88, 44, 3, "f0" if k == 2 else "f1")
            a.text(x + 72, dy + 33, ("Q12  Find 3/4 of 120", "Q13  Simplify 3x + 5x", "Q14  Find 15% of 80")[i], "t14")
        with a.g(m=f"move {.5 + i * .7:.1f} .7" if opens else f"press {.5 + i * .7:.1f} .5", s="--y:-41px" if opens else ""):
            fy = dy + 41 if opens else dy
            a.rect(x + 16, fy, w - 32, 37 if opens else 78, 8, "f0")
            mid = fy + (18 if opens else 39)
            a.text(x + 40, mid + 5.5, who, "tb")
            if opens:
                with a.live():
                    a.tick(x + w - 60, mid + 1, 1, m=f"draw {1 + i * .7:.1f} .3")
            else:
                with a.at(x + w - 64, mid - 17):
                    a.path("M7 13V9a7 7 0 0 1 14 0v4", "ln ss", stroke_width=3)
                    a.rect(2, 13, 24, 18, 4, "f-stop")
    a.write()


def ledger():
    """A payment typed wrongly, reversed with a reason, and recorded again."""
    naira = lambda v: ("-" if v < 0 else "") + f"\u20a6{abs(v):,}"
    a = Art("ledger", "A payment typed as 58,000 naira is reversed with a reason and recorded again as 85,000. All three lines stay "
            "in the record.", h=400, cycle=10)
    x, y, w = 22, 18, 426
    a.paper(x, y, w, 350, 12)
    a.text(x + 24, y + 38, "Tobi Okeke, JSS 1A", "tb t18")
    a.line((x + 24, y + 56), (x + w - 24, y + 56), c="ln sb", stroke_width=2)
    lines = (("POS payment", "Mrs Bello, 9:12", 58_000, ""), ("Reversed: wrong amount", "Mrs Bello, 9:20", -58_000, "ts"),
             ("POS payment", "Mrs Bello, 9:21", 85_000, ""))
    for i, (what, who, amount, tone) in enumerate(lines):
        ry, at = y + 92 + i * 66, .4 + i * 1.5
        with a.live(), a.g(m=f"in {at:.1f} .45"):
            a.text(x + 24, ry, what, "tb " + tone)
            a.text(x + 24, ry + 20, who, "tm t14")
            a.text(x + w - 24, ry + 2, naira(amount), "tb t18 te " + tone)
        a.line((x + 24, ry + 37), (x + w - 24, ry + 37), c="ln s3", stroke_width=1.2)
    a.rect(x + 12, y + 286, w - 24, 48, 9, "f1")
    a.text(x + 26, y + 316, "Paid", "tb t18")
    with a.live():
        a.text(x + w - 26, y + 316, naira(sum(l[2] for l in lines)), "tb t22 te th", "in 4 .4")
    a.write()


def billing():
    """A class billed once: each child gets the bill, and nobody gets it twice."""
    items = (("Tuition", 95_000), ("ICT levy", 20_000), ("PTA levy", 5_000))
    a = Art("billing", "The term's bill for JSS 1A is made up from three fee items and charged once to each of its 25 children.",
            h=430, cycle=9)
    x, y, w = 60, 16, 360
    a.paper(x, y, w, 168, 12)
    a.text(x + 22, y + 34, "JSS 1A, first term", "tb")
    a.line((x + 22, y + 48), (x + w - 22, y + 48), c="ln s3", stroke_width=1.5)
    for i, (what, amount) in enumerate(items):
        a.text(x + 22, y + 74 + i * 24, what)
        a.text(x + w - 22, y + 74 + i * 24, f"\u20a6{amount:,}", "te")
    a.text(x + 22, y + 152, "Each child", "tb")
    a.text(x + w - 22, y + 152, f"\u20a6{sum(v for _, v in items):,}", "tb te th")
    x, y, w, h = 60, 222, 360, 180
    a.paper(x, y, w, h, 12)
    with a.live():
        a.link([(240, 184), (240, 222)], .5, .3)
    for i in range(25):
        cx, cy = x + 34 + (i % 5) * 44, y + 28 + (i // 5) * 31
        a.circle(cx, cy, 11, "f2")
        with a.live():
            a.circle(cx, cy, 11, "fh", f"pop {1 + i * .1:.1f} .35")
    with a.live():
        a.path("".join(f"M{x + 29.5 + (i % 5) * 44} {n(y + 28.3 + (i // 5) * 31)}l3.2 3.4 6-7" for i in range(25)), "ln s0",
               "draw 1.2 2.6 linear", stroke_width=2.2)
        a.count(x + w - 26, y + 92, 25, "tb t44 te th", 1.2)
    a.text(x + w - 26, y + 118, "children", "tm te")
    a.text(x + w - 26, y + 138, "billed once", "tm te")
    a.write()


def install():
    """The school's own app, dropped onto a phone's home screen."""
    a = Art("install", "A school's crest drops onto a phone's home screen beside the other apps, and opens the school's portal.",
            h=440, cycle=9)
    x, y, w, h = 134, 12, 212, 400
    a.phone(x, y, w, h)
    a.path(f"M{x + 7} {y + 40}v{h - 65}a18 18 0 0 0 18 18h{w - 50}a18 18 0 0 0 18-18v-{h - 65}z", "f1")
    a.text(x + 24, y + 28, "8:05", "t13 tb")
    for i in range(12):
        ax, ay = x + 24 + (i % 3) * 58, y + 62 + (i // 3) * 74
        if i != 4:
            a.rect(ax, ay, 46, 46, 12, ("f3", "f4", "f3", "f4")[(i + i // 3) % 4])
            a.rect(ax + 8, ay + 53, 30, 6, 3, "f3")
    ax, ay = x + 24 + 58, y + 62 + 74
    with a.live():
        a.rect(ax, ay, 46, 46, 12, "ln s4 gone", "out 1.1 .3", stroke_width=2, stroke_dasharray="4 5")
        with a.g(m="land 1 .6"):
            a.rect(ax + 3, ay + 5, 46, 46, 12, "sh")
            a.rect(ax, ay, 46, 46, 12, "fb")
            a.crest(ax + 10, ay + 8, 1, "f0", "fb")
        a.text(ax + 23, ay + 62, "Crestfield", "t13 tb tc", "in 1.5 .4")
        a.circle(ax + 23, ay + 23, 30, "ln sh2 gone", "ring 2.4 .8", stroke_width=3)
    a.rect(x + 18, y + h - 66, w - 36, 48, 14, "f0")
    for i in range(3):
        a.rect(x + 36 + i * 52, y + h - 60, 36, 36, 10, "f3")
    # what is in it
    for (cx, cy, words, at) in ((14, 96, "Results", 3), (352, 146, "Fees", 3.3), (10, 262, "Registers", 3.6), (346, 306, "CBT", 3.9)):
        wide = measure(words, 15, True) + 34
        with a.live(), a.g(m=f"in {at} .4"):
            a.paper(cx, cy, wide, 42, 10, dx=5, dy=6)
            a.text(cx + wide / 2, cy + 26.5, words, "tb tc")
    a.write()


def two_days():
    """From a school's list to a school that is ready, in 48 hours."""
    a = Art("two-days", "A school's student list arrives, and within 48 hours its classes, students, staff, papers and fee items are "
            "in place.", h=430, cycle=11)
    cx, cy, r = 116, 212, 88
    a.circle(cx + 8, cy + 10, r + 20, "sh")
    a.circle(cx, cy, r + 20, "f0")
    a.circle(cx, cy, r, "ln s1", stroke_width=20)
    with a.live():
        a.path(f"M{cx} {cy - r}a{r} {r} 0 1 1-.1 0", "ln sh2", "draw .6 5.4 linear", stroke_width=20)
        a.count(cx, cy + 14, 48, "tb t60 tc", .6)
    a.text(cx, cy + 40, "hours", "tm tc t18")
    for k in range(12):
        from math import cos, pi, sin
        t = k * pi / 6
        a.line((cx + cos(t) * (r - 20), cy + sin(t) * (r - 20)), (cx + cos(t) * (r - 25), cy + sin(t) * (r - 25)), c="ln s4", stroke_width=2.5)
    x, y = 244, 30
    a.paper(x, y, 220, 366, 14)
    a.text(x + 24, y + 38, "Your school", "tb t18")
    a.line((x + 24, y + 56), (x + 202, y + 56), c="ln s3", stroke_width=1.5)
    for i, words in enumerate(("Student list in", "Classes set up", "Staff added", "Papers and grades", "Report card", "Fee items")):
        ry, at = y + 92 + i * 48, .4 + i * 1.05
        a.circle(x + 36, ry - 5, 13, "f2")
        with a.live():
            a.circle(x + 36, ry - 5, 13, "fh", f"pop {at:.1f} .35")
            a.path(f"M{x + 30.5} {ry - 4.7}l4 4.2 7.5-8.6", "ln s0", f"draw {at + .15:.2f} .25", stroke_width=2.6)
        a.text(x + 62, ry, words)
    a.write()


def oyo():
    """The Oyo State sheet's CA: six scores of ten, halved."""
    scores = (("Attendance", 9), ("Notebooks", 8), ("Open Day", 10), ("Textbooks", 7), ("School test", 8), ("Teacher test", 9))
    total, exam = sum(v for _, v in scores), 58
    a = Art("oyo", "The Oyo State report sheet: six CA scores of ten add up to 51 out of 60, are halved to 25.5 out of 30, and the exam "
            "is added to make 83.5.", h=440, cycle=11)
    x, y, w = 24, 16, 424
    a.paper(x, y, w, 398, 12)
    a.text(x + 24, y + 37, "Mathematics, JSS 2A", "tb")
    a.text(x + w - 24, y + 37, "Oyo State sheet", "tm te")
    a.line((x + 24, y + 54), (x + w - 24, y + 54), c="ln sb", stroke_width=2)
    for i, (what, score) in enumerate(scores):
        ry, at = y + 82 + i * 29, .3 + i * .25
        a.text(x + 24, ry, what)
        a.rect(x + 128, ry - 12, 216, 13, 6.5, "f1")
        with a.live():
            a.rect(x + 128, ry - 12, 21.6 * score, 13, 6.5, "fh", f"grow {at:.2f} .7")
            a.count(x + w - 24, ry, score, "tb te", at)
    ry = y + 288
    a.line((x + 24, ry - 26), (x + w - 24, ry - 26), c="ln s3", stroke_width=1.5)
    for label, figure, of, at, dy, big in (("CA, six scores", total, "of 60", 2.2, 0, ""), ("Halved", total / 2, "of 30", 3.4, 30, ""),
                                           ("Exam", exam, "of 70", 4.4, 60, ""), ("Total", total / 2 + exam, "of 100", 5.4, 94, " t22 th")):
        a.text(x + 24, ry + dy, label, "tb" if big else "")
        a.text(x + w - 24, ry + dy, of, "tm te")
        with a.live():
            a.text(x + w - 78, ry + dy, f"{figure:g}", "tb te" + big, f"in {at} .4")
    a.line((x + 24, ry + 70), (x + w - 24, ry + 70), c="ln s3", stroke_width=1.5)
    a.write()


def offline():
    """A register taken with no network, and sent when it is back."""
    a = Art("offline", "A teacher takes the JSS 2B register while the network is down. It is saved on the phone and reaches the "
            "principal's screen when the connection returns.", h=440, cycle=11)
    x, y, w, h = 20, 14, 226, 404
    a.phone(x, y, w, h)
    a.text(x + 24, y + 54, "JSS 2B register", "tb")
    a.text(x + 24, y + 73, "Thu 15 Oct", "tm t14")
    signal(a, x + w - 38, y + 56, 1.2, 6)
    names = ("Amina Bello", "Chidi Okafor", "Dayo Ajayi", "Efe Oghene", "Funke Ade", "Gozie Nnaji")
    for i, name in enumerate(names):
        ry, at, here = y + 110 + i * 38, .5 + i * .55, i != 3
        a.line((x + 24, ry - 24), (x + w - 24, ry - 24), c="ln s3", stroke_width=1.2)
        a.text(x + 24, ry, name)
        with a.live():
            if here:
                a.tick(x + w - 42, ry - 4, 1, m=f"draw {at:.2f} .25")
            else:
                a.text(x + w - 24, ry, "Absent", "t14 tb te ts", f"in {at:.2f} .3")
    a.rect(x + 18, y + h - 62, w - 36, 42, 10, "f1")
    with a.live():
        a.text(x + w / 2, y + h - 36, "Saved on this phone", "tb tc th gone", "show 3.9 2.3")
        a.text(x + w / 2, y + h - 36, "Sent", "tb tc thi", "in 6.6 .4")
    x, y, w, h = 290, 150, 172, 164
    a.paper(x, y, w, h)
    a.text(x + 18, y + 32, "JSS 2B today", "tb")
    a.line((x + 18, y + 46), (x + w - 18, y + 46), c="ln s3", stroke_width=1.5)
    a.text(x + 18, y + 84, "Present")
    a.text(x + 18, y + 118, "Absent")
    with a.live():
        a.count(x + w - 18, y + 86, 24, "tb t22 te th", 7.3)
        a.text(x + w - 18, y + 120, 1, "tb t22 te", "in 7.5 .4")
        a.line((246, 232), (290, 232), c="ln s4 gone", m="show 1.2 4.9", stroke_width=5, stroke_dasharray="1 11")
        a.link([(246, 232), (290, 232)], 6.4, .5)
    a.text(x + 18, y + 144, "Principal's screen", "tm t13")
    a.write()


# -- the free tools, and the pages about Classnode -------------------------------------------------

def skipped(rows):
    """Positions with ties shared and the next one skipped (1st, 2nd, 2nd, 4th): how the free calculator starts."""
    names = ("1st", "2nd", "3rd", "4th", "5th", "6th")
    return [names[sum(1 for _, other in rows if other > total)] for _, total in rows]


def ranking():
    """A pasted score sheet, then the same class in order with its positions."""
    a = Art("ranking", "A pasted score sheet becomes a class list in order: Bolu and Emeka share 2nd, Adaeze is 4th, and Chika, whose exam is "
            "missing, is not ranked.", h=500, cycle=12, hero=True)
    a.mark()
    x, y, w = 14, 18, 250
    a.paper(x, y, w, 222, 5, dx=6, dy=8)
    a.path(f"M{x} {y + 34}h{w}M{x} {y + 72}h{w}M{x} {y + 110}h{w}M{x} {y + 148}h{w}M{x} {y + 186}h{w}M{x + 122} {y}v222M{x + 188} {y}v222", "ln s3",
           stroke_width=1.2)
    for cx, words in ((x + 16, "Name"), (x + 136, "CA"), (x + 202, "Exam")):
        a.text(cx, y + 23, words, "tb")
    sheet = [("Bolu", 26, 52), ("Chika", 24, "-"), ("Damilola", 29, 55), ("Emeka", 25, 53), ("Adaeze", 22, 49)]
    with a.live():
        for i, (name, ca, exam) in enumerate(sheet):
            at = round(.3 + i * .22, 2)
            ry = y + 59 + i * 38
            a.text(x + 16, ry, name, "", f"type {at} .1")
            a.text(x + 172, ry, ca, "te", f"type {at + .08:.2f} .1")
            a.text(x + 236, ry, exam, "te" + (" tb ts" if exam == "-" else ""), f"type {at + .16:.2f} .1")
    x, y, w = 132, 262, 332
    a.paper(x, y, w, 226, 14)
    a.text(x + 24, y + 36, "JSS 2A, Mathematics", "tb t18")
    a.line((x + 24, y + 50), (x + w - 24, y + 50), c="ln sb", stroke_width=2.5)
    marked = sorted(((n_, ca + ex) for n_, ca, ex in sheet if ex != "-"), key=lambda q: (-q[1], q[0]))
    places = skipped(marked)
    where = {name: i for i, (name, _, _) in enumerate(sheet)}
    with a.live():
        for i, ((name, total), place) in enumerate(zip(marked, places)):
            ry = y + 77 + i * 29
            # each row slides from where it stood on the sheet to where it stands in the class
            with a.g(m="in 2 .3"), a.g(m=f"move {2.6 + i * .12:.2f} .7", s=f"--y:{(where[name] - i) * 29}px"):
                a.text(x + 24, ry, name, "t17")
                a.text(x + 220, ry, total, "t17 tb te")
                a.text(x + w - 24, ry, place, "t17 te" + (" tb th" if place == "1st" else ""))
        a.text(x + 24, y + 206, "Chika", "tm t17", "in 3.9 .4")
        a.text(x + w - 24, y + 206, "Exam missing", "tm t17 te", "in 3.9 .4")
        a.link([(264, 129), (398, 129), (398, 262)], 1.4, .7)
    a.write()


def types():
    """One paper, shuffled into Type A and Type B, and the key to each."""
    a = Art("types", "One question paper becomes a Type A and a Type B, with the questions and options in a different order on each and an answer "
            "key for both.", h=500, cycle=12, hero=True, strict=True)
    a.mark()
    x, y, w = 120, 26, 240
    a.paper(x, y, w, 150, 8)
    a.text(x + 20, y + 34, "Mathematics, JSS 2", "tb t17")
    a.line((x + 20, y + 48), (x + w - 20, y + 48), c="ln s3", stroke_width=1.5)
    for i, q in enumerate(("1  Find 3/4 of 120", "2  Simplify 3x + 5x", "3  Find 15% of 80")):
        a.text(x + 20, y + 76 + i * 27, q)
    kinds = (("A", 12, ("Simplify 3x + 5x", "Find 3/4 of 120", "Find 15% of 80"), "C  A  D"), ("B", 246, ("Find 15% of 80", "Simplify 3x + 5x", "Find 3/4 of 120"), "B  D  A"))
    for k, (kind, x, questions, key) in enumerate(kinds):
        y, w = 236, 222
        a.paper(x, y, w, 242, 8)
        a.rect(x + w - 62, y + 16, 44, 40, 6, "f0 sb", stroke_width=2.5)
        a.text(x + w - 40, y + 44, kind, "tb t22 tc")
        a.text(x + 18, y + 42, f"Type {kind}", "tb t18")
        a.line((x + 18, y + 70), (x + w - 18, y + 70), c="ln s3", stroke_width=1.5)
        with a.live():
            for i, q in enumerate(questions):
                a.text(x + 18, y + 98 + i * 30, f"{i + 1}  {q}", "", f"in {1.8 + k * .5 + i * .22:.2f} .4")
        a.rect(x + 12, y + 178, w - 24, 48, 8, "f1")
        a.text(x + 26, y + 207, "Key", "tb")
        with a.live():
            a.text(x + w - 26, y + 208, key, "tb t18 te th", f"in {3.6 + k * .3:.1f} .4")
    with a.live():
        a.link([(200, 176), (200, 206), (122, 206), (122, 236)], 1, .6)
        a.link([(280, 176), (280, 206), (358, 206), (358, 236)], 1, .6)
    a.write()


def practice():
    """A UTME practice screen: the clock, a question, and why the answer is right."""
    a = Art("practice", "A practice test on a computer: an answer is chosen, marked right, and explained.", h=500, cycle=12, hero=True)
    a.mark()
    monitor(a, 18, 30, 440, 372)
    a.path("M26 102v-55a9 9 0 0 1 9-9h406a9 9 0 0 1 9 9v55z", "f1")
    for i, name in enumerate(("English", "Maths", "Physics", "Biology")):
        if i == 1:
            a.rect(130, 54, 84, 32, 8, "f0")
        a.text((86, 172, 256, 336)[i], 75, name, "tc" + (" tb th" if i == 1 else ""))
    a.text(432, 76, "1:42:08", "tb t17 te")
    a.text(50, 134, "Question 12 of 40", "tm")
    a.text(50, 166, "Solve for x: 3x - 7 = 14", "tb t22")
    for i, (letter, value) in enumerate(zip("ABCD", ("5", "7", "9", "21"))):
        bx, by = 50 + (i % 2) * 192, 186 + (i // 2) * 54
        a.rect(bx, by, 182, 44, 8, "f0 s3", stroke_width=1.8)
        if letter == "B":
            with a.live():
                a.rect(bx, by, 182, 44, 8, "f2 sh2", "in 1.4 .3", stroke_width=2.6)
                a.tick(bx + 150, by + 23, 1.1, m="draw 2.4 .3", w=3)
        a.text(bx + 16, by + 28, letter, "tm t17")
        a.text(bx + 44, by + 28, value, "tb t17")
    a.rect(50, 302, 376, 76, 8, "f1")
    with a.live():
        a.text(66, 330, "Why B is right", "tb thi", "in 3 .4")
        a.text(66, 356, "3x = 14 + 7 = 21, so x = 7", "", "in 3.4 .4")
    a.write()


def _tool(name, draw):
    a = Art(name, "", w=440, h=250, cycle=0, cls="art-crop")
    draw(a)
    a.write()


def mini_ranking():
    def draw(a):
        a.paper(50, 34, 340, 300, 14)
        a.text(76, 74, "JSS 2A, Mathematics", "tb t22")
        a.line((76, 94), (364, 94), c="ln sb", stroke_width=3)
        # As pasted, in the order of their names; then in the order of their totals. A row that moves passes over the rest.
        rows = (("Damilola", 84, "1st", 2), ("Bolu", 78, "2nd", 1), ("Emeka", 78, "2nd", 3), ("Adaeze", 71, "4th", 0))
        with a.live():
            for i, (name, total, place, pasted) in sorted(enumerate(rows), key=lambda row: row[0] != row[1][3]):
                ry, shift = 128 + i * 36, (pasted - i) * 36
                with a.g(m="move .7 .8" if shift else "", s=f"--y:{shift}px" if shift else ""):
                    if shift:
                        a.rect(68, ry - 24, 300, 34, 0, "f0")
                    a.text(76, ry, name, "t18")
                    a.text(276, ry, total, "tb t22 te")
                a.text(364, ry, place, "t18 te" + (" tb th" if not i else ""), f"in {1.6 + i * .14:.2f} .4")
    _tool("mini-ranking", draw)


def mini_types():
    def draw(a):
        for k, (kind, x, y) in enumerate((("A", 34, 34), ("B", 232, 66))):
            a.paper(x, y, 176, 260, 8)
            a.rect(x + 112, y + 18, 46, 46, 6, "f0 sb", stroke_width=3)
            a.text(x + 135, y + 50, kind, "tb t26 tc")
            a.text(x + 18, y + 48, "Type", "tb t22")
            # Type B's questions are Type A's, dealt into another order.
            for i in range(4):
                a.text(x + 18, y + 102 + i * 34, i + 1, "tb t18")
                was = (i + 2 * k) % 4
                a.rect(x + 42, y + 92 + i * 34, (112, 88, 104, 72)[was], 9, 4.5, "f3", f"move {.7 + i * .12:.2f} .8" if k else "",
                       f"--y:{(was - i) * 34}px" if k else "")
    _tool("mini-types", draw)


def mini_practice():
    def draw(a):
        monitor(a, 30, 30, 380, 300)
        a.path("M38 96v-49a9 9 0 0 1 9-9h346a9 9 0 0 1 9 9v49z", "f1")
        a.text(58, 74, "UTME practice", "tb t18")
        a.text(382, 76, "1:42:08", "tb t22 te th")
        a.text(58, 130, "Solve 3x - 7 = 14", "tb t26")
        for i, (letter, value) in enumerate(zip("AB", ("5", "7"))):
            bx = 58 + i * 166
            a.rect(bx, 146, 156, 46, 9, "f0 s3", stroke_width=2)
            if letter == "B":
                with a.live():
                    a.rect(bx, 146, 156, 46, 9, "f2 sh2", "in .9 .3", stroke_width=3)
                    a.tick(bx + 124, 170, 1.2, m="draw 1.5 .3", w=3.4)
            a.text(bx + 18, 177, letter, "tm t22")
            a.text(bx + 50, 177, value, "tb t22")
            a.rect(bx, 200, 156, 46, 9, "f0 s3", stroke_width=2)
            a.text(bx + 18, 231, "CD"[i], "tm t22")
            a.text(bx + 50, 231, (9, 21)[i], "tb t22")
    _tool("mini-practice", draw)


def separate():
    """Four schools, each behind its own wall, and a copy of all of them kept somewhere else every night."""
    a = Art("separate", "Your school's records are kept behind a wall of their own, apart from every other school's, and a copy is made every night.", h=500, cycle=11,
            hero=True)
    a.mark()
    x, y, w, h = 14, 34, 268, 432
    a.rect(x + 9, y + 11, w, h, 18, "sh")
    a.rect(x, y, w, h, 18, "fb")
    for i, name in enumerate(("Your school", "Another school", "Another school", "Another school")):
        by = y + 14 + i * 102
        a.rect(x + 14, by, w - 28, 92, 8, "f0")
        a.crest(x + 30, by + 18, 1.05, "f3" if i else "fb")
        a.text(x + 70, by + 38, name, "tm" if i else "tb t17")
        for k in range(3):
            a.rect(x + 30 + k * 72, by + 58, 64, 16, 4, "f2" if i else ("fh", "f5", "f4")[k])
        with a.live():
            a.path(f"M{x + w - 49} {by + 31}v-4a6 6 0 0 1 12 0v4", "ln sh2", stroke_width=2.6)
            a.rect(x + w - 53, by + 31, 20, 15, 3.5, "fh", f"pop {.4 + i * .3:.1f} .4")
    x, y, w = 326, 168, 138
    a.paper(x, y, w, 164, 14)
    a.text(x + 18, y + 34, "Every night", "tb")
    for i, day in enumerate(("Mon", "Tue", "Wed", "Thu")):
        a.text(x + 18, y + 66 + i * 26, day)
        with a.live():
            a.tick(x + w - 32, y + 62 + i * 26, .9, m=f"draw {2.9 + i * .4:.1f} .25")
    with a.live():
        a.link([(282, 250), (326, 250)], 2.2, .5)
    a.write()


def asked():
    """A question, and the answer given in plain words."""
    a = Art("asked", "A school asks whether teachers can enter scores on their phones, and the answer is yes.", h=460, cycle=10, hero=True)
    a.mark(top=90, foot=(240, 470))
    a.paper(14, 40, 330, 104, 18)
    a.path("M52 143h34l-30 28z", "f0")
    a.text(38, 82, "Can our teachers enter", "tb t22")
    a.text(38, 114, "scores on their phones?", "tb t22")
    with a.live():
        with a.g("gone", "show .8 1.6"):
            a.rect(300, 196, 92, 52, 18, "fb")
            for i in range(3):
                a.circle(326 + i * 20, 222, 5, "f0 wave", s=f"--i:{i * 3}")
        with a.g(m="in 2.4 .4"):
            a.rect(117, 199, 354, 142, 18, "sh")
            a.rect(110, 190, 354, 142, 18, "fb")
            a.path("M392 331h34l-4 28z", "fb")
            a.text(136, 232, "Yes, in the browser.", "tb t22 tw")
            a.text(136, 264, "If the network drops, the", "t18 tw")
            a.text(136, 288, "scores wait on the phone and", "t18 tw")
            a.text(136, 312, "send when it is back.", "t18 tw")
    a.write()


def tools():
    """The three free tools on the three points of the mark."""
    a = Art("tools", "The three free tools: a class in order with its positions, a paper in two types, and a practice test on a screen.", h=520,
            cycle=11, hero=True)
    a.mark()
    x, y, w = 12, 34, 226
    a.paper(x, y, w, 182, 12)
    a.text(x + 20, y + 32, "JSS 2A", "tb t17")
    a.line((x + 20, y + 46), (x + w - 20, y + 46), c="ln sb", stroke_width=2.5)
    rows = [("Damilola", 84), ("Bolu", 78), ("Emeka", 78), ("Adaeze", 71)]
    with a.live():
        for i, ((name, total), place) in enumerate(zip(rows, skipped(rows))):
            ry = y + 74 + i * 28
            with a.g(m=f"in {.3 + i * .25:.2f} .4"):
                a.text(x + 20, ry, name)
                a.text(x + 146, ry, total, "tb te")
                a.text(x + w - 20, ry, place, "te" + (" tb th" if not i else ""))
    for k, (kind, x, y) in enumerate((("A", 280, 26), ("B", 356, 62))):
        with a.live(), a.g(m=f"in {1.5 + k * .4:.1f} .45"):
            a.paper(x, y, 110, 148, 7)
            a.rect(x + 66, y + 14, 30, 30, 5, "f0 sb", stroke_width=2.4)
            a.text(x + 81, y + 36, kind, "tb t18 tc")
            for i in range(4):
                a.text(x + 14, y + 68 + i * 20, i + 1, "tb t13")
                a.rect(x + 28, y + 60 + i * 20, (64, 48, 58, 40)[(i + 2 * k) % 4], 7, 3.5, "f3")
    monitor(a, 94, 262, 304, 198)
    a.path("M102 308v-29a9 9 0 0 1 9-9h270a9 9 0 0 1 9 9v29z", "f1")
    a.text(116, 295, "UTME practice", "tb")
    a.text(376, 295, "1:42:08", "tb te th")
    a.text(116, 342, "Solve 3x - 7 = 14", "tb t18")
    for i, (letter, value) in enumerate(zip("ABCD", ("5", "7", "9", "21"))):
        bx, by = 116 + (i % 2) * 134, 356 + (i // 2) * 46
        a.rect(bx, by, 124, 38, 7, "f0 s3", stroke_width=1.6)
        if letter == "B":
            with a.live():
                a.rect(bx, by, 124, 38, 7, "f2 sh2", "in 3.4 .3", stroke_width=2.4)
        a.text(bx + 14, by + 24.5, letter, "tm")
        a.text(bx + 38, by + 24.5, value, "tb")
    with a.live():
        a.link([(238, 118), (280, 118)], 1.2, .4)
        a.link([(410, 210), (410, 330), (398, 330)], 2.4, .5, ends=(True, True), r=10)
    a.write()


def absent():
    """A page that is not here, on a register."""
    a = Art("absent", "A register of the site's pages: Home, Pricing and Blog are present, and this page is absent.", h=440, cycle=9, hero=True)
    a.mark(top=80, foot=(240, 450))
    x, y, w = 60, 24, 360
    a.paper(x, y, w, 370, 14)
    a.text(x + 26, y + 42, "Register", "tb t22")
    a.line((x + 26, y + 60), (x + w - 26, y + 60), c="ln sb", stroke_width=2.5)
    for i, name in enumerate(("Home", "Pricing", "Free tools", "Blog", "This page")):
        ry = y + 100 + i * 56
        a.text(x + 26, ry, name, "t18" + (" tb" if i == 4 else ""))
        with a.live():
            if i < 4:
                a.tick(x + w - 48, ry - 5, 1.2, m=f"draw {.4 + i * .4:.1f} .3", w=3)
            else:
                a.stamp(x + w - 104, ry - 22, "Absent", 2.4)
        if i < 4:
            a.line((x + 26, ry + 22), (x + w - 26, ry + 22), c="ln s3", stroke_width=1.4)
    a.write()


def notebook():
    """An exercise book, open, with notes being written in it."""
    a = Art("notebook", "An exercise book lies open. Notes for the term are being written in it: results, fees and registers.", h=400, cycle=12,
            hero=True)
    a.mark(top=70, foot=(240, 420))
    x, y, w, h = 28, 44, 424, 300
    a.rect(x + 10, y + 14, w, h, 12, "sh")
    a.rect(x, y, w, h, 12, "fb")
    for px in (x + 10, x + w / 2 + 1):
        a.rect(px, y + 8, w / 2 - 11, h - 16, 5, "f0")
    a.path("".join(f"M{x + 10} {y + 62 + i * 30}h{w / 2 - 11:.0f}M{x + w / 2 + 1:.0f} {y + 62 + i * 30}h{w / 2 - 11:.0f}" for i in range(8)), "ln s3",
           stroke_width=1.2, s="stroke-linecap:butt")
    a.path(f"M{x + 40} {y + 8}v{h - 16}M{x + w / 2 + 31:.0f} {y + 8}v{h - 16}", "ln ss", stroke_width=1.2, opacity=.55)
    # the fold
    a.path(f"M{x + w / 2 - 1:.0f} {y + 8}v{h - 16}", "ln s3", stroke_width=3)
    left, right = x + 52, x + w / 2 + 43
    a.text(left, y + 55, "Notes for", "tb t22")
    a.text(left, y + 85, "the term", "tb t22")
    with a.live():
        for i, (words, at) in enumerate((("Results", .5), ("Fees", 1.4), ("Registers", 2.3), ("Report cards", 3.2))):
            ry = y + 145 + i * 30
            a.text(left, ry, words, "t17", f"in {at} .4")
            a.tick(left + 116, ry - 5, 1, m=f"draw {at + .5:.1f} .3")
        # a page of writing, a line at a time
        from random import Random

        r = Random(4)
        for i, long in enumerate((140, 124, 134, 84, 0, 130, 116, 56)):
            if long:
                ry, cx, d = y + 57 + i * 30, 0, ""
                while cx < long:
                    d += f"M{right + cx:.0f} {ry}"
                    for _ in range(r.choice((3, 4, 5, 6))):
                        # a letter: low, tall or below the line, and on to the next
                        wide, high = r.choice((4, 5, 6)), r.choice((-7, -7, -9, -9, -20, 12))
                        d += f"q{wide / 2:g} {high} {wide} 0"
                        cx += wide
                    cx += 9
                a.path(d, "ln sb", f"draw {.6 + i * .7:.1f} .8 linear", stroke_width=1.8)
    a.write()


# -- the school office's pages, and the whole school's --------------------------------------------

NAIRA = "\u20a6"


def pill(a, x, y, words, m="", c="f2", ink="th", end=False):
    """A small label for where something has got to: `x` is its left edge, or its right with `end`."""
    w = measure(words, 13, True) + 20
    x = x - w if end else x
    with a.g(m=m):
        a.rect(x, y - 15, w, 22, 11, c)
        a.text(x + w / 2, y, words, f"t13 tb tc {ink}")
    return w


def child(a, x, y, s=1.0, back="f2", skin="f4"):
    """A passport photograph: a head and shoulders on a plain ground, 60 by 72."""
    with a.g(transform=f"translate({n(x)} {n(y)}) scale({n(s)})"):
        a.rect(0, 0, 60, 72, 6, back)
        a.circle(30, 29, 13, skin)
        a.path("M8 72c0-17 9-25 22-25s22 8 22 25z", "fb")
        a.path("M23 48l7 9 7-9", "ln s0", stroke_width=2.4)


def qr(a, x, y, size, seed=7):
    """A square code. It leads nowhere: its middle is drawn by chance."""
    from random import Random

    r, cells = Random(seed), 21
    m = size / cells
    eye = lambda cx, cy: (cx < 8 and (cy < 8 or cy > 12)) or (cx > 12 and cy < 8)  # noqa: E731
    d = "".join(f"M{n(x + cx * m)} {n(y + cy * m)}h{n(m)}v{n(m)}h{n(-m)}z"
                for cy in range(cells) for cx in range(cells) if not eye(cx, cy) and r.random() < .46)
    a.path(d, "fb")
    for ex, ey in ((0, 0), (14, 0), (0, 14)):
        a.rect(x + (ex + .5) * m, y + (ey + .5) * m, 6 * m, 6 * m, 0, "ln sb", stroke_width=m, s="stroke-linejoin:miter")
        a.rect(x + (ex + 2) * m, y + (ey + 2) * m, 3 * m, 3 * m, 0, "fb")


def accounts():
    """What was spent, by its receipts, and the term as the proprietor reads it."""
    spent = (("Salaries", 2_400_000), ("Diesel and power", 318_000), ("Repairs", 187_000), ("Teaching materials", 96_500))
    received, owed = 4_650_000, 1_140_000
    naira = lambda v: f"{NAIRA}{v:,}"  # noqa: E731
    a = Art("accounts", "Receipts for diesel, a water pump and chalk are recorded as expenses. The proprietor reads the term on one "
            "page: money received, money spent and what is still owed.", h=520, cycle=12, hero=True)
    a.mark()

    # 1. The receipts, one on top of another.
    for i, (rx, ry, turn, what, who, amount) in enumerate((
            (18, 24, -4, "Diesel", "Filling station", 64_000), (34, 106, 3, "Water pump", "Aqua Pumps", 187_000),
            (14, 186, -2, "Chalk, markers", "Bookshop", 18_500))):
        with a.g(transform=f"rotate({turn} {rx + 82} {ry + 40})"), a.g(m=f"land {.2 + i * .5:.1f} .5"):
            a.path(zigzag(rx + 5, ry + 7, 164, 76, 12), "sh")
            a.path(zigzag(rx, ry, 164, 76, 12), "f0")
            a.text(rx + 14, ry + 25, what, "tb")
            a.text(rx + 14, ry + 43, who, "tm t13")
            a.text(rx + 150, ry + 64, naira(amount), "tb te")

    # 2. The same money, sorted.
    x, y, w, h = 236, 30, 230, 222
    a.paper(x, y, w, h)
    a.text(x + 18, y + 31, "Spent this term", "tb")
    a.line((x + 18, y + 44), (x + w - 18, y + 44), c="ln s3", stroke_width=1.5)
    long = w - 36
    for i, (what, amount) in enumerate(spent):
        ry, at = y + 70 + i * 38, 1.9 + i * .3
        a.text(x + 18, ry, what, "t14")
        with a.live():
            a.text(x + w - 18, ry, naira(amount), "t14 tb te", f"in {at:.1f} .4")
        a.rect(x + 18, ry + 8, long, 7, 3.5, "f2")
        with a.live():
            a.rect(x + 18, ry + 8, max(7, long * amount / spent[0][1]), 7, 3.5, "fh", f"grow {at:.1f} .7")

    # 3. The term, on one page.
    x, y, w, h = 58, 300, 356, 200
    a.paper(x, y, w, h, 12, dx=8, dy=10)
    a.crest(x + 20, y + 16)
    a.text(x + 58, y + 30, "Crestfield College", "tb")
    a.text(x + 58, y + 48, "Money, first term", "tm t14")
    a.line((x + 20, y + 60), (x + w - 20, y + 60), c="ln sb", stroke_width=2)
    out = sum(v for _, v in spent)
    for i, (what, amount) in enumerate((("Received", received), ("Spent", out), ("Still owed", owed))):
        ry = y + 87 + i * 27
        a.text(x + 20, ry, what)
        with a.live():
            a.text(x + w - 20, ry, naira(amount), "tb te", f"in {4.9 + i * .5:.1f} .4")
    a.rect(x + 12, y + 152, w - 24, 36, 8, "f1")
    a.text(x + 22, y + 175.5, "Received less spent", "tb")
    with a.live():
        a.text(x + w - 22, y + 176, naira(received - out), "tb t18 te th", "in 6.8 .4")
        a.link([(204, 141), (236, 141)], 1.3, .4)
        a.link([(440, 252), (440, 370), (414, 370)], 4.1, .6)
    a.write()


def admission():
    """A form on a parent's phone, the office's list, and the offer."""
    a = Art("admission", "A parent fills in the admission form on a phone. The child appears in the school's list of applicants, is offered "
            "a place, and the offer letter is stamped accepted.", h=520, cycle=12, hero=True)
    a.mark()
    x, y, w, h = 16, 14, 186, 272
    a.phone(x, y, w, h)
    a.text(x + 20, y + 49, "Apply for a place", "tb t17")
    for i, (label, typed, at) in enumerate((("First name", "Zainab", .5), ("Surname", "Balogun", 1), ("Class applying for", "JSS 1", 1.5))):
        fy = y + 74 + i * 50
        a.text(x + 20, fy, label, "tm t13")
        a.rect(x + 20, fy + 6, w - 40, 29, 8, "f1 s4", stroke_width=1.5)
        with a.live():
            a.text(x + 31, fy + 26, typed, "tb", f"type {at} .2")
    with a.g(m="press 2.2 .5"):
        a.rect(x + 20, y + 220, w - 40, 34, 10, "fb")
        a.text(x + w / 2, y + 242, "Send the form", "tb tw tc")

    x, y, w, h = 236, 32, 230, 186
    a.paper(x, y, w, h)
    a.text(x + 18, y + 31, "Applicants", "tb")
    a.text(x + w - 18, y + 31, "JSS 1", "tm t14 te")
    a.line((x + 18, y + 44), (x + w - 18, y + 44), c="ln s3", stroke_width=1.5)
    for i, (name, where) in enumerate((("Zainab Balogun", ""), ("Kabiru Lawal", "Test scored"), ("Uzoma Igwe", "Invited"), ("Yemisi Falola", "New"))):
        ry = y + 72 + i * 32
        if where:
            a.text(x + 18, ry, name, "t14")
            pill(a, x + w - 16, ry, where, c="f1", ink="", end=True)
            continue
        with a.live(), a.g(m="in 3.2 .4"):
            a.rect(x + 10, ry - 21, w - 20, 31, 8, "f1")
            a.text(x + 18, ry, name, "t14 tb")
        with a.live():
            with a.g("gone", m="show 3.4 1.4"):
                pill(a, x + w - 16, ry, "New", c="f0", ink="", end=True)
            pill(a, x + w - 16, ry, "Offered", "pop 4.8 .4", "fb", "tw", True)

    x, y, w, h = 74, 298, 330, 208
    a.paper(x, y, w, h, 12, dx=8, dy=10)
    a.crest(x + 22, y + 15)
    a.text(x + 60, y + 29, "Crestfield College", "tb")
    a.text(x + 60, y + 47, "Offer of admission", "tm t14")
    a.line((x + 22, y + 59), (x + w - 22, y + 59), c="ln sb", stroke_width=2)
    with a.live():
        a.text(x + 22, y + 86, "Zainab Balogun", "tb t18", "in 6.4 .4")
        a.text(x + 22, y + 107, "JSS 1, 2027/2028 session", "", "in 6.7 .4")
    for i, long in enumerate((286, 270, 172)):
        a.rect(x + 22, y + 121 + i * 14, long, 6, 3, "f2")
    a.line((x + 22, y + 184), (x + 142, y + 184), c="ln s3", stroke_width=1.5)
    a.text(x + 22, y + 199, "Principal", "tm t13")
    with a.live():
        a.path(f"M{x + 30} {y + 180}c6-15 12-24 16-21 5 3-8 23-2 23 6 0 9-17 14-16 5 1-4 14 1 14 5 1 7-10 12-9 4 1-3 8 2 8 6 0 14-6 30-9",
               "ln sh2", "draw 7.1 1 linear", stroke_width=2.2)
        a.stamp(x + w - 112, y + 160, "Accepted", 8.3)
        a.link([(202, 104), (236, 104)], 2.7, .4)
        a.link([(438, 218), (438, 352), (404, 352)], 5.4, .6)
    a.write()


def timetable():
    """A week that fills itself, and a lesson moved off a clash."""
    days, periods = ("Mon", "Tue", "Wed", "Thu", "Fri"), 5
    week = (("Maths", "English", "Yoruba", "Maths", "Civic"), ("English", "Maths", "Science", "English", "Science"),
            ("Science", "Civic", "", "Yoruba", "English"), ("ICT", "Social", "English", "Science", "Maths"),
            ("ICT", "Science", "Maths", "Social", ""))
    a = Art("timetable", "A class's week fills with lessons. Mathematics on Wednesday clashes with the teacher's other class, so it moves to a "
            "free period, and the teacher sees the day on a phone.", h=520, cycle=12, hero=True)
    a.mark()
    x, y, w, h = 14, 18, 452, 282
    a.paper(x, y, w, h, 12, dx=8, dy=10)
    a.crest(x + 18, y + 14, .85)
    a.text(x + 52, y + 33, "JSS 2A, first term", "tb")
    left, top, cw, ch = x + 40, y + 74, 79, 40
    for d, day in enumerate(days):
        a.text(left + d * cw + cw / 2, top - 9, day, "tm t13 tc")
    for k in range(periods):
        a.text(x + 24, top + k * ch + 24, k + 1, "tm t13 tc")
        for d in range(5):
            a.rect(left + d * cw + 2, top + k * ch + 2, cw - 4, ch - 4, 7, "f1")
    # The lessons the vice principal placed are the darker ones; the rest are filled in.
    with a.live():
        for k, row in enumerate(week):
            for d, subject in enumerate(row):
                if not subject or (d, k) == (2, 4):
                    continue
                fixed = subject == "ICT"
                at = .2 + k * .12 if fixed else 1 + (k * 5 + d) * .06
                with a.g(m=f"pop {at:.2f} .35"):
                    a.rect(left + d * cw + 2, top + k * ch + 2, cw - 4, ch - 4, 7, "f4" if fixed else "f3")
                    a.text(left + d * cw + cw / 2, top + k * ch + 25, subject, "t14 tb tc")
        cx, cy = left + 2 * cw + 2, top + 4 * ch + 2
        with a.g(m="move 4.6 .7", s=f"--y:{-2 * ch}px"), a.g(m="pop 2.8 .4"):
            a.rect(cx, cy, cw - 4, ch - 4, 7, "fb")
            a.text(cx + cw / 2 - 2, cy + 23, "Maths", "t14 tb tc tw")
            a.rect(cx - 3, cy - 3, cw + 2, ch + 2, 9, "ln ss gone", "show 3.2 1.3", stroke_width=3)

    # The teacher's own day.
    x, y, w, h = 26, 314, 194, 194
    a.phone(x, y, w, h)
    a.text(x + 20, y + 47, "My timetable", "tb")
    a.text(x + 20, y + 64, "Today, Wednesday", "tm t13")
    for i, (when, where) in enumerate((("8:40", "JSS 2B"), ("9:20", "JSS 3A"), ("11:00", "JSS 2A"), ("13:00", "JSS 1B"))):
        ry = y + 91 + i * 27
        if i == 2:
            with a.live():
                a.rect(x + 13, ry - 19, w - 26, 28, 7, "f2", "in 6.4 .4")
                a.text(x + 20, ry, when, "tb th", "in 6.5 .4")
                a.text(x + w - 20, ry, where, "tb te th", "in 6.6 .4")
        else:
            a.text(x + 20, ry, when)
            a.text(x + w - 20, ry, where, "tb te")
    # Why it moved.
    x, y, w, h = 250, 340, 214, 138
    a.paper(x, y, w, h)
    a.text(x + 18, y + 31, "Wednesday, period 3", "tb")
    a.line((x + 18, y + 44), (x + w - 18, y + 44), c="ln s3", stroke_width=1.5)
    a.text(x + 18, y + 70, "Mrs Alabi is with")
    a.text(x + 18, y + 91, "JSS 3A in this period.")
    with a.live():
        a.tick(x + 19, y + 113, .95, m="draw 5.4 .3")
        a.text(x + 41, y + 118, "Moved to period 5", "tb thi", "in 5.5 .4")
        a.link([(302, 300), (302, 340)], 3.4, .4)
        a.link([(250, 424), (220, 424)], 5.9, .4)
    a.write()


def attendance():
    """The register on a phone, the term it adds up to, and the line on the report card."""
    names = ("Amina Bello", "Chidi Okafor", "Tunde Adebayo", "Efe Oghene", "Funke Ade")
    here, days = 58, 60
    a = Art("attendance", "A teacher taps the one child who is not in class and saves the register. The days add up over the term, and the report "
            "card says 58 of 60 days.", h=520, cycle=12, hero=True)
    a.mark()
    x, y, w, h = 16, 14, 190, 306
    a.phone(x, y, w, h)
    a.text(x + 20, y + 50, "JSS 2B register", "tb")
    a.text(x + 20, y + 68, "Tap who is not here", "tm t13")
    for i, name in enumerate(names):
        ry = y + 80 + i * 33
        a.rect(x + 18, ry, w - 36, 28, 7, "f0 s3", stroke_width=1.5)
        if name.startswith("Tunde"):
            with a.live():
                a.rect(x + 18, ry, w - 36, 28, 7, "f0 ss", "in 1 .25", stroke_width=2.2)
                a.text(x + 28, ry + 19, name, "t14 gone", "out 1 .2")
                a.text(x + 28, ry + 19, name, "t14 tb ts", "in 1 .2")
        else:
            a.text(x + 28, ry + 19, name, "t14")
    with a.g(m="press 1.8 .5"):
        a.rect(x + 18, y + h - 55, w - 36, 36, 10, "fb")
        a.text(x + w / 2, y + h - 32, "Save the register", "tb tw tc")

    # Twelve weeks of it: a dot for a day, a ring for a day missed.
    x, y, w, h = 240, 34, 226, 196
    a.paper(x, y, w, h)
    a.text(x + 18, y + 31, "Tunde Adebayo", "tb")
    a.text(x + w - 18, y + 31, "12 weeks", "tm t14 te")
    a.line((x + 18, y + 44), (x + w - 18, y + 44), c="ln s3", stroke_width=1.5)
    missed = {(4, 7), (2, 11)}
    with a.live():
        for week in range(12):
            with a.g(m=f"in {2.8 + week * .13:.2f} .3"):
                for day in range(5):
                    cx, cy = x + 24 + week * 16.2, y + 66 + day * 24
                    if (day, week) in missed:
                        a.circle(cx, cy, 5, "ln ss", stroke_width=2.4)
                    else:
                        a.circle(cx, cy, 5.6, "fh")

    x, y, w, h = 72, 344, 336, 154
    a.paper(x, y, w, h, 12, dx=8, dy=10)
    a.crest(x + 20, y + 16)
    a.text(x + 58, y + 30, "First term report", "tb")
    a.text(x + 58, y + 48, "Tunde Adebayo, JSS 2B", "tm t14")
    a.line((x + 20, y + 60), (x + w - 20, y + 60), c="ln sb", stroke_width=2)
    a.text(x + 20, y + 89, "Attendance")
    a.rect(x + 20, y + 106, w - 40, 12, 6, "f2")
    with a.live():
        a.text(x + w - 20, y + 89, f"Present {here} of {days} days", "tb te", "in 6 .4")
        a.rect(x + 20, y + 106, (w - 40) * here / days, 12, 6, "fh", "grow 6.2 .9")
        a.count(x + w - 20, y + 141, f"{here / days * 100:.1f}", "tb th te", 6.6, unit="%")
        a.link([(206, 130), (240, 130)], 2.3, .4)
        a.link([(438, 230), (438, 398), (408, 398)], 4.9, .7)
    a.write()


def id_card():
    """A card on its lanyard, and a phone that checks it."""
    a = Art("id-card", "A student ID card with a photo, a name and a class hangs on a lanyard. A phone reads the code on its back and says "
            "the card is valid.", h=520, cycle=11, hero=True)
    a.mark()
    # The lanyard, and the card's front on it.
    a.path("M96 -8L172 52M252 -8L176 52", "ln sb", stroke_width=9, s="stroke-linecap:butt")
    a.rect(163, 44, 22, 26, 5, "f5")
    x, y, w, h = 24, 66, 300, 192
    with a.g("sway", s="transform-box:view-box;transform-origin:174px 52px"):
        a.paper(x, y, w, h, 14, dx=8, dy=10)
        a.rect(x + w / 2 - 22, y + 10, 44, 9, 4.5, "f2")
        a.crest(x + 20, y + 26, .9)
        a.text(x + 54, y + 45, "Crestfield College", "tb t17")
        a.rect(x, y + 64, w, 7, 0, "fb")
        with a.live(), a.g(m="pop .3 .5"):
            child(a, x + 20, y + 86, 1.22)
        a.text(x + 110, y + 98, "Student ID card", "tm t13")
        with a.live():
            a.text(x + 110, y + 122, "Adaeze Obi", "tb t22", "in .8 .4")
        for i, (label, value) in enumerate((("Class", "JSS 2A"), ("Number", "CFC/033"))):
            a.text(x + 110, y + 147 + i * 22, label, "tm t14")
            with a.live():
                a.text(x + 172, y + 147 + i * 22, value, "tb t14", f"in {1.1 + i * .2:.1f} .4")

    # Its back.
    x, y, w, h = 36, 312, 216, 150
    a.paper(x, y, w, h, 12)
    a.rect(x, y + 14, w, 5, 0, "fb")
    qr(a, x + 18, y + 36, 88)
    a.text(x + 120, y + 52, "Scan to", "t14")
    a.text(x + 120, y + 70, "check this", "t14")
    a.text(x + 120, y + 88, "card", "t14")
    a.rect(x + 120, y + 104, 72, 6, 3, "f2")
    a.rect(x + 120, y + 118, 56, 6, 3, "f2")
    with a.live():
        with a.g(m="move 2.4 1.4 ease-in-out", s="--y:-90px"):
            a.rect(x + 11, y + 124, 102, 4, 2, "fh gone", "show 2.4 1.4")

    # The phone at the gate.
    x, y, w, h = 288, 218, 176, 282
    a.phone(x, y, w, h)
    mid = x + w / 2
    a.text(mid, y + 52, "Crestfield College", "t14 tb tc")
    a.rect(x + 18, y + 66, w - 36, 194, 12, "f1")
    with a.live():
        a.circle(mid, y + 98, 20, "f-ok", "pop 4.7 .5")
        a.path(f"M{mid - 8.5} {y + 99}l6 6.5 11-13", "ln s0", "draw 4.9 .3", stroke_width=3.6)
        a.text(mid, y + 140, "Valid", "tb t22 tc", "in 5 .4")
        with a.g(m="in 5.4 .4"):
            child(a, mid - 24, y + 152, .8, back="f3")
        a.text(mid, y + 232, "Adaeze Obi", "tb tc", "in 5.7 .4")
        a.text(mid, y + 250, "JSS 2A", "tm t14 tc", "in 5.8 .4")
        a.link([(252, 392), (288, 392)], 4, .4)
    a.write()


def app():
    """One app, on three people's phones."""
    a = Art("app", "A school's own app, with its crest, on three phones: a teacher takes the register, a bursar records a payment, and a parent "
            "opens a report card.", h=520, cycle=12, hero=True)
    a.mark(top=110, foot=(240, 470))
    phones = ((14, 18), (318, 18), (166, 254))
    w, h = 148, 236
    for x, y in phones:
        a.phone(x, y, w, h)

    # The teacher.
    x, y = phones[0]
    a.text(x + 18, y + 50, "Mrs Alabi", "tb")
    a.text(x + 18, y + 67, "Class teacher", "tm t13")
    for i, (words, at) in enumerate((("Register", .6), ("Scores", 1.2), ("Remarks", 1.8))):
        ry = y + 82 + i * 45
        a.rect(x + 16, ry, w - 32, 38, 9, "f1")
        a.text(x + 28, ry + 24, words, "t14 tb")
        with a.live():
            a.tick(x + w - 42, ry + 20, 1, m=f"draw {at} .3")

    # The parent.
    x, y = phones[1]
    a.text(x + 18, y + 50, "Mrs Obi", "tb")
    a.text(x + 18, y + 67, "Adaeze's mother", "tm t13")
    a.rect(x + 16, y + 82, w - 32, 128, 9, "f1")
    a.crest(x + 28, y + 94, .7)
    a.text(x + 54, y + 109, "JSS 2A", "t14 tb")
    with a.live():
        for i, (subject, mark) in enumerate((("Maths", 79), ("English", 74), ("Science", 81), ("Civic", 76))):
            with a.g(m=f"in {5.2 + i * .25:.2f} .35"):
                a.text(x + 28, y + 135 + i * 21, subject, "t14")
                a.text(x + w - 28, y + 135 + i * 21, mark, "t14 tb te")

    # The bursar.
    x, y = phones[2]
    a.text(x + 18, y + 50, "Mr Olatunji", "tb")
    a.text(x + 18, y + 67, "Bursar", "tm t13")
    a.rect(x + 16, y + 82, w - 32, 76, 9, "f1")
    a.text(x + 28, y + 104, "Paid today", "tm t13")
    with a.live():
        a.text(x + 28, y + 128, f"{NAIRA}85,000", "tb t18", "in 3.4 .4")
        a.text(x + 28, y + 147, "Tobi Okeke", "t13", "in 3.6 .4")
    with a.g(m="press 4 .5"):
        a.rect(x + 16, y + 168, w - 32, 38, 10, "fb")
        a.text(x + w / 2, y + 192, "Print receipt", "t14 tb tw tc")

    # The one app, between them.
    x, y = 197, 74
    a.rect(x + 6, y + 8, 86, 86, 21, "sh")
    a.rect(x, y, 86, 86, 21, "fb")
    a.crest(x + 21, y + 18, 1.7, "f0", "fb")
    a.text(x + 43, y + 110, "Crestfield", "tb tc")
    with a.live():
        a.link([(162, 116), (197, 116)], 2.2, .4)
        a.link([(240, 200), (240, 254)], 2.6, .4)
        a.link([(283, 116), (318, 116)], 4.6, .4)
    a.write()


def primary():
    """A primary class teacher fills in every subject, and the card is made."""
    marks = (("English", 71), ("Mathematics", 84), ("Verbal reasoning", 68), ("Quantitative", 77), ("Basic science", 80))
    average = round(sum(m for _, m in marks) / len(marks), 1)
    a = Art("primary", "A Primary 3 class teacher enters every subject for her own class, rates conduct, and the child's report card is made with "
            "the average and a remark.", h=520, cycle=12, hero=True)
    a.mark()
    x, y, w, h = 16, 14, 200, 262
    a.phone(x, y, w, h)
    a.text(x + 20, y + 50, "Olamide, Primary 3", "tb")
    a.text(x + 20, y + 68, "Mrs Bello, class teacher", "tm t13")
    for i, (subject, mark) in enumerate(marks):
        ry = y + 82 + i * 33
        a.text(x + 20, ry + 19, subject, "t14")
        a.rect(x + w - 62, ry, 42, 28, 7, "f1")
        with a.live():
            a.rect(x + w - 62, ry, 42, 28, 7, "ln sh2 gone", f"show {.3 + i * .42:.2f} .5", stroke_width=2.4)
            a.text(x + w - 41, ry + 19, mark, "tb tc", f"type {.6 + i * .42:.2f} .2")

    x, y, w, h = 250, 34, 214, 164
    a.paper(x, y, w, h)
    a.text(x + 18, y + 31, "Conduct and skills", "tb")
    a.line((x + 18, y + 44), (x + w - 18, y + 44), c="ln s3", stroke_width=1.5)
    for i, (what, of) in enumerate((("Punctuality", 4), ("Neatness", 5), ("Handwriting", 4), ("Sharing", 5))):
        ry = y + 70 + i * 25
        a.text(x + 18, ry, what, "t14")
        for k in range(5):
            cx = x + w - 90 + k * 17
            a.circle(cx, ry - 5, 5.6, "f2")
            if k < of:
                with a.live():
                    a.circle(cx, ry - 5, 5.6, "fh", f"pop {3.6 + i * .25 + k * .07:.2f} .3")

    x, y, w, h = 86, 268, 322, 240
    a.paper(x, y, w, h, 12, dx=8, dy=10)
    a.crest(x + 20, y + 16)
    a.text(x + 58, y + 30, "Crestfield College", "tb")
    a.text(x + 58, y + 48, "Olamide Adewale, Primary 3", "tm t14")
    a.line((x + 20, y + 60), (x + w - 20, y + 60), c="ln sb", stroke_width=2)
    for i, (subject, mark) in enumerate(marks):
        ry = y + 83 + i * 21
        a.text(x + 20, ry, subject)
        with a.live():
            a.text(x + w - 76, ry, mark, "tb te", f"in {5.6 + i * .2:.1f} .3")
            a.text(x + w - 20, ry, grade(mark), "te", f"in {5.7 + i * .2:.1f} .3")
    a.line((x + 20, y + 179), (x + w - 20, y + 179), c="ln s3", stroke_width=1.5)
    a.text(x + 20, y + 201, "Average", "tb")
    with a.live():
        a.count(x + 84, y + 201, average, "tb th", 6.8)
        a.text(x + 20, y + 224, "Reads well and helps her classmates.", "thi", "in 7.4 .5")
        a.link([(216, 116), (250, 116)], 3, .4)
        a.link([(438, 198), (438, 326), (408, 326)], 4.9, .6)
    a.write()


#: `settings.PRICE_PER_PUPIL_NAIRA` and `settings.PRICE_PER_STUDENT_NAIRA`, which this script does not read:
#: `website/tests/test_look.py` holds them together.
OUR_PRICES = (400, 1_500)


def compare():
    """Six products' published prices on one line, and Classnode's: the table under it has the figures."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from website.landing_school import SURVEY

    ours = tuple((v, True) for v in OUR_PRICES)
    rows = [("Classnode", ours)] + [(p.name, p.plans) for p in SURVEY if p.plans]
    # Most schools that ask for CBT will pay the first filled dot, so that is the order. Ours stands by its
    # secondary price, the higher one: the lower is for nursery and primary, not a smaller plan.
    rows.sort(key=lambda row: OUR_PRICES[-1] if row[1] is ours else next(v for v, tests in row[1] if tests))
    a = Art("compare", "Published prices for each student, each term, on a line from nothing to 3,500 naira, for Classnode and six other "
            "products. A filled dot is a plan that lists computer based tests, and a ring is a plan that does not. Classnode has "
            "one price for nursery and primary and one for secondary.", h=520, cycle=14, hero=True)
    a.mark()
    x, y, w, h = 14, 18, 452, 486
    a.paper(x, y, w, h, 14, dx=8, dy=10)
    a.text(x + 26, y + 40, "What school software costs", "tb t22")
    a.text(x + 26, y + 64, "For each student, each term. December 2026", "tm")
    left, right, top, pitch, most = x + 150, x + w - 30, y + 114, 43, 3_500
    at = lambda v: left + (right - left) * v / most  # noqa: E731
    foot = top + pitch * len(rows) - 14
    for v in (0, 1_000, 2_000, 3_000):
        a.line((at(v), top - 14), (at(v), foot), c="ln s3", stroke_width=1.2)
        a.text(at(v), foot + 20, f"{NAIRA}{v:,}", "tm t13 tc")
    for i, (name, plans) in enumerate(rows):
        ry, us, start = top + 8 + i * pitch, name == "Classnode", .5 + i * .3
        if us:
            a.rect(x + 14, ry - 19, w - 28, 38, 9, "f1")
        a.text(x + 26, ry + 5, name, "tb th" if us else "")
        if us:
            a.text(at(plans[0][0]) - 13, ry + 4.5, "primary", "tm t13 te")
            a.text(at(plans[-1][0]) + 13, ry + 4.5, "secondary", "tm t13")
        with a.live():
            if len(plans) > 1:
                a.line((at(plans[0][0]), ry), (at(plans[-1][0]), ry), c="ln s4", m=f"draw {start:.1f} .6", stroke_width=3)
            for k, (value, tests) in enumerate(plans):
                look = ("fb" if us else "fh") if tests else "f0 sh2"
                a.circle(at(value), ry, 7 if tests else 6, look, f"pop {start + .15 + k * .15:.2f} .4", stroke_width=0 if tests else 2.6)
    ky = y + h - 26
    a.circle(x + 33, ky - 5, 6, "fh")
    a.text(x + 48, ky, "Plan with CBT", "t14")
    a.circle(x + 171, ky - 5, 5.5, "f0 sh2", stroke_width=2.6)
    a.text(x + 186, ky, "Plan without it", "t14")
    a.write()


def sections():
    """A pupil goes up through the school, and one record goes with them."""
    steps = (("Nursery", "Creche to Nursery 2", "Nursery 1"), ("Primary", "Primary 1 to 6", "Primary 3"),
             ("Junior", "JSS 1 to 3", "JSS 1"), ("Senior", "SS 1 to 3", "SS 3"))
    a = Art("sections", "Four steps go up from nursery to primary, junior secondary and senior secondary, and one pupil's record climbs them.",
            h=440, cycle=11)
    wide, base = 112, 420
    tops = [330, 262, 194, 126]
    for i, ((name, classes, _), top) in enumerate(zip(steps, tops)):
        x = 14 + i * (wide + 1)
        a.rect(x + 7, top + 9, wide, base - top, 10, "sh")
    for i, ((name, classes, _), top) in enumerate(zip(steps, tops)):
        x = 14 + i * (wide + 1)
        a.path(f"M{x} {base}V{top + 10}a10 10 0 0 1 10-10h{wide - 20}a10 10 0 0 1 10 10V{base}z", ("f0", "f2", "f3", "f4")[i])
        a.text(x + 13, top + 30, name, "tb t17")
        a.text(x + 13, top + 49, classes if i else "To Nursery 2", "t13" + (" tm" if i < 2 else ""))
        # its windows
        for k in range(max(0, (base - top - 74) // 40)):
            for q in range(2):
                a.rect(x + 15 + q * 46, top + 68 + k * 40, 32, 22, 4, ("f1", "f0", "f0", "f0")[i])
    # the record that climbs
    with a.live():
        for i, ((_, _, where), top) in enumerate(zip(steps, tops)):
            x, y = 14 + i * (wide + 1) + 6, top - 86
            last = i == 3
            with a.g("" if last else "gone", m="in 6.4 .5" if last else f"show {.3 + i * 2.05:.2f} 1.95"):
                a.paper(x, y, 100, 74, 9, dx=5, dy=6)
                a.crest(x + 11, y + 11, .62)
                a.text(x + 34, y + 25, "Zainab", "tb t14")
                a.line((x + 11, y + 36), (x + 89, y + 36), c="ln s3", stroke_width=1.3)
                a.text(x + 11, y + 58, where, "tb th")
    a.write()


def expense():
    """An expense with its receipt, waiting for a second person."""
    a = Art("expense", "A receipt for a water pump is photographed on a phone. The expense is recorded with its category, waits, and is approved by a "
            "second person.", h=430, cycle=11)
    x, y, w, h = 14, 18, 190, 330
    a.phone(x, y, w, h)
    a.text(x + w / 2, y + 48, "Photo of the receipt", "t14 tb tc")
    a.rect(x + 16, y + 62, w - 32, 210, 10, "f3")
    with a.g(transform=f"rotate(-4 {x + 95} {y + 166})"):
        a.path(zigzag(x + 43, y + 82, 104, 160, 10), "f0")
        a.text(x + 95, y + 106, "Aqua Pumps", "t13 tb tc")
        for i, long in enumerate((76, 62, 70)):
            a.rect(x + 57, y + 120 + i * 15, long, 5, 2.5, "f2")
        a.line((x + 57, y + 172), (x + 133, y + 172), c="ln s3", stroke_width=1.4)
        a.text(x + 133, y + 196, f"{NAIRA}187,000", "tb te")
        a.text(x + 57, y + 222, "Paid", "tm t13")
    for cx, cy, dx, dy in ((x + 26, y + 72, 1, 1), (x + w - 26, y + 72, -1, 1), (x + 26, y + 262, 1, -1), (x + w - 26, y + 262, -1, -1)):
        a.path(f"M{cx + 18 * dx} {cy}H{cx}V{cy + 18 * dy}", "ln s0", stroke_width=3.4)
    with a.live():
        a.rect(x + 16, y + 62, w - 32, 210, 10, "f0 gone", "show .5 .35")
    with a.g(m="press .3 .5"):
        a.circle(x + w / 2, y + h - 30, 17, "f0 sb", stroke_width=4)
        a.circle(x + w / 2, y + h - 30, 10, "fb")

    x, y, w, h = 236, 54, 228, 306
    a.paper(x, y, w, h, 12, dx=8, dy=10)
    a.text(x + 20, y + 34, "New expense", "tb t18")
    a.line((x + 20, y + 50), (x + w - 20, y + 50), c="ln sb", stroke_width=2)
    for i, (label, value) in enumerate((("What for", "Borehole pump"), ("Category", "Repairs"), ("Paid to", "Aqua Pumps"), ("How", "Transfer"),
                                        ("Amount", f"{NAIRA}187,000"))):
        ry = y + 78 + i * 29
        a.text(x + 20, ry, label, "tm t14")
        with a.live():
            a.text(x + w - 20, ry, value, "te" + (" tb" if i == 4 else ""), f"in {1.6 + i * .3:.1f} .35")
    a.line((x + 20, y + 214), (x + w - 20, y + 214), c="ln s3", stroke_width=1.4)
    a.text(x + 20, y + 238, "Recorded by Mr Olatunji", "tm t13")
    with a.live():
        with a.g("gone", m="show 3.6 2.2"):
            a.circle(x + 28, y + 269, 7, "ln sb", stroke_width=2.4)
            a.path(f"M{x + 28} {y + 265}v4h3", "ln sb", stroke_width=2)
            a.text(x + 44, y + 274, "Waiting for approval", "tb th")
        a.link([(204, 190), (236, 190)], 1.1, .4)
        a.stamp(x + 20, y + 252, "Approved", 6, -4)
        a.text(x + 128, y + 273, "Dr Adeyemi", "tb t14", "in 6.5 .4")
    a.write()


def clash():
    """One teacher, two lessons, one period: refused, and moved."""
    a = Art("clash", "A Mathematics lesson for JSS 2A is dropped on a period when its teacher is already with JSS 3A. It is refused, with the "
            "reason, and goes to a free period instead.", h=430, cycle=10)
    x, y, w = 22, 18, 436
    a.paper(x, y, w, 300, 14, dx=8, dy=10)
    a.text(x + 24, y + 36, "Mrs Alabi, Wednesday", "tb t18")
    a.text(x + w - 24, y + 36, "Mathematics", "tm te")
    a.line((x + 24, y + 54), (x + w - 24, y + 54), c="ln sb", stroke_width=2)
    slots = (("8:40", "JSS 2B"), ("9:20", "JSS 3A"), ("10:20", "JSS 1B"), ("11:00", ""), ("11:40", "JSS 1A"))
    top, pitch = y + 68, 45
    for i, (when, where) in enumerate(slots):
        ry = top + i * pitch
        a.text(x + 24, ry + 24, when, "tm")
        a.rect(x + 84, ry, w - 108, 37, 9, "f1")
        if where:
            a.rect(x + 84, ry, 150, 37, 9, "f3")
            a.text(x + 102, ry + 24, where, "tb")
    with a.live():
        # it tries the taken period, then the free one
        busy, free = top + pitch, top + 3 * pitch
        a.rect(x + 80, busy - 4, w - 100, 45, 11, "ln ss gone", "show 1.6 2.2", stroke_width=3)
        with a.g(m="move 4 .7", s=f"--x:0px;--y:{busy - free}px"), a.g(m="pop .8 .45"):
            a.rect(x + 246, free, 150, 37, 9, "fb")
            a.text(x + 264, free + 24, "JSS 2A", "tb tw")
        with a.g("gone", m="show 1.7 2.1"):
            a.path(f"M{x + 366} {busy + 11}l15 15M{x + 381} {busy + 11}l-15 15", "ln s0", stroke_width=3.4)
        a.tick(x + 366, free + 18, 1, "s0", m="draw 4.8 .3", w=3)
    ny = 344
    a.paper(x + 36, ny, w - 72, 62, 12)
    with a.live():
        with a.g("gone", m="show 1.8 2.4"):
            a.text(x + 58, ny + 27, "Not possible", "tb ts")
            a.text(x + 58, ny + 47, "Mrs Alabi is with JSS 3A at 9:20.", "t14")
        with a.g(m="in 5 .4"):
            a.text(x + 58, ny + 27, "Saved", "tb thi")
            a.text(x + 58, ny + 47, "JSS 2A has Mathematics at 11:00.", "t14")
    a.write()


def offer():
    """The offer letter is printed, and the child joins the class list."""
    a = Art("offer", "An offer letter comes out of the school's printer. When the family accepts, the child's name joins the JSS 1A class list with the "
            "parent's number beside it.", h=430, cycle=10)
    x, y, w, h = 30, 56, 216, 262
    a.add(f'<clipPath id="offer-slot"><rect x="{x - 20}" y="{y}" width="{w + 60}" height="{h + 40}"/></clipPath>')
    a.rect(x - 16, y - 40, w + 32, 52, 14, "fb")
    a.rect(x - 2, y - 6, w + 4, 8, 4, "f5")
    a.circle(x + w - 4, y - 24, 4.5, "fh")
    with a.g(clip_path="url(#offer-slot)"), a.g(m="print .4 1.8", s=f"--y:-{h + 10}px"):
        a.paper(x, y - 2, w, h, 3)
        a.crest(x + 18, y + 16, .85)
        a.text(x + 50, y + 34, "Crestfield College", "tb")
        a.line((x + 18, y + 52), (x + w - 18, y + 52), c="ln sb", stroke_width=2)
        a.text(x + 18, y + 80, "Offer of admission", "tb t17")
        a.text(x + 18, y + 103, "Zainab Balogun", "")
        a.text(x + 18, y + 123, "JSS 1, 2027/2028", "")
        for i, long in enumerate((176, 162, 172, 98)):
            a.rect(x + 18, y + 140 + i * 15, long, 6, 3, "f2")
        a.path(f"M{x + 24} {y + 234}c6-15 12-24 16-21 5 3-8 23-2 23 6 0 9-17 14-16 5 1-4 14 1 14 5 1 7-10 12-9 6 1 4 8 22 0", "ln sh2", stroke_width=2.2)
    with a.live():
        a.stamp(x + 104, y + 208, "Accepted", 2.8)
    x, y, w, h = 268, 118, 196, 270
    a.paper(x, y, w, h, 12, dx=8, dy=10)
    a.text(x + 20, y + 34, "JSS 1A", "tb t18")
    with a.live():
        a.text(x + w - 20, y + 34, "24", "tb te gone", "out 5 .2")
        a.text(x + w - 20, y + 34, "25", "tb te th", "in 5.1 .3")
    a.line((x + 20, y + 50), (x + w - 20, y + 50), c="ln sb", stroke_width=2)
    for i, name in enumerate(("Adeola Ojo", "Chinedu Okoro", "Hadiza Yakubu")):
        a.text(x + 20, y + 78 + i * 28, name)
    ry = y + 78 + 3 * 28
    with a.live():
        a.rect(x + 10, ry - 19, w - 20, 92, 9, "f1", "in 4.4 .4")
        a.text(x + 20, ry + 2, "Zainab Balogun", "tb th", "in 4.6 .4")
        with a.g(m="in 5.6 .4"):
            child(a, x + 20, ry + 14, .62, back="f3")
            a.text(x + 68, ry + 32, "Mrs Balogun", "t14")
            a.text(x + 68, ry + 51, "Parent linked", "tm t14")
        a.link([(224, 280), (268, 280)], 3.7, .4)
    a.write()


def verify():
    """This session's card is valid, and last session's is not."""
    a = Art("verify", "Two student ID cards are scanned at the gate. This session's card opens a page that says Valid with the child's photo. An old "
            "card says Expired and shows no photo.", h=440, cycle=10)
    for i, (y, session, good) in enumerate(((16, "2026/2027", True), (232, "2024/2025", False))):
        x, w, h = 16, 214, 146
        a.paper(x, y + 18, w, h, 12)
        a.rect(x, y + 32, w, 5, 0, "fb")
        qr(a, x + 18, y + 54, 88, seed=7 + i)
        a.text(x + 120, y + 68, "Session", "tm t13")
        a.text(x + 120, y + 87, session, "tb")
        a.rect(x + 120, y + 104, 74, 6, 3, "f2")
        a.rect(x + 120, y + 118, 56, 6, 3, "f2")
        start = .4 + i * 3.4
        with a.live():
            with a.g(m=f"move {start:.1f} 1.1 ease-in-out", s="--y:-84px"):
                a.rect(x + 11, y + 140, 102, 4, 2, "fh gone", f"show {start:.1f} 1.1")
        px, ph = 280, 184
        a.rect(px + 8, y + 10, 184, ph, 22, "sh")
        a.rect(px, y, 184, ph, 22, "fb")
        a.rect(px + 7, y + 7, 170, ph - 14, 16, "f0")
        mid = px + 92
        a.text(mid, y + 34, "Crestfield College", "t13 tb tc")
        with a.live():
            a.link([(230, y + 92), (280, y + 92)], start + 1.1, .4)
            if good:
                a.circle(px + 40, y + 66, 15, "f-ok", f"pop {start + 1.7:.1f} .45")
                a.path(f"M{px + 33.5} {y + 66.7}l4.6 5 8.6-10.2", "ln s0", f"draw {start + 1.9:.1f} .25", stroke_width=3)
                a.text(px + 64, y + 73, "Valid", "tb t22", f"in {start + 1.9:.1f} .35")
                with a.g(m=f"in {start + 2.2:.1f} .4"):
                    child(a, px + 26, y + 94, .98)
                    a.text(px + 98, y + 122, "Adaeze", "tb")
                    a.text(px + 98, y + 141, "JSS 2A", "tm t14")
            else:
                a.circle(px + 40, y + 66, 15, "f-stop", f"pop {start + 1.7:.1f} .45")
                a.path(f"M{px + 34.5} {y + 60.5}l11 11M{px + 45.5} {y + 60.5}l-11 11", "ln s0", f"draw {start + 1.9:.1f} .25", stroke_width=3)
                a.text(px + 64, y + 73, "Expired", "tb t22", f"in {start + 1.9:.1f} .35")
                with a.g(m=f"in {start + 2.2:.1f} .4"):
                    a.text(px + 25, y + 112, "This card is no", "t14")
                    a.text(px + 25, y + 131, "longer valid.", "t14")
    a.write()


# -- the free result sheet and the comments --------------------------------------------------------

def workbook():
    """A result sheet in Excel that adds itself up."""
    rows = (("Damilola Ojo", 17, 18, 49), ("Bolu Adeleke", 15, 16, 48), ("Emeka Nwosu", 16, 15, 48), ("Adaeze Obi", 18, 17, None))
    totals = [None if exam is None else one + two + exam for _, one, two, exam in rows]
    order = sorted({t for t in totals if t is not None}, reverse=True)
    place = lambda t: "" if t is None else {1: "1st", 2: "2nd", 3: "3rd"}[order.index(t) + 1]  # noqa: E731
    a = Art("workbook", "A result sheet in Excel: two tests and an exam go in, and the total, the grade and the position work themselves out. A child "
            "with no exam score has no total and no position.", h=500, cycle=11, hero=True)
    a.mark(top=90, foot=(240, 500))
    x, y, w, h = 14, 34, 452, 372
    a.rect(x + 9, y + 11, w, h, 12, "sh")
    a.rect(x, y, w, h, 12, "f0")
    a.path(f"M{x} {y + 44}v-32a12 12 0 0 1 12-12h{w - 24}a12 12 0 0 1 12 12v32z", "f2")
    a.text(x + 20, y + 28, "fx", "tm")
    a.rect(x + 46, y + 10, w - 60, 25, 4, "f0")
    a.text(x + 56, y + 28, '=IF(COUNT(B2:D2)<3,"",SUM(B2:D2))', "t14")
    cols = ((x + 34, 124, "A"), (x + 158, 48, "B"), (x + 206, 48, "C"), (x + 254, 48, "D"), (x + 302, 52, "E"), (x + 354, 46, "F"), (x + 400, 52, "G"))
    for cx, cw, letter in cols:
        a.text(cx + cw / 2, y + 63, letter, "tm t13 tc")
    heads = ("Name", "Test 1", "Test 2", "Exam", "Total", "Grade", "Pos")
    pitch, top = 46, y + 74
    a.rect(x, top, w, 34, 0, "f1")
    a.text(x + 17, top + 22, 1, "tm t13 tc")
    for (cx, cw, _), words in zip(cols, heads):
        a.text(cx + (10 if words == "Name" else cw / 2), top + 22, words, "t13 tb" + ("" if words == "Name" else " tc"))
    lines = "".join(f"M{n(cx)} {y + 44}V{top + 34 + pitch * 5}" for cx, _, _ in cols)
    a.path(lines + "".join(f"M{x} {top + 34 + i * pitch}h{w}" for i in range(6)) + f"M{x} {top}h{w}", "ln s3", stroke_width=1.2, s="stroke-linecap:butt")
    for i, ((name, one, two, exam), total) in enumerate(zip(rows, totals)):
        ry = top + 34 + i * pitch + 29
        a.text(x + 17, ry, i + 2, "tm t13 tc")
        a.text(cols[0][0] + 10, ry, name, "t14")
        with a.live():
            for k, value in enumerate((one, two, exam)):
                cx, cw, _ = cols[k + 1]
                if value is not None:
                    a.text(cx + cw / 2, ry, value, "tc", f"type {.5 + i * .5 + k * .15:.2f} .2")
            if total is None:
                cx, cw, _ = cols[3]
                a.rect(cx + 2, ry - 27, cw - 4, pitch - 4, 3, "ln sh2", "in 4.4 .4", stroke_width=2.6)
            else:
                a.count(cols[4][0] + 26, ry, total, "tb th tc", .95 + i * .5)
                a.text(cols[5][0] + 23, ry, grade(total), "tc", f"in {1.1 + i * .5:.2f} .3")
                a.text(cols[6][0] + 26, ry, place(total), "tb tc", f"in {3 + i * .18:.2f} .4")
    ry = top + 34 + 4 * pitch + 28
    with a.live():
        a.text(cols[0][0] + 10, ry, "No exam score, so no total and no position.", "tb thi t14", "in 4.7 .4")
    # the workbook's sheets
    sy = y + h - 38
    a.path(f"M{x} {sy}h{w}v26a12 12 0 0 1-12 12h{-(w - 24)}a12 12 0 0 1-12-12z", "f2")
    for i, words in enumerate(("Mathematics", "English", "Broadsheet")):
        tx = x + 20 + (0, 112, 194)[i]
        if not i:
            a.rect(tx - 10, sy, 104, 26, 0, "f0")
        a.text(tx, sy + 18, words, "t14" + (" tb th" if not i else ""))
    a.write()


def remarks():
    """A remark is chosen for a child, and written on the card."""
    a = Art("remarks", "A comment is chosen from a short list and written on a child's report sheet, first the class teacher's and then the "
            "principal's.", h=500, cycle=12, hero=True)
    a.mark(top=90, foot=(240, 500))
    x, y, w, h = 14, 22, 262, 216
    a.paper(x, y, w, h, 12)
    a.text(x + 20, y + 34, "A good result", "tb t17")
    a.line((x + 20, y + 48), (x + w - 20, y + 48), c="ln s3", stroke_width=1.5)
    for i, words in enumerate(("Works hard and finishes well.", "Steady work in every subject.", "Asks good questions in class.", "Ready for more challenge.")):
        ry = y + 78 + i * 36
        if i == 1:
            with a.live():
                a.rect(x + 10, ry - 22, w - 20, 33, 8, "f2", "in 1 .35")
        a.text(x + 20, ry, words, "t14")
        if i == 1:
            with a.live():
                a.tick(x + w - 38, ry - 4, .95, m="draw 1.3 .3")
    x, y, w, h = 78, 212, 372, 262
    a.paper(x, y, w, h, 12, dx=8, dy=10)
    a.crest(x + 22, y + 18)
    a.text(x + 60, y + 32, "Crestfield College", "tb")
    a.text(x + 60, y + 50, "Emeka Nwosu, JSS 2A", "tm t14")
    a.line((x + 22, y + 63), (x + w - 22, y + 63), c="ln sb", stroke_width=2)
    for i, (who, words, at) in enumerate((("Class teacher's comment", "Steady work in every subject.", 2.3),
                                          ("Principal's comment", "A good term. Aim for the top five.", 5.2))):
        ry = y + 92 + i * 80
        a.text(x + 22, ry, who, "tm t14")
        a.line((x + 22, ry + 36), (x + w - 22, ry + 36), c="ln s3", stroke_width=1.5)
        with a.live():
            # a word at a time, as it is written
            cx = x + 22
            for k, word in enumerate(words.split()):
                a.text(cx, ry + 27, word, "t18 th", f"in {at + k * .26:.2f} .25")
                cx += measure(word + " ", 18)
    with a.live():
        a.stamp(x + w - 108, y + 214, "Ready", 7.8)
    a.write()


def mini_workbook():
    def draw(a):
        a.rect(47, 41, 360, 300, 12, "sh")
        a.rect(40, 32, 360, 300, 12, "f0")
        a.path("M40 72v-28a12 12 0 0 1 12-12h336a12 12 0 0 1 12 12v28z", "f2")
        a.text(60, 58, "fx", "tm t18")
        a.text(92, 58, "=SUM(B2:D2)", "tb t18")
        for i, cx in enumerate((176, 232, 288, 344)):
            a.text(cx + 24, 100, ("Test", "Test", "Exam", "Total")[i], "tm tc" + (" tb" if i == 3 else ""))
        a.path("M176 72v260M232 72v260M288 72v260M344 72v260M40 112h360M40 158h360M40 204h360M40 250h360", "ln s3", stroke_width=1.6,
               s="stroke-linecap:butt")
        for i, (name, scores) in enumerate((("Damilola", (17, 18, 49)), ("Bolu", (15, 16, 48)), ("Emeka", (16, 15, 48)))):
            ry = 142 + i * 46
            a.text(56, ry, name, "t18")
            for k, v in enumerate(scores):
                a.text(200 + k * 56, ry, v, "t18 tc")
            with a.live():
                a.count(368, ry, sum(scores), "tb t22 th tc", .7 + i * .5)
    _tool("mini-workbook", draw)


def mini_remarks():
    def draw(a):
        a.paper(44, 40, 352, 300, 14)
        a.crest(68, 62, 1.1)
        a.text(110, 84, "Emeka Nwosu, JSS 2A", "tb t18")
        a.line((68, 106), (372, 106), c="ln sb", stroke_width=3)
        a.text(68, 138, "Class teacher's comment", "tm")
        with a.live():
            cx, ry = 68, 172
            for k, word in enumerate("Steady work in every subject. Keep it up.".split()):
                if k == 5:
                    cx, ry = 68, 206
                a.text(cx, ry, word, "t22 th", f"in {.6 + k * .24:.2f} .25")
                cx += measure(word + " ", 22) - .02 * 22 * (len(word) + 1)
        a.line((68, 182), (372, 182), c="ln s3", stroke_width=1.6)
        a.line((68, 216), (372, 216), c="ln s3", stroke_width=1.6)
    _tool("mini-remarks", draw)


DRAWINGS = {f.__name__.replace('_', '-'): f for f in (results, cbt, checker, fees, website, pricing, excel, lagos, ibadan, compound, wrong, chain, formats, printer, utme, slips, slips_exam, bank,
                                                  ledger, billing, install, two_days, oyo, offline, ibadan_cbt, ibadan_results,
                                                  ibadan_website, mini_cbt, mini_results, mini_website, role_proprietor,
                                                  role_principal, role_bursar, oyo_towns, ranking, types, practice, mini_ranking,
                                                  mini_types, mini_practice, separate, asked, tools, absent, notebook,
                                                  accounts, admission, timetable, attendance, id_card, app, primary, compare,
                                                  sections, expense, clash, offer, verify, workbook, remarks, mini_workbook,
                                                  mini_remarks)}

if __name__ == "__main__":
    for name in sys.argv[1:] or DRAWINGS:
        DRAWINGS[name]()
