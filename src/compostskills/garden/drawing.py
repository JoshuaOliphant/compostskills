"""What everything drawn in the garden shares: shapes that know how far they reach, names made safe
to draw, and small differences that come from a name in place of chance."""

import hashlib
import math
import re
from dataclasses import dataclass
from xml.sax.saxutils import escape

Point = tuple[float, float]


@dataclass(frozen=True)
class Shape:
    """A piece of a drawing, and points that no part of it goes outside of."""

    svg: str
    hull: tuple[Point, ...]


@dataclass(frozen=True)
class Box:
    """Left, top, right and bottom."""

    left: float
    top: float
    right: float
    bottom: float

    @property
    def width(self) -> float:
        return self.right - self.left

    @property
    def height(self) -> float:
        return self.bottom - self.top


def around(points: list[Point], room: float = 0) -> Box:
    """The smallest box that holds `points`, and `room` more on every side."""
    xs, ys = [x for x, _ in points], [y for _, y in points]
    return Box(min(xs) - room, min(ys) - room, max(xs) + room, max(ys) + room)


def placed(shape: Shape, x: float, y: float, turn: float = 0, k: float = 1, hand: int = 1) -> Shape:
    """`shape` moved to a place, turned by `turn` degrees and `k` times its size. A `hand` of -1
    mirrors it, before it is turned."""
    a = math.radians(turn)
    cos, sin = math.cos(a) * k, math.sin(a) * k
    hull = tuple(
        (x + cos * hand * px - sin * py, y + sin * hand * px + cos * py) for px, py in shape.hull
    )
    move = f"translate({num(x)} {num(y)})"
    if turn:
        move += f" rotate({num(turn)})"
    if k != 1 or hand != 1:
        move += f" scale({k * hand:.3f} {k:.3f})"
    return Shape(f'<g transform="{move}">{shape.svg}</g>', hull)


def num(value: float) -> str:
    """A number as short as it can be written to a tenth."""
    return (
        f"{value:.1f}".rstrip("0").rstrip(".").replace("-0", "0")
        if abs(value) < 0.05
        else (f"{value:.1f}".rstrip("0").rstrip("."))
    )


def line(points: list[Point]) -> str:
    return "M" + "L".join(f"{num(x)} {num(y)}" for x, y in points)


def mix(a: str, b: str, share: float) -> str:
    """Color `a` with `share` of `b` in it."""
    pairs = zip(bytes.fromhex(a[1:]), bytes.fromhex(b[1:]), strict=True)
    return "#" + "".join(f"{round(x + (y - x) * share):02x}" for x, y in pairs)


# What XML can't hold: control characters, half of a character pair, and two that aren't characters.
_NOT_TEXT = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def as_text(words: str) -> str:
    """A stranger's words as text in the drawing or the page, never as markup."""
    return escape(shown(words), {'"': "&quot;"})


def shown(words: str) -> str:
    """The words with a mark for each character that a page can't hold."""
    return _NOT_TEXT.sub("\ufffd", words)


def traits(*names: str) -> list[float]:
    """Numbers from 0 to 1 that a name always gives, in place of chance."""
    digest = hashlib.sha256("\0".join(names).encode("utf-8", "surrogatepass")).digest()
    return [int.from_bytes(digest[i : i + 4]) / 2**32 for i in range(0, 32, 4)]
