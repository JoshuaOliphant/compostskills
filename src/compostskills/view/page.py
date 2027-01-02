"""The page of a person's skills: skills in, one HTML text out.

The page carries its own style and script and asks for nothing else. Every name and text on it was
written by somebody, often a stranger, so they go in as data that the script puts there as text and
never as markup, and the page itself forbids any script but its own. It reads no skills and knows
no command but the ones it names.
"""

import base64
import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass
from html import escape
from importlib import resources
from typing import Literal

from compostskills.lineage import words
from compostskills.sections import is_file
from compostskills.view.names import depth, listed, named
from compostskills.view.reading import Reading, original, reading
from compostskills.whose import Part

_SCRIPTS = ("read.js", "page.js")  # one script: the second uses what the first names

Group = Literal["changed", "yours", "upstream"]


@dataclass(frozen=True)
class Skill:
    """A remix to show."""

    name: str
    source: str  # the name of where it came from
    credit: str  # and its license, in words
    parts: list[Part]

    @property
    def group(self) -> Group:
        """Whether the person changed it, wrote all of it, or left it as it came."""
        here = {p.whose for p in self.parts if p.whose != "gone"}
        if here == {"yours"}:
            return "yours"
        return "upstream" if {p.whose for p in self.parts} <= {"upstream"} else "changed"


def tally(skills: list[Skill]) -> str:
    """How many skills there are, and how many of each group."""
    count = Counter(skill.group for skill in skills)
    said = [
        f"{count[group]} {what}"
        for group, what in (
            ("changed", "you changed"),
            ("yours", "you wrote"),
            ("upstream", "as they came" if count["upstream"] != 1 else "as it came"),
        )
        if count[group]
    ]
    return f"{len(skills)} skill{'' if len(skills) == 1 else 's'}: {', '.join(said)}."


def page(skills: list[Skill], missing: list[str]) -> str:
    """The page for `skills`, naming the remixes that couldn't be read."""
    style = _file("page.css")
    script = f'"use strict";\n{{\n{"".join(map(_file, _SCRIPTS))}}}\n'
    policy = (
        f"default-src 'none'; style-src '{_hash(style)}'; script-src '{_hash(script)}'; "
        "base-uri 'none'; form-action 'none'"
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{policy}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Your skills</title>
<style>{style}</style>
</head>
<body>
<header id="top">
<div>
<h1>Your skills</h1>
<p>{tally(skills)}</p>
<p class="small"><span id="saved"></span>Run <code>compostskills view</code> again after a \
change.</p>
{_missing(missing)}<p id="needs">This page needs JavaScript to show them.</p>
</div>
<div id="search">
<label class="unseen" for="q">Search names and every part</label>
<input id="q" type="search" placeholder="Search names and every part" autocomplete="off" \
spellcheck="false">
<kbd aria-hidden="true">/</kbd>
</div>
<div id="kinds" role="group" aria-label="Which parts to show"></div>
<p id="found" class="small" role="status"></p>
</header>
<main id="panes">
<nav id="list" aria-label="Your skills">
<div id="heads">
<label><span class="unseen">Group the skills by</span><select id="by">
<option value="change">By what you changed</option>
<option value="source">By where it came from</option>
</select></label>
<span>Edited</span><span>Wrote</span><span>Original only</span>
</div>
<div id="rows"></div>
<div id="none" hidden>
<p></p>
<button type="button" class="press">Clear the search and filter</button>
</div>
</nav>
<section id="detail" aria-label="The skill you picked" tabindex="-1"></section>
</main>
<script type="application/json" id="skills">{_data(skills)}</script>
<script>{script}</script>
</body>
</html>
"""


def _missing(names: list[str]) -> str:
    if not names:
        return ""
    verb = "isn't here: it" if len(names) == 1 else "aren't here: they"
    told = listed([f"<bdi>{escape(shown(name))}</bdi>" for name in names])
    return (
        f'<p id="missing">{told} {verb} couldn\'t be read. '
        "<code>compostskills view</code> says why.</p>\n"
    )


# What every part says


def _data(skills: list[Skill]) -> str:
    """Each skill with its parts in the order they are read, as data for the page's script. Nothing
    in it can end the element it stands in."""
    told = json.dumps(
        [
            {
                "name": shown(s.name),
                "source": shown(s.source),
                "credit": shown(s.credit),
                "group": s.group,
                "parts": _parts(s),
            }
            for s in skills
        ],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return told.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")


def _parts(s: Skill) -> list[dict]:
    keys = {q.key for q in s.parts}
    told = []
    for q in s.parts:
        one: dict = {"what": shown(named(q.key, keys)), "whose": q.whose}
        if is_file(q.key):
            one["file"] = True
        elif deep := depth(q.key, keys):
            one["deep"] = deep
        if q.text is not None:
            one["says"] = _said(reading(q.key, q.text, q.before))
            one["words"] = q.words
        if q.before is not None and q.text is not None:
            one["before"] = _said(original(q.original or q.key, q.before, q.key, q.text))
            if q.original != q.key:
                one["was"] = shown(named(q.original or "", keys | _above(q.original or "")))
            if q.text != q.before and q.text.split() == q.before.split():
                one["spaced"] = True
            if "cut" in one["says"] or "cut" in one["before"]:
                # the page can count only the words it holds
                one["plus"], one["minus"] = _apart(q.text, q.before), _apart(q.before, q.text)
        told.append(one)
    return told


def _apart(text: str, other: str) -> int:
    """How many words of a text the other doesn't have."""
    return (Counter(words(text)) - Counter(words(other))).total()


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


# What a page can't hold: control characters, half of a pair, and two that aren't characters
_NOT_TEXT = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def shown(words: str) -> str:
    """The words with a mark for each character that a page can't hold."""
    return _NOT_TEXT.sub("\ufffd", words)


def _file(name: str) -> str:
    return (resources.files(__package__) / name).read_text(encoding="utf-8")


def _hash(text: str) -> str:
    return "sha256-" + base64.b64encode(hashlib.sha256(text.encode("utf-8")).digest()).decode()
