"""Section arms: the skill under test with one top-level section of its SKILL.md taken out.

A top-level section is the intro, or a heading at the shallowest level SKILL.md uses, with every
deeper heading under it. The frontmatter is never taken out, since the agent needs it to find
the skill at all.
"""

import shutil
from pathlib import Path

from compostskills import sections
from compostskills.sections import FILE_PREFIX, FRONTMATTER, INTRO, Section


def _groups(parts: list[Section]) -> list[tuple[str, list[Section]]]:
    """SKILL.md's top-level sections, by key, each with the sections under it."""
    body = [s for s in parts if s.key != FRONTMATTER and not s.key.startswith(FILE_PREFIX)]
    levels = [lv for s in body if (lv := sections.level(s)) is not None]
    top = min(levels, default=None)
    groups: list[tuple[str, list[Section]]] = []
    for part in body:
        # A section starts a group of its own when it is the intro, a top-level heading, or a
        # deeper heading with no top-level heading before it to belong to.
        if part.key == INTRO or sections.level(part) == top or not groups or groups[-1][0] == INTRO:
            groups.append((part.key, [part]))
        else:
            groups[-1][1].append(part)
    return [(key, group) for key, group in groups if "".join(s.text for s in group).strip()]


def top_level(skill_folder: Path) -> list[str]:
    """The keys of the sections a section-mode fit test takes out one at a time."""
    return [key for key, _ in _groups(sections.split(skill_folder))]


def without_section(skill_folder: Path, heading_path: str, into: Path) -> Path:
    """A copy of the skill at `into` whose SKILL.md lacks the top-level section `heading_path`
    and everything under it; every other file stays as it is."""
    parts = sections.split(skill_folder)
    dropped = {id(s) for key, group in _groups(parts) if key == heading_path for s in group}
    shutil.copytree(skill_folder, into, symlinks=False)
    kept = [s for s in parts if id(s) not in dropped]
    # The same bytes back: text that isn't UTF-8 was read with surrogateescape and stays as it was.
    (into / sections.SKILL_FILE).write_bytes(sections.join(kept).encode("utf-8", "surrogateescape"))
    return into
