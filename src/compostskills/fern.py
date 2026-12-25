"""The drawing of a fern: a list of a skill's parts in, one SVG picture out.

A pressed sword fern on its sheet, drawn by the plant's own rules. SKILL.md is the tallest frond,
with a leaflet for each of its parts from base to tip; each folder of other files is a smaller,
paler frond from the same root. Everything on it comes from the parts and their names, so the same
parts always draw the same fern. This module reads no files and knows no command.
"""

import hashlib
import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal
from xml.sax.saxutils import escape

from compostskills.sections import FILE_PREFIX, is_file

Whose = Literal["upstream", "changed", "yours", "gone"]

Point = tuple[float, float]

# DESIGN.md's colors: olive is what came with the skill, violet is the person's own.
BOARD, INK = "#f6f6f1", "#1d261d"
FROND, FROND_DEEP, DRY = "#5d7343", "#3a4f30", "#8a8f52"
STAMP, STAMP_DEEP = "#5b3f87", "#452f69"
STALK = "#50542f"

# Every fern has the same sheet, root and scale, so two pictures can be laid side by side.
WIDTH, HEIGHT = 720, 690
ROOT: Point = (WIDTH / 2, HEIGHT - 48)
MAIN_SCALE, SIDE_SCALE = 560.0, 365.0

# How far fronds lean from upright, in degrees, by the order they grow in.
_LEANS = (38, 57, 48, 66)
_STUB_ROOM = 0.22  # of the stalk a leaflet takes


@dataclass(frozen=True)
class Part:
    key: str  # its name as `sections` gives it
    whose: Whose
    size: int  # how many characters of text it has
    original: str | None = None  # the name upstream had for it
    place: int | None = None  # its number on its frond when the skill was first brought in
    words: int | None = 0  # how many it has under its heading, or None for a file that isn't text


def frond_of(key: str) -> str | None:
    """The frond a part grows on: None for SKILL.md's, a top-level folder's name, or "" for the
    files in no folder."""
    if not is_file(key):
        return None
    folder, slash, _ = key.removeprefix(FILE_PREFIX).partition("/")
    return folder if slash else ""


@dataclass(frozen=True)
class Leaflet:
    """A leaflet, or the stub of one, where it grows."""

    part: Part
    label: str  # its name and whose words it holds
    marks: str  # its drawing, as SVG
    edge: list[Point]


@dataclass(frozen=True)
class Frond:
    folder: str | None  # as `frond_of` gives it
    leaflets: list[Leaflet]  # from base to tip
    stem: str
    stalk: list[Point]


def grow(skill: str, parts: list[Part]) -> list[Frond]:
    """A fern without its sheet: its fronds from the one farthest behind to SKILL.md's in front.
    Everything on it is placed from `ROOT`."""
    fronds: dict[str | None, list[Part]] = {None: []}
    for p in parts:
        fronds.setdefault(frond_of(p.key), []).append(p)
    main = fronds.pop(None)
    # The fullest folder leans least. Only parts the skill came with count, so a new file of the
    # person's doesn't make two fronds trade places.
    grown = sorted(
        fronds.items(), key=lambda g: (-sum(p.place is not None for p in g[1]), g[0] or "")
    )

    height = _stalk_length(MAIN_SCALE, _count(main))
    natural = [_stalk_length(SIDE_SCALE, _count(ps)) for _, ps in grown]
    lengths = [
        min(n, max(height * 0.8, 120 + 0.8 * _count(ps)))
        for n, (_, ps) in zip(natural, grown, strict=True)
    ]
    height = max([height, *(n * 0.85 for n in lengths)])  # SKILL.md's is always the tallest

    leans = _leans(len(grown), _count(main))
    # The two in front are nearer in tone, so a leaflet can be told from one of the frond behind.
    paleness = [0.14 if i < 2 else 0.24 for i in range(len(grown))]
    first = 1 if traits(skill)[0] < 0.5 else -1
    side_fronds = [
        _frond(folder, ps, (skill, folder or ""), lean * first, SIDE_SCALE, length, pale)
        for (folder, ps), length, lean, pale in zip(grown, lengths, leans, paleness, strict=True)
    ]
    return [*reversed(side_fronds), _frond(None, main, (skill,), 0, MAIN_SCALE, height)]


