"""The four vegetables: what a leaf, a flower and a fruit of each look like.

The shape says what a part is, the same on all four: a leaf came with the skill, a flower on its
leaf is one the person edited, a fruit is one they wrote, a cut stem is one theirs leaves out.
Leaves point right from (0, 0), flowers stand on it, fruits hang from it. Every size and color here
was settled by looking, so look again after changing one.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, get_args

from compostskills.garden.drawing import Point, Shape, num

Vegetable = Literal["tomato", "pea", "pepper", "eggplant"]
VEGETABLES: tuple[Vegetable, ...] = get_args(Vegetable)


@dataclass(frozen=True)
class Greens:
    """The greens of a plant: a leaf's face, its lower half, its ribs, and the stems."""

    face: str
    shade: str
    rib: str
    stem: str


@dataclass(frozen=True)
class Kit:
    """All that makes one vegetable differ from another."""

    greens: Greens
    thick: float  # how thick its tall stem is
    staked: bool  # whether it climbs a cane
    leaf: Callable[[Greens, float], Shape]  # its second argument, 0 to 1, varies it a little
    flower: Callable[[], Shape]
    fruit: Callable[[float], Shape]  # its argument is how long the fruit is
    tip: Callable[[Greens], Shape]  # how a stem ends


# Leaves


def _oval(x: float, y: float, long: float, wide: float, turn: float, c: Greens) -> str:
    """One simple leaf, or one of the small ones that make up a larger."""
    a, b, w = num(long * 0.18), num(long * 0.66), wide
    top = f"C{a} {num(-w * 0.78)} {b} {num(-w * 0.72)} {num(long)} 0"
    low = f"C{b} {num(w * 0.72)} {a} {num(w * 0.78)} 0 0Z"
    return (
        f'<g transform="translate({num(x)} {num(y)}) rotate({num(turn)})">'
        f'<path d="M0 0{top}{low}" fill="{c.face}"/>'
        f'<path d="M{num(long)} 0{low}" fill="{c.shade}" opacity=".55"/>'
        f'<path d="M1 0H{num(long * 0.9)}" stroke="{c.rib}" stroke-width=".9"/></g>'
    )


_LOBES = ((0, 0), (0.12, 0.7), (0.22, 0.55), (0.34, 1.1), (0.46, 0.74), (0.58, 0.98), (0.7, 0.55))
_LOBES_END = ((0.82, 0.52), (1, 0))


def _lobed(x: float, y: float, long: float, turn: float, c: Greens) -> str:
    """One of the small leaves that make up a tomato's, with its ragged edge."""
    half = [(p * long, q * long * 0.34) for p, q in _LOBES + _LOBES_END]
    ring = [(px, -py) for px, py in half] + half[-2:0:-1]

    def path(points: list[Point]) -> str:
        return "M" + "L".join(f"{num(px)} {num(py)}" for px, py in points) + "Z"

    return (
        f'<g transform="translate({num(x)} {num(y)}) rotate({num(turn)})" stroke-linejoin="round">'
        f'<path d="{path(ring)}" fill="{c.face}" stroke="{c.face}" stroke-width="2.4"/>'
        f'<path d="{path(half)}" fill="{c.shade}" opacity=".55"/>'
        f'<path d="M0 0H{num(long * 0.86)}" stroke="{c.rib}" stroke-width=".9"/></g>'
    )


def _tendril(x: float, y: float, turn: float, k: float, color: str) -> str:
    return (
        f'<path transform="translate({num(x)} {num(y)}) rotate({num(turn)}) scale({k:.2f})" '
        'd="M0 0C8 -2 15 -9 22 -7C29 -5 28 4 22 4C17 4 17 -2 21 -2" fill="none" '
        f'stroke="{color}" stroke-width="1.3" stroke-linecap="round"/>'
    )


def _tomato_leaf(c: Greens, varied: float) -> Shape:
    j = (varied - 0.5) * 10
    return Shape(
        f'<path d="M0 0Q26 -9 44 -4" stroke="{c.stem}" stroke-width="2.2" fill="none"/>'
        + _lobed(15, -5, 21, -62 + j, c)
        + _lobed(17, -4, 20, 56 + j, c)
        + _lobed(30, -7, 22, -52 + j, c)
        + _lobed(31, -5, 21, 50 + j, c)
        + _lobed(41, -4.5, 27, 4 + j, c),
        ((0, 1), (0, -4), (14, -28), (48, -30), (71, -10), (71, 4), (48, 17), (24, 18)),
    )


