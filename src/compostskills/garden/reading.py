"""A part's own words, ready to be read on the page: in blocks of prose, code and tables, with the
words the person put into a part they edited, or took out of it, told from the others.

The words stay as they were written, markup and all. Only the line breaks that wrap a paragraph
go, since a screen has a width of its own.
"""

import re
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from itertools import zip_longest
from pathlib import PurePosixPath
from typing import Literal

from compostskills.sections import FILE_PREFIX, FRONTMATTER, is_file

MOST = 40_000  # characters of one part on the page
_LAST_LINE = 2_000  # a cut comes at the end of a line when that loses no more than this
# How often the pieces of two texts may meet before lining them up takes too long
_TOO_MANY_MEETINGS = 200_000
# One that meets itself more often than this, like the commas of a long row, only goes with its
# neighbors
_COMMON = 2_500
# A line and what became of it are told apart word by word, unless no more than this of either is
# in the other: then all of it is marked
_ALIKE = 0.3

# Code between fences; the first may stand on a list's item
_FENCE = re.compile(r"\s*(?:(?:[-*+]|\d+[.)])\s+)?(`{3,}(?=[^`]*$)|~{3,})")
# A line that starts something of its own: a list's item, a heading, a quote, a table, a rule, a tag
_STARTS = re.compile(r"\s*([-*+]\s|\d+[.)]\s|#{1,6}\s|>|\||<|([-*_])\s*(\2\s*){2,}$)")
# and one that the next line never carries on
_ENDS = re.compile(r"\s*(#{1,6}\s|\||<|([-*_])\s*(\2\s*){2,}$)|.*(  |\\)$")
# The line under a table's first row
_RULED = re.compile(r"\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?")
_BAR = re.compile(r"(?<!\\)\|")
# Spaces, a mark like a full stop, or a word
_PIECES = re.compile(r"\s+|[!-/:-@\[-^`{-~]|[^\s!-/:-@\[-^`{-~]+")

_Run = tuple[str, bool]  # some words, and whether they are only in this one of two texts

# Prose is Markdown; plain words are a text file's, or settings
BlockKind = Literal["prose", "code", "table", "plain"]


@dataclass(frozen=True)
class Block:
    kind: BlockKind
    runs: list[str]  # by turns words in both texts and words only in this one, the first may be ""


@dataclass(frozen=True)
class Reading:
    blocks: list[Block]
    cut: bool  # whether the page holds only the start of it
    more: bool = False  # whether words were taken out past that start


def reading(key: str, text: str, before: str | None = None) -> Reading:
    """What part `key` says. `before` is what it said when it came, for one the person edited."""
    start = _start(text, MOST)
    lines = _lines(key, start)
    said = [line for _, line in lines]
    if before is None:
        told = [[(line, False)] for line in said]
    else:
        told = _compared([line for _, line in _lines(key, _start(before, MOST * 2))], said)
    return Reading(_blocks(lines, told), start is not text)


def original(key: str, before: str, now_key: str, now: str) -> Reading:
    """What a part the person edited said when it came, as part `key`, with the words they took out
    told from those still in `now`, which is part `now_key`."""
    start = _start(before, MOST)
    lines = _lines(key, start)
    kept = [line for _, line in _lines(now_key, _start(now, MOST * 2))]
    blocks = _blocks(lines, _compared(kept, [line for _, line in lines]))
    if start is before:
        return Reading(blocks, False)
    marked = Counter(word for block in blocks for run in block.runs[1::2] for word in _words(run))
    lost = Counter(_words(before)) - Counter(_words(now)) - marked
    return Reading(blocks, True, bool(lost))


def _blocks(lines: list[tuple[BlockKind, str]], told: list[list[_Run]]) -> list[Block]:
    blocks: list[Block] = []
    for (kind, _), runs in zip(lines, told, strict=True):
        if blocks and blocks[-1].kind == kind:
            _add(blocks[-1].runs, "\n", runs[0][1] and len(blocks[-1].runs) % 2 == 0)
        else:
            blocks.append(Block(kind, [""]))
        for words, only_here in runs:
            _add(blocks[-1].runs, words, only_here)
    return blocks


def _start(text: str, most: int) -> str:
    """The text, or as much of it as the page has room for."""
    if len(text) <= most:
        return text
    end = text.rfind("\n", most - _LAST_LINE, most)
    return text[: most if end < 0 else end]


