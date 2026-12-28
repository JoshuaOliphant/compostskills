"""What the garden says: a plant's sentence, and what each of its marks is, in plain words.

A name can be a stranger's, so where one stands inside a sentence it is kept from turning the words
after it around.
"""

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

from compostskills.sections import FILE_PREFIX, FRONTMATTER, INTRO, is_file, is_heading
from compostskills.whose import Part, Whose, stem_of

# what a letter or mark is that can turn the words around it from right to left
_MARKS = frozenset(("RLE", "RLO", "RLI", "LRE", "LRO", "LRI", "FSI", "PDF", "PDI"))
_TURNS = _MARKS | {"R", "AL", "AN"}


@dataclass(frozen=True)
class Kind:
    """A kind of mark, and what the key says of it."""

    whose: Whose
    mark: str
    means: str


KEY = (
    Kind("upstream", "Leaf", "came with it"),
    Kind("changed", "Flower", "you edited"),
    Kind("yours", "Fruit", "you wrote"),
    Kind("gone", "Cut stem", "left out"),
)


def listed(names: list[str]) -> str:
    return " and ".join(filter(None, [", ".join(names[:-1]), names[-1]]))


def parts_left_out(count: int) -> str:
    return f"{count} part{'' if count == 1 else 's'} left out"


# A plant's sentence


def sentence(parts: list[Part], skill: str, *, mine: bool = False) -> str:
    """What a plant shows: how many parts, and whose words they hold. `mine` is whether the person
    marked the skill as theirs."""
    main = Counter(p.whose for p in parts if not is_file(p.key))
    files = Counter(p.whose for p in parts if is_file(p.key))
    told = _count(main, "section", skill, skill, mine)
    told += _count(files, "file", skill, "it" if main["upstream"] else skill, mine)
    return " ".join(told) or "It has no text."


def _count(count: Counter[str], noun: str, skill: str, called: str, mine: bool) -> list[str]:
    """How many there are of `noun`. `called` is what `skill` is called among other counts."""
    came, edited, own, gone = (count[w] for w in ("upstream", "changed", "yours", "gone"))
    here = came + edited + own
    nouns = f"{here} {noun}{'' if here == 1 else 's'}"
    every = "" if here == 1 else "all "
    told = []
    if here and (mine or own == here):
        told.append(f"{nouns}, {every}yours.")
    elif here and came == here:
        told.append(f"{nouns}, {every}from {_apart(skill)}.")
    elif here and edited == here:
        told.append(f"{nouns}, which you edited.")
    elif here:
        each = [
            f"{came} came with {_apart(called)}" if came else "",
            f"{edited} you edited" if edited else "",
            f"{own} you wrote" if own else "",
        ]
        told.append(f"{nouns}: {', '.join(filter(None, each))}.")
    if gone:
        more = "more " if here else f"{noun}{'' if gone == 1 else 's'} "
        told.append(f"{gone} {more}{'is' if gone == 1 else 'are'} left out.")
    return told


# One mark


@dataclass(frozen=True)
class Told:
    """What is said of a mark."""

    what: str  # its name
    whose: str
    where: str
    title: str  # all a browser shows of it without the page's script


