"""Which bed each remix grows in, with which vegetable, and what the bed's sign says.

A bed is a source. Its number is the source's place in the order the first remix was made from
each, and its vegetable comes from that number alone, so a new skill never moves or changes one
that is there already. Nothing about beds is stored.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from compostskills.garden.vegetables import VEGETABLES, Vegetable
from compostskills.garden.words import listed
from compostskills.license import MIT_BY_NAME, NONE_FOUND
from compostskills.sources import Source
from compostskills.whose import Part


@dataclass(frozen=True)
class Planted:
    """A remix to grow."""

    name: str
    skill: str
    said: str  # what its plant shows, in words
    parts: list[Part]


@dataclass(frozen=True)
class Bed:
    title: str  # the first line of its sign: the source's name
    under: str  # the second: its license
    vegetable: Vegetable
    plants: list[Planted]  # in the order they were made


def vegetables(sources: Iterable[str]) -> dict[str, Vegetable]:
    """The vegetable of each source's bed, in the order of the beds, from the source of every
    remix in the order they were made."""
    beds = dict.fromkeys(sources)
    return {source: VEGETABLES[i % len(VEGETABLES)] for i, source in enumerate(beds)}


def sign(name: str, source: Source | None) -> tuple[str, str]:
    """What the sign of the bed for source `name` says: that name, then its license. `source` is
    its record, or None when it has been taken out of pile.toml by hand."""
    if source is None:
        return name, _NO_LICENSE
    if source.repo is None:
        return name, "A folder on this computer"
    credit = _license(source.license)
    if source.copyright and credit != _NO_LICENSE:
        credit += f", {_copyright(source.copyright)}"
    return name, credit if name == source.repo else f"From {source.repo}. {credit}"


_NO_LICENSE = "No license found"
_UNRECOGNIZED = re.compile(r"unrecognized \(see (.+)\)")


def _license(recorded: str) -> str:
    """The license as `license.detect` records it, in words."""
    if recorded in (NONE_FOUND, "unknown"):
        return _NO_LICENSE
    names = ["MIT" if name == MIT_BY_NAME else name for name in recorded.split(" and ")]
    files = [found[1] for name in names if (found := _UNRECOGNIZED.fullmatch(name))]
    known = [name for name in names if not _UNRECOGNIZED.fullmatch(name)]
    if not known:
        return f"Its license is in {listed(files)}"
    told = f"{listed(known)} license{'' if len(known) == 1 else 's'}"
    return f"{told}, and see {listed(files)}" if files else told


def _copyright(notice: str) -> str:
    """ "Copyright (c) 2026 Somebody" as "© 2026 Somebody"."""
    whose = re.sub(r"^(copyright\b|\(c\)|©|[\s:,])+", "", notice, flags=re.IGNORECASE)
    return f"© {whose}"
