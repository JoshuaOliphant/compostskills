"""The garden's page: beds of plants in, one HTML text out.

The page carries its own style, script and typeface and asks for nothing else. Every name and text
on it was written by somebody, often a stranger, so they go in as text and never as markup, and the
page itself forbids any script but its own. It reads no skills and knows no command.

The same skills can be read as a plain list. Its script makes that from the garden and from the
words of every part, which the page carries as data.
"""

import base64
import hashlib
import json
import math
import shlex
from dataclasses import dataclass
from importlib import resources

from compostskills.garden.beds import Bed, Planted
from compostskills.garden.drawing import as_text, num, shown
from compostskills.garden.heap import heap
from compostskills.garden.plant import Mark, Plant, alone, grow
from compostskills.garden.reading import Reading, original, reading
from compostskills.garden.typeface import face, wrapped
from compostskills.garden.vegetables import VEGETABLES, Vegetable
from compostskills.garden.words import KEY, depth, listed, named, parts_left_out, told
from compostskills.sections import FILE_PREFIX
from compostskills.whose import Part, stem_of

_SCRIPTS = ("read.js", "page.js", "list.js")  # one script: each uses what the ones before it name
_TAG = (16, 134)  # the size of the words on a name tag, and the room for them


@dataclass(frozen=True)
class _LeftOut:
    """A part on the heap, and the cut stem it was."""

    plant: int
    mark: int  # that stem's place in the order of the plant's marks
    planted: Planted
    vegetable: Vegetable
    part: Part


