"""Claude Code: personal skills in ~/.claude/skills, project skills in <project>/.claude/skills."""

from collections.abc import Mapping
from pathlib import Path

from compostskills.tools import InstalledSkill, ScanResult

TOOL = "Claude Code"


def skill_folders(root: Path) -> list[Path]:
    """Folders directly under `root` that hold a SKILL.md, sorted by name."""
    if not root.is_dir():
        return []
    return sorted(p for p in root.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())


class ClaudeCode:
    name = "claude-code"

    def find(self, user_home: Path, projects: list[Path], env: Mapping[str, str]) -> ScanResult:
        result = ScanResult()
        places = [("personal", user_home / ".claude" / "skills")]
        places += [(f"project {p.name}", p / ".claude" / "skills") for p in projects]
        for label, root in places:
            place = f"{TOOL}, {label}"
            result.places_looked.append(f"{place} ({root})")
            for folder in skill_folders(root):
                skill = InstalledSkill(folder.name, TOOL, place, folder, origin=None)
                result.skills.append(skill)
        return result
