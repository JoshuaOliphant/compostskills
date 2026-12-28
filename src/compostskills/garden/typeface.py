"""The garden's typeface, carried inside each page and picture so that neither asks for anything."""

import base64
from functools import cache
from importlib import resources


@cache
def face() -> str:
    """Bricolage Grotesque as a CSS rule that holds the font itself."""
    data = (resources.files(__package__) / "bricolage-grotesque.woff2").read_bytes()
    font = base64.b64encode(data).decode("ascii")
    return (
        '@font-face{font-family:"Bricolage Grotesque";font-weight:200 800;'
        f'src:url("data:font/woff2;base64,{font}") format("woff2")}}'
    )


# How wide each character from " " to "~" is, in thousandths of the size of the text. Each is its
# width in plain text or in a name's bold, whichever is more.
# fmt: off
_WIDTHS = (
    254, 279, 339, 619, 635, 962, 757, 168, 313, 303, 416, 522, 180, 345, 214, 357,
    660, 334, 593, 601, 609, 605, 652, 501, 651, 646, 226, 204, 522, 522, 522, 417,
    970, 684, 674, 675, 695, 610, 585, 713, 716, 285, 366, 677, 509, 924, 762, 719,
    638, 721, 669, 646, 561, 723, 666, 971, 675, 620, 565, 319, 349, 309, 559, 590,
    283, 577, 628, 560, 627, 575, 389, 595, 619, 268, 274, 575, 265, 929, 619, 606,
    628, 627, 422, 539, 388, 610, 559, 845, 551, 596, 513, 355, 265, 337, 522,
)
# fmt: on


def width(words: str, size: float) -> float:
    """How wide `words` are, never less than they are: pictures break their own lines."""
    return size * sum(_WIDTHS[ord(c) - 32] if " " <= c <= "~" else 1000 for c in words) / 1000


def wrapped(words: str, size: float, room: float) -> list[str]:
    """`words` in lines no wider than `room`, broken at spaces, after hyphens, or, in a name longer
    than a line, anywhere."""
    lines, row = [], ""
    for piece in _pieces(words):
        if row and width((row + piece).rstrip(), size) > room:
            lines.append(row.rstrip())
            row = ""
        row += piece
        while width(row.rstrip(), size) > room:
            fits = next(n for n in range(len(row), 0, -1) if n == 1 or width(row[:n], size) <= room)
            lines.append(row[:fits])
            row = row[fits:]
    return [*lines, row.rstrip()] if row or not lines else lines


def _pieces(words: str) -> list[str]:
    """`words` cut after each space and hyphen."""
    pieces, start = [], 0
    for i, c in enumerate(words, 1):
        if c in " -":
            pieces.append(words[start:i])
            start = i
    return [*pieces, words[start:]]
