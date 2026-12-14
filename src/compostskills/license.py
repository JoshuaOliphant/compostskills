"""A source's license: its name, and its first copyright line, read from the top of the tree."""

import re
from pathlib import Path

NONE_FOUND = "none found"
FILES = ("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING")
_READ_LIMIT = 64 * 1024
# The first entry whose phrases all appear names the license; more specific texts come first.
_KNOWN: list[tuple[str, tuple[str, ...]]] = [
    ("AGPL-3.0", ("gnu affero general public license", "version 3")),
    ("LGPL-3.0", ("gnu lesser general public license", "version 3")),
    ("LGPL-2.1", ("gnu lesser general public license", "version 2.1")),
    ("GPL-3.0", ("gnu general public license", "version 3")),
    ("GPL-2.0", ("gnu general public license", "version 2")),
    ("Apache-2.0", ("apache license", "version 2.0")),
    ("MPL-2.0", ("mozilla public license", "2.0")),
    ("CC0-1.0", ("cc0 1.0 universal",)),
    ("CC-BY-SA-4.0", ("attribution-sharealike 4.0 international",)),
    ("CC-BY-4.0", ("attribution 4.0 international",)),
    ("Unlicense", ("free and unencumbered software released into the public domain",)),
    ("BSD-3-Clause", ("redistribution and use in source and binary forms", "neither the name")),
    ("BSD-2-Clause", ("redistribution and use in source and binary forms",)),
    ("MIT", ("permission is hereby granted, free of charge",)),
    ("ISC", ("permission to use, copy, modify, and/or distribute this software",)),
]
_PLACEHOLDERS = ("[yyyy]", "{yyyy}", "<year>", "[year]", "free software foundation")


def _license_file(tree: Path) -> Path | None:
    by_name = {p.name.casefold(): p for p in tree.iterdir()} if tree.is_dir() else {}
    for name in FILES:
        candidate = by_name.get(name.casefold())
        # A link could point anywhere on this computer: only a plain file in the tree is read.
        if candidate is not None and candidate.is_file() and not candidate.is_symlink():
            return candidate
    return None


def _name(text: str, file_name: str) -> str:
    flat = re.sub(r"\s+", " ", text).casefold()
    for name, phrases in _KNOWN:
        if all(phrase in flat for phrase in phrases):
            return name
    return f"unrecognized (see {file_name})"


def _copyright(text: str) -> str | None:
    for line in text.splitlines():
        stripped = line.strip()
        lowered = stripped.casefold()
        if not (lowered.startswith("copyright") or stripped.startswith("©")):
            continue
        if any(placeholder in lowered for placeholder in _PLACEHOLDERS):
            continue
        return stripped[:200]
    return None


def detect(tree: Path) -> tuple[str, str | None]:
    """`(license name, first copyright line)`: the name is `"none found"` with no license file."""
    found = _license_file(tree)
    if found is None:
        return NONE_FOUND, None
    with found.open("rb") as handle:
        text = handle.read(_READ_LIMIT).decode("utf-8", errors="replace")
    return _name(text, found.name), _copyright(text)
