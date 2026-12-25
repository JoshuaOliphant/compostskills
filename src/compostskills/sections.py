"""Sections: the parts of a skill that lineage follows.

A skill's SKILL.md splits into its frontmatter, the text before the first heading (the intro),
and each heading with the text up to the next heading of any level. Headings are flat, not
nested, but each is known by its heading path: its parent headings and its own, joined with
" > ", and numbered " #2", " #3" when a path repeats. Only ATX headings (`#` to `######`)
outside fenced code blocks count; setext headings are text. Every other file in the skill is one
section of its own, known as `file:<relative path>`.
"""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from compostskills import store

SKILL_FILE = "SKILL.md"
FRONTMATTER = "frontmatter"
INTRO = "intro"
FILE_PREFIX = "file:"

_LINE = re.compile(r"[^\n]*\n|[^\n]+$")
# A backtick fence's info string can't hold a backtick (CommonMark); a tilde fence's can.
_FENCE_OPEN = re.compile(r" {0,3}(`{3,}(?=[^`]*$)|~{3,})")
_HEADING = re.compile(r" {0,3}(#{1,6})(?:[ \t]+(.*))?$")
_CLOSING_HASHES = re.compile(r"(?:^|[ \t]+)#+[ \t]*$")
# A section's ending: its last line break and any blank lines after it. The blank lines that end
# a section keep the next heading apart from it; they are not part of what the section says.
_ENDING = re.compile(r"\r?\n(?:[ \t]*\r?\n)*[ \t]*\Z")
_BLANK_LINES_AT_END = re.compile(r"(?<=\n)(?:[ \t]*\r?\n)*[ \t]*\Z")


@dataclass(frozen=True)
class Section:
    key: str
    text: str


def is_heading(key: str) -> bool:
    return key not in (FRONTMATTER, INTRO) and not key.startswith(FILE_PREFIX)


def is_file(key: str) -> bool:
    """Whether `key` names a file other than SKILL.md."""
    return key.startswith(FILE_PREFIX)


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogateescape")).hexdigest()


def ending(text: str) -> str:
    """The end of `text` from its last line break on, when only blank lines follow it."""
    found = _ENDING.search(text)
    return text[found.start() :] if found else ""


def same_but_blank_lines_at_end(a: str, b: str) -> bool:
    """Whether two section texts differ by nothing but blank lines after their last line."""
    return _BLANK_LINES_AT_END.sub("", a) == _BLANK_LINES_AT_END.sub("", b)


def is_text(text: str) -> bool:
    """Whether what was read is text: bytes that are not UTF-8 read back as lone surrogates."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def wording(text: str) -> str:
    """`text` without what an editor settles by itself: its kind of line ending, and the line
    break and blank lines at its end."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    said = text.rstrip(" \t\n")
    return said + text[len(said) :].partition("\n")[0]  # spaces that end the last line stay


def _read(folder: Path, path: Path) -> str:
    # Any bytes round-trip: text that is not UTF-8 is kept as it is, not refused.
    return store.read(folder, path).decode("utf-8", "surrogateescape")


def _frontmatter(lines: list[str]) -> int:
    """How many lines the frontmatter takes, `---` to `---`; 0 when there is none."""
    if not lines or lines[0].rstrip() != "---":
        return 0
    for i, line in enumerate(lines[1:], start=1):
        if line.rstrip() == "---":
            return i + 1
    return 0  # never closed: it is text, not frontmatter


def _heading(line: str) -> tuple[int, str] | None:
    """`(level, title)` when `line` is an ATX heading."""
    found = _HEADING.fullmatch(line.rstrip("\r\n"))
    if found is None:
        return None
    title = _CLOSING_HASHES.sub("", found.group(2) or "").strip()
    return len(found.group(1)), title


def _free_key(path: str, used: set[str]) -> str:
    """A key for a heading at `path` that no other section has.

    A heading titled like a reserved key ("intro", "file:...") is known with its `#` so it can't
    be taken for one; a repeat, or a clash with a numbered key, takes the next free " #N".
    """
    if path in (FRONTMATTER, INTRO) or path.startswith(FILE_PREFIX):
        path = "# " + path
    key, n = path, 1
    while key in used:
        n += 1
        key = f"{path} #{n}"
    return key


def level(section: Section) -> int | None:
    """The heading level a section starts with, or None for the frontmatter, intro and files."""
    if section.key in (FRONTMATTER, INTRO) or section.key.startswith(FILE_PREFIX):
        return None
    found = _heading(_LINE.findall(section.text)[0])
    return found[0] if found else None


def split_text(text: str) -> list[Section]:
    """The sections of one SKILL.md text, in order; joined, they are `text` again."""
    lines = _LINE.findall(text)
    taken = _frontmatter(lines)
    found: list[tuple[str, list[str]]] = []
    if taken:
        found.append((FRONTMATTER, lines[:taken]))
    current: tuple[str, list[str]] = (INTRO, [])
    found.append(current)
    path: list[tuple[int, str]] = []
    used = {FRONTMATTER, INTRO}
    fence: str | None = None
    for line in lines[taken:]:
        bare = line.rstrip("\r\n")
        if fence is not None:
            if re.fullmatch(rf" {{0,3}}{re.escape(fence[0])}{{{len(fence)},}}[ \t]*", bare):
                fence = None
        elif opened := _FENCE_OPEN.match(bare):
            fence = opened.group(1)
        elif heading := _heading(line):
            level, title = heading
            while path and path[-1][0] >= level:
                path.pop()
            path.append(heading)
            key = _free_key(" > ".join(t for _, t in path), used)
            used.add(key)
            current = (key, [])
            found.append(current)
        current[1].append(line)
    return [Section(key, "".join(part)) for key, part in found if part]


def split(folder: Path) -> list[Section]:
    """Every section of the skill in `folder`: SKILL.md's in order, then each file by path."""
    result: list[Section] = []
    others: list[Section] = []
    for rel, path in store.files(folder):
        if rel == SKILL_FILE:
            result = split_text(_read(folder, path))
        else:
            others.append(Section(FILE_PREFIX + rel, _read(folder, path)))
    return result + others


def join(sections: list[Section]) -> str:
    """The SKILL.md text the sections make: `join(split(folder))` is SKILL.md as it was."""
    return "".join(s.text for s in sections if not s.key.startswith(FILE_PREFIX))
