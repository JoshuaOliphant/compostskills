"""The gully's page: ferns in, one HTML text out.

The page carries its own style, script and typeface and asks for nothing else. Every name on it was
written by somebody, often a stranger, so names go in as text and never as markup, and the page
itself forbids any script but its own. It reads no skills and knows no command.
"""

import base64
import hashlib
import unicodedata
from dataclasses import dataclass
from importlib import resources

from compostskills.fern import (
    ROOT,
    Frond,
    Leaflet,
    Part,
    as_text,
    frond_of,
    grow,
)
from compostskills.gully.planting import BANKS, Seedling, Spot, ground, plant
from compostskills.sections import FILE_PREFIX, FRONTMATTER, INTRO

_BANK_COLORS = ("#d6dfcb", "#c1cfb4", "#a9ba9b")
_STREAM = "#dfe9e6"
# what a letter or mark is that can turn the words around it from right to left
_TURNS = frozenset(("R", "AL", "AN", "RLE", "RLO", "RLI", "LRE", "LRO", "LRI", "PDF", "PDI"))
_FOOT = 930  # the bottom of the scene
_SKY = 40  # above the tallest fern
_NARROWEST = 760  # so a lone fern still stands in a gully


@dataclass(frozen=True)
class Planted:
    """A remix to grow in the gully."""

    number: int  # its place in the order the remixes were made
    name: str
    skill: str
    said: str  # what its fern shows, in words
    parts: list[Part]


