#!/usr/bin/env python3
"""Print one version's entry in CHANGELOG.md, as the notes for its GitHub release.

    scripts/release_notes.py            the version in pyproject.toml
    scripts/release_notes.py 0.4.4      that version

Exits 1 when the version has no entry, or its entry has no day or no text. The tests run it on
this repo, so such a version fails CI and stops before it is published.

An entry's heading is `## <version> - YYYY-MM-DD`. GitHub shows every line break in release notes
as a break, so the lines of a paragraph or a list item are joined. Code belongs in a fence.
"""

import re
import sys
import tomllib
from datetime import date
from pathlib import Path

VERSION_HEADING = re.compile(r"## (\d\S*)(?: - (\d{4}-\d\d-\d\d))?\s*")
FENCE = re.compile(r"\s*(?:```|~~~)")
STANDS_ALONE = re.compile(r"\s*(?:#{1,6} |\|)")  # a heading or a table row
STARTS_BLOCK = re.compile(r"\s*(?:#{1,6} |\||>|[-*+] |\d+[.)] )")


def entry(changelog: str, version: str) -> str:
    """`version`'s text in `changelog`, or ValueError saying what is missing."""
    heading = f"'## {version} - YYYY-MM-DD'"
    lines = changelog.splitlines()
    headings = [
        (i, match)
        for i, (line, code) in enumerate(zip(lines, in_fence(lines), strict=True))
        if not code and (match := VERSION_HEADING.fullmatch(line))
    ]
    for n, (start, match) in enumerate(headings):
        if match[1] != version:
            continue
        if match[2] is None:
            raise ValueError(f"the entry has no day: write its heading as {heading}")
        date.fromisoformat(match[2])
        end = headings[n + 1][0] if n + 1 < len(headings) else len(lines)
        text = joined(lines[start + 1 : end])
        if all(STANDS_ALONE.match(line) for line in text.splitlines() if line):
            raise ValueError("the entry says nothing: write what changed")
        return text
    raise ValueError(f"no entry: add one under {heading}")


def joined(lines: list[str]) -> str:
    """`lines` with each paragraph and list item on one line, and fenced code as it was."""
    out: list[str] = []
    joinable = False  # whether the next line can continue the last one
    for line, code in zip(lines, in_fence(lines), strict=True):
        if code:
            out.append(line)
            joinable = False
        elif joinable and line.strip() and not STARTS_BLOCK.match(line):
            out[-1] = f"{out[-1].rstrip()} {line.strip()}"
        else:
            out.append(line)
            joinable = bool(line.strip()) and not STANDS_ALONE.match(line)
    return "\n".join(out).strip()


def in_fence(lines: list[str]) -> list[bool]:
    """Whether each line is part of a fenced block, its opening and closing lines included."""
    marks: list[bool] = []
    inside = False
    for line in lines:
        fence = bool(FENCE.match(line))
        marks.append(inside or fence)
        inside = inside != fence
    return marks


def main(argv: list[str]) -> int:
    version = argv[0] if argv else tomllib.loads(read("pyproject.toml"))["project"]["version"]
    try:
        print(entry(read("CHANGELOG.md"), version))
    except ValueError as problem:
        print(f"CHANGELOG.md, {version}: {problem}", file=sys.stderr)
        return 1
    return 0


def read(name: str) -> str:
    return Path(name).read_text(encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
