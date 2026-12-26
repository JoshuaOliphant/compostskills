"""Whose words each part of a remix holds, checked against the versions of its skill that were kept.

This is not `lineage`: a lineage status says what a section is tracked against, so upstream's
changes are never dropped. Here the question is who wrote what the section says now. An adopted
change is upstream's words at once, and so is a section whose parent heading was renamed.

An original is a part of the skill as upstream had it, known by its name, with its text at each
kept version. Each original answers for one part of the remix at most.
"""

import heapq
from collections import Counter
from dataclasses import dataclass, field
from typing import Literal

from compostskills import lineage, pending, rulings, sections, snapshots
from compostskills.errors import Refusal
from compostskills.manifest import Manifest
from compostskills.remixes import Remix
from compostskills.sections import FILE_PREFIX, INTRO, Section, is_file, wording
from compostskills.store import SnapshotId, Store

# An original with fewer words than this is known under another name only by where it sits: any
# text at all keeps half of a few words.
FEW_WORDS = 8
# How many times a word of one text may meet the same word in the other before lining them up takes
# longer than a person would wait. Two long pages meet some hundred thousand times.
TOO_MANY_MEETINGS = 2_000_000

Whose = Literal["upstream", "changed", "yours", "gone"]


@dataclass(frozen=True)
class Part:
    key: str  # its name as `sections` gives it
    whose: Whose
    original: str | None = None  # the name upstream had for it
    words: int | None = 0  # how many it has under its heading, or None for a file that isn't text
    # What it says under its heading, or said when it is gone; None for a file that isn't text
    text: str | None = field(default="", repr=False, compare=False)
    # and for one that was changed, what its original said
    before: str | None = field(default=None, repr=False, compare=False)


def stem_of(key: str) -> str | None:
    """Which part of the skill's folder a part is in, a stem of its plant: None for SKILL.md, a
    top-level folder's name, or "" for the files in no folder."""
    if not is_file(key):
        return None
    folder, slash, _ = key.removeprefix(FILE_PREFIX).partition("/")
    return folder if slash else ""


@dataclass
class _Matches:
    """Which original each part of the remix came from."""

    original: dict[str, str] = field(default_factory=dict)  # a part's name to its original's
    part: dict[str, str] = field(default_factory=dict)  # and back

    def add(self, part: str, original: str) -> None:
        self.original[part] = original
        self.part[original] = part


def parts(m: Manifest, store: Store, r: Remix) -> list[Part]:
    """Every part of `r` in the order `lineage` lists them, and each part of the version it
    follows that is gone from it, after the one it used to follow. In a skill the person marked as
    theirs, every part it has is theirs."""
    now = [s for s in lineage.read(r) if not _blank(s)]
    kept = _kept_versions(m, store, r)
    versions = [[s for s in version if not _blank(s)] for version in kept.values()]
    if not versions:
        raise _at_odds(r, "names no version of the skill it came from")
    found = _Matches()
    theirs = _same_text(now, versions, found)
    originals = {s.key for version in versions for s in version}
    for s in now:
        if s.key not in theirs and s.key in originals and s.key not in found.part:
            found.add(s.key, s.key)
    _under_another_name([s for s in now if s.key not in theirs], now, versions, found)

    # by whether they are files, and the part each comes after
    gone: dict[tuple[bool, str | None], list[Part]] = {}
    for o in r.origins:
        if o.source_key in found.part:
            continue
        order = [s.key for s in kept[o.snapshot]]
        if o.source_key not in order:
            raise _at_odds(r, f"names '{o.source_key}', which isn't in the version it came from")
        at = order.index(o.source_key)
        if _blank(kept[o.snapshot][at]):
            continue
        before = _nearest(order[:at][::-1], found, o.source_key)
        left_out = Part(o.source_key, "gone", o.source_key, text=_says(kept[o.snapshot][at]))
        gone.setdefault((is_file(o.source_key), before), []).append(left_out)

    before = {s.key: s for version in kept.values() for s in version}
    before |= {
        o.source_key: s for o in r.origins for s in kept[o.snapshot] if s.key == o.source_key
    }
    result: list[Part] = []
    for files in (False, True):
        result += gone.get((files, None), [])
        for s in (s for s in now if is_file(s.key) == files):
            original = found.original.get(s.key)
            whose = "upstream" if s.key in theirs else "yours" if original is None else "changed"
            if r.mine:
                whose = "yours"
            was = _says(before[original]) if whose == "changed" and original else None
            result.append(Part(s.key, whose, original, _words(s), _says(s), was))
            result += gone.get((files, s.key), [])
    return result


def _blank(s: Section) -> bool:
    """Whether a part is only the blank lines between the description and the first heading. They
    say nothing, so nobody wrote them and nobody can leave them out."""
    return s.key == INTRO and not s.text.strip()


def _at_odds(r: Remix, what: str) -> Refusal:
    """The record was changed by hand: no command writes one like it."""
    return Refusal(
        f"Can't tell whose words remix '{r.name}' holds: its record in pile.toml {what}. "
        "Put the record right, then try again."
    )