def told(name: str, skill: str, run: list[Part], on_stem: list[Part], keys: set[str]) -> Told:
    """What is said of a mark of remix `name` of `skill`: the part it is, or the parts a cut stem
    stands for. `on_stem` has every part of its stem, and `keys` every part of the plant."""
    p = run[0]
    label = ", ".join(q.key.removeprefix(FILE_PREFIX) for q in run)
    if p.whose == "gone":
        whose = f"From {_apart(skill)}, left out of yours"
        names = [named(q.key, keys)[0] for q in run]
        if len(run) == 1:
            return Told(names[0], whose, "It's on the compost heap.", f"{label}: {_low(whose)}")
        where = f"{listed([_apart(n) for n in names])}. They're on the compost heap."
        return Told(parts_left_out(len(run)), whose, where, f"{label}: {_low(whose)}")

    came = f"Came with {_apart(skill)}"
    whose = {
        "upstream": came,
        "changed": f"{came}, you edited it",
        "yours": "You wrote it",
    }[p.whose]
    what, under = named(p.key, keys)
    here = [q for q in on_stem if q.whose != "gone"]
    place = f"In {_apart(name)}{under}. {here.index(p) + 1} of {len(here)} {_kind(p, len(here))}"
    if p.words is None:
        where = f"{place}. It isn't text."
    elif p.words == 0:
        where = f"{place}. No words of its own."
    else:
        where = f"{place}, about {p.words:,} word{'' if p.words == 1 else 's'}."
    return Told(what, whose, where, f"{label}: {_low(whose)}")


def _low(words: str) -> str:
    return words[0].lower() + words[1:]


def _kind(p: Part, count: int) -> str:
    folder = stem_of(p.key)
    if folder is None:
        return "section" if count == 1 else "sections"
    if folder:
        return f"in {_apart(folder)}"
    return "loose file" if count == 1 else "loose files"


def _apart(name: str) -> str:
    """A name in a sentence, kept from turning the words after it around when it has letters or
    marks that run from right to left. Marks of its own that could end that go."""
    if not any(unicodedata.bidirectional(c) in _TURNS for c in name):
        return name
    plain = "".join(c for c in name if unicodedata.bidirectional(c) not in _MARKS)
    return f"\N{FIRST STRONG ISOLATE}{plain}\N{POP DIRECTIONAL ISOLATE}"


def named(key: str, keys: set[str]) -> tuple[str, str]:
    """A part's own name, and where it is under others: a heading's key is the headings it is
    under and its own, joined, with a number when the skill has that name there already. (So a
    heading that reads "Step #2", in a skill with a "Step", is told as the second "Step".)"""
    if key == FRONTMATTER:
        return "Name and description", ""
    if key == INTRO:
        return "Opening words", ""
    if is_file(key):
        path = key.removeprefix(FILE_PREFIX)
        folder = stem_of(key)
        return (path.removeprefix(f"{folder}/") if folder else path), ""
    key, nth = _numbered(key, keys)
    cuts = _cuts(key, keys)
    under = ""
    if cuts:
        parent, key = key[: cuts[-1]], key[cuts[-1] + 3 :]
        under = f", under {_apart(named(parent, keys)[0])}"
    if nth > 1:
        under += f", the {_ordinal(nth)} of that name"
    # a heading named like one of those above keeps its mark in its key, to be told from it
    reserved = key[2:] in (FRONTMATTER, INTRO) or key[2:].startswith(FILE_PREFIX)
    name = key[2:] if key.startswith("# ") and reserved else key
    return name or "A heading with no words", under


def depth(key: str, keys: set[str]) -> int:
    """How many headings of the skill a heading is under."""
    return len(_cuts(key, keys)) if is_heading(key) else 0


def _cuts(key: str, keys: set[str]) -> list[int]:
    """Where the name of each heading that `key` is under ends in it; the last is the nearest."""
    return [i for i in range(len(key)) if key.startswith(" > ", i) and key[:i] in keys]


# As `sections` numbers a name that repeats: from #2, so any other number is the author's own
_REPEAT = re.compile(r"(.*) #([2-9]|[1-9][0-9]{1,5})", re.DOTALL)


def _numbered(key: str, keys: set[str]) -> tuple[str, int]:
    found = _REPEAT.fullmatch(key)
    return (found[1], int(found[2])) if found and found[1] in keys else (key, 1)


def _ordinal(n: int) -> str:
    words = {2: "second", 3: "third", 4: "fourth", 5: "fifth"}
    end = "th" if n % 100 in (11, 12, 13) else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return words.get(n, f"{n}{end}")
