"""Lineage: where each section of a remix came from, and what the person has done to it."""

from dataclasses import dataclass
from typing import Literal

from compostskills import sections
from compostskills.errors import Refusal
from compostskills.remixes import Remix, SectionOrigin

Status = Literal["unchanged", "edited", "yours", "removed", "no_longer"]


@dataclass(frozen=True)
class Entry:
    key: str
    status: Status
    origin: SectionOrigin | None


def classify(r: Remix) -> list[Entry]:
    """Every section of the remix folder as it is now, and every origin section now gone.

    A gone origin is "no_longer" when it was a heading and a heading of the person's own now
    sits where it was (a rename, so its upstream changes still matter), otherwise "removed".
    Gone origins are listed where they used to be.
    """
    if not r.folder.is_dir():
        raise Refusal(f"The folder of remix '{r.name}' is missing: nothing is at {r.folder}.")
    current = sections.split(r.folder)
    where = {s.key: i for i, s in enumerate(current)}
    origins = {o.key: o for o in r.origins}
    order = [o.key for o in r.origins]

    def gone_status(i: int) -> Status:
        before = [where[k] for k in order[:i] if k in where]
        after = [where[k] for k in order[i + 1 :] if k in where]
        low = max(before, default=-1)
        high = min(after, default=len(current))
        low, high = min(low, high), max(low, high)
        between = current[low + 1 : high]
        if sections.is_heading(order[i]) and any(
            s.key not in origins and sections.is_heading(s.key) for s in between
        ):
            return "no_longer"
        return "removed"

    gone = [i for i, key in enumerate(order) if key not in where]
    entries: list[Entry] = []
    for s in current:
        origin = origins.get(s.key)
        if origin is None:
            entries.append(Entry(s.key, "yours", None))
            continue
        here = order.index(s.key)
        while gone and gone[0] < here:
            i = gone.pop(0)
            entries.append(Entry(order[i], gone_status(i), origins[order[i]]))
        same = sections.text_hash(s.text) == origin.text_hash
        entries.append(Entry(s.key, "unchanged" if same else "edited", origin))
    entries += [Entry(order[i], gone_status(i), origins[order[i]]) for i in gone]
    return entries
