"""A source's license: its name, and its first copyright line, read from the top of the tree."""

import re
from pathlib import Path

NONE_FOUND = "none found"
# A file that names MIT by its title alone, with none of the license's text. GitHub's license
# detector calls such a file no license at all; the name says what the file does hold.
MIT_BY_NAME = "MIT (by name only)"
# LICENSE, LICENCE, LICENSE-MIT, COPYING.txt, UNLICENSE and the like, in any case.
_FILE_STARTS = ("license", "licence", "copying", "unlicense")
_READ_LIMIT = 64 * 1024
# How much of the text a GNU license's title is looked for in. Each GNU text names the others
# further down (GPLv3 names the Affero and Lesser licenses), so only its title counts.
_TITLE_SPAN = 400
# The first entry whose phrases all appear names the license; more specific texts come first.
# Entries marked True are matched on the title only.
_KNOWN: list[tuple[str, tuple[str, ...], bool]] = [
    ("AGPL-3.0", ("gnu affero general public license", "version 3"), True),
    ("LGPL-3.0", ("gnu lesser general public license", "version 3"), True),
    ("LGPL-2.1", ("gnu lesser general public license", "version 2.1"), True),
    ("GPL-3.0", ("gnu general public license", "version 3"), True),
    ("GPL-2.0", ("gnu general public license", "version 2"), True),
    ("Apache-2.0", ("apache license", "version 2.0"), False),
    ("MPL-2.0", ("mozilla public license", "2.0"), False),
    ("CC0-1.0", ("cc0 1.0 universal",), False),
    ("CC-BY-SA-4.0", ("attribution-sharealike 4.0 international",), False),
    ("CC-BY-4.0", ("attribution 4.0 international",), False),
    ("Unlicense", ("free and unencumbered software released into the public domain",), False),
    (
        "BSD-3-Clause",
        ("redistribution and use in source and binary forms", "neither the name"),
        False,
    ),
    ("BSD-2-Clause", ("redistribution and use in source and binary forms",), False),
    ("MIT", ("permission is hereby granted, free of charge",), False),
    ("ISC", ("permission to use, copy, modify, and/or distribute this software",), False),
]
# The titles the MIT License goes by, as the whole of a file's text apart from its copyright line.
_MIT_TITLES = re.compile(r"(?:the )?mit(?: license)?(?: \(mit\))?")
_PLACEHOLDERS = ("[yyyy]", "{yyyy}", "<year>", "[year]", "free software foundation")
# A notice, not prose that starts with the word: "Copyright (c) ...", "Copyright 2026 ...", "©".
_NOTICE = re.compile(r"^(?:©|copyright\b.*?(?:\(c\)|©|\b(?:19|20)\d\d\b))")


def _license_files(tree: Path) -> list[Path]:
    if not tree.is_dir():
        return []
    return sorted(
        p
        for p in tree.iterdir()
        if p.name.casefold().startswith(_FILE_STARTS)
        # A link could point anywhere on this computer: only a plain file in the tree is read.
        and p.is_file()
        and not p.is_symlink()
    )


def _name(text: str, file_name: str) -> str:
    flat = re.sub(r"\s+", " ", text).casefold()
    for name, phrases, title_only in _KNOWN:
        where = flat[:_TITLE_SPAN] if title_only else flat
        if all(phrase in where for phrase in phrases):
            return name
    rest = [line.strip().casefold() for line in text.splitlines()]
    rest = [line for line in rest if line and not _NOTICE.match(line)]
    if len(rest) == 1 and _MIT_TITLES.fullmatch(rest[0]):
        return MIT_BY_NAME
    return f"unrecognized (see {file_name})"


def is_mit(name: str) -> bool:
    """Whether a source's license name, as `detect` gives it, includes the MIT License."""
    return any(part in ("MIT", MIT_BY_NAME) for part in name.split(" and "))


def _copyright(text: str) -> str | None:
    for line in text.splitlines():
        stripped = line.strip()
        lowered = stripped.casefold()
        if not _NOTICE.match(lowered):
            continue
        if any(placeholder in lowered for placeholder in _PLACEHOLDERS):
            continue
        return stripped[:200]
    return None


def detect(tree: Path) -> tuple[str, str | None]:
    """`(license name, first copyright line)`: the name is `"none found"` with no license file.

    A repo with several license files (LICENSE-MIT and LICENSE-APACHE) gets every name found,
    joined with " and "; the copyright line is the first one in any of them.
    """
    names: list[str] = []
    notice: str | None = None
    for found in _license_files(tree):
        with found.open("rb") as handle:
            text = handle.read(_READ_LIMIT).decode("utf-8", errors="replace")
        if (name := _name(text, found.name)) not in names:
            names.append(name)
        notice = notice or _copyright(text)
    return (" and ".join(names) or NONE_FOUND), notice
