"""The content store: exact, checked snapshots of skill folders.

A snapshot id is `sha256:` followed by the hex SHA-256 of the folder's listing. The listing has
one line per file, sorted by the file's relative path (POSIX separators, compared as Python
strings), each line the UTF-8 bytes of

    <relative path> NUL <"x" if any execute bit is set, else "-"> NUL <hex SHA-256 of the bytes> LF

Anything named `.git` (a folder and everything under it, or a file) and files named `.DS_Store`
are left out; file bytes are never normalized. Ids are stored in manifests, so this format can
never change.

Snapshots live under `<home>/snapshots/<hex>/` and are checked against their id every time they
are read, so a file changed by hand after the snapshot was taken is caught, never used.
"""

import errno
import hashlib
import os
import re
import shutil
import stat
import tempfile
from pathlib import Path, PurePosixPath
from typing import NewType

from compostskills.errors import Refusal
from compostskills.files import INCOMING, write_new

SnapshotId = NewType("SnapshotId", str)
PREFIX = "sha256:"
IGNORED_FILES = frozenset({".DS_Store"})
IGNORED_FOLDERS = frozenset({".git"})
_ID = re.compile(r"sha256:[0-9a-f]{64}")


class UnsafePath(Refusal):
    """A path in a skill folder that could reach outside it."""

    def __init__(
        self, path: str, why: str = "points outside the skill folder", skill: str | None = None
    ) -> None:
        if path == ".":  # the skill folder itself
            what = f"skill '{skill}'" if skill else "the skill folder"
        else:
            what = f"{path} in skill '{skill}'" if skill else path
        super().__init__(f"Refused: {what} {why}. Nothing was added.")
        self.path = path
        self.why = why

    def in_skill(self, skill: str) -> "UnsafePath":
        """The same refusal, naming the skill the path is in."""
        return UnsafePath(self.path, self.why, skill)


class DamagedSnapshot(Refusal):
    """A stored snapshot whose files no longer match its id."""

    def __init__(
        self, sid: SnapshotId, skill: str | None = None, folder: Path | None = None
    ) -> None:
        whose = f" of skill '{skill}'" if skill else ""
        repair = (
            f" To store a fresh copy, remove {folder} and bring the skill in again."
            if folder
            else ""
        )
        super().__init__(
            f"Snapshot {sid}{whose} is damaged: its files no longer match what was stored. "
            f"It will not be used.{repair if folder else ''}"
        )
        self.sid = sid
        self.skill = skill


def is_snapshot_id(value: object) -> bool:
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def check_relpath(path: str) -> None:
    """Refuse a relative path that is absolute, steps up with `..`, or is not UTF-8."""
    try:
        path.encode("utf-8")
    except UnicodeEncodeError:
        shown = path.encode("utf-8", "backslashreplace").decode("utf-8")
        raise UnsafePath(shown, "has a name that is not UTF-8") from None
    pure = PurePosixPath(path)
    if pure.is_absolute() or ".." in pure.parts or "\\" in path:
        raise UnsafePath(path, "is not a plain path inside the skill folder")


def _rel(folder: Path, path: str | os.PathLike[str]) -> str:
    return Path(path).relative_to(folder).as_posix()


def read(folder: Path, path: Path) -> bytes:
    """The bytes of `path` in `folder`, refused as unsafe when they can't be read."""
    try:
        return path.read_bytes()
    except OSError:
        raise UnsafePath(_rel(folder, path), "could not be read") from None


def _target(path: Path, rel: str) -> Path:
    """Where the link at `path` leads. A loop is refused on every Python: 3.12 would raise."""
    try:
        return Path(os.path.realpath(path, strict=True))
    except OSError as error:
        if error.errno == errno.ELOOP:
            raise UnsafePath(rel, "is a link that loops") from None
        return path.resolve()  # leads to nothing: refused below as not a regular file


