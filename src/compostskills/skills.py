"""Finding skills: a skill is a folder holding a SKILL.md."""

import os
from pathlib import Path

from compostskills.store import IGNORED_FOLDERS


def find(tree: Path) -> list[Path]:
    """Every folder in `tree`, `tree` itself included, that holds a SKILL.md, sorted.

    A skill's own subfolders are part of it, so they are not searched for more skills. A linked
    folder holding a SKILL.md is listed, so the safe-path check can refuse it, but no linked
    folder is searched, and nothing under `.git` is.
    """
    found: list[Path] = []
    for here, dirnames, _ in os.walk(tree):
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
