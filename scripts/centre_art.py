"""Draw the two technical drawings of `/cbt-centre-setup/` (`website.cbt_centre`).

    python scripts/centre_art.py

Writes two template parts, both inline SVG in the page:

- `website/templates/website/parts/centre_hero.svg.html`: the hero's CBT room, a cutaway in
  isometric projection. Solar panels on the roof feed a battery and an inverter, the inverter
  feeds the exam server (with the Classnode mark), cables run from the server under every row
  of desks, and nine screens show a question and a timer, each with a student at it.
- `website/templates/website/parts/centre_room.svg.html`: the same room taken apart, layer
  above layer (floor and spacing, network and switches, computers), with the server, the
  power and the room's security beside them, and a numbered pin on each part.

Every shape is drawn here in room units (x to the right and down, y to the left and down, z
up) and projected once, so the two drawings share one angle, one stroke and one set of fills.
Classes only: the colours, strokes and motion are `static/website/centre.css`'s. Run it again
after changing a shape; nothing served imports this file.
"""

from math import cos, pi, sin
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PARTS = ROOT / "website/templates/website/parts"
C, S = cos(pi / 6), 0.5


def fmt(v):
    v = round(v, 1)
    return f"{v:g}" if v else "0"


def num(v):
    """`fmt`, short: no leading zero (`.5`, `-.5`)."""
    s = fmt(v)
    return s.replace("0.", ".", 1) if s.startswith(("0.", "-0.")) else s


def nums(values):
    """Numbers for path data with only the spaces SVG needs: none before a minus sign, and none
    before a point when the number before it has one already."""
    out, last = "", ""
    for v in values:
        t = num(v)
        if out and not t.startswith("-") and not (t.startswith(".") and "." in last):
            out += " "
        out += t
        last = t
    return out


class Drawing:
    def __init__(self, ox, oy):
        self.ox, self.oy = ox, oy
        self.out = []
        self.seen = []

    def p(self, x, y, z=0):
        pt = (self.ox + (x - y) * C, self.oy + (x + y) * S - z)
        self.seen.append(pt)
        return pt

    def bounds(self, pad=8):
        xs, ys = [a for a, _ in self.seen], [b for _, b in self.seen]
        return (min(xs) - pad, min(ys) - pad, max(xs) - min(xs) + 2 * pad, max(ys) - min(ys) + 2 * pad)

    def d(self, pts, close=True):
        """Path data: the first point absolute, the rest relative to the one before (shorter)."""
        pts = [self.p(*q) if len(q) == 3 else q for q in pts]
        r = [(round(a, 1), round(b, 1)) for a, b in pts]
        s = "M" + nums(r[0])
        if len(r) > 1:
            s += "l" + nums([v for k in range(1, len(r)) for v in (r[k][0] - r[k - 1][0], r[k][1] - r[k - 1][1])])
        return s + ("z" if close else "")

    def add(self, s):
        self.out.append(s)

    def multi(self, lines, cls, close=False, extra=""):
        """Several open (or closed) lines in one path."""
        if not lines:
            return
        self.add(f'<path class="{cls}" d="{"".join(self.d(q, close) for q in lines)}"{extra}/>')

    def poly(self, pts, cls, close=True, extra=""):
        self.add(f'<path class="{cls}" d="{self.d(pts, close)}"{extra}/>')

    def box(self, x, y, z, w, dp, h, cls="", faces="txy"):
        """A box: its top and the two faces a viewer sees (+x, the right; +y, the left)."""
        parts = []
        if "y" in faces:
            parts.append(("fy", [(x, y + dp, z), (x + w, y + dp, z), (x + w, y + dp, z + h), (x, y + dp, z + h)]))
        if "x" in faces:
            parts.append(("fx", [(x + w, y, z), (x + w, y + dp, z), (x + w, y + dp, z + h), (x + w, y, z + h)]))
        if "t" in faces:
            parts.append(("ft", [(x, y, z + h), (x + w, y, z + h), (x + w, y + dp, z + h), (x, y + dp, z + h)]))
        inner = "".join(f'<path class="{f}" d="{self.d(q)}"/>' for f, q in parts)
        self.add(f'<g class="{cls}">{inner}</g>' if cls else inner)

    def on_x(self, x, y0, z0, w, h):
        """A point maker on the face x = x, seen from +x: u runs left to right, v top to bottom."""
        return lambda u, v: (x, y0 + w - u * w, z0 + h - v * h)

    def on_y(self, y, x0, z0, w, h):
        """A point maker on the face y = y, seen from +y: u runs left to right, v top to bottom."""
        return lambda u, v: (x0 + u * w, y, z0 + h - v * h)

    def svg(self, cls, box, label=None):
        attrs = f'class="{cls}" viewBox="{box}"'
        attrs += f' role="img" aria-label="{label}"' if label else ' aria-hidden="true"'
        return f"<svg {attrs}>" + "".join(self.out) + "</svg>"


