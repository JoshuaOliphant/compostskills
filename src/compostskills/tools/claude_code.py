"""Claude Code: personal skills in ~/.claude/skills, project skills in <project>/.claude/skills,
and the skills inside installed plugins."""

from collections.abc import Mapping
from pathlib import Path

from compostskills.tools import InstalledSkill, ScanResult, claude_plugins, skill_folders

TOOL = "Claude Code"


class ClaudeCode:
    name = "claude-code"

    def find(self, user_home: Path, projects: list[Path], env: Mapping[str, str]) -> ScanResult:
        result = ScanResult()
        places = [("personal", user_home / ".claude" / "skills")]
        places += [(f"project {p.name}", p / ".claude" / "skills") for p in projects]
        for label, root in places:
            place = f"{TOOL}, {label}"
            result.places_looked.append(f"{place} ({root})")
            try:
                folders = skill_folders(root)
            except OSError:
                result.notes.append(f"{place} could not be read ({root}).")
                continue
            for folder in folders:
                skill = InstalledSkill(folder.name, TOOL, place, folder, origin=None)
                result.skills.append(skill)
        result.places_looked.append(f"{TOOL}, plugins (listed by the claude command)")
        try:
            result.skills += claude_plugins.plugin_skills(env, result.notes)
        except claude_plugins.ClaudeCliMissing:
            result.notes.append(
                "Plugin skills could not be read: the Claude Code CLI (claude) was not found."
            )
        except claude_plugins.ClaudeCliFailed as error:
            result.notes.append(f"Plugin skills could not be read: {error}.")
        return result