def _pea_leaf(c: Greens, varied: float) -> Shape:
    j = (varied - 0.5) * 8
    return Shape(
        f'<path d="M0 0Q24 -5 47 -3" stroke="{c.stem}" stroke-width="1.9" fill="none"/>'
        + _tendril(46, -3, -24 + j, 0.95, c.stem)
        + _tendril(44, -3, 22 + j, 0.7, c.stem)
        + _oval(17, -3.5, 25, 15, -58 + j, c)
        + _oval(17, -3, 25, 15, 50 + j, c)
        + _oval(35, -4, 22, 13, -50 + j, c)
        + _oval(35, -3.5, 22, 13, 44 + j, c),
        ((0, 1), (0, -4), (18, -30), (58, -28), (74, -18), (72, -2), (62, 15), (34, 21), (18, 17)),
    )


def _pepper_leaf(c: Greens, varied: float) -> Shape:
    j = (varied - 0.5) * 10
    return Shape(
        f'<path d="M0 0Q14 -5 24 -4" stroke="{c.stem}" stroke-width="2.2" fill="none"/>'
        + _oval(9, -4, 24, 13, -58 + j, c)
        + _oval(11, -3, 23, 13, 52 + j, c)
        + _oval(22, -4, 44, 24, 2 + j, c),
        ((0, 1), (0, -4), (8, -26), (28, -28), (56, -20), (67, -8), (66, 4), (44, 14), (18, 20)),
    )


_EGGPLANT_EDGE = (
    "M12 -2C12 -16 24 -25 36 -21C45 -22 52 -16 58 -14C61 -8 66 -5 71 1"
    "C62 4 60 9 54 11C48 17 40 16 34 19C24 21 13 13 12 -2Z"
)
_EGGPLANT_LOW = "M12 -2C13 13 24 21 34 19C40 16 48 17 54 11C60 9 62 4 71 1Z"
_EGGPLANT_VEINS = "M24 -.5l9 -13M37 -.3l9 -11M49 0l7 -7M24 -.5l9 12M37 -.3l9 10"


def _eggplant_leaf(c: Greens, varied: float) -> Shape:
    del varied  # its edge is uneven enough
    return Shape(
        f'<path d="M0 0L14 -2" stroke="{c.stem}" stroke-width="2.4"/>'
        f'<path d="{_EGGPLANT_EDGE}" fill="{c.face}"/>'
        f'<path d="{_EGGPLANT_LOW}" fill="{c.shade}" opacity=".5"/>'
        f'<path d="M12 -2Q40 -3 67 1" stroke="{c.rib}" stroke-width="1.3" fill="none"/>'
        f'<path d="{_EGGPLANT_VEINS}" stroke="{c.rib}" stroke-width=".8"/>',
        ((0, 1), (0, -2), (12, -14), (24, -23), (46, -23), (60, -14), (71, 1), (54, 14), (28, 20)),
    )


# Flowers


