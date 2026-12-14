"""Finding skills: a skill is a folder holding a SKILL.md."""

import os
from dataclasses import dataclass
from pathlib import Path

from compostskills.errors import Refusal
from compostskills.store import IGNORED_FOLDERS


def find(tree: Path) -> list[Path]:
    """Every folder in `tree`, `tree` itself included, that holds a SKILL.md, sorted.

    A skill's own subfolders are part of it, so they are not searched for more skills. A linked
    folder holding a SKILL.md is listed, so the safe-path check can refuse it, but no linked
    folder is searched, and nothing under `.git` is.
    """
    found: list[Path] = []

    def unreadable(error: OSError) -> None:  # skipping it would drop its skills without a word
        # Named inside the tree: a downloaded tree sits in a cache folder named by its version.
        where = os.path.relpath(error.filename, tree)
        what = "the folder" if where == "." else where
        raise Refusal(f"Refused: {what} could not be read. Nothing was added.")

    for here, dirnames, _ in os.walk(tree, onerror=unreadable):
        folder = Path(here)
        if (folder / "SKILL.md").is_file():
            found.append(folder)
            dirnames.clear()
        else:
            dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_FOLDERS)
            found.extend(
                folder / d
                for d in dirnames
                if (folder / d).is_symlink() and (folder / d / "SKILL.md").is_file()
            )
    return sorted(found)


class DuplicateSkill(Refusal):
    """Two skills in one source share a name, so neither can be told apart."""

    def __init__(self, name: str, first: str, second: str) -> None:
        self.reason = f"two skills are both named '{name}' ({first} and {second})"
        super().__init__(f"{self.reason[0].upper()}{self.reason[1:]}.")


@dataclass(frozen=True)
class Found:
    name: str
    folder: Path
    path: str  # where the skill sits inside the source, POSIX, "." for the source itself


def named(tree: Path, root_name: str) -> list[Found]:
    """Every skill in `tree` with its name: a folder's own name, or `root_name` for `tree`."""
    found = [
        Found(
            root_name if folder == tree else folder.name,
            folder,
            "." if folder == tree else folder.relative_to(tree).as_posix(),
        )
        for folder in find(tree)
    ]
    seen: dict[str, str] = {}
    for f in found:
        if f.name in seen:
            raise DuplicateSkill(f.name, seen[f.name], f.path)
        seen[f.name] = f.path
    return found