def mark(dr, face, u, v, size_u, size_v):
    """The Classnode mark (`i-brand-mark`) on a face: a square with a triangle and three dots."""
    q = lambda a, b: face(u + a * size_u, v + b * size_v)
    dr.poly([q(0, 0), q(1, 0), q(1, 1), q(0, 1)], "cc-mk")
    tri = [q(0.3, 0.33), q(0.7, 0.33), q(0.5, 0.71)]
    dr.poly(tri, "cc-mk-l")
    for a, b in ((0.3, 0.33), (0.7, 0.33), (0.5, 0.71)):
        cx, cy = dr.p(*q(a, b))
        dr.add(f'<circle class="cc-mk-d" cx="{fmt(cx)}" cy="{fmt(cy)}" r="1.2"/>')


def screen(dr, face, cls="cc-scr", options=True):
    """A CBT screen on a monitor's face: off, then waking to a question, three options and a timer.

    `options=False` leaves the options out, for a screen drawn too small to read them."""
    dr.add(f'<g class="{cls}">')
    dr.poly([face(0, 0), face(1, 0), face(1, 1), face(0, 1)], "cc-scr-off")
    dr.add('<g class="cc-scr-on">')
    dr.poly([face(0, 0), face(1, 0), face(1, 1), face(0, 1)], "cc-scr-bg")
    dr.multi([[face(0.1, 0.2), face(0.62, 0.2)], [face(0.1, 0.33), face(0.46, 0.33)]], "cc-scr-q")
    opts = [(0.5, False), (0.63, True), (0.76, False)] if options else []
    dr.multi([[face(0.1, v), face(0.15, v), face(0.15, v + 0.07), face(0.1, v + 0.07)] for v, pick in opts if not pick], "cc-scr-o", close=True)
    if options:
        dr.poly([face(0.1, 0.63), face(0.15, 0.63), face(0.15, 0.7), face(0.1, 0.7)], "cc-scr-o cc-scr-pick")
        dr.multi([[face(0.21, v + 0.035), face(0.52, v + 0.035)] for v, _ in opts], "cc-scr-l")
    else:
        dr.multi([[face(0.1, v), face(0.52, v)] for v in (0.55, 0.68, 0.81)], "cc-scr-l")
    # The timer: a small bar that runs down.
    dr.poly([face(0.72, 0.2), face(0.9, 0.2)], "cc-scr-t0", close=False)
    dr.poly([face(0.72, 0.2), face(0.9, 0.2)], "cc-scr-t", close=False, extra=' pathLength="1"')
    dr.add("</g></g>")


