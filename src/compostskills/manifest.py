"""The manifest: a `pile.toml`, `<home>/pile.toml` or compost's own, named with `--manifest`.

Everything compostskills owns sits under one top-level `[compostskills]` table, as arrays of
tables (`[[compostskills.source]]`, `[[compostskills.snapshot]]`, ...). `save` keeps every other
line of the file as it was read and in order (only giving a last line its missing line ending,
and one blank line before compostskills' part), and writes compostskills' tables fresh at the
end of the file. Before writing, it reads the result back and refuses, writing
nothing, unless everything outside `[compostskills]` means what it meant before. compost's own
`pile.py` ignores the `[compostskills]` table, so it still loads the file.
"""

import os
import re
import stat
import tempfile
import tomllib
from pathlib import Path
from typing import Any

import tomlkit
from tomlkit.exceptions import ParseError
from tomlkit.items import AoT, Item, Table
from tomlkit.toml_document import TOMLDocument

from compostskills.context import Context
from compostskills.errors import Refusal

ROOT = "compostskills"


# A table header line: `[...]` or `[[...]]`, and whether it opens one of compostskills' own tables.
_HEADER = re.compile(r"^\s*\[")
_OURS = re.compile(rf"^\s*\[\[?\s*{ROOT}\s*[.\]]")
# Lines with their endings; a last line without one is still a line.
_LINE = re.compile(r"[^\n]*\n|[^\n]+$")


class Manifest:
    def __init__(self, path: Path, document: TOMLDocument, text: str = "") -> None:
        self.path = path
        self._doc = document
        self._read = text

    @classmethod
    def load(cls, path: Path) -> "Manifest":
        """Read `path`; a missing file is an empty manifest."""
        if not path.exists():
            return cls(path, tomlkit.document())
        try:
            text = path.read_bytes().decode("utf-8")  # keeps `\r\n` line endings as they are
        except OSError as error:
            raise Refusal(f"The manifest {path} could not be read ({error.strerror}).") from error
        except UnicodeDecodeError as error:
            raise Refusal(f"The manifest {path} is not UTF-8 text.") from error
        try:
            return cls(path, tomlkit.parse(text), text)
        except ParseError as error:
            raise Refusal(f"The manifest {path} is not valid TOML: {error}") from error

    def _existing_root(self) -> Table | None:
        root = self._doc.get(ROOT)
        if root is not None and not isinstance(root, Table):
            raise Refusal(f"The manifest {self.path} has '{ROOT}' that is not a table.")
        return root

    def _root(self) -> Table:
        root = self._existing_root()
        if root is None:
            root = tomlkit.table(is_super_table=True)
            self._doc.append(ROOT, root)
        return root

    def compost_sources(self) -> list[dict[str, Any]]:
        """compost's own `[[source]]` entries, for reading only."""
        return self._records(self._doc.get("source", []), "source")

    def items(self, table: str) -> list[dict[str, Any]]:
        root = self._existing_root()
        return self._records([] if root is None else root.get(table, []), f"{ROOT}.{table}")

    def _records(self, found: Any, name: str) -> list[dict[str, Any]]:
        if not isinstance(found, AoT | list):
            raise Refusal(f"The manifest {self.path} has '{name}' that is not a list.")
        records = [item.unwrap() if isinstance(item, Item) else item for item in found]
        if not all(isinstance(record, dict) for record in records):
            raise Refusal(f"The manifest {self.path} has '{name}' entries that are not tables.")
        return [dict(record) for record in records]

    def append(self, table: str, item: dict[str, Any]) -> None:
        root = self._root()
        if table not in root:
            root.append(table, tomlkit.aot())
        root[table].append(_table(item))

    def replace(self, table: str, items: list[dict[str, Any]]) -> None:
        root = self._root()
        array = tomlkit.aot()
        for item in items:
            array.append(_table(item))
        if table in root:
            del root[table]
        if items:
            root.append(table, array)

    def save(self) -> None:
        """Write the manifest in one step, keeping the file's mode and any link to it.

        Every line outside compostskills' tables is written back as it was read; those tables
        are written fresh at the end. Refuses, writing nothing, if the result would read back
        differently outside `[compostskills]`, or would not read back at all.
        """
        text = self._render()
        target = self.path.resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        mode = stat.S_IMODE(target.stat().st_mode) if target.exists() else 0o644
        fd, temp = tempfile.mkstemp(prefix=".pile-", suffix=".toml", dir=target.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
            os.chmod(temp, mode)
            os.replace(temp, target)
        except BaseException:
            Path(temp).unlink(missing_ok=True)
            raise
        self._read = text

    def _render(self) -> str:
        root = self._existing_root()
        ours_data = {} if root is None else root.unwrap()
        newline = "\r\n" if "\r\n" in self._read else "\n"
        kept = _without_ours(self._read)
        ours = tomlkit.dumps({ROOT: ours_data}).replace("\n", newline) if ours_data else ""
        if kept and ours:
            if not kept.endswith("\n"):
                kept += newline
            if _LINE.findall(kept)[-1].strip():
                kept += newline
        text = kept + ours

        def refused() -> Refusal:
            return Refusal(
                f"Saving would change parts of {self.path} that compostskills does not own, "
                "so nothing was saved."
            )

        try:
            before, after = tomllib.loads(self._read), tomllib.loads(text)
        except tomllib.TOMLDecodeError as error:
            raise refused() from error
        if after.pop(ROOT, {}) != ours_data:
            raise refused()
        before.pop(ROOT, None)
        if after != before:
            raise refused()
        return text


def field(m: "Manifest", table: str, item: dict[str, Any], key: str) -> Any:
    """`item[key]`, refusing a hand-edited record that lacks it."""
    if key not in item:
        raise Refusal(f"The manifest {m.path} has a '{ROOT}.{table}' entry with no '{key}'.")
    return item[key]


def _without_ours(text: str) -> str:
    """`text` with compostskills' tables cut out, every other line kept as it was.

    A table runs from its header to its last key line; comments and blank lines after that
    belong to whatever follows, so a comment above a later table of compost's stays with it.
    """
    kept: list[str] = []
    unplaced: list[str] = []
    ours = False
    for line in _LINE.findall(text):
        if _HEADER.match(line):
            ours = bool(_OURS.match(line))
            if not ours:
                kept += unplaced
                unplaced = []
        if not ours:
            kept.append(line)
        elif not line.strip() or line.lstrip().startswith("#"):
            unplaced.append(line)
        else:
            unplaced = []
    return "".join(kept + unplaced)


def _table(item: dict[str, Any]) -> Table:
    table = tomlkit.table()
    for key, value in item.items():
        if value is not None:  # TOML has no null: a missing key reads back as None
            table.append(key, value)
    return table


def default_path(ctx: Context) -> Path:
    return ctx.home / "pile.toml"


def open(ctx: Context) -> Manifest:  # noqa: A001 - the interface names it `open`
    """The manifest `--manifest` names, which must exist, or `<home>/pile.toml`."""
    if ctx.manifest_path is None:
        return Manifest.load(default_path(ctx))
    if not ctx.manifest_path.exists():
        raise Refusal(f"The manifest {ctx.manifest_path} does not exist.")
    if not ctx.manifest_path.is_file():
        raise Refusal(f"The manifest {ctx.manifest_path} is not a file.")
    return Manifest.load(ctx.manifest_path)
