"""The manifest: `<home>/pile.toml`, a superset of compost's `pile.toml`.

Everything compostskills owns sits under one top-level `[compostskills]` table, as arrays of
tables (`[[compostskills.source]]`, `[[compostskills.snapshot]]`, ...). Everything else in the
file is left exactly as it was: tomlkit keeps comments, order and formatting.
"""

import os
import stat
import tempfile
from pathlib import Path
from typing import Any

import tomlkit
from tomlkit.exceptions import ParseError
from tomlkit.items import AoT, Table
from tomlkit.toml_document import TOMLDocument

from compostskills.context import Context
from compostskills.errors import Refusal

ROOT = "compostskills"


class Manifest:
    def __init__(self, path: Path, document: TOMLDocument) -> None:
        self.path = path
        self._doc = document

    @classmethod
    def load(cls, path: Path) -> "Manifest":
        """Read `path`; a missing file is an empty manifest."""
        if not path.exists():
            return cls(path, tomlkit.document())
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as error:
            raise Refusal(f"The manifest {path} could not be read ({error.strerror}).") from error
        except UnicodeDecodeError as error:
            raise Refusal(f"The manifest {path} is not UTF-8 text.") from error
        try:
            return cls(path, tomlkit.parse(text))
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

    def items(self, table: str) -> list[dict[str, Any]]:
        root = self._existing_root()
        found = [] if root is None else root.get(table, [])
        if not isinstance(found, AoT | list):
            raise Refusal(f"The manifest {self.path} has '{ROOT}.{table}' that is not a list.")
        return [dict(item.unwrap() if isinstance(item, Table) else item) for item in found]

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
        """Write the manifest in one step, keeping the file's mode and any link to it."""
        target = self.path.resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        mode = stat.S_IMODE(target.stat().st_mode) if target.exists() else 0o644
        fd, temp = tempfile.mkstemp(prefix=".pile-", suffix=".toml", dir=target.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(tomlkit.dumps(self._doc))
            os.chmod(temp, mode)
            os.replace(temp, target)
        except BaseException:
            Path(temp).unlink(missing_ok=True)
            raise


def field(m: "Manifest", table: str, item: dict[str, Any], key: str) -> Any:
    """`item[key]`, refusing a hand-edited record that lacks it."""
    if key not in item:
        raise Refusal(f"The manifest {m.path} has a '{ROOT}.{table}' entry with no '{key}'.")
    return item[key]


def _table(item: dict[str, Any]) -> Table:
    table = tomlkit.table()
    for key, value in item.items():
        if value is not None:  # TOML has no null: a missing key reads back as None
            table.append(key, value)
    return table


def default_path(ctx: Context) -> Path:
    return ctx.home / "pile.toml"


def open(ctx: Context) -> Manifest:  # noqa: A001 - the interface names it `open`
    return Manifest.load(default_path(ctx))