def _kept_versions(m: Manifest, store: Store, r: Remix) -> dict[SnapshotId, list[Section]]:
    """The skill at every version kept, oldest first: those recorded for its source, the one
    waiting since the last `status`, and those the remix or its rulings name. The copy a ruling
    kept of the remix is left out: its words are the person's."""
    ids = {x.id: r.skill for x in snapshots.for_source(m, r.source) if x.skill == r.skill}
    ids |= {o.snapshot: o.skill for o in r.origins if o.snapshot not in ids}
    waiting = pending.get(m, r.source)
    if waiting is not None and r.skill in waiting.snapshots:
        ids.setdefault(waiting.snapshots[r.skill], r.skill)
    for ruling in rulings.all(m):
        if ruling.remix == r.name:
            ids.setdefault(ruling.old_snapshot, r.skill)
            ids.setdefault(ruling.new_snapshot, r.skill)
    return {sid: sections.split(store.get(sid, skill)) for sid, skill in ids.items()}


def _same_text(now: list[Section], versions: list[list[Section]], found: _Matches) -> set[str]:
    """The parts that say what a part of some kept version says, wherever they sit now."""
    saying: dict[str, dict[str, None]] = {}
    for s in (s for version in versions for s in version):
        saying.setdefault(wording(s.text), {})[s.key] = None
    theirs = {s.key: saying[text] for s in now if (text := wording(s.text)) in saying}
    for key, originals in theirs.items():  # one still under its own name is that one
        if key in originals:
            found.add(key, key)
    for key, originals in theirs.items():
        if key not in found.original:
            free = next((o for o in originals if o not in found.part), None)
            if free is not None:  # none: the person repeats a part that is there already
                found.add(key, free)
    return set(theirs)


def _under_another_name(
    changed: list[Section], now: list[Section], versions: list[list[Section]], found: _Matches
) -> None:
    """Match each part that keeps at least half the words of an original under another name, the
    closest first."""
    new = {s.key: _Text(s) for s in changed if s.key not in found.original}
    where = {s.key: i for i, s in enumerate(now)}
    settled = _Matches(dict(found.original), dict(found.part))
    # Lining up two texts word by word is slow, so it waits until a pair is the closest left going
    # by the words they share in any order, which is never less than what is kept in order.
    close: list[tuple[float, int, int, bool, str, str, _Text]] = []
    for version in versions:
        order = [s.key for s in version]
        for i, original in enumerate(version):
            if original.key in found.part:
                continue
            gone = _Text(original)
            for key, mine in new.items():
                if is_file(key) != is_file(original.key):
                    continue
                if gone.total < FEW_WORDS and not _sits_where(
                    key, original.key, order, i, where, settled
                ):
                    continue
                if (share := gone.share_in(mine)) >= lineage.RENAME_KEPT:
                    close.append((-share, where[key], i, False, key, original.key, gone))
    heapq.heapify(close)
    while close:
        share, at, i, in_order, part, original, gone = heapq.heappop(close)
        if part in found.original or original in found.part or -share < lineage.RENAME_KEPT:
            continue
        if in_order:
            found.add(part, original)
        else:
            share = -gone.share_kept_by(new[part])
            heapq.heappush(close, (share, at, i, True, part, original, gone))


def _says(s: Section) -> str | None:
    """What a part says, a heading's without its heading line; None when it isn't text."""
    if not sections.is_text(s.text):
        return None
    return lineage.body(s.text) if sections.is_heading(s.key) else s.text


def _words(s: Section) -> int | None:
    """How many words a part has, a heading's without its heading line; None when it isn't text."""
    said = _says(s)
    return None if said is None else len(lineage.words(said))


class _Text:
    """A part's words, as it is known by them under another name: a heading's without its heading
    line, and none for a file that isn't text."""

    def __init__(self, s: Section) -> None:
        heading = sections.is_heading(s.key)
        self.text = lineage.body(s.text) if heading else s.text if sections.is_text(s.text) else ""
        self.words = Counter(lineage.words(self.text))
        self.total = self.words.total()

    def share_in(self, other: "_Text") -> float:
        """How much of its words `other` has, in any order."""
        return (self.words & other.words).total() / self.total if self.total else 1.0

    def share_kept_by(self, other: "_Text") -> float:
        """How much of its words `other` keeps in order, or has at all when the two are too
        long and too repetitive (a table of numbers) to line up."""
        meetings = sum(n * other.words[word] for word, n in self.words.items())
        if meetings > TOO_MANY_MEETINGS:
            return self.share_in(other)
        return lineage.share_kept(self.text, other.text)


def _sits_where(
    key: str, original: str, order: list[str], i: int, where: dict[str, int], settled: _Matches
) -> bool:
    """Whether heading `key` sits between the parts that heading `original` sat between."""
    if not (sections.is_heading(key) and sections.is_heading(original)):
        return False
    before = _nearest(order[:i][::-1], settled, original)
    after = _nearest(order[i + 1 :], settled, original)
    ends = sorted(
        [-1 if before is None else where[before], len(where) if after is None else where[after]]
    )
    return ends[0] < where[key] < ends[1]


def _nearest(originals: list[str], found: _Matches, like: str) -> str | None:
    """The part that the first of `originals` still on the plant is now, of the same kind as
    `like`: a file, or a part of SKILL.md."""
    here = (found.part[o] for o in originals if o in found.part)
    return next((key for key in here if is_file(key) == is_file(like)), None)
