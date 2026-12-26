"""The compost heap: soil in a wooden bin, with a dry leaf on it for each part that was left out,
as many as fit."""

from dataclasses import astuple

from compostskills.garden.drawing import mix, placed, traits
from compostskills.garden.vegetables import KITS, Greens, Vegetable
from compostskills.whose import Part

_MOST = 40  # leaves: a bin holds no more before they hide each other
_DRY = ("#c2a65a", "#a9ad63", "#c08a4c")  # what fallen leaves have turned toward
_SLATS = ((-44, _LIGHT := "#b59a66"), (-27, "#a98d59"), (-10, _LIGHT))
_POST = "#8f7446"


def heap(left_out: list[tuple[str, Vegetable, Part]]) -> str:
    """The bin as an SVG picture, for each part left out with the name of its remix and what that
    grows as."""
    leaves = "".join(_leaf(i, *one) for i, one in enumerate(left_out[:_MOST]))
    slats = "".join(
        f'<rect x="-150" y="{y}" width="300" height="13" rx="2" fill="{color}"/>'
        for y, color in _SLATS
    )
    posts = "".join(
        f'<rect x="{x}" y="-58" width="12" height="62" rx="2" fill="{_POST}"/>' for x in (-154, 142)
    )
    return (
        '<svg class="bin" viewBox="-170 -108 340 114" aria-hidden="true">'
        '<path d="M-138 0C-120 -52 -62 -88 -4 -90S112 -56 138 0Z" fill="#33291d"/>'
        '<path d="M-120 0C-100 -40 -52 -66 0 -67S96 -42 122 0Z" fill="#4f3e29"/>'
        f"{leaves}{slats}{posts}</svg>"
    )


def _leaf(i: int, name: str, vegetable: Vegetable, p: Part) -> str:
    """A leaf where it fell. Each lies a golden share of the heap from the last, so a few are as
    well spread as many."""
    turn, tone, varied, deep, *_ = traits(name, p.key, str(i))
    across = -0.86 + 1.72 * ((i * 0.618) % 1)
    top = 74 * (1 - abs(across) ** 1.7)
    toward = _DRY[int(tone * len(_DRY))]
    dry = Greens(*(mix(c, toward, 0.72) for c in astuple(KITS[vegetable].greens)))
    leaf = KITS[vegetable].leaf(dry, varied)
    y = -14 - top * (0.6 + 0.4 * deep)
    return placed(leaf, across * 112, y, -50 + 100 * turn, 0.5 + 0.16 * tone).svg