def student(dr, x, y):
    """A seated student seen from behind and to the side: a stool back, shoulders and a head."""
    sx, sy = dr.p(x, y, 18)
    torso = (
        f"M{fmt(sx - 9.5)} {fmt(sy)}c-.4-8 .6-16 3.2-20.5 1.6-2.7 3.8-4 6.3-4s4.7 1.3 6.3 4"
        f"c2.6 4.5 3.6 12.5 3.2 20.5z"
    )
    dr.add(
        f'<g class="cc-pp"><path d="{torso}"/><circle cx="{fmt(sx + 0.4)}" cy="{fmt(sy - 30)}" r="5.6"/></g>'
    )


def hero():
    dr = Drawing(262, 112)
    # The sun, high on the left: the source of the power line.
    sx, sy = 70, 46
    rays = "".join(
        dr.d([(sx + cos(a) * 17, sy + sin(a) * 17), (sx + cos(a) * 23, sy + sin(a) * 23)], close=False)
        for a in [k * pi / 4 for k in range(8)]
    )
    dr.add(f'<g class="cc-sun"><circle cx="{sx}" cy="{sy}" r="11"/><path class="cc-sun-r" d="{rays}"/></g>')

    # Soft shadow of the whole room on the ground.
    dr.poly([(-14, -14, 0), (326, -14, 0), (340, 280, 0), (-14, 290, 0)], "cc-ground")

    # The floor, with a faint grid of tiles.
    W, D, H = 312, 266, 104
    dr.poly([(0, 0, 0), (W, 0, 0), (W, D, 0), (0, D, 0)], "cc-floor")
    tiles = "".join(dr.d([(t, 0, 0), (t, D, 0)], close=False) for t in range(26, W, 26)) + "".join(
        dr.d([(0, t, 0), (W, t, 0)], close=False) for t in range(26, D, 26)
    )
    dr.add(f'<path class="cc-tile" d="{tiles}"/>')

    # The two walls left standing: their inner faces, their tops and the cut ends.
    dr.box(-8, -8, 0, 8, D + 8, H, "cc-wall cc-wall-l", faces="txy")
    dr.box(0, -8, 0, W, 8, H, "cc-wall cc-wall-r", faces="txy")
    # A whiteboard on the left wall and a window on the right.
    wb = dr.on_x(0, 118, 46, 104, 36)
    dr.poly([wb(0, 0), wb(1, 0), wb(1, 1), wb(0, 1)], "cc-board")
    win = dr.on_y(0, 176, 36, 120, 30)
    dr.poly([win(0, 0), win(1, 0), win(1, 1), win(0, 1)], "cc-win")
    dr.poly([win(1 / 3, 0), win(1 / 3, 1)], "cc-win-m", close=False)
    dr.poly([win(2 / 3, 0), win(2 / 3, 1)], "cc-win-m", close=False)

    # The power: a battery bank and an inverter against the right wall, and the conduit that feeds them.
    dr.add('<g class="cc-pwr">')
    dr.box(14, 2, 0, 40, 26, 40, "cc-unit")
    for k in range(3):
        cell = dr.on_y(28, 19 + k * 12, 8, 9, 24)
        dr.poly([cell(0, 0), cell(1, 0), cell(1, 1), cell(0, 1)], f"cc-cell cc-cell-{k + 1}")
    dr.box(62, 2, 10, 30, 14, 46, "cc-unit")
    inv = dr.on_y(16, 66, 30, 22, 18)
    dr.poly([inv(0, 0), inv(1, 0), inv(1, 1), inv(0, 1)], "cc-inv")
    dr.poly([inv(0.2, 0.5), inv(0.8, 0.5)], "cc-inv-l", close=False)
    dr.add("</g>")
    # The exam server: a rack with three units, each with a light, and the mark.
    dr.box(112, 2, 0, 38, 34, 82, "cc-srv")
    for k in range(3):
        unit = dr.on_y(36, 116, 12 + k * 18, 30, 12)
        dr.poly([unit(0, 0), unit(1, 0), unit(1, 1), unit(0, 1)], "cc-slot")
        lx, ly = dr.p(*unit(0.82, 0.5))
        dr.add(f'<circle class="cc-led" style="--i:{k}" cx="{fmt(lx)}" cy="{fmt(ly)}" r="1.6"/>')
    mark(dr, dr.on_y(36, 116, 66, 30, 14), 0.3, 0.1, 0.36, 0.8)

    # Power lines: roof to battery, battery to inverter, inverter to server.
    power = [
        [(30, 0.5, H), (30, 0.5, 40)],
        [(54, 1, 22), (62, 1, 22)],
        [(92, 1, 22), (112, 1, 22)],
    ]
    for line in power:
        dr.poly(line, "cc-pl", close=False)
        dr.poly(line, "cc-flow", close=False, extra=' pathLength="1"')

    # The network: a trunk from the server along the wall, a run under each row of desks.
    rows = [(76, 0), (162, 1), (248, 2)]
    cols = [92, 154, 216]
    trunk = [(131, 36, 0), (131, 48, 0)]
    dr.poly([(70, 48, 0), (262, 48, 0)], "cc-cab", close=False)
    dr.poly(trunk, "cc-cab", close=False)
    for k, (rx, _) in enumerate(rows):
        run = [(131, 36, 0), (131, 48, 0), (rx + 14, 48, 0), (rx + 14, 248, 0)]
        dr.poly(run[2:], "cc-cab", close=False)
        dr.poly(run, "cc-data", close=False, extra=f' pathLength="1" style="--i:{k}"')

    # One desk, drawn once at the room's origin and placed nine times, back to front: its
    # shadow, legs and top, the monitor and its screen, the stool and the student.
    sym = Drawing(0, 0)
    sym.poly([(-2, -25, 0), (30, -25, 0), (34, 27, 0), (2, 27, 0)], "cc-shadow")
    sym.multi([[(2, -22, 0), (2, -22, 28)], [(2, 22, 0), (2, 22, 28)], [(24, 22, 0), (24, 22, 28)]], "cc-leg")
    sym.box(0, -24, 28, 28, 48, 3, "cc-desk")
    sym.multi([[(7, 0, 31), (7, 0, 39)]], "cc-leg")
    sym.box(4, -17, 38, 3, 34, 24, "cc-mon")
    screen(sym, sym.on_x(7, -15, 40, 30, 20))
    sym.multi([[(37, 0, 0), (37, 0, 17)]], "cc-leg")
    sym.box(34, -8, 17, 12, 16, 2, "cc-stool", faces="ty")
    student(sym, 40, 0)
    dr.add('<symbol id="cc-desk" overflow="visible">' + "".join(sym.out) + "</symbol>")
    n = 0
    for rx, r in rows:
        for c in cols:
            ux, uy = dr.p(rx, c, 0)
            dr.add(f'<use href="#cc-desk" x="{fmt(ux)}" y="{fmt(uy)}" style="--i:{n}"/>')
            n += 1

    # The roof over the back of the room, with the solar array on it.
    dr.add('<g class="cc-roofs">')
    dr.box(-8, -8, H, W + 8, 58, 6, "cc-roof")
    panels = []
    for k in range(4):
        x0 = 8 + k * 72
        q = [(x0, 42, H + 8), (x0 + 64, 42, H + 8), (x0 + 64, 6, H + 26), (x0, 6, H + 26)]
        dr.poly([(x0 + 2, 44, H + 6), (x0 + 66, 44, H + 6), (x0 + 66, 8, H + 6), (x0 + 2, 8, H + 6)], "cc-pshadow")
        dr.poly(q, "cc-panel")
        grid = []
        for g in range(1, 4):
            grid.append(dr.d([(x0 + g * 16, 42, H + 8), (x0 + g * 16, 6, H + 26)], close=False))
        grid.append(dr.d([(x0, 24, H + 17), (x0 + 64, 24, H + 17)], close=False))
        dr.add(f'<path class="cc-pgrid" d="{"".join(grid)}"/>')
        panels.append(q)
    dr.add('<path class="cc-glint" d="' + "".join(dr.d([q[3], q[2]], close=False) for q in panels) + '"/>')
    dr.add("</g>")
    return dr


