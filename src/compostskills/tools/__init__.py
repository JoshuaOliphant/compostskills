"""Tool adapters: where an agent tool keeps skills, and how to find and install them."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Protocol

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


@dataclass(frozen=True)
class Place:
    """Where a skill is installed: the person's own skills, one project's, or a folder they named
    with `install --to` (held in `project`, the folder its skills go in)."""

    kind: Literal["personal", "project", "folder"]
    project: Path | None = None

    def label(self) -> str:
        if self.kind == "folder":
            return str(self.project)
        return "personal" if self.kind == "personal" else f"project {self.project}"


class ToolAdapter(Protocol):
    name: str
    title: str  # the tool's name as a person knows it
    reserved: frozenset[str]  # file names an install writes, which a remix can't hold

    def find(self, user_home: Path, projects: list[Path], env: Mapping[str, str]) -> ScanResult: ...

    def skill_folder(self, user_home: Path, place: Place, name: str) -> Path:
        """Where the skill `name` is installed at `place`."""
        ...

    def owns(self, folder: Path) -> bool:
        """Whether compostskills installed `folder`: true only when its marker file is there."""
        ...

    def edited(self, folder: Path) -> bool:
        """Whether a folder compostskills installed was changed since, or can't be checked."""
        ...

    def install(self, src: Path, dest: Path, notice: str, marker: dict[str, str]) -> None:
        """Make `dest` match `src` exactly, plus a NOTICE and the marker, whole or not at all."""
        ...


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