def page(ferns: list[Planted], missing: list[str]) -> str:
    """The page for `ferns`, naming the remixes that couldn't be read."""
    grown = [grow(f.skill, f.parts) for f in ferns]
    boxes = [_box(fronds) for fronds in grown]
    spots = plant(
        [
            Seedling(f.number, f.name, right - left)
            for f, (left, _, right, _) in zip(ferns, boxes, strict=True)
        ]
    )
    style, script = _file("page.css").replace("/*FONT*/", _font()), _file("page.js")
    policy = (
        f"default-src 'none'; style-src '{_hash(style)}'; script-src '{_hash(script)}'; "
        "font-src data:; base-uri 'none'; form-action 'none'"
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{policy}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Your fern gully</title>
<style>{style}</style>
</head>
<body>
<main>
<header>
<h1>Your fern gully</h1>
<div>{_introduction(ferns, missing)}</div>
</header>
<div id="view">{_scene(ferns, grown, boxes, spots)}</div>
<div id="slip" data-start="Each is a section of a skill. {_key(ferns)}">
<div id="told">
<h2 id="what">Each leaflet is a section of a skill</h2>
<p id="whose" hidden><i></i><span></span></p>
<p id="where">Rest the pointer on one to read its name. {_key(ferns)}</p>
</div>
<div id="walk" role="group" aria-label="Along this fern" hidden>
<button type="button" id="down" aria-label="Next leaflet down" disabled>\N{DOWNWARDS ARROW}</button>
<button type="button" id="up" aria-label="Next leaflet up" disabled>\N{UPWARDS ARROW}</button>
</div>
</div>
<section id="find" aria-labelledby="find-title" hidden>
<h2 id="find-title">Find a fern</h2>
<ul>{_list(ferns)}</ul>
</section>
</main>
<script>{script}</script>
</body>
</html>
"""


# The words


def _introduction(ferns: list[Planted], missing: list[str]) -> str:
    count = "One fern" if len(ferns) == 1 else f"{len(ferns)} ferns"
    if not missing:
        count += ", for your one remix" if len(ferns) == 1 else ", one for each of your remixes"
    told = f"<p>{count}.</p>"
    if missing:
        names = as_text(_listed(missing))
        verb = "isn't here: it" if len(missing) == 1 else "aren't here: they"
        told += f'<p id="missing">{names} {verb} couldn\'t be read.</p>'
    return told


def _key(ferns: list[Planted]) -> str:
    """What the colors that are on the page mean."""
    whose = {p.whose for f in ferns for p in f.parts}
    if whose & {"yours", "changed"}:
        return "Olive came with it, violet is yours."
    return "Olive means it came with the skill."


def _listed(names: list[str]) -> str:
    return " and ".join(filter(None, [", ".join(names[:-1]), names[-1]]))


def _list(ferns: list[Planted]) -> str:
    def item(i: int, f: Planted) -> str:
        theirs = any(p.whose in ("yours", "changed") for p in f.parts)
        leaf = '<i></i><span class="unseen">, has words of yours</span>' if theirs else ""
        return f'<li><button type="button" data-fern="{i}">{as_text(f.name)}{leaf}</button></li>'

    order = sorted(range(len(ferns)), key=lambda i: (ferns[i].name.casefold(), ferns[i].name))
    return "".join(item(i, ferns[i]) for i in order)


@dataclass(frozen=True)
class _Told:
    """What the slip says of a leaflet."""

    what: str
    whose: str
    where: str


def _tell(f: Planted, p: Part, on_frond: list[Part], keys: set[str]) -> _Told:
    came = f"Came with {_apart(f.skill)}"
    whose = {
        "upstream": came,
        "changed": f"{came}, changed by you",
        "yours": "Yours",
        "gone": f"{came}, now gone",
    }[p.whose]
    what, under = _named(p.key, keys)
    where = f"In {_apart(f.name)}{under}."
    if p.whose == "gone":
        return _Told(what, whose, f"{where} A bare stub marks where it grew.")
    here = [q for q in on_frond if q.whose != "gone"]
    folder = frond_of(p.key)
    if folder is None:
        kind = "section" if len(here) == 1 else "sections"
    elif folder:
        kind = f"in {_apart(folder)}"
    else:
        kind = "loose file" if len(here) == 1 else "loose files"
    place = f"{here.index(p) + 1} of {len(here)} {kind}"
    if p.words is None:
        return _Told(what, whose, f"{where} {place}. It isn't text.")
    if p.words == 0:
        none = "There are none" if p.key == INTRO else "No words of its own"
        return _Told(what, whose, f"{where} {place}. {none}.")
    count = f"about {p.words:,} word{'' if p.words == 1 else 's'}"
    return _Told(what, whose, f"{where} {place}, {count}.")


def _apart(name: str) -> str:
    """A name in a sentence, kept from turning the words after it around when it has letters or
    marks that run from right to left."""
    turns = any(unicodedata.bidirectional(c) in _TURNS for c in name)
    return f"\N{FIRST STRONG ISOLATE}{name}\N{POP DIRECTIONAL ISOLATE}" if turns else name


def _named(key: str, keys: set[str]) -> tuple[str, str]:
    """A part's own name, and where it is under others: a heading's key is the headings it is
    under and its own, joined, with a number when the skill has that name there already. (So a
    heading that reads "Step #2", in a skill with a "Step", is told as the second "Step".)"""
    if key == FRONTMATTER:
        return "Name and description", ""
    if key == INTRO:
        return "Opening words", ""
    if key.startswith(FILE_PREFIX):
        path = key.removeprefix(FILE_PREFIX)
        folder = frond_of(key)
        return (path.removeprefix(f"{folder}/") if folder else path), ""
    key, nth = _numbered(key, keys)
    # the longest part of the key that is a heading here itself is the one it is under
    cuts = [i for i in range(len(key)) if key.startswith(" > ", i) and key[:i] in keys]
    under = ""
    if cuts:
        parent, key = key[: cuts[-1]], key[cuts[-1] + 3 :]
        under = f", under {_apart(_named(parent, keys)[0])}"
    if nth > 1:
        under += f", the {_ordinal(nth)} of that name"
    # a heading named like one of those above keeps its mark in its key, to be told from it
    reserved = key[2:] in (FRONTMATTER, INTRO) or key[2:].startswith(FILE_PREFIX)
    name = key[2:] if key.startswith("# ") and reserved else key
    return name or "A heading with no words", under


def _numbered(key: str, keys: set[str]) -> tuple[str, int]:
    base, mark, number = key.rpartition(" #")
    repeats = bool(mark) and base in keys and number.isascii() and number.isdigit()
    return (base, int(number)) if repeats else (key, 1)


def _ordinal(n: int) -> str:
    words = {2: "second", 3: "third", 4: "fourth", 5: "fifth"}
    end = "th" if n % 100 in (11, 12, 13) else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return words.get(n, f"{n}{end}")


# The scene


def _box(fronds: list[Frond]) -> tuple[float, float, float, float]:
    """Left, top, right and bottom of a fern, from its root."""
    edges = [f.stalk for f in fronds] + [x.edge for f in fronds for x in f.leaflets]
    xs = [x - ROOT[0] for edge in edges for x, _ in edge]
    ys = [y - ROOT[1] for edge in edges for _, y in edge]
    return min(xs), min(ys), max(xs), max(ys)


def _scene(
    ferns: list[Planted],
    grown: list[list[Frond]],
    boxes: list[tuple[float, float, float, float]],
    spots: list[Spot],
) -> str:
    reach = max(max(-(s.x + box[0]), s.x + box[2]) for s, box in zip(spots, boxes, strict=True))
    half = max(_NARROWEST / 2, reach + 40)
    top = min(s.y + box[1] for s, box in zip(spots, boxes, strict=True)) - _SKY
    planted = [
        (s, _fern(i, f, fronds, box, s))
        for i, (f, fronds, box, s) in enumerate(zip(ferns, grown, boxes, spots, strict=True))
    ]
    scene = ""
    for bank in range(BANKS):
        scene += f'<path d="{_bank(bank, half)}" fill="{_BANK_COLORS[bank]}"/>'
        if bank == BANKS - 1:
            scene += f'<path d="{_stream()}" fill="{_STREAM}"/>'
        scene += "<g>" + "".join(drawn for s, drawn in planted if s.bank == bank) + "</g>"
    view = f"{-half:.0f} {top:.0f} {2 * half:.0f} {_FOOT - top:.0f}"
    return (
        f'<svg viewBox="{view}" width="{2 * half:.0f}" height="{_FOOT - top:.0f}" '
        f'role="group" aria-label="Your ferns">{scene}</svg>'
    )


def _bank(bank: int, half: float) -> str:
    """The ground, drawn well past the ferns so that a wide window never shows its end."""
    past = round(half / 30) * 30 + 2400
    edge = "L".join(f"{x} {ground(bank, x):.0f}" for x in range(-past, past + 1, 30))
    return f"M{-past} {_FOOT + 400}L{edge}L{past} {_FOOT + 400}Z"


def _stream() -> str:
    return (
        "M-3 846C40 860 -90 872 -10 892S-120 920 -150 930L-190 1330L230 1330L170 930"
        "C120 905 40 900 80 880S50 860 9 846Z"
    )


def _fern(
    i: int, f: Planted, fronds: list[Frond], box: tuple[float, float, float, float], spot: Spot
) -> str:
    keys = {p.key for p in f.parts}
    left, top, right, bottom = box
    drawn = "".join(_frond(f, frond, keys) for frond in fronds)
    return (
        f'<g class="fern" data-fern="{i}" data-name="{as_text(f.name)}" '
        f'data-said="{as_text(f.said)}" role="img" aria-label="{as_text(f"{f.name}. {f.said}")}" '
        f'transform="translate({spot.x:.1f} {spot.y:.1f})">'
        f'<rect class="room" x="{left - 6:.0f}" y="{top - 6:.0f}" '
        f'width="{right - left + 12:.0f}" height="{bottom - top + 12:.0f}" rx="8" fill="none"/>'
        f'<g transform="translate({-ROOT[0]:.0f} {-ROOT[1]:.0f})">{drawn}</g></g>'
    )


def _frond(f: Planted, frond: Frond, keys: set[str]) -> str:
    on_it = [x.part for x in frond.leaflets]
    name = "SKILL.md" if frond.folder is None else frond.folder
    leaflets = "".join(_leaflet(x, _tell(f, x.part, on_it, keys)) for x in frond.leaflets)
    return f'<g data-frond="{as_text(name)}">{leaflets}{frond.stem}</g>'


def _leaflet(x: Leaflet, told: _Told) -> str:
    return (
        f'<g class="leaflet" data-owner="{x.part.whose}" data-what="{as_text(told.what)}" '
        f'data-whose="{as_text(told.whose)}" data-where="{as_text(told.where)}">'
        f"<title>{as_text(x.label)}</title>{x.marks}</g>"
    )


# What the page carries


def _file(name: str) -> str:
    return (resources.files(__package__) / name).read_text(encoding="utf-8")


def _font() -> str:
    data = (resources.files(__package__) / "bricolage-grotesque.woff2").read_bytes()
    return f"data:font/woff2;base64,{base64.b64encode(data).decode('ascii')}"


def _hash(text: str) -> str:
    return "sha256-" + base64.b64encode(hashlib.sha256(text.encode("utf-8")).digest()).decode()