def room():
    """The room taken apart: three plates, one above the other, and three parts beside them.

    Each part carries a numbered pin, the number of its line in the list beside the drawing."""
    dr = Drawing(0, 0)
    pins = []

    def pin(n, x, y, z):
        pins.append((n, dr.p(x, y, z)))

    W, D, GAP = 180, 132, 136
    seats = [(rx, c) for rx in (18, 76, 134) for c in (24, 66, 108)]

    # Thin guides from plate to plate at the four corners, as an exploded drawing has.
    dr.multi([[(x, y, 6), (x, y, 2 * GAP)] for x, y in ((0, 0), (W, 0), (0, D), (W, D))], "cc-guide")

    # Floor plate: each desk's footprint, and the walkways between the rows.
    dr.add('<g class="cc-ex cc-ex-1">')
    dr.box(0, 0, 0, W, D, 6, "cc-plate")
    dr.multi([[(rx, c - 15, 6), (rx + 22, c - 15, 6), (rx + 22, c + 15, 6), (rx, c + 15, 6)] for rx, c in seats], "cc-foot", close=True)
    dr.multi([[(x, 8, 6), (x, D - 8, 6)] for x in (58, 116)], "cc-dim")
    pin(6, 58, D - 4, 6)
    dr.add("</g>")

    # Network plate: a cable to every seat, and two switches, one of them the spare.
    dr.add('<g class="cc-ex cc-ex-2">')
    z = GAP
    dr.poly([(0, 0, z), (W, 0, z), (W, D, z), (0, D, z)], "cc-glass")
    dr.multi([[(14, 118, z), (14, 12, z), (156, 12, z)]] + [[(rx + 11, 12, z), (rx + 11, 122, z)] for rx, _ in seats[::3]], "cc-cab")
    for rx, _ in seats[::3]:
        dr.poly([(14, 104, z), (14, 12, z), (rx + 11, 12, z), (rx + 11, 122, z)], "cc-data", close=False, extra=' pathLength="1"')
    dr.box(4, 86, z, 20, 14, 6, "cc-sw")
    dr.box(4, 106, z, 20, 14, 6, "cc-sw cc-sw-spare")
    pin(2, 145, 92, z)
    pin(3, 4, 122, z + 6)
    dr.add("</g>")

    # Computers plate: nine monitors, one symbol placed nine times.
    dr.add('<g class="cc-ex cc-ex-3">')
    z = 2 * GAP
    dr.poly([(0, 0, z), (W, 0, z), (W, D, z), (0, D, z)], "cc-glass")
    sym = Drawing(0, 0)
    sym.box(6, -3, 0, 3, 6, 6, "cc-stand")
    sym.box(4, -15, 6, 3, 30, 21, "cc-mon")
    screen(sym, sym.on_x(7, -13, 8, 26, 17), options=False)
    dr.add('<symbol id="cc-mon1" overflow="visible">' + "".join(sym.out) + "</symbol>")
    for k, (rx, c) in enumerate(seats):
        ux, uy = dr.p(rx, c, z)
        dr.p(rx + 7, c - 15, z + 27)
        dr.p(rx + 7, c + 15, z + 27)
        dr.add(f'<use href="#cc-mon1" x="{fmt(ux)}" y="{fmt(uy)}" style="--i:{k}"/>')
    pin(1, W, 0, z + 12)
    dr.add("</g>")

    # The exam server, to the left of the stack.
    dr.add('<g class="cc-ex cc-ex-4">')
    sx, sy = -30, D + 44
    dr.box(sx, sy, 0, 32, 30, 84, "cc-srv")
    for j in range(3):
        unit = dr.on_y(sy + 30, sx + 4, 12 + j * 18, 24, 12)
        dr.poly([unit(0, 0), unit(1, 0), unit(1, 1), unit(0, 1)], "cc-slot")
    mark(dr, dr.on_y(sy + 30, sx + 4, 66, 24, 14), 0.28, 0.1, 0.44, 0.8)
    pin(4, sx, sy + 30, 84)
    dr.add("</g>")

    # The power, to the right: a panel over a battery bank and an inverter.
    dr.add('<g class="cc-ex cc-ex-5">')
    px, py = W + 44, -36
    dr.box(px, py, 0, 30, 22, 36, "cc-unit")
    for j in range(3):
        cell = dr.on_y(py + 22, px + 4 + j * 8, 7, 6, 22)
        dr.poly([cell(0, 0), cell(1, 0), cell(1, 1), cell(0, 1)], f"cc-cell cc-cell-{j + 1}")
    dr.box(px + 34, py + 6, 0, 18, 12, 44, "cc-unit")
    dr.poly([(px + 15, py + 11, 36), (px + 15, py + 11, 74)], "cc-pl", close=False)
    dr.poly([(px + 15, py + 11, 74), (px + 15, py + 11, 36)], "cc-flow", close=False, extra=' pathLength="1"')
    dr.poly([(px - 10, py + 30, 74), (px + 48, py + 30, 74), (px + 48, py - 4, 96), (px - 10, py - 4, 96)], "cc-panel")
    pin(5, px + 52, py + 18, 44)
    dr.add("</g>")

    # The room's security, in front: a lockable door in its frame, and a camera on a bracket.
    dr.add('<g class="cc-ex cc-ex-6">')
    qx, qy = W + 22, D + 40
    dr.box(qx, qy, 0, 4, 46, 72, "cc-door")
    lx, ly = dr.p(qx + 4, qy + 10, 36)
    dr.add(
        f'<g class="cc-lock"><path d="M{fmt(lx - 3.5)} {fmt(ly - 1)}v-4a3.5 3.5 0 0 1 7 0v4"/>'
        f'<rect x="{fmt(lx - 5.5)}" y="{fmt(ly - 1)}" width="11" height="9" rx="2"/></g>'
    )
    cx, cy = dr.p(qx + 4, qy + 40, 72)
    dr.add(
        f'<g class="cc-cam"><path d="M{fmt(cx)} {fmt(cy)}v-8h-6"/>'
        f'<rect x="{fmt(cx - 22)}" y="{fmt(cy - 13)}" width="18" height="8" rx="2"/></g>'
    )
    dr.p(qx + 4, qy + 40, 90)
    pin(7, qx + 4, qy + 46, 56)
    dr.add("</g>")
    return dr, pins


def write(name, text):
    (PARTS / name).write_text(text + "\n")
    print(name, len(text.encode()), "bytes")


def main():
    PARTS.mkdir(parents=True, exist_ok=True)
    head = "{% comment %}Generated by scripts/centre_art.py: do not edit by hand.{% endcomment %}\n"
    h = hero()
    hb = " ".join(str(round(v)) for v in h.bounds(10))
    write("centre_hero.svg.html", head + h.svg("cc-hero-svg", hb, "{{ c.HERO_ALT }}"))
    r, pins = room()
    box = tuple(round(v) for v in r.bounds(12))
    svg = r.svg("cc-room-svg", " ".join(str(v) for v in box))
    marks = "".join(
        f'<span class="cc-pin" data-n="{n}" style="left:{fmt((x - box[0]) / box[2] * 100)}%;top:{fmt((y - box[1]) / box[3] * 100)}%">'
        "</span>"
        for n, (x, y) in sorted(pins)
    )
    write("centre_room.svg.html", head + f'<div class="cc-room-fig" aria-hidden="true">{svg}{marks}</div>')


if __name__ == "__main__":
    main()
