"""Lineage: where each section of a remix came from, and what the person has done to it."""

from dataclasses import dataclass
from typing import Literal

from compostskills import sections
from compostskills.errors import Refusal
from compostskills.remixes import Remix, SectionOrigin
from compostskills.store import UnsafePath

Status = Literal["unchanged", "edited", "yours", "removed", "no_longer"]


@dataclass(frozen=True)
class Entry:
    key: str
    status: Status
    origin: SectionOrigin | None


def classify(r: Remix) -> list[Entry]:
    """Every section of the remix folder as it is now, and every origin section now gone.

    A gone origin is "no_longer" when it was a heading and a heading of the person's own now
    sits between its nearest surviving neighbours (a rename, so its upstream changes still
    matter), otherwise "removed". Each gone origin is listed after its nearest surviving
    predecessor of its own kind (SKILL.md section or file), or first among its kind when it has
    none, so SKILL.md's sections still come before the files.
    """
    if not r.folder.is_dir():
        raise Refusal(f"The folder of remix '{r.name}' is missing: nothing is at {r.folder}.")
    try:
        current = sections.split(r.folder)
    except UnsafePath as unsafe:
        if unsafe.path == ".":
            what, fix = f"its folder {r.folder}", "Put the folder itself back in its place"
        else:
            what, fix = f"{unsafe.path} in {r.folder}", "Fix or remove that file"
        raise Refusal(
            f"Can't read remix '{r.name}': {what} {unsafe.why}. {fix}, then try again."
        ) from None
    where = {s.key: i for i, s in enumerate(current)}
    origins = {o.key: o for o in r.origins}
    order = [o.key for o in r.origins]

    def survivor(keys: list[str]) -> str | None:
        return next((k for k in keys if k in where), None)

    def gone_status(i: int) -> Status:
        if not sections.is_heading(order[i]):
            return "removed"
        before, after = survivor(order[:i][::-1]), survivor(order[i + 1 :])
        ends = sorted(
            [-1 if before is None else where[before]]
            + [len(current) if after is None else where[after]]
        )
        between = current[ends[0] + 1 : ends[1]]
        if any(s.key not in origins and sections.is_heading(s.key) for s in between):
            return "no_longer"
        return "removed"

    def is_file(key: str) -> bool:
        return key.startswith(sections.FILE_PREFIX)

    trailing: dict[tuple[bool, str | None], list[Entry]] = {}
    for i, key in enumerate(order):
        if key not in where:
            kind = is_file(key)
            kin = [k for k in order[:i][::-1] if is_file(k) == kind]
            entry = Entry(key, gone_status(i), origins[key])
            trailing.setdefault((kind, survivor(kin)), []).append(entry)

    entries: list[Entry] = []
    for kind in (False, True):
        entries += trailing.get((kind, None), [])
        for s in (s for s in current if is_file(s.key) == kind):
            origin = origins.get(s.key)
            if origin is None:
                entries.append(Entry(s.key, "yours", None))
            else:
                same = sections.text_hash(s.text) == origin.text_hash
                entries.append(Entry(s.key, "unchanged" if same else "edited", origin))
            entries += trailing.get((kind, s.key), [])
    return entries