def page(beds: list[Bed], missing: list[str]) -> str:
    """The page for `beds`, naming the remixes that couldn't be read."""
    plants = [(bed, p, grow(bed.vegetable, p.skill, p.parts)) for bed in beds for p in bed.plants]
    left_out = [
        _LeftOut(i, at, p, bed.vegetable, part)
        for i, (bed, p, plant) in enumerate(plants)
        for at, mark in enumerate(plant.walk())
        for part in mark.parts
        if part.whose == "gone"
    ]
    bin_ = heap([(one.planted.name, one.vegetable, one.part) for one in left_out])
    style = face() + _file("page.css") + _sizes(beds, [plant for _, _, plant in plants])
    script = f'"use strict";\n{{\n{"".join(map(_file, _SCRIPTS))}}}\n'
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
<title>Your garden</title>
<style>{style}</style>
</head>
<body>
<main>
<header>
<div>
<div id="title">
<h1><span class="in-garden">Your garden</span><span class="in-list">Your skills</span></h1>
<p id="saved" hidden></p>
</div>
<p>{len(plants)} skill{"" if len(plants) == 1 else "s"}.<span class="in-garden"> Leaves came with \
a skill, and flowers and fruit are yours.<span class="in-awake"> Pick any part to read it.</span> \
<a href="#read">How to read a plant</a></span></p>
{_missing(missing)}</div>
{_to_heap(bin_, len(left_out))}
</header>
<div id="bar">
<details id="find">
<summary>Find a plant</summary>
<div><ul>{_names(plants)}</ul></div>
</details>
<div id="views" role="group" aria-label="How to see your skills" hidden>
<button type="button" data-view="garden">Garden</button>
<button type="button" data-view="list">List</button>
</div>
</div>
<section id="list" aria-label="Your skills" hidden></section>
<div id="beds">{_beds(beds, plants)}</div>
<div id="slip">
<div id="key" data-wears="{beds[0].vegetable}">{_key()}</div>
<div id="told" hidden>
<div id="about">
<h2 id="what"></h2>
<p id="whose"><span></span></p>
<p id="where"></p>
</div>
<div id="says"></div>
</div>
<div id="leave" hidden>
<button type="button" id="back">Close</button>
<button type="button" id="again" hidden>Back to the heap</button>
<button type="button" id="to-list">See in list</button>
<button type="button" id="to-change" hidden>Change below</button>
</div>
<div id="walk" role="group" aria-label="From part to part" hidden>
<button type="button" id="previous" aria-label="Previous part">&lsaquo;</button>
<span id="count"></span>
<button type="button" id="following" aria-label="Next part">&rsaquo;</button>
</div>
</div>
<section id="heap" aria-labelledby="heap-title">
{bin_}
<div>
<h2 id="heap-title">The compost heap</h2>
{_heap(left_out)}
</div>
</section>
<section id="read" aria-labelledby="read-title">
<h2 id="read-title">How to read a plant</h2>
<ul>{_legend()}</ul>
<div>
<p><b>The tall stem is SKILL.md,</b> read from the ground up.</p>
<p><b>Each small stem is a folder</b> of the skill's files. Files in no folder share one.</p>
<p><b>Each bed is a place skills came from,</b> planted with one vegetable.</p>
</div>
</section>
<section id="next" aria-labelledby="next-title">
<h2 id="next-title">What to do next</h2>
<ul>{_next()}</ul>
</section>
</main>
<script type="application/json" id="words">{_words([p for _, p, _ in plants])}</script>
<script>{script}</script>
</body>
</html>
"""


# The top


def _missing(names: list[str]) -> str:
    if not names:
        return ""
    verb = "isn't here: it" if len(names) == 1 else "aren't here: they"
    command = as_text(f"compostskills garden {shlex.quote(names[0])}")
    return (
        f'<p id="missing">{as_text(listed(names))} {verb} couldn\'t be read. '
        f"Run <code>{command}</code> to see why.</p>\n"
    )


def _to_heap(bin_: str, count: int) -> str:
    """The heap at the top of the page. A bare one leads nowhere."""
    if not count:
        return f'<p id="to-heap">{bin_}<span class="tag">Nothing left out yet</span></p>'
    return (
        f'<a id="to-heap" href="#heap">{bin_}<span class="tag">{parts_left_out(count)}</span></a>'
    )


# The beds


def _sizes(beds: list[Bed], plants: list[Plant]) -> str:
    """The page's rules for each plant's size and each bed's board, which has room for its longest
    name. They are rules since the page allows no style of its own on an element."""
    rules = [
        f"#plant-{i} svg{{--w:{num(math.ceil(p.box.width))};--h:{num(math.ceil(p.box.height))}}}"
        for i, p in enumerate(plants)
    ]
    for i, bed in enumerate(beds):
        rows = max(len(wrapped(p.name, *_TAG)) for p in bed.plants)
        if rows > 1:
            rules.append(f"#bed-{i}{{--rows:{rows}}}")
    return "\n".join(rules)


def _beds(beds: list[Bed], plants: list[tuple[Bed, Planted, Plant]]) -> str:
    drawn, first = "", 0
    for i, bed in enumerate(beds):
        items = "".join(
            _plant(n, p, plant)
            for n, (_, p, plant) in enumerate(plants[first : first + len(bed.plants)], first)
        )
        first += len(bed.plants)
        drawn += (
            f'<section class="bed" id="bed-{i}" data-vegetable="{bed.vegetable}" '
            f'aria-labelledby="sign-{i}"><div class="sign"><h2 id="sign-{i}">{as_text(bed.title)}'
            f"</h2><p>{as_text(bed.under)}</p></div><ul>{items}</ul></section>\n"
        )
    return drawn


def _plant(i: int, p: Planted, plant: Plant) -> str:
    keys = {q.key for q in p.parts}
    numbers = {id(q): n for n, q in enumerate(p.parts)}
    box = plant.box
    wide, high = math.ceil(box.width), math.ceil(box.height)
    view = f"{num(box.left)} {num(box.bottom - high)} {wide} {high}"

    def data(mark: Mark, here: list[Part]) -> str:
        t = told(p.name, p.skill, mark.parts, here, keys)
        parts = " ".join(str(numbers[id(q)]) for q in mark.parts)
        return (
            f' class="part" data-owner="{mark.parts[0].whose}" data-parts="{parts}" '
            f'data-what="{as_text(t.what)}" '
            f'data-whose="{as_text(t.whose)}" data-where="{as_text(t.where)}">'
            f"<title>{as_text(t.title)}</title>"
        )

    stems = "".join(stem.svg(data) for stem in plant.stems)
    return (
        f'<li class="plant" id="plant-{i}" data-name="{as_text(p.name)}" '
        f'data-said="{as_text(p.said)}"><svg viewBox="{view}" role="img" '
        f'aria-label="{as_text(f"{p.name}. {p.said}")}">{stems}</svg>'
        f'<span class="tag" aria-hidden="true">{as_text(p.name)}</span></li>'
    )


def _names(plants: list[tuple[Bed, Planted, Plant]]) -> str:
    """Every plant's name, with a small fruit or flower beside one that holds the person's words."""

    def item(i: int) -> str:
        bed, p, _ = plants[i]
        whose = {q.whose for q in p.parts}
        yours = next((one for one in ("yours", "changed") if one in whose), None)
        mark = _sample(bed.vegetable, yours) if yours else ""
        note = '<span class="unseen">, has words of yours</span>' if yours else ""
        return f'<li><a href="#plant-{i}"><span>{as_text(p.name)}{note}</span>{mark}</a></li>'

    order = sorted(range(len(plants)), key=lambda i: (plants[i][1].name.casefold(), i))
    return "".join(map(item, order))


# What the marks mean


def _sample(vegetable: Vegetable, whose: str) -> str:
    drawn, box = alone(vegetable, whose)
    view = " ".join(map(num, (box.left, box.top, box.width, box.height)))
    return (
        f'<svg class="mark {vegetable}" data-mark="{whose}" viewBox="{view}" aria-hidden="true">'
        f"{drawn}</svg>"
    )


def _key() -> str:
    """The four kinds of mark, each drawn as every vegetable: the page shows one at a time."""
    return "".join(
        f'<span class="kind" data-show="{one.whose}">'
        f"{''.join(_sample(v, one.whose) for v in VEGETABLES)}<span><b>{one.mark}</b> "
        f"{one.means}</span></span>"
        for one in KEY
    )


_MEANINGS = {
    "upstream": (
        "A leaf came with the skill.",
        "It has the words it had when you got it. A bigger leaf has more words.",
    ),
    "changed": (
        "A flower on its leaf: you edited it.",
        "It started as theirs, and you changed the words.",
    ),
    "yours": ("A fruit is a part you wrote.", "A bigger fruit has more words."),
    "gone": (
        "A cut stem is a part yours leaves out.",
        "Its name is on the compost heap. Parts left out side by side share one.",
    ),
}


def _legend() -> str:
    return "".join(
        f"<li><div>{''.join(_sample(v, one.whose) for v in VEGETABLES)}</div>"
        f"<p><b>{_MEANINGS[one.whose][0]}</b> {_MEANINGS[one.whose][1]}</p></li>"
        for one in KEY
    )


# The heap


def _heap(left_out: list[_LeftOut]) -> str:
    if not left_out:
        return (
            "<p>Nothing left out yet. Take a part out of your version, draw the garden again, and "
            "it's named here.</p>"
        )

    def item(one: _LeftOut) -> str:
        what = as_text(named(one.part.key, {q.key for q in one.planted.parts})[0])
        of = f"from {as_text(one.planted.name)}"
        number = next(n for n, q in enumerate(one.planted.parts) if q is one.part)
        return (
            f'<li><a href="#plant-{one.plant}" data-mark="{one.mark}" data-part="{number}" '
            f'aria-label="{what}, {of}">'
            f"<span>{what}</span> <small>{of}</small></a></li>"
        )

    return (
        "<p>These parts came with a skill, and yours leaves them out. Pick one to see what it "
        f"said and where it grew.</p>\n<details><summary>{parts_left_out(len(left_out))}</summary>"
        f"<ul>{''.join(map(item, left_out))}</ul></details>"
    )


# The foot

_NEXT = (
    (
        "Bring in another skill,",
        "then make a copy of your own to edit.",
        "compostskills add owner/repo",
        "compostskills remix <skill> --as <name>",
    ),
    ("See what changed upstream", "since you last looked.", "compostskills status"),
    ("Draw this garden again", "after you edit a skill or make another.", "compostskills garden"),
)


def _next() -> str:
    def item(what: str, why: str, *commands: str) -> str:
        typed = "".join(f"<code>{as_text(command)}</code>" for command in commands)
        return f"<li><p><b>{what}</b> {why}</p>{typed}</li>"

    return "".join(item(*one) for one in _NEXT)


# What every part says


def _words(plants: list[Planted]) -> str:
    """Each plant's parts in the order they are read, as data for the page's script. Nothing in it
    can end the element it stands in."""
    told = json.dumps([_parts(p) for p in plants], ensure_ascii=False, separators=(",", ":"))
    return told.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")


def _parts(p: Planted) -> list[dict]:
    keys = {q.key for q in p.parts}
    told = []
    for q in p.parts:
        one: dict = {"what": shown(named(q.key, keys)[0]), "whose": q.whose}
        if stem_of(q.key) is not None:
            one["file"] = shown(q.key.removeprefix(FILE_PREFIX))
        elif deep := depth(q.key, keys):
            one["deep"] = deep
        if q.text is not None:
            one["says"] = _said(reading(q.key, q.text, q.before))
            if q.whose != "gone":
                one["words"] = q.words
        if q.before is not None and q.text is not None:
            one["before"] = _said(original(q.original or q.key, q.before, q.key, q.text))
            if q.original != q.key:
                one["was"] = shown(named(q.original or "", keys | _above(q.original or ""))[0])
        told.append(one)
    return told


def _above(key: str) -> set[str]:
    """The names of the headings that a heading gone from the skill may have been under."""
    return {key[:i] for i in range(len(key)) if key.startswith(" > ", i)}


def _said(r: Reading) -> dict:
    told: dict = {"blocks": [[block.kind, *map(shown, block.runs)] for block in r.blocks]}
    if r.cut:
        told["cut"] = True
    if r.more:
        told["more"] = True
    return told


# What the page carries


def _file(name: str) -> str:
    return (resources.files(__package__) / name).read_text(encoding="utf-8")


def _hash(text: str) -> str:
    return "sha256-" + base64.b64encode(hashlib.sha256(text.encode("utf-8")).digest()).decode()
