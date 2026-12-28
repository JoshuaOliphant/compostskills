"""What the garden's tests share: a parser that reads a drawn plant with nothing of the code that
drew it, and a skill to grow."""

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from xml.etree import ElementTree

SVG = "{http://www.w3.org/2000/svg}"
KINDS = {
    frozenset({"leaf"}): "leaf",
    frozenset({"leaf", "flower"}): "flower",
    frozenset({"fruit"}): "fruit",
    frozenset({"cut"}): "cut",
}
# How each kind of flower and fruit is told from the others by its color
FLOWERS = {"tomato": "#f2c230", "pea": "#f7dbe6", "pepper": "#fffdf4", "eggplant": "#a994d6"}
FRUITS = {"tomato": "#c8412b", "pea": "#5b3f87", "pepper": "#e8892b", "eggplant": "#5b3f87"}

STEPS = "# Steps\nWalk to the end of the garden, then look under the third pot for it.\n"
FERNS = "# Ferns\nKeep them damp, out of the wind and away from the afternoon sun.\n"
MOSS = "# Moss\nLeave it alone; it does well enough on the north side of anything.\n"
BODY = "Read me first.\n" + STEPS + FERNS + MOSS

Draw = Callable[..., str]  # a remix's name to the text of its picture


@dataclass(frozen=True)
class Mark:
    """One mark as a drawing has it."""

    stem: str
    name: str  # as its title gives it: a cut stem's has every part it stands for
    said: str
    looks: str  # told by what is drawn: a leaf, a flower on its leaf, a fruit or a cut stem
    node: ElementTree.Element


def shapes(node: ElementTree.Element) -> frozenset[str]:
    return frozenset(
        e.attrib["class"] for e in node.iter(f"{SVG}g") if e is not node and "class" in e.attrib
    )


def fills(node: ElementTree.Element, shape: str) -> set[str]:
    [drawn] = [e for e in node.iter(f"{SVG}g") if e.get("class") == shape]
    return {e.attrib["fill"] for e in drawn.iter() if e.get("fill", "none") != "none"}


def contrast(one: str, other: str) -> float:
    """How far apart two colors are, as WCAG 2 counts it."""

    def light(color: str) -> float:
        channels = [c / 255 for c in bytes.fromhex(color[1:])]
        red, green, blue = [
            c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels
        ]
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    dark, bright = sorted([light(one), light(other)])
    return (bright + 0.05) / (dark + 0.05)


def marks(drawing: str | ElementTree.Element) -> list[Mark]:
    """Every mark in the order it is drawn: a stem's from the ground up, SKILL.md's stem last."""
    root = ElementTree.fromstring(drawing) if isinstance(drawing, str) else drawing
    found = []
    for stem in (g for g in root.iter(f"{SVG}g") if "data-stem" in g.attrib):
        for mark in stem.findall(f"{SVG}g"):
            title = mark.findtext(f"{SVG}title")
            if title is None:  # the stem itself
                assert not shapes(mark)
                continue
            name, _, said = title.rpartition(": ")
            found.append(Mark(stem.attrib["data-stem"], name, said, KINDS[shapes(mark)], mark))
    return found


def each(drawing: str | ElementTree.Element) -> list[Mark]:
    """The same with one for each part, where a cut stem stands for several."""
    return [
        replace(m, name=name)
        for m in marks(drawing)
        for name in (m.name.split(", ") if m.looks == "cut" else [m.name])
    ]


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_bytes().decode()
    assert old in text
    path.write_bytes(text.replace(old, new, 1).encode())


def outside_words(drawing: str) -> str:
    """A drawing's own markup, without the words it shows or its typeface."""
    return re.sub(r">[^<]*<", "><", drawing)
