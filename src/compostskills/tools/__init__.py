"""Tool adapters: where an agent tool keeps skills, and how to find and install them."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from compostskills.errors import Refusal


@dataclass(frozen=True)
class InstalledSkill:
    name: str
    tool: str
    place: str
    path: Path
    origin: str | None


@dataclass
class ScanResult:
    skills: list[InstalledSkill] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    places_looked: list[str] = field(default_factory=list)


def skill_folders(root: Path) -> list[Path]:
    """Folders directly under `root` that hold a SKILL.md, sorted by name."""
    if not root.is_dir():
        return []
    return sorted(p for p in root.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())


class ToolAdapter(Protocol):
    name: str

    def find(self, user_home: Path, projects: list[Path], env: Mapping[str, str]) -> ScanResult: ...


def _registry() -> dict[str, ToolAdapter]:
    from compostskills.tools.claude_code import ClaudeCode

    return {"claude-code": ClaudeCode()}


def names() -> list[str]:
    return sorted(_registry())


def get(name: str) -> ToolAdapter:
    adapters = _registry()
    if name not in adapters:
        raise Refusal(f"Unknown tool '{name}'. Supported tools: {', '.join(names())}.")
    return adapters[name]