def _petals(d: str, count: int, look: str) -> str:
    turns = (360 // count * i for i in range(count))
    return "".join(f'<path transform="rotate({a})" d="{d}" {look}/>' for a in turns)


def _star(stem: str, petals: str, heart: str) -> Shape:
    """A flower that opens flat, on its own short stem."""
    return Shape(
        f'<path d="M0 0Q-1 -5 0 -11" stroke="{stem}" stroke-width="2" fill="none"/>'
        f'<g transform="translate(0 -15)">{petals}<circle r="4" fill="{heart}"/></g>',
        ((-15, -15), (-10, -30), (10, -30), (15, -15), (10, -2), (0, 0), (-10, -2)),
    )


def _tomato_flower() -> Shape:
    d = "M0 0C-3.8 -5 -2.6 -11 0 -14.5C2.6 -11 3.8 -5 0 0Z"
    return _star("#6b8b4c", _petals(d, 5, 'fill="#f2c230"'), "#d99a1c")


def _pepper_flower() -> Shape:
    d = "M0 0C-6 -4 -5 -12 0 -15C5 -12 6 -4 0 0Z"
    look = 'fill="#fffdf4" stroke="#b9bfa4" stroke-width=".8"'
    return _star("#5f8a45", _petals(d, 6, look), "#8aa84c")


def _eggplant_flower() -> Shape:
    petals = _petals("M0 0C-7 -3 -7 -11 0 -15C7 -11 7 -3 0 0Z", 5, 'fill="#a994d6"')
    veins = _petals("M0 -2V-11", 5, 'stroke="#5b3f87" stroke-width=".9"')
    return _star("#64805a", petals + veins, "#f0c53c")


def _pea_flower() -> Shape:
    wings = (
        "M0 3C-17 5 -23 -9 -17 -19C-12 -27 -3 -25 0 -18C3 -25 12 -27 17 -19C23 -9 17 5 0 3Z",
        "M0 1V-17M-3 0Q-11 -5 -12 -17M3 0Q11 -5 12 -17",
        "M0 2C-11 5 -14 -5 -8 -11C-3 -13 0 -7 0 -3C0 -7 3 -13 8 -11C14 -5 11 5 0 2Z",
        "M-3.4 1.5C-3 -4 3 -4 3.4 1.5C2 4 -2 4 -3.4 1.5Z",
        "M-5 2C-4 6 4 6 5 2L2 3L0 1L-2 3Z",
    )
    return Shape(
        '<path d="M0 0Q-2 -6 0 -11" stroke="#7fa070" stroke-width="1.8" fill="none"/>'
        f'<g transform="translate(0 -12)"><path d="{wings[0]}" fill="#f7dbe6"/>'
        f'<path d="{wings[1]}" stroke="#dba9bf" stroke-width=".8" fill="none"/>'
        f'<path d="{wings[2]}" fill="#d6779b"/><path d="{wings[3]}" fill="#fff6f0"/>'
        f'<path d="{wings[4]}" fill="#527a52"/></g>',
        (
            (-21, -18),
            (-18, -34),
            (-8, -38),
            (8, -38),
            (18, -34),
            (21, -18),
            (12, -8),
            (0, 0),
            (-12, -8),
        ),
    )


# Fruits


def _tomato_fruit(long: float) -> Shape:
    r = 8 + (long - 34) * 0.16
    R, n = num(r), num
    shade = (
        f"M{n(r * 0.35)} {n(-r * 0.93)}A{R} {R} 0 0 1 {n(-r * 0.6)} {n(r * 0.8)}"
        f"A{n(r * 1.25)} {n(r * 1.25)} 0 0 0 {n(r * 0.35)} {n(-r * 0.93)}Z"
    )
    return Shape(
        '<path d="M0 -1Q4 3 0 8" stroke="#6b8b4c" stroke-width="2" fill="none"/>'
        f'<g transform="translate(0 {n(8 + r)})"><circle r="{R}" fill="#c8412b"/>'
        f'<path d="{shade}" fill="#9c2c1e" opacity=".55"/>'
        f'<ellipse cx="{n(-r * 0.4)}" cy="{n(-r * 0.35)}" rx="{n(r * 0.2)}" ry="{n(r * 0.3)}" '
        'fill="#ef8c74" opacity=".9"/>'
        f'<path transform="translate(0 {n(-r * 0.92)}) scale({r / 11:.2f})" '
        'd="M0 -2L3 1L10 0L4 4L5 9L0 5L-5 9L-4 4L-10 0L-3 1Z" fill="#3d6430"/></g>',
        (
            (-r, 5),
            (r, 5),
            (r + 1, 8 + r),
            (r * 0.7, 9 + 2 * r),
            (-r * 0.7, 9 + 2 * r),
            (-r - 1, 8 + r),
        ),
    )


def _pea_pod(long: float) -> Shape:
    w, n = 7.6, num
    right = f"C{w} 8 {n(w * 1.25)} {n(long * 0.3)} {n(w * 1.1)} {n(long * 0.62)}"
    end = f"C{n(w * 0.95)} {n(long * 0.86)} 3 {n(long)} -1.5 {n(long + 3)}"
    left = (
        f"C-2 {n(long * 0.95)} {n(-w * 0.95)} {n(long * 0.84)} {n(-w * 0.9)} {n(long * 0.55)}"
        f"C{n(-w * 0.9)} {n(long * 0.28)} {n(-w * 0.7)} 8 0 6Z"
    )
    count = max(3, round((long - 14) / 9.5))
    room = (long - 20) / count
    peas = "".join(
        f'<ellipse cx=".6" cy="{n(12 + room * (i + 0.5))}" '
        f'rx="{n(4.9 - 1.3 * abs(i - (count - 1) / 2) / count)}" ry="{n(min(4.4, room * 0.46))}"/>'
        for i in range(count)
    )
    return Shape(
        '<path d="M0 -1V7" stroke="#7fa070" stroke-width="2"/>'
        f'<path d="M0 6{right}{end}{left}" fill="#5b3f87"/>'
        f'<path d="M0 6{right}{end}C5 {n(long * 0.7)} 5 {n(long * 0.3)} 0 6Z" fill="#402a63"/>'
        f'<g fill="#8468b4">{peas}</g>'
        '<path d="M-6 9C-6 3 -2 2 0 2S6 3 6 9L3 6.5L0 9.5L-3 6.5Z" fill="#527a52"/>',
        ((-7, 0), (7, 0), (10, long * 0.5), (5, long * 0.95), (-1.5, long + 4), (-8, long * 0.6)),
    )


def _curve(start: Point, *bends: tuple[float, float, float, float, float, float]) -> str:
    """A closed outline: from `start`, each bend as its two handles and its end."""
    bent = "".join("C" + " ".join(map(num, bend)) for bend in bends)
    return f"M{num(start[0])} {num(start[1])}{bent}Z"


def _pepper_fruit(long: float) -> Shape:
    long *= 0.86
    w, n = long * 0.36, num
    body = _curve(
        (-w * 0.45, 8),
        (-w * 1.1, 7, -w * 1.15, long * 0.45, -w * 0.8, long * 0.86),
        (-w * 0.6, long * 1.04, -w * 0.15, long * 0.98, 0, long * 0.93),
        (w * 0.15, long * 0.98, w * 0.6, long * 1.04, w * 0.8, long * 0.86),
        (w * 1.15, long * 0.45, w * 1.1, 7, w * 0.45, 8),
    )
    shade = _curve(
        (w * 0.3, 10),
        (w * 0.6, long * 0.4, w * 0.5, long * 0.7, w * 0.2, long * 0.95),
        (w * 0.6, long * 1.03, w * 0.9, long * 0.8, w * 0.98, long * 0.5),
        (w * 1.05, long * 0.25, w * 0.8, 8, w * 0.3, 10),
    )
    shine = f"M{n(-w * 0.5)} {n(long * 0.3)}Q{n(-w * 0.72)} {n(long * 0.5)} "
    shine += f"{n(-w * 0.55)} {n(long * 0.7)}"
    cap = f"M{n(-w * 0.6)} 9Q0 3 {n(w * 0.6)} 9Q0 13 {n(-w * 0.6)} 9Z"
    half = ((4, -2), (w * 1.05, 10), (w, long * 0.8), (w * 0.5, long + 1))
    return Shape(
        '<path d="M0 -2Q3 2 0 8" stroke="#4d7a35" stroke-width="3.4" fill="none"/>'
        f'<path d="{body}" fill="#e8892b"/><path d="{shade}" fill="#bd6114" opacity=".75"/>'
        f'<path d="{shine}" stroke="#ffc98a" stroke-width="{n(w * 0.2)}" stroke-linecap="round" '
        f'fill="none"/><path d="{cap}" fill="#4d7a35"/>',
        half + tuple((-x, y) for x, y in half),
    )


def _eggplant_fruit(long: float) -> Shape:
    w, n = long * 0.27, num
    right = (w * 0.7, long * 0.3, w, long * 0.55, w, long * 0.72)
    end = (w, long * 0.92, w * 0.5, long, 0, long)
    body = _curve(
        (5, 7),
        right,
        end,
        (-w * 0.5, long, -w, long * 0.92, -w, long * 0.72),
        (-w, long * 0.55, -w * 0.7, long * 0.3, -5, 7),
    )
    shade = _curve((3, 7), right, end, (w * 0.5, long * 0.8, w * 0.4, long * 0.4, 3, 7))
    shine = f"M{n(-w * 0.45)} {n(long * 0.42)}Q{n(-w * 0.72)} {n(long * 0.6)} "
    shine += f"{n(-w * 0.6)} {n(long * 0.76)}"
    half = ((4, -1), (9, 6), (w + 1, long * 0.6), (w * 0.8, long), (0, long + 1))
    return Shape(
        '<path d="M0 -1V6" stroke="#64805a" stroke-width="3"/>'
        f'<path d="{body}" fill="#5b3f87"/><path d="{shade}" fill="#402a63"/>'
        f'<path d="{shine}" stroke="#9f86cc" stroke-width="{n(max(1.6, w * 0.17))}" '
        'stroke-linecap="round" fill="none"/>'
        '<path d="M-7 5C-4 1 4 1 7 5L8 13L4 9.5L0 14L-4 9.5L-8 13Z" fill="#5a7a4c"/>',
        half + tuple((-x, y) for x, y in half),
    )


# What isn't a leaf, a flower or a fruit


def _bud(c: Greens) -> Shape:
    """A stem ends in a closed bud: too small and too round to be taken for a leaf."""
    return Shape(
        f'<path d="M-3.4 1C-6 -4 -3.4 -10 0 -12C3.4 -10 6 -4 3.4 1Z" fill="{c.shade}"/>'
        f'<path d="M0 -11V-3" stroke="{c.rib}" stroke-width=".9"/>',
        ((-6, 1), (-5, -9), (0, -12), (5, -9), (6, 1)),
    )


def _curl(c: Greens) -> Shape:
    """A pea's stem ends in tendrils, looking for something to climb."""
    return Shape(
        _tendril(0, 0, -72, 1, c.stem) + _tendril(0, 0, -118, 0.8, c.stem),
        ((-4, 1), (-20, -14), (-14, -22), (4, -29), (14, -26), (14, -14), (3, 1)),
    )


def cut_stem(count: int, c: Greens) -> Shape:
    """A side stem with its end cut off. More ends where more parts were left out side by side."""
    arms = [(25, -11, -22)]
    if count > 1:
        arms.append((17, -21, -58))
    if count > 3:
        arms.append((20, 3, 12))
    branches = "".join(
        f'<path d="M0 0Q8 -4 {x} {y}" stroke="{c.shade}" stroke-width="5.4" fill="none"/>'
        for x, y, _ in arms
    )
    faces = "".join(
        f'<ellipse transform="translate({x} {y}) rotate({turn})" rx="2.4" ry="4.4" '
        'fill="#f0dcaa" stroke="#7a5a30" stroke-width="1.1"/>'
        for x, y, turn in arms
    )
    hull = ((0, 3), (-2, -3), (11, -24), (22, -25), (29, -16), (29, -6), (24, 8), (17, 8))
    return Shape(branches + faces, hull)


KITS: dict[Vegetable, Kit] = {
    "tomato": Kit(
        Greens("#557f3f", "#3d6430", "#9dbb7f", "#6b8b4c"),
        4.6,
        True,
        _tomato_leaf,
        _tomato_flower,
        _tomato_fruit,
        _bud,
    ),
    "pea": Kit(
        Greens("#6d9267", "#527a52", "#a9c49b", "#7fa070"),
        2.8,
        True,
        _pea_leaf,
        _pea_flower,
        _pea_pod,
        _curl,
    ),
    "pepper": Kit(
        Greens("#4f8a4a", "#386b36", "#a5cb95", "#5f8a45"),
        4.8,
        True,
        _pepper_leaf,
        _pepper_flower,
        _pepper_fruit,
        _bud,
    ),
    "eggplant": Kit(
        Greens("#6b8f5c", "#4d7148", "#a9c197", "#64805a"),
        5,
        False,
        _eggplant_leaf,
        _eggplant_flower,
        _eggplant_fruit,
        _bud,
    ),
}
