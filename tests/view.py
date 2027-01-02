"""What the tests of the page share: a reader of its data that uses none of the code that wrote it,
and a skill to change."""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

STEPS = "# Steps\nWalk to the end of the garden, then look under the third pot for it.\n"
FERNS = "# Ferns\nKeep them damp, out of the wind and away from the afternoon sun.\n"
MOSS = "# Moss\nLeave it alone; it does well enough on the north side of anything.\n"
BODY = "Read me first.\n" + STEPS + FERNS + MOSS

FRONT, OPENING = "Name and description", "Opening words"  # what the page calls those two parts


@dataclass(frozen=True)
class Seen:
    """One part as the page has it."""

    name: str  # with the headings it is under in front
    whose: str
    told: dict  # all of what the page's data says of it

    @property
    def is_file(self) -> bool:
        return bool(self.told.get("file"))

    def runs(self, which: str = "says") -> list[str] | None:
        """Its words, the shared ones and those of only this version by turns."""
        said = self.told.get(which)
        return [run for _, *block in said["blocks"] for run in block] if said else None


SeenParts = Callable[..., list[Seen]]  # a remix's name to its parts


def data(page: str) -> list[dict]:
    """The skills in the page's data."""
    [found] = re.findall(r'<script type="application/json" id="skills">(.*?)</script>', page)
    return json.loads(found)


def parts(page: str, remix: str = "mine") -> list[Seen]:
    """A remix's parts in the order they are read."""
    [skill] = [s for s in data(page) if s["name"] == remix]
    found, above = [], []
    for told in skill["parts"]:
        name = told["what"]
        if not told.get("file"):
            above = [*above[: told.get("deep", 0)], name]
            name = " > ".join(above)
        found.append(Seen(name, told["whose"], told))
    return found


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_bytes().decode()
    assert old in text
    path.write_bytes(text.replace(old, new, 1).encode())
