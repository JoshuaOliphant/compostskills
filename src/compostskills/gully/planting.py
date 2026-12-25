"""Where each fern stands in the gully.

Three banks face a stream. A fern's bank and side of the stream come from its number alone, and
its place from its own width and the widths of those between it and the stream. So a new fern moves
nobody, and one that grows only nudges the ones farther out. Everything is measured from the
middle of the stream, in the units ferns are drawn in.
"""

import math
from dataclasses import dataclass

from compostskills.fern import traits

BANKS = 3  # the one farthest behind is 0
_TURNS = (1, 0, 2)  # the bank each new fern goes to, over and over
_GROUND = (600.0, 725.0, 838.0)  # how far down each bank is where it meets the stream
_RISE = (70.0, 95.0, 85.0)  # how much higher it is farther out
_SHORE = (12.0, 84.0, 165.0)  # how far from the middle its first fern begins
_SHARE = 0.84  # of its width that a fern keeps to itself: neighbors' leaflets reach into the rest
_GAP = 8.0


@dataclass(frozen=True)
class Seedling:
    number: int  # its place in the order the remixes were made
    name: str
    width: float


@dataclass(frozen=True)
class Spot:
    bank: int
    x: float  # of its foot
    y: float


def plant(ferns: list[Seedling]) -> list[Spot]:
    """A spot for each fern. `ferns` are in the order of their numbers, which may have gaps."""
    taken = {(bank, side): _SHORE[bank] for bank in range(BANKS) for side in (-1, 1)}
    spots = []
    for f in ferns:
        turn, step = divmod(f.number, BANKS)
        bank, side = _TURNS[step], 1 if (turn + step) % 2 else -1
        room = f.width * _SHARE
        x = side * (taken[bank, side] + room / 2)
        taken[bank, side] += room + _GAP
        spots.append(Spot(bank, x, ground(bank, x) + 6 + 28 * traits(f.name, "gully")[0]))
    return spots


def ground(bank: int, x: float) -> float:
    """How far down the edge of a bank is, `x` from the middle of the stream."""
    rise = _RISE[bank] * min(1.25, abs(x) / 750) ** 1.7
    return _GROUND[bank] - rise - 7 * math.sin(x / 90 + bank * 2)
