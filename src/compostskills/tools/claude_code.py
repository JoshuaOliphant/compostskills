"""Claude Code: personal skills in ~/.claude/skills, project skills in <project>/.claude/skills,
and the skills inside installed plugins."""

import json
import shutil
import tempfile
from collections.abc import Mapping
from pathlib import Path

from compostskills.files import INCOMING, OUTGOING, write_new
from compostskills.store import UnsafePath, files, holds_unkept, read, snapshot_id
from compostskills.tools import InstalledSkill, Place, ScanResult, claude_plugins, skill_folders

TOOL = "Claude Code"
MARKER = ".compostskills.json"
NOTICE = "NOTICE"
INSTALLED = "installed"  # the marker's key for the id of what was installed, the marker left out


class ClaudeCode:
    name = "claude-code"
    title = TOOL
    reserved = frozenset({MARKER})

    def skill_folder(self, user_home: Path, place: Place, name: str) -> Path:
        root = user_home if place.kind == "personal" else place.project
        assert root is not None  # a project place always names its project
        return root / ".claude" / "skills" / name

    def owns(self, folder: Path) -> bool:
        marker = folder / MARKER
        return not marker.is_symlink() and marker.is_file()

    def edited(self, folder: Path) -> bool:
        try:
            recorded = json.loads((folder / MARKER).read_text(encoding="utf-8")).get(INSTALLED)
            now = snapshot_id(folder, frozenset({MARKER}))
        except (OSError, ValueError, AttributeError, UnsafePath):
            return True  # a marker or a folder that can't be read is never written over unasked
        return recorded != now or holds_unkept(folder)

    def install(self, src: Path, dest: Path, notice: str, marker: dict[str, str]) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=INCOMING, dir=dest.parent))
        try:
            staging.chmod(0o755)  # mkdtemp makes it private; a skill is read like any folder
            for rel, path in files(src):
                copy = staging / rel
                copy.parent.mkdir(parents=True, exist_ok=True)
                write_new(copy, read(src, path))
                shutil.copymode(path, copy)
            own = staging / NOTICE
            text = notice.encode()
            if own.is_file():  # the skill's own NOTICE is kept, after the one naming its sources
                text += b"\nThe skill's own NOTICE follows.\n\n" + own.read_bytes()
                own.unlink()  # its mode was the skill's: the NOTICE written here is never code
            write_new(own, text)
            stamp = {**marker, INSTALLED: snapshot_id(staging)}
            write_new(staging / MARKER, (json.dumps(stamp, indent=2) + "\n").encode("utf-8"))
            old = None
            if dest.exists():
                old = Path(tempfile.mkdtemp(prefix=OUTGOING, dir=dest.parent))
                dest.rename(old / dest.name)
            try:
                staging.rename(dest)
            except BaseException:
                if old is not None:
                    (old / dest.name).rename(dest)
                    old.rmdir()
                raise
            if old is not None:
                shutil.rmtree(old, ignore_errors=True)  # the install is in place: never undo it
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise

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
