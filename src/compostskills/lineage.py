"""Lineage: where each section of a remix came from, and what the person has done to it."""

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Literal

from compostskills import sections
from compostskills.errors import Refusal
from compostskills.remixes import Remix, SectionOrigin
from compostskills.sections import Section
from compostskills.store import Store, UnsafePath

Status = Literal["unchanged", "edited", "yours", "removed", "no_longer"]

# How much of a gone heading's text a heading of the person's own must keep to be its rename.
RENAME_KEPT = 0.5
_WORD = re.compile(r"\w+")


@dataclass(frozen=True)
class Entry:
    key: str
    status: Status
    origin: SectionOrigin | None
    replaced: bool = False


def read(r: Remix) -> list[Section]:
    """Every section of the remix folder as it is now; refuses a folder that can't be read."""
    if not r.folder.is_dir():
        raise Refusal(f"The folder of remix '{r.name}' is missing: nothing is at {r.folder}.")
    try:
        return sections.split(r.folder)
    except UnsafePath as unsafe:
        if unsafe.path == ".":
            what, fix = f"its folder {r.folder}", "Put the folder itself back in its place"
        else:
            what, fix = f"{unsafe.path} in {r.folder}", "Fix or remove that file"
        raise Refusal(
            f"Can't read remix '{r.name}': {what} {unsafe.why}. {fix}, then try again."
        ) from None


def classify(r: Remix, store: Store) -> list[Entry]:
    """Every section of the remix folder as it is now, and every origin section now gone.

    A gone origin is "no_longer" when it was a heading and a heading of the person's own now
    sits between its nearest surviving neighbours and keeps at least half of its text (a
    rename, so its upstream changes still matter), otherwise "removed". Either way `replaced`
    says whether a heading of the person's own sits in its place, where adopt can't tell which
    of their sections an upstream change belongs in. `store` holds the snapshots the gone text
    is read from. Each gone origin is listed after its nearest surviving
    predecessor of its own kind (SKILL.md section or file), or first among its kind when it has
    none, so SKILL.md's sections still come before the files.
    """
    current = read(r)
    where = {s.key: i for i, s in enumerate(current)}
    origins = {o.key: o for o in r.origins}
    order = [o.key for o in r.origins]

    def survivor(keys: list[str]) -> str | None:
        return next((k for k in keys if k in where), None)

    texts: dict[tuple[str, str], dict[str, str]] = {}

    def origin_text(o: SectionOrigin) -> str | None:
        if (o.snapshot, o.skill) not in texts:
            stored = sections.split(store.get(o.snapshot, o.skill))
            texts[o.snapshot, o.skill] = {s.key: s.text for s in stored}
        return texts[o.snapshot, o.skill].get(o.source_key)

    def gone_status(i: int) -> tuple[Status, bool]:
        """The gone origin's status, and whether a heading of the person's own took its place."""
        if not sections.is_heading(order[i]):
            return "removed", False
        before, after = survivor(order[:i][::-1]), survivor(order[i + 1 :])
        ends = sorted(
            [-1 if before is None else where[before]]
            + [len(current) if after is None else where[after]]
        )
        between = current[ends[0] + 1 : ends[1]]
        candidates = [s for s in between if s.key not in origins and sections.is_heading(s.key)]
        if not candidates:
            return "removed", False
        gone = origin_text(origins[order[i]])
        if gone is not None and any(
            share_kept(body(gone), body(s.text)) >= RENAME_KEPT for s in candidates
        ):
            return "no_longer", True
        return "removed", True

    def is_file(key: str) -> bool:
        return key.startswith(sections.FILE_PREFIX)

    trailing: dict[tuple[bool, str | None], list[Entry]] = {}
    for i, key in enumerate(order):
        if key not in where:
            kind = is_file(key)
            kin = [k for k in order[:i][::-1] if is_file(k) == kind]
            status, replaced = gone_status(i)
            entry = Entry(key, status, origins[key], replaced)
            trailing.setdefault((kind, survivor(kin)), []).append(entry)

    entries: list[Entry] = []
    for kind in (False, True):
        entries += trailing.get((kind, None), [])
        for s in (s for s in current if is_file(s.key) == kind):
            origin = origins.get(s.key)
            if origin is None:
                entries.append(Entry(s.key, "yours", None))
            else:
                same = sections.text_hash(s.text) == origin.text_hash or (
                    not is_file(s.key)
                    and (was := origin_text(origin)) is not None
                    and sections.same_but_blank_lines_at_end(s.text, was)
                )
                entries.append(Entry(s.key, "unchanged" if same else "edited", origin))
            entries += trailing.get((kind, s.key), [])
    return entries


def body(text: str) -> str:
    """A heading section's text under its heading line."""
    return text.partition("\n")[2]


def words(text: str) -> list[str]:
    return _WORD.findall(text.casefold())


def share_kept(gone: str, mine: str) -> float:
    """How much of `gone`'s words `mine` keeps, in order, from 0 to 1; a `gone` with no words is
    kept whole. Words, not characters: any long text holds most of a short text's letters."""
    was, now = words(gone), words(mine)
    if not was:
        return 1.0
    blocks = SequenceMatcher(None, was, now, autojunk=False).get_matching_blocks()
    return sum(b.size for b in blocks) / len(was)