def draw(name: str, skill: str, said: str, parts: list[Part]) -> str:
    """The fern of remix `name` of `skill` on its sheet, with `said` as its description."""
    *shrub, tall = grow(skill, parts)
    behind = "".join(f'<g data-frond="{as_text(f.folder or "")}">{_marks(f)}</g>' for f in shrub)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" role="img">'
        f"<title>{as_text(name)}</title><desc>{as_text(said)}</desc>"
        '<defs><filter id="pressed" x="-10%" y="-10%" width="120%" height="120%">'
        f'<feDropShadow dx="1.5" dy="3" stdDeviation="2.4" flood-color="{INK}" '
        'flood-opacity=".26"/></filter></defs>'
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="{BOARD}"/>'
        f'{behind}<g data-frond="SKILL.md" filter="url(#pressed)">{_marks(tall)}</g></svg>\n'
    )


def _marks(frond: Frond) -> str:
    leaflets = (f"<g><title>{as_text(x.label)}</title>{x.marks}</g>" for x in frond.leaflets)
    return "".join(leaflets) + frond.stem


def _count(parts: list[Part]) -> int:
    return sum(p.whose != "gone" for p in parts)


def _leans(fronds: int, leaflets: int) -> list[float]:
    """Each frond's lean, to either side by turns; a short plant's lie a little lower, clear of
    its only tall frond."""
    low = 9 if leaflets < 9 and fronds <= 6 else 0
    if fronds <= 2 * len(_LEANS):
        leans = [float(_LEANS[i // 2]) for i in range(fronds)]
    else:  # more folders than a sword fern has room for: share the room out evenly
        leans = [36 + 32 * (i // 2) / ((fronds - 1) // 2) for i in range(fronds)]
    return [(a + low) * (1 if i % 2 else -1) for i, a in enumerate(leans)]


# The plant


def _stalk_length(scale: float, leaflets: int) -> float:
    """Long quickly at first, then ever slower, so 1 part and 60 parts both make a fern."""
    return scale * (0.2 + 0.8 * (1 - math.exp(-leaflets / 20)))


@dataclass(frozen=True)
class _Stalk:
    """A curve from the root to the tip."""

    points: tuple[Point, Point, Point, Point]

    def at(self, t: float) -> Point:
        u = 1 - t
        weights = (u**3, 3 * u * u * t, 3 * u * t * t, t**3)
        x, y = (sum(w * p[i] for w, p in zip(weights, self.points, strict=True)) for i in (0, 1))
        return x, y

    def heading(self, t: float) -> float:
        (ax, ay), (bx, by) = self.at(max(t - 0.01, 0)), self.at(min(t + 0.01, 1))
        return math.atan2(by - ay, bx - ax)


def _bent(lean: float, length: float, bend: float) -> _Stalk:
    """A stalk from the root, bent by the skill's name and drooping the more it leans."""
    up = math.radians(lean - 90)
    droop = lean / 90 * length * 0.22
    off = bend * length

    def point(along: float, aside: float) -> Point:
        return (
            ROOT[0] + math.cos(up) * length * along - math.sin(up) * aside,
            ROOT[1] + math.sin(up) * length * along + math.cos(up) * aside,
        )

    return _Stalk(
        (
            point(0, 0),
            point(0.34, -off * 0.5 - droop * 0.3),
            point(0.7, off),
            point(1, off * 0.3 + droop),
        )
    )


def _frond(
    folder: str | None,
    parts: list[Part],
    names: tuple[str, ...],
    lean: float,
    scale: float,
    length: float,
    pale: float = 0,
) -> Frond:
    """One frond: a leaflet for each part from base to tip, the last at the tip, and a stub for
    each that is gone. A side frond, the pale kind, keeps its lower stalk bare, clear of the
    others, and its leaflets swept toward its tip.

    Every proportion shifts a little with each leaflet and none jumps, so a skill that gains a
    part grows into its next fern."""
    first, bend, *_ = traits(*names)
    stalk = _bent(lean, length, 0.32 * bend - 0.16)
    n = max(_count(parts), 1)
    side = pale > 0
    bare = 0.46 if side else 0.13 + 0.17 * math.exp(-(n - 1) / 6)
    if side:
        reach = scale * (0.27 - 0.11 * math.exp(-n / 9))
        reach = min(reach, length * (0.34 + 0.3 * math.exp(-(n - 1) / 3)))
    else:
        reach = scale * (0.27 - 0.06 * math.exp(-n / 9))
    plump = 0.105 + 0.035 * math.exp(-n / 10)
    opened, closing = (56, 18) if side else (80, 34)  # degrees from the stalk, lowest to tip
    crowding = 0 if side else 0.2  # how much closer the leaflets sit toward the tip

    room = [_STUB_ROOM if p.whose == "gone" else 1.0 for p in parts]
    total = sum(room)
    gap = length * (1 - bare) / max(total, 1)
    tip = next((p for p in reversed(parts) if p.whose != "gone"), None)
    drawn: list[Leaflet] = []
    along = 0.0
    for p, hand, taken in zip(parts, _sides(parts, 1 if first < 0.5 else -1), room, strict=True):
        u = min(along / max(total - 0.62, 0.6), 1)
        t = bare + (1 - bare) * u * (1 + crowding * (1 - u))
        along += taken
        at, up = stalk.at(t), stalk.heading(t)
        if p.whose == "gone":
            edge = _stub(at, up + hand * 1.1, 5 + length * 0.012)
            marks = _twig(edge, length)
        else:
            long = reach * _taper(u, n) * _fullness(p.size)
            if p is tip:
                long = max(long * 0.85, reach * (0.28 + 0.1 * math.exp(-(n - 1) / 5)))
                blade = _tip(stalk.at(1), stalk.heading(1), long, hand)
            else:
                half = min(long * plump, max(gap * 0.55, long * 0.08 * min(1, 40 / n)))
                spread = math.radians(opened - closing * u**1.6)
                angle = _clear_of_the_ground(at, up, hand, spread, long)
                blade = _side_blade(at, angle, long, half, hand)
            edge = blade.upper + blade.lower[::-1]
            marks = _leaflet(blade, p, pale)
        drawn.append(Leaflet(p, _label(p, names[0]), marks, edge))
    outline = _stem(stalk, length)
    color = _mix(STALK, BOARD, pale + 0.12 if pale else 0)
    return Frond(folder, drawn, f'<path d="{_outline(outline)}" fill="{color}"/>', outline)


def _clear_of_the_ground(at: Point, up: float, hand: int, spread: float, long: float) -> float:
    """Which way a leaflet points: `spread` from the stalk, or less where its end would hang below
    the root, since nothing does on a pressed plant."""

    def end() -> float:
        return at[1] + math.sin(up + hand * (spread - 0.12)) * long

    while end() > ROOT[1] - 6 and spread > 0.15:
        spread -= 0.08
    return up + hand * spread


def _sides(parts: list[Part], first: int) -> list[int]:
    """Which side of the stalk each part is on. Those the skill first came with take turns as they
    did then, so growth never moves one across; any other goes opposite the one below it."""
    sides: list[int] = []
    below = -first
    for p in parts:
        below = -below if p.place is None else first * (-1 if p.place % 2 else 1)
        sides.append(below)
    return sides


def _taper(u: float, n: int) -> float:
    """How long a leaflet at `u` (0 at the lowest, 1 at the tip) may be, for the frond's outline:
    a little short at the foot, then ever shorter to the tip, and both more so on a long frond."""
    foot = 0.15 * (1 - math.exp(-n / 12)) * math.exp(-u / 0.1)
    return (1 - foot) * math.exp(-(1.65 - 0.9 * math.exp(-n / 20)) * u**3)


def _fullness(size: int) -> float:
    """From 0.4 for a line of text to 1 for about 600 words, each doubling adding the same."""
    return 0.4 + 0.6 * min(1.0, math.log(max(size, 60) / 60) / math.log(4000 / 60))


# The leaflets


@dataclass(frozen=True)
class _Blade:
    """A leaflet's midrib and its two edges, each from the stalk to the leaflet's point."""

    rib: list[Point]
    upper: list[Point]
    lower: list[Point]
    length: float
    half: float  # half its width


Along = Callable[[float], float]  # a measure along a leaflet, from 0 at the stalk to 1


def _side_blade(base: Point, angle: float, length: float, half: float, hand: int) -> _Blade:
    """A sword fern's leaflet: toothed, curving to the tip, lopsided where it meets the stalk, with
    a thumb on its upper edge and the lower one cut away."""

    def above(s: float) -> float:
        thumb = 0.55 * math.exp(-(((s - 0.10) / 0.05) ** 2))
        return min(1, (s / 0.07) ** 0.6) + thumb / max(_narrowing(s), 0.1)

    def below(s: float) -> float:
        return math.sin(min(1, 0.1 + s / 0.24) * math.pi / 2)

    return _blade(base, angle, length, half, hand, 0.34, above, below)


def _tip(base: Point, angle: float, length: float, hand: int) -> _Blade:
    """The leaflet that ends a frond, the same on both sides."""

    def width(s: float) -> float:
        return math.sin(min(1, 0.2 + s / 0.42) * math.pi / 2)

    return _blade(base, angle, length, length * 0.095, hand, 0.12, width, width)


def _narrowing(s: float) -> float:
    """How a leaflet narrows to its point."""
    return (1 - s**2.6) ** 0.9 * (1 - 0.34 * s)


def _blade(
    base: Point,
    angle: float,
    length: float,
    half: float,
    hand: int,
    curl: float,
    above: Along,
    below: Along,
) -> _Blade:
    steps = 2 * max(9, min(30, int(length / 3.2)))
    teeth = max(9, int(length / 7))
    rib: list[Point] = []
    upper: list[Point] = []
    lower: list[Point] = []
    x, y = base
    for i in range(steps + 1):
        s = i / steps
        a = angle - hand * curl * s * s
        w = half * _narrowing(s)
        if 0.12 < s < 0.96:
            w *= 1 + 0.10 * ((s * teeth) % 1)
        nx, ny = math.sin(a) * hand, -math.cos(a) * hand
        up, down = w * above(s), w * below(s)
        rib.append((x, y))
        upper.append((x + nx * up, y + ny * up))
        lower.append((x - nx * down, y - ny * down))
        x += math.cos(a) * length / steps
        y += math.sin(a) * length / steps
    return _Blade(rib, upper, lower, length, half)


def _leaflet(b: _Blade, p: Part, pale: float) -> str:
    """Olive for upstream's words, violet for the person's, half of each when they changed
    upstream's. Spores in rows say the same without color: two rows, one, or none."""
    if p.whose == "yours":
        face, shade, rib = STAMP, STAMP_DEEP, _mix(STAMP, BOARD, 0.45)
    else:
        toward, by, *_ = traits(p.original or p.key)
        face = _mix(FROND, DRY if toward < 0.5 else FROND_DEEP, 0.3 * by)
        shade, rib = _mix(face, FROND_DEEP, 0.5), _mix(face, BOARD, 0.42)
    solid = p.whose == "changed"
    if solid:
        shade = STAMP
    face, shade, rib = (_mix(c, BOARD, pale) for c in (face, shade, rib))
    rows = {"upstream": [], "changed": [b.lower], "yours": [b.upper, b.lower]}[p.whose]
    return (
        f'<path d="{_outline(b.upper + b.lower[::-1])}" fill="{face}"/>'
        f'<path d="{_outline(b.rib + b.lower[::-1])}" fill="{shade}"'
        + ("/>" if solid else ' opacity=".5"/>')
        + f'<path d="{_line(b.rib[: int(len(b.rib) * 0.93)])}" fill="none" stroke="{rib}" '
        f'stroke-width="{max(0.8, b.half * 0.1):.2f}"/>'
        + "".join(_spores(b, edge) for edge in rows)
    )


def _spores(b: _Blade, edge: list[Point]) -> str:
    """One row of spores, halfway between the midrib and an edge, smaller toward the point."""
    count = max(2, int(b.length * 0.6 / max(6.5, b.half * 0.85)))
    dots = []
    for i in range(count):
        j = int((0.14 + 0.6 * (i + 0.5) / count) * (len(b.rib) - 1))
        (rx, ry), (ex, ey) = b.rib[j], edge[j]
        x, y = rx + (ex - rx) * 0.52, ry + (ey - ry) * 0.52
        radius = max(1.2, 0.24 * math.hypot(ex - rx, ey - ry))
        dots.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{radius:.1f}"/>')
    return f'<g fill="{_mix(STAMP, BOARD, 0.72)}">{"".join(dots)}</g>'


def _stub(at: Point, angle: float, size: float) -> list[Point]:
    x, y = at
    return [at, (x + math.cos(angle) * size, y + math.sin(angle) * size)]


def _twig(stub: list[Point], length: float) -> str:
    return (
        f'<path d="{_line(stub)}" stroke="{STALK}" '
        f'stroke-width="{max(1.4, length * 0.005):.1f}" stroke-linecap="round"/>'
    )


def _stem(stalk: _Stalk, length: float) -> list[Point]:
    """The outline of the stalk itself, thinner toward the tip."""
    steps = 50
    thick = max(1.6, length * 0.0085)
    left: list[Point] = []
    right: list[Point] = []
    for i in range(steps + 1):
        t = i / steps
        (x, y), a = stalk.at(t), stalk.heading(t)
        w = thick * (1 - 0.75 * t) * 0.8
        left.append((x - math.sin(a) * w, y + math.cos(a) * w))
        right.append((x + math.sin(a) * w, y - math.cos(a) * w))
    return left + right[::-1]


# Words, chance and paths


def _label(p: Part, skill: str) -> str:
    said = {
        "upstream": f"came with {skill}",
        "changed": f"came with {skill}, changed by you",
        "yours": "yours",
        "gone": f"came with {skill}, now gone",
    }
    return f"{p.key.removeprefix(FILE_PREFIX)}: {said[p.whose]}"


# What XML can't hold: control characters, half of a character pair, and two that aren't characters.
_NOT_TEXT = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def as_text(words: str) -> str:
    """A stranger's words as text in the picture, never as markup."""
    return escape(_NOT_TEXT.sub("\ufffd", words), {'"': "&quot;"})


def traits(*names: str) -> list[float]:
    """Numbers from 0 to 1 that a name always gives, in place of chance."""
    digest = hashlib.sha256("\0".join(names).encode("utf-8", "surrogatepass")).digest()
    return [int.from_bytes(digest[i : i + 4]) / 2**32 for i in range(0, 32, 4)]


def _mix(a: str, b: str, share: float) -> str:
    """Color `a` with `share` of `b` in it."""
    pairs = zip(bytes.fromhex(a[1:]), bytes.fromhex(b[1:]), strict=True)
    return "#" + "".join(f"{round(x + (y - x) * share):02x}" for x, y in pairs)


def _line(points: list[Point]) -> str:
    return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in points)


def _outline(points: list[Point]) -> str:
    return _line(points) + "Z"