def _add(runs: list[str], words: str, only_here: bool) -> None:
    if not words or (len(runs) % 2 == 0) == only_here:
        runs[-1] += words
    else:
        runs.append(words)


def _lines(key: str, text: str) -> list[tuple[BlockKind, str]]:
    """The text's lines, each with its kind. A paragraph is one line."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip("\n").rstrip()
    lines = text.split("\n") if text else []
    if key == FRONTMATTER:
        return [("plain", line) for line in lines if line.rstrip() != "---"]
    kind = PurePosixPath(key.removeprefix(FILE_PREFIX)).suffix.lower() if is_file(key) else ".md"
    if kind not in (".md", ".markdown"):
        return [("plain" if kind == ".txt" else "code", line) for line in lines]
    taken = _frontmatter(lines)
    settings: list[tuple[BlockKind, str]] = [("plain", line) for line in lines[:taken]]
    return settings + _markdown(lines[taken:])


def _frontmatter(lines: list[str]) -> int:
    """How many lines of settings a file starts with."""
    if not lines or lines[0].rstrip() != "---":
        return 0
    return next((i + 1 for i, line in enumerate(lines) if i and line.rstrip() == "---"), 0)


def _markdown(lines: list[str]) -> list[tuple[BlockKind, str]]:
    told: list[tuple[BlockKind, list[str]]] = []
    fence = ""
    in_table = False
    goes_on = False  # whether the next line may carry this one on
    apart = True  # whether the last line was blank, or code set in by four spaces
    for line, following in zip_longest(lines, lines[1:], fillvalue=""):
        opened = _FENCE.match(line)
        if fence:
            told.append(("code", [line]))
            if opened and opened[1].startswith(fence) and not line.strip(" \t`~"):
                fence = ""
            continue
        in_table = "|" in line and (in_table or _heads_table(line, following))
        if in_table:
            told.append(("table", [line]))
            goes_on = apart = False
            continue
        set_in = apart and line.startswith(("    ", "\t"))
        apart = set_in or not line.strip()
        if opened:
            fence = opened[1]
            told.append(("code", [line]))
            goes_on = False
            continue
        if goes_on and line.strip() and not _STARTS.match(line):
            told[-1][1].append(line.lstrip())
        else:
            told.append(("prose", [line]))
        goes_on = not apart and not _ENDS.match(line)
    return [(kind, " ".join(parts)) for kind, parts in told]


def _heads_table(line: str, following: str) -> bool:
    return bool(_RULED.fullmatch(following.strip())) and _cells(line) == _cells(following)


def _cells(row: str) -> int:
    return len(_BAR.findall(row.strip().strip("|"))) + 1


# What one text has and the other doesn't


def _compared(was: list[str], now: list[str]) -> list[list[_Run]]:
    """Each line of `now`, with the words that aren't in `was` told from the others."""
    if _meetings(_written(was), _written(now)) > _TOO_MANY_MEETINGS:
        known = set(was)
        return [[(line, bool(line.strip()) and line not in known)] for line in now]
    ways = [_lined_up(was, now, across=True)]
    if _meetings(was, now) <= _TOO_MANY_MEETINGS:
        ways.insert(0, _lined_up(was, now, across=False))
    return min(ways, key=_marked)


def _lined_up(was: list[str], now: list[str], across: bool) -> list[list[_Run]]:
    """The lines of `now` compared with those of `was`: `across` a blank line, for a paragraph that
    joined another, or with every blank line where it stands."""
    there = [n for n, line in enumerate(was) if line.strip() or not across]
    here = [n for n, line in enumerate(now) if line.strip() or not across]
    told: list[list[_Run]] = [[(line, False)] for line in now]
    match = SequenceMatcher(None, [was[n] for n in there], [now[n] for n in here], autojunk=False)
    for how, i, j, k, end in match.get_opcodes():
        if how == "insert":
            for n in here[k:end]:
                told[n] = [(now[n], bool(now[n].strip()))]
        elif how == "replace":
            first, last = here[k], here[end - 1] + 1
            told[first:last] = _replaced(was[there[i] : there[j - 1] + 1], now[first:last])
    return told


