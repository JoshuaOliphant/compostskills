"""A part's own words, ready to be read on the page: in blocks of prose and of code, with the words
the person put into a part they edited told from those it came with.

The words stay as they were written, markup and all. Only the line breaks that wrap a paragraph
go, since a screen has a width of its own.
"""

import re
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from itertools import zip_longest
from pathlib import PurePosixPath

from compostskills.sections import FILE_PREFIX, FRONTMATTER, is_file

MOST = 40_000  # characters of one part on the page
_LAST_LINE = 2_000  # a cut comes at the end of a line when that loses no more than this
# How often the pieces of two texts may meet before lining them up takes too long
_TOO_MANY_MEETINGS = 200_000
# A line that kept fewer of its words than this was written anew, and is marked whole
_ALIKE = 0.3

# Code between fences; the first may stand on a list's item
_FENCE = re.compile(r"\s*(?:(?:[-*+]|\d+[.)])\s+)?(`{3,}(?=[^`]*$)|~{3,})")
# A line that starts something of its own: a list's item, a heading, a quote, a table, a rule, a tag
_STARTS = re.compile(r"\s*([-*+]\s|\d+[.)]\s|#{1,6}\s|>|\||<|([-*_])\s*(\2\s*){2,}$)")
# and one that the next line never carries on
_ENDS = re.compile(r"\s*(#{1,6}\s|\||<|([-*_])\s*(\2\s*){2,}$)|.*(  |\\)$")
_PIECES = re.compile(r"\s+|\S+")

_Run = tuple[str, bool]  # some words, and whether the person put them there


@dataclass(frozen=True)
class Block:
    code: bool
    runs: list[str]  # by turns words it came with and words of the person's, the first may be ""


@dataclass(frozen=True)
class Reading:
    blocks: list[Block]
    cut: bool  # whether the page holds only the start of it


def reading(key: str, text: str, before: str | None = None) -> Reading:
    """What part `key` says. `before` is what it said when it came, for one the person edited."""
    start = _start(text, MOST)
    lines = _lines(key, start)
    said = [line for _, line in lines]
    if before is None:
        told = [[(line, False)] for line in said]
    else:
        told = _compared([line for _, line in _lines(key, _start(before, MOST * 2))], said)
    blocks: list[Block] = []
    for (code, _), runs in zip(lines, told, strict=True):
        if blocks and blocks[-1].code == code:
            _add(blocks[-1].runs, "\n", runs[0][1] and len(blocks[-1].runs) % 2 == 0)
        else:
            blocks.append(Block(code, [""]))
        for words, mine in runs:
            _add(blocks[-1].runs, words, mine)
    return Reading(blocks, start is not text)


def _start(text: str, most: int) -> str:
    """The text, or as much of it as the page has room for."""
    if len(text) <= most:
        return text
    end = text.rfind("\n", most - _LAST_LINE, most)
    return text[: most if end < 0 else end]


def _add(runs: list[str], words: str, mine: bool) -> None:
    if not words or (len(runs) % 2 == 0) == mine:
        runs[-1] += words
    else:
        runs.append(words)


def _lines(key: str, text: str) -> list[tuple[bool, str]]:
    """The text's lines, each with whether it is code. A paragraph is one line."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip("\n").rstrip()
    lines = text.split("\n") if text else []
    if key == FRONTMATTER:
        return [(False, line) for line in lines if line.rstrip() != "---"]
    kind = PurePosixPath(key.removeprefix(FILE_PREFIX)).suffix.lower() if is_file(key) else ".md"
    if kind not in (".md", ".markdown"):
        return [(kind != ".txt", line) for line in lines]
    taken = _frontmatter(lines)
    return [(False, line) for line in lines[:taken]] + _markdown(lines[taken:])


def _frontmatter(lines: list[str]) -> int:
    """How many lines of settings a file starts with."""
    if not lines or lines[0].rstrip() != "---":
        return 0
    return next((i + 1 for i, line in enumerate(lines) if i and line.rstrip() == "---"), 0)


def _markdown(lines: list[str]) -> list[tuple[bool, str]]:
    told: list[tuple[bool, list[str]]] = []
    fence = ""
    goes_on = False  # whether the next line may carry this one on
    apart = True  # whether the last line was blank, or code set in by four spaces
    for line in lines:
        opened = _FENCE.match(line)
        if fence:
            told.append((True, [line]))
            if opened and opened[1].startswith(fence) and not line.strip(" \t`~"):
                fence = ""
            continue
        set_in = apart and line.startswith(("    ", "\t"))
        apart = set_in or not line.strip()
        if opened:
            fence = opened[1]
            told.append((True, [line]))
            goes_on = False
            continue
        if goes_on and line.strip() and not _STARTS.match(line):
            told[-1][1].append(line.lstrip())
        else:
            told.append((False, [line]))
        goes_on = not apart and not _ENDS.match(line)
    return [(code, " ".join(parts)) for code, parts in told]


# What the person put there


def _compared(was: list[str], now: list[str]) -> list[list[_Run]]:
    """Each line of `now`, with the words that aren't in `was` told from the others."""
    if _meetings(was, now) > _TOO_MANY_MEETINGS:
        known = set(was)
        return [[(line, bool(line.strip()) and line not in known)] for line in now]
    told: list[list[_Run]] = []
    match = SequenceMatcher(None, was, now, autojunk=False)
    for how, i, j, k, end in match.get_opcodes():
        old, new = "\n".join(was[i:j]), "\n".join(now[k:end])
        if how == "replace" and (j - i == end - k or _too_many(old, new)):
            # as many lines, or too many to tell: each is taken for what became of one
            for a, b in zip_longest(was[i : i + end - k], now[k:end], fillvalue=""):
                told += _words_compared(a, b)
        elif how == "replace":
            told += _words_compared(old, new)
        else:
            told += [[(line, how == "insert")] for line in now[k:end]]
    return told


def _words_compared(was: str, now: str) -> list[list[_Run]]:
    """The lines of `now` where some of them changed, compared word by word."""
    a, b = _PIECES.findall(was), _PIECES.findall(now)
    whole = [[(line, True)] for line in now.split("\n")]
    if _too_many(was, now):
        return whole
    theirs = [True] * len(b)
    for same in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        theirs[same.b : same.b + same.size] = [False] * same.size
    words = [mine for piece, mine in zip(b, theirs, strict=True) if not piece.isspace()]
    if words.count(False) <= _ALIKE * len(words):
        return whole
    for n in range(1, len(b) - 1):  # the space between two words of the person's is theirs too
        if b[n].isspace() and theirs[n - 1] and theirs[n + 1]:
            theirs[n] = True
    told: list[list[_Run]] = [[]]
    for piece, mine in zip(b, theirs, strict=True):
        for n, words_ in enumerate(piece.split("\n")):
            if n:
                told.append([])
            told[-1].append((words_, mine))
    return told


def _too_many(was: str, now: str) -> bool:
    return _meetings(_PIECES.findall(was), _PIECES.findall(now)) > _TOO_MANY_MEETINGS


def _meetings(a: list[str], b: list[str]) -> int:
    other = Counter(b)
    return sum(n * other[piece] for piece, n in Counter(a).items())
