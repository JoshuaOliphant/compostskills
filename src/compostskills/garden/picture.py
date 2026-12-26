"""One plant as a picture of its own: in a short bed, with its name, its sentence, and a key to the
marks it has. The picture carries its typeface, so its words fit the same on every computer."""

from compostskills.garden.beds import Planted
from compostskills.garden.drawing import as_text, num
from compostskills.garden.plant import Stem, alone, grow
from compostskills.garden.typeface import face, width, wrapped
from compostskills.garden.vegetables import Vegetable
from compostskills.garden.words import KEY, told

INK = "#1d261d"
_SKY, _GRASS, _PAPER = "#e2ebee", "#dfe6cd", "#fbfbf7"
_SOIL, _TAG = "#3b2d1d", "#fbf4e0"
_BOARD, _LIT, _DEEP = "#b8955f", "#cfae78", "#8f7044"

_EDGE = 28.0  # around everything
_NARROWEST = 420.0
_SIZE = 17  # of the words
_ROW = 24.0  # from one line of them to the next


def picture(p: Planted, vegetable: Vegetable) -> str:
    plant = grow(vegetable, p.skill, p.parts)
    wide = max(_NARROWEST, plant.box.width + 2 * _EDGE + 24)
    inside = wide - 2 * _EDGE
    ground = _EDGE - plant.box.top
    keys = {q.key for q in p.parts}
    stems = "".join(_stem(p, stem, keys) for stem in plant.stems)

    name = wrapped(p.name, _SIZE, inside - 48)
    board = 24 + _ROW * len(name)
    tag = max(width(row, _SIZE) for row in name) + 20
    foot = ground + 8 + board
    said = wrapped(p.said, _SIZE, inside)
    words = foot + 50
    key, high = _key(vegetable, {q.whose for q in p.parts}, inside, words + _ROW * len(said) + 4)
    middle = wide / 2 - (plant.box.left + plant.box.right) / 2
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {num(wide)} {num(high)}" role="img" '
        f'font-family="Bricolage Grotesque, sans-serif" font-size="{_SIZE}" fill="{INK}">'
        f"<title>{as_text(p.name)}</title><desc>{as_text(p.said)}</desc><style>{face()}</style>"
        f'<defs><linearGradient id="air" x2="0" y2="1"><stop stop-color="{_SKY}"/>'
        f'<stop offset="1" stop-color="{_GRASS}"/></linearGradient></defs>'
        + _panel(0, 0, wide, high, _PAPER)
        + _panel(0, 0, wide, foot + 16, "url(#air)")
        + _panel(_EDGE, ground - 4, inside, 20, _SOIL, 3)
        + f'<g transform="translate({num(middle)} {num(ground)})" fill="none">{stems}</g>'
        + _panel(_EDGE - 6, ground + 8, inside + 12, board, _DEEP, 3)
        + _panel(_EDGE - 6, ground + 8, inside + 12, board - 3, _LIT, 3)
        + _panel(_EDGE - 6, ground + 10, inside + 12, board - 5, _BOARD, 2)
        + _panel((wide - tag) / 2, ground + 18, tag, board - 21, _TAG, 3)
        + _lines(name, wide / 2, ground + 36, ' font-weight="600" text-anchor="middle"')
        + _lines(said, _EDGE, words)
        + f"{key}</svg>\n"
    )


def _panel(x: float, y: float, wide: float, high: float, color: str, round_: float = 0) -> str:
    corner = f' rx="{num(round_)}"' if round_ else ""
    return (
        f'<rect x="{num(x)}" y="{num(y)}" width="{num(wide)}" height="{num(high)}"{corner} '
        f'fill="{color}"/>'
    )


def _lines(rows: list[str], x: float, y: float, look: str = "") -> str:
    return "".join(
        f'<text x="{num(x)}" y="{num(y + _ROW * i)}"{look}>{as_text(row)}</text>'
        for i, row in enumerate(rows)
    )


def _stem(p: Planted, stem: Stem, keys: set[str]) -> str:
    here = [q for mark in stem.marks for q in mark.parts]
    marks = "".join(
        f"<g><title>{as_text(told(p.name, p.skill, mark.parts, here, keys).title)}</title>"
        f"{mark.svg}</g>"
        for mark in stem.marks
    )
    folder = "SKILL.md" if stem.folder is None else stem.folder
    return f'<g data-stem="{as_text(folder)}"><g class="bare">{stem.bare}</g>{marks}</g>'


def _key(vegetable: Vegetable, has: set[str], inside: float, top: float) -> tuple[str, float]:
    """What the marks this plant has mean, two to a line, and how far down the picture that goes."""
    shown = [one for one in KEY if one.whose in has]
    drawn = ""
    for i, one in enumerate(shown):
        x, y = _EDGE + i % 2 * inside / 2, top + i // 2 * 58
        mark, box = alone(vegetable, one.whose)
        k = min(46 / box.width, 40 / box.height)
        left = x + 23 - k * (box.left + box.right) / 2
        up = y + 20 - k * (box.top + box.bottom) / 2
        drawn += (
            f'<g transform="translate({num(left)} {num(up)}) scale({k:.3f})" fill="none">{mark}</g>'
            + _lines([one.mark], x + 58, y + 17, ' font-weight="700"')
            + _lines([one.means], x + 58, y + 37)
        )
    rows = (len(shown) + 1) // 2
    return f'<g data-key="">{drawn}</g>', top + 58 * rows + (_EDGE - 14)