def _replaced(was: list[str], now: list[str]) -> list[list[_Run]]:
    """The lines of `now` that stand where those of `was` did, each taken for what became of one
    or all of them compared together, whichever marks less."""
    old, new = "\n".join(was), "\n".join(now)
    too_many = _too_many(old, new)
    ways = []
    if len(was) == len(now) or too_many:
        pairs = zip_longest(was[: len(now)], now, fillvalue="")
        ways.append([line for a, b in pairs for line in _words_compared(a, b)])
    if not too_many:
        ways.append(_words_compared(old, new))
    return min(ways, key=_marked)


def _marked(told: list[list[_Run]]) -> int:
    """How many characters are told apart."""
    return sum(len(words) for line in told for words, apart in line if apart)


def _written(lines: list[str]) -> list[str]:
    return [line for line in lines if line.strip()]


def _words_compared(was: str, now: str) -> list[list[_Run]]:
    """The lines of `now` where some of them changed, compared word by word."""
    a, b = _words(was), _words(now)
    lines = now.split("\n")
    rest = iter(a)
    if all(word in rest for word in b):  # the other has them all, in this order
        return [[(line, False)] for line in lines]
    whole = [[(line, bool(line.strip()))] for line in lines]
    if _too_many(was, now):
        return whole
    first = _alike(a, b)
    last = _alike(a[first:][::-1], b[first:][::-1])
    while last and not b[-last].isalnum():  # a mark goes with the word before it
        last -= 1
    old, new = a[first : len(a) - last], b[first : len(b) - last]
    often = Counter(old)
    common = {piece for piece, n in Counter(new).items() if n * often[piece] > _COMMON}
    apart_here = [True] * len(new)
    match = SequenceMatcher(common.__contains__, old, new, autojunk=False)
    for same in match.get_matching_blocks():
        apart_here[same.b : same.b + same.size] = [False] * same.size
    only_now = [False] * first + apart_here + [False] * last
    if only_now.count(False) <= _ALIKE * min(len(a), len(b)):
        return whole
    pieces = _PIECES.findall(now)
    told_apart = iter(only_now)
    apart = [not piece.isspace() and next(told_apart) for piece in pieces]
    for n in range(1, len(pieces) - 1):  # the space between two words told apart is told with them
        if pieces[n].isspace() and apart[n - 1] and apart[n + 1]:
            apart[n] = True
    _settle(pieces, apart)
    told: list[list[_Run]] = [[]]
    for piece, only_here in zip(pieces, apart, strict=True):
        for n, words_ in enumerate(piece.split("\n")):
            if n:
                told.append([])
            told[-1].append((words_, only_here))
    return told


def _alike(a: list[str], b: list[str]) -> int:
    """How many words the two start with alike."""
    pairs = enumerate(zip(a, b, strict=False))
    return next((n for n, (x, y) in pairs if x != y), min(len(a), len(b)))


def _settle(pieces: list[str], apart: list[bool]) -> None:
    """Of the places where a run could stand and leave the same words behind, choose the one where
    it starts as a word does: "Two." between "One." and "Three.", never ". Two"."""
    end = 0
    while end < len(pieces):
        start = next((n for n in range(end, len(pieces)) if apart[n]), len(pieces))
        end = next((n for n in range(start, len(pieces)) if not apart[n]), len(pieces))
        first, last = start, end
        while (
            last < len(pieces)
            and not apart[last]
            and pieces[first] == pieces[last]
            and not _starts_a_word(pieces, first)
        ):
            first, last = first + 1, last + 1
        if first > start and _starts_a_word(pieces, first):
            apart[start:first] = [False] * (first - start)
            apart[end:last] = [True] * (last - end)
            end = last
            start = first
        for edge in (start, end - 1):
            if edge < len(pieces) and pieces[edge].isspace():
                apart[edge] = False


def _starts_a_word(pieces: list[str], n: int) -> bool:
    return not pieces[n].isspace() and (n == 0 or pieces[n - 1].isspace())


def _words(text: str) -> list[str]:
    return [piece for piece in _PIECES.findall(text) if not piece.isspace()]


def _too_many(was: str, now: str) -> bool:
    return _meetings(_words(was), _words(now)) > _TOO_MANY_MEETINGS


def _meetings(a: list[str], b: list[str]) -> int:
    other = Counter(b)
    return sum(n * other[piece] for piece, n in Counter(a).items())