def files(folder: Path) -> list[tuple[str, Path]]:
    """`(relative path, path)` for every file to snapshot, sorted, after checking the tree."""
    if folder.is_symlink():
        raise UnsafePath(".", "is a link to a folder")
    root = folder.resolve()
    found: list[tuple[str, Path]] = []

    def unreadable(error: OSError) -> None:
        raise UnsafePath(_rel(folder, error.filename), "could not be read")

    for dirpath, dirnames, filenames in os.walk(folder, onerror=unreadable):
        here = Path(dirpath)
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_FOLDERS)
        for name in [*dirnames, *filenames]:
            if name in IGNORED_FILES or name in IGNORED_FOLDERS:
                continue  # never stored, so where it leads doesn't matter (a worktree's .git)
            path = here / name
            rel = _rel(folder, path)
            check_relpath(rel)
            if path.is_symlink():
                target = _target(path, rel)
                if not target.is_relative_to(root):
                    raise UnsafePath(rel)
                if IGNORED_FOLDERS.intersection(target.relative_to(root).parts):
                    raise UnsafePath(rel, "points into a folder that is never stored")
                if target.is_dir():
                    raise UnsafePath(rel, "is a link to a folder")
        for name in filenames:
            path = here / name
            rel = _rel(folder, path)
            if name in IGNORED_FILES or name in IGNORED_FOLDERS:
                continue
            if not path.resolve().is_file():
                raise UnsafePath(rel, "is not a regular file")
            found.append((rel, path))
    return sorted(found)


def holds_unkept(folder: Path) -> bool:
    """Whether `folder` holds anything named `.git`, which a snapshot never stores."""
    for _dirpath, dirnames, filenames in os.walk(folder):
        if IGNORED_FOLDERS.intersection(dirnames) or IGNORED_FOLDERS.intersection(filenames):
            return True
    return False


def check_tree(folder: Path) -> None:
    """Refuse a skill folder holding a link that leads outside it, or anything not a plain file."""
    files(folder)


def _executable(folder: Path, path: Path) -> bool:
    try:
        mode = path.stat().st_mode
    except OSError:
        raise UnsafePath(_rel(folder, path), "could not be read") from None
    return bool(mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH))


def snapshot_id(folder: Path, leave_out: frozenset[str] = frozenset()) -> SnapshotId:
    """The id of `folder`'s files, less any whose relative path is in `leave_out`."""
    listing = hashlib.sha256()
    for rel, path in files(folder):
        if rel in leave_out:
            continue
        digest = hashlib.sha256(read(folder, path)).hexdigest()
        flag = "x" if _executable(folder, path) else "-"
        listing.update(f"{rel}\0{flag}\0{digest}\n".encode())
    return SnapshotId(PREFIX + listing.hexdigest())


class Store:
    def __init__(self, home: Path) -> None:
        self.root = home / "snapshots"

    def _path(self, sid: SnapshotId) -> Path:
        if not is_snapshot_id(sid):
            raise Refusal(f"'{sid}' is not a snapshot id.")
        return self.root / sid.removeprefix(PREFIX)

    def discard(self, sid: SnapshotId) -> None:
        """Remove a snapshot this run just stored and nothing records yet."""
        shutil.rmtree(self._path(sid), ignore_errors=True)

    def put(self, folder: Path, skill: str | None = None) -> SnapshotId:
        """Store `folder` and return its id; storing the same content again changes nothing."""
        return self.keep(folder, skill)[0]

    def keep(self, folder: Path, skill: str | None = None) -> tuple[SnapshotId, bool]:
        """Like `put`, and also whether this call is the one that stored the snapshot."""
        sid = snapshot_id(folder)
        if self._path(sid).exists():
            self.get(sid, skill)
            return sid, False
        self.root.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=INCOMING, dir=self.root))
        try:
            for rel, path in files(folder):
                dest = staging / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                write_new(dest, read(folder, path))
                dest.chmod(0o755 if _executable(folder, path) else 0o644)
            if snapshot_id(staging) != sid:  # the folder changed while it was being copied
                raise Refusal(f"{folder} changed while it was being stored. Nothing was added.")
            staging.chmod(0o755)  # mkdtemp makes it private; snapshots are read like any folder
            try:
                staging.rename(self._path(sid))
            except OSError:
                if not self._path(sid).exists():
                    raise
                self.get(sid, skill)  # another run stored the same content first
                return sid, False
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        return sid, True

    def get(self, sid: SnapshotId, skill: str | None = None) -> Path:
        """The stored folder for `sid`, after checking its files still match the id."""
        path = self._path(sid)
        if not path.is_dir():
            raise DamagedSnapshot(sid, skill)
        try:
            matches = snapshot_id(path) == sid
        except UnsafePath:
            matches = False
        if not matches:
            raise DamagedSnapshot(sid, skill, path)
        return path
