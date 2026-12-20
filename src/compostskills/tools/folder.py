"""Any folder that holds one folder per skill, for a tool compostskills has no adapter for.

`install --to <folder>` writes a remix into `<folder>/<remix>` exactly as Claude Code's adapter
writes into its skills folder: the same files, NOTICE and marker, and the same rules on what it
may write over. It is never scanned and can't be named with `--tool`.
"""

from pathlib import Path

from compostskills.tools import Place
from compostskills.tools.claude_code import ClaudeCode


class Folder(ClaudeCode):
    name = "folder"
    title = "a folder"

    def skill_folder(self, user_home: Path, place: Place, name: str) -> Path:
        assert place.project is not None  # a folder place always names its folder
        return place.project / name
