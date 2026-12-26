"""One plant: a skill's parts and a vegetable in, the drawn plant and how much room it takes out.

SKILL.md is the tallest stem, with its parts from the ground up. Each folder of other files is a
smaller stem beside it. A plant stands on (0, 0), and the same parts always draw the same plant.
This module reads no files and knows no command.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass

from compostskills.garden.drawing import (
    Box,
    Point,
    Shape,
    around,
    as_text,
    line,
    mix,
    num,
    placed,
    traits,
)
from compostskills.garden.vegetables import KITS, Greens, Vegetable, cut_stem
from compostskills.whose import Part, stem_of

# A plant is never wider than this, so that it fits the smallest phone at the size all plants
# have there.
WIDEST = 420.0
_SIDE_SCALE = 0.56  # how large a small stem and its leaves are beside the tall one
_CUT_ROOM = 0.62  # of the room a leaf takes along its stem
_AIR = "#f6f6f1"  # what the smaller stems are paler toward
_CANE = "#b59a66"


@dataclass(frozen=True)
class Mark:
    """A leaf, a leaf with its flower, a fruit or a cut stem, where it grows."""

    parts: list[Part]  # the one part it is, or every part that was left out side by side
    svg: str


@dataclass(frozen=True)
class Stem:
    folder: str | None  # as `stem_of` gives it
    bare: str  # the stem itself, as SVG
    marks: list[Mark]  # from the ground up

    def svg(self, told: Callable[[Mark, list[Part]], str]) -> str:
        """The stem as a group, each mark in a group of its own. `told` gives what goes on the
        group of a mark and inside it before the drawing, from it and every part on the stem."""
        here = [p for mark in self.marks for p in mark.parts]
        marks = "".join(f"<g{told(mark, here)}{mark.svg}</g>" for mark in self.marks)
        name = as_text("SKILL.md" if self.folder is None else self.folder)
        return f'<g data-stem="{name}"><g class="bare">{self.bare}</g>{marks}</g>'


@dataclass(frozen=True)
class Plant:
    stems: list[Stem]  # from the one farthest behind to SKILL.md's in front
    box: Box

    def walk(self) -> list[Mark]:
        """Its marks in the order a person goes along them: up SKILL.md's stem, then up the others,
        the nearest first."""
        return [mark for stem in reversed(self.stems) for mark in stem.marks]


def grow(vegetable: Vegetable, skill: str, parts: list[Part]) -> Plant:
    """The plant of a remix of `skill`."""
    stems: dict[str | None, list[Part]] = {None: []}
    for p in parts:
        stems.setdefault(stem_of(p.key), []).append(p)
    main = _side_by_side(stems.pop(None))
    # The fullest folder stands nearest. Only parts the skill came with count, so a new file of the
    # person's doesn't make two stems trade places.
    order = sorted(stems, key=lambda f: (-sum(p.original is not None for p in stems[f]), f or ""))
    folders = [(folder, _side_by_side(stems[folder])) for folder in order]

    tall = _height(_room(main))
    heights = [
        min(_height(_room(runs)) * _SIDE_SCALE, max(tall * 0.8, 60 + 3.2 * _room(runs)))
        for _, runs in folders
    ]
    tall = max([tall, *(h * 1.12 for h in heights)])  # SKILL.md's is always the tallest

    first = 1 if traits(skill)[0] < 0.5 else -1
    ranks = math.ceil(len(folders) / 2)
    drawn: list[tuple[Stem, list[Point]]] = []
    for i, ((folder, runs), height) in enumerate(zip(folders, heights, strict=True)):
        side, rank = first * (1 if i % 2 else -1), i // 2 + 1
        foot = rank * min(26, 104 / ranks)
        lean = 0.25 + min(0.05 * rank, 0.22 * rank / ranks)
        lean = min(lean, (WIDEST / 2 - 56 - foot) / height)
        shape = _Line(side * foot, side * lean, height, traits(skill, folder or ""), _SIDE_SCALE)
        drawn.append(_stem(vegetable, folder, runs, shape, side))
    upright = _Line(0, 0, tall, traits(skill, ""), 1)
    drawn = [*reversed(drawn), _stem(vegetable, None, main, upright, first)]
    points = [point for _, hull in drawn for point in hull]
    return Plant([stem for stem, _ in drawn], around(points, 3))


def alone(vegetable: Vegetable, whose: str) -> tuple[str, Box]:
    """One mark by itself, for the key."""
    kit = KITS[vegetable]
    leaf = kit.leaf(kit.greens, 0.5)
    if whose == "yours":
        fruit = placed(kit.fruit(46), 0, 0, -14, 1.5 if vegetable == "tomato" else 1)
        return fruit.svg, around(list(fruit.hull), 1)
    if whose == "gone":
        color, end = kit.greens.stem, cut_stem(1, kit.greens)
        stem = f'<path d="M-3 14Q-1 -4 0 -26" stroke="{color}" stroke-width="4.4" fill="none"/>'
        return stem + end.svg, around([(-5, 14), (2, -26), *end.hull], 1)
    if whose == "changed":
        small, flower = placed(leaf, 0, 0, 0, 0.8), kit.flower()
        return small.svg + flower.svg, around([*small.hull, *flower.hull], 1)
    return leaf.svg, around(list(leaf.hull), 1)


def _side_by_side(parts: list[Part]) -> list[list[Part]]:
    """The parts of one stem, with those left out next to each other taken together."""
    runs: list[list[Part]] = []
    for p in parts:
        if p.whose == "gone" and runs and runs[-1][0].whose == "gone":
            runs[-1].append(p)
        else:
            runs.append([p])
    return runs


def _taken(run: list[Part]) -> float:
    return _CUT_ROOM if run[0].whose == "gone" else 1


def _room(runs: list[list[Part]]) -> float:
    return sum(map(_taken, runs))


def _height(room: float) -> float:
    """Tall quickly at first, then steadily, so a leaf has room on a stem of any length."""
    return 84 + 400 * (1 - math.exp(-room / 10.5)) + 8 * max(0, room - 14)


@dataclass(frozen=True)
class _Line:
    """Where a stem goes: from its foot, leaning, with a sway of its own."""

    foot: float
    lean: float
    height: float
    traits: list[float]
    scale: float

    def at(self, u: float) -> Point:
        """The point at `u`, 0 at the ground and 1 at the tip."""
        sway = (self.traits[1] - 0.5) * 15 * self.scale
        wave = math.sin(u * 3.3 + self.traits[2] * 6) * sway * u**0.6
        return self.foot + self.lean * self.height * u + wave, -self.height * u


def _stem(
    vegetable: Vegetable, folder: str | None, runs: list[list[Part]], at: _Line, first: int
) -> tuple[Stem, list[Point]]:
    """One stem with its marks on alternate sides, and the points it reaches to."""
    kit, k = KITS[vegetable], at.scale
    greens = kit.greens if folder is None else _paler(kit.greens)
    tip = placed(kit.tip(greens), *at.at(1), 0, k)
    hull = [(at.foot - 4, 0), (at.foot + 4, 0), *tip.hull]
    bare = ""
    if kit.staked:
        x, y = at.at(1)
        bare = (
            f'<path d="M{num(at.foot - 3 * k)} 3L{num(x + 3)} {num(y - 14 * k)}" stroke="{_CANE}" '
            f'stroke-width="{num(3 * k)}" stroke-linecap="round"/>'
        )
        hull.append((x + 5, y - 16 * k))
    bare += (
        f'<path d="{line([at.at(i / 30) for i in range(31)])}" fill="none" '
        f'stroke="{greens.stem}" stroke-width="{num(kit.thick * k)}" stroke-linecap="round"/>'
    )
    bare += tip.svg

    total = max(_room(runs), 1)
    # high enough that no leaf lies on the soil, or that a fruit hangs clear of the one above it
    fruited = any(run[0].whose == "yours" for run in runs[:2])
    low = max(0.13, (48 if fruited else 21) * k / at.height)
    gap = at.height * (1 - low) / total / k
    size = k * min(1, 0.5 + gap / 48)  # leaves are smaller where they are many
    marks: list[Mark] = []
    along, hand = 0.0, first
    for run in runs:
        u = min(1, low + (1 - low) * (along + 0.2) / max(total - 0.15, 0.9))
        along += _taken(run)
        shape = _mark(vegetable, greens, run, at.at(u), hand, u, k, size)
        marks.append(Mark(run, shape.svg))
        hull += shape.hull
        hand = -hand
    return Stem(folder, bare, marks), hull


def _paler(c: Greens) -> Greens:
    return Greens(*(mix(color, _AIR, 0.2) for color in (c.face, c.shade, c.rib, c.stem)))


def _mark(
    vegetable: Vegetable,
    c: Greens,
    run: list[Part],
    at: Point,
    hand: int,
    u: float,
    k: float,
    size: float,
) -> Shape:
    kit, p, (x, y) = KITS[vegetable], run[0], at
    if p.whose == "gone":
        return _of_kind("cut", placed(cut_stem(len(run), c), x, y, 0, k**0.7, hand))
    a, b, turn, *_ = traits(p.original or p.key)
    if p.whose == "yours":
        long, shrunk = (34 + 34 * _fullness(p.words)) * k**0.7, k**0.3
        fx = x + hand * (21 + 5 * b) * k
        fy = min(y - 6 * k, -(long + 12) * shrunk - 1)  # clear of the soil
        fruit = _of_kind("fruit", placed(kit.fruit(long), fx, fy, -hand * (8 + 8 * turn), shrunk))
        stalk = _stalk(x, y, (hand * 12 * k, -14 * k), (fx - x, fy - y), c.stem, 2 * k)
        return Shape(stalk + fruit.svg, fruit.hull)
    tilt = hand * (-26 - 12 * u + (a - 0.5) * 12)
    leaf = placed(kit.leaf(c, b), x, y, tilt, size * _fullness(p.words), hand)
    leaf = _of_kind("leaf", leaf)
    if p.whose == "upstream":
        return leaf
    flower = placed(kit.flower(), x + hand * 8 * k, y - 15 * k, hand * 14, 0.62 + 0.38 * k)
    flower = _of_kind("flower", flower)
    stalk = _stalk(x, y, (hand * 5 * k, -9 * k), (hand * 8 * k, -16 * k), c.stem, 1.8 * k)
    return Shape(leaf.svg + stalk + flower.svg, leaf.hull + flower.hull)


def _of_kind(kind: str, shape: Shape) -> Shape:
    return Shape(shape.svg.replace("<g ", f'<g class="{kind}" ', 1), shape.hull)


def _stalk(x: float, y: float, bend: Point, end: Point, color: str, thick: float) -> str:
    return (
        f'<path d="M{num(x)} {num(y)}q{num(bend[0])} {num(bend[1])} {num(end[0])} {num(end[1])}" '
        f'stroke="{color}" stroke-width="{num(thick)}" fill="none"/>'
    )


def _fullness(words: int | None) -> float:
    """From 0.4 for a few words to 1 for about 600, each doubling adding the same."""
    return 0.4 + 0.6 * min(1.0, math.log(max(words or 0, 10) / 10) / math.log(60))
