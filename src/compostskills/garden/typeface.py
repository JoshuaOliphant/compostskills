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


_NARROW, _MIDDLING, _WIDE = frozenset(" !'(),.:;I[]`ijl|\"-\\{}"), frozenset("/Jfrt*?"), "mwMW%@&N"


def width(words: str, size: float) -> float:
    """About how wide `words` are, never less than they are: pictures break their own lines."""

    def share(c: str) -> float:
        if c in _NARROW:
            return 0.36
        if c in _MIDDLING:
            return 0.45
        if c in _WIDE or not c.isascii():
            return 1
        return 0.78 if c.isupper() else 0.66

    return size * sum(map(share, words))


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
