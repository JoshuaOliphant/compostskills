"""GitHub upstreams, read over git the way compost's `pile.py` `sync_clone` keeps its copies.

Each repo is kept as a blobless copy under `<cache>/<owner>/<repo>/copy`, refreshed when its
newest version is asked for. Each version that is read is written out once, under
`<cache>/<owner>/<repo>/versions/<version>`, and reused after that. git uses whatever
credentials the machine already has; none are stored here, and git never stops to ask for one.
"""

import os
import re
import shutil
import stat
import subprocess
import tempfile
import unicodedata
from collections.abc import Iterable, Mapping
from datetime import date
from pathlib import Path, PurePosixPath

from compostskills.errors import Refusal
from compostskills.files import INCOMING
from compostskills.upstream import GitTooOld, UpstreamUnreachable, is_repo

TIMEOUT_SECONDS = 300
_EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
# Files are written out byte for byte as the upstream holds them, on every computer: no line-ending
# changes and no filters, whatever this computer's settings or the repo's .gitattributes say.
EXACT = [
    "-c", "core.autocrlf=false",
    "-c", "core.eol=lf",
    "-c", f"core.attributesFile={os.devnull}",
    f"--attr-source={_EMPTY_TREE}",
]  # fmt: skip
# Variables that name a repo for git; set by a hook or script, they would override `-C <copy>`.
REPO_ENV = frozenset(
    {
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_COMMON_DIR",
        "GIT_NAMESPACE",
        "GIT_CEILING_DIRECTORIES",
        "GIT_DISCOVERY_ACROSS_FILESYSTEM",
    }
)
MOST_PLACES = 200  # that a path is followed through: links can lead round in a circle
_VERSION = re.compile(r"^[0-9a-f]{40}$")
# A version as a person is shown it (12 characters) up to in full.
VERSION_START = re.compile(r"^[0-9a-f]{12,40}$")
NOT_FOUND = "it was not found, or this computer has no access to it"
OFFLINE = "it could not be reached: check this computer's network connection"
FAILED = "the download stopped part way; try again"
# What git says when it can't reach the server at all, rather than being turned away by it.
_NETWORK = (
    "could not resolve host",
    "unable to access",
    "failed to connect",
    "connection refused",
    "connection timed out",
    "network is unreachable",
)
_REFUSED = (
    "not found",
    "does not appear to be a git repository",
    "authentication failed",
    "could not read username",
    "permission denied",
    "does not exist",
    "returned error: 4",
)


def _reason(said: str) -> str:
    """Why a download failed, in a person's words, from what git printed."""
    lowered = said.casefold()
    if any(sign in lowered for sign in _REFUSED):
        return NOT_FOUND
    if any(sign in lowered for sign in _NETWORK):
        return OFFLINE
    return FAILED


class _GitFailed(Exception):
    """git ran and failed. Its own words stay in here: they are never shown to a person."""

    def __init__(self, said: str) -> None:
        super().__init__(said)
        self.said = said


def _text(said: bytes) -> str:
    """git's output as text, line endings made plain the way Python's text mode reads them."""
    return said.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")


def _identity(path: Path) -> tuple[int, int] | None:
    """What the disk holds at `path`, so two names for one thing can be told; None for nothing."""
    try:
        found = path.lstat()
    except OSError:
        return None
    return found.st_dev, found.st_ino


def _at[T](path: Path, things: Mapping[tuple[int, int], T]) -> T | None:
    thing = _identity(path)
    return None if thing is None else things.get(thing)


def _read_only(tree: Path) -> None:
    """Take the write bits off every file, so a version read once can't be changed by hand."""
    for here, _, files in os.walk(tree):
        for name in files:
            path = Path(here) / name
            if not path.is_symlink():
                mode = path.stat().st_mode
                path.chmod(stat.S_IMODE(mode) & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))


def _held(tree: Path, names: Iterable[str]) -> dict[str, tuple[int, int]]:
    """What the disk holds for each of a version's `names`, folders before what is in them. A name
    inside a folder the disk put a file or a link in place of has nothing of its own."""
    held: dict[str, tuple[int, int]] = {}
    folders = {"."}
    for name in names:
        thing = _identity(tree / name)
        if thing is None or str(PurePosixPath(name).parent) not in folders:
            continue
        held[name] = thing
        if stat.S_ISDIR((tree / name).lstat().st_mode):
            folders.add(name)
    return held


def _passed(tree: Path, path: str) -> list[Path]:
    """Every place in `tree` that `path` goes through, the links in it followed one at a time, and
    last where it ends."""
    ahead = list(reversed(PurePosixPath(path).parts))
    here, passed = tree, [tree]
    while ahead and len(passed) < MOST_PLACES:
        part = ahead.pop()
        here = here.parent if part == ".." else here / part
        passed.append(here)
        if here.is_symlink():
            ahead.extend(reversed(PurePosixPath(os.readlink(here)).parts))
            here = here.parent
    return passed


def _cannot_hold(one: str, other: str) -> str:
    alike = unicodedata.normalize("NFC", one) == unicodedata.normalize("NFC", other)
    names = f"two names that both read {one!r}" if alike else f"both {one!r} and {other!r}"
    return f"this computer's disk can't hold {names}, so a skill would not come in as it is there"


class GitHubAdapter:
    def __init__(self, cache_dir: Path, base_url: str, *, env: Mapping[str, str]):
        self.cache_dir = cache_dir
        self.base_url = base_url.rstrip("/")
        self.env = dict(env)

    def _git(self, repo: str, *args: str, env: Mapping[str, str] | None = None) -> str:
        return _text(self._git_bytes(repo, *args, env=env))

    def _git_bytes(self, repo: str, *args: str, env: Mapping[str, str] | None = None) -> bytes:
        """What git printed, byte for byte, as a file's contents need."""
        exe = shutil.which("git", path=self.env.get("PATH", ""))
        if exe is None:
            raise UpstreamUnreachable(repo, "git is needed to download it and is not installed")
        # A git hook or a script can set these for its own repo; they would point git there.
        kept = {k: v for k, v in self.env.items() if k not in REPO_ENV}
        full_env = kept | {"GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"} | dict(env or {})
        try:
            result = subprocess.run(
                [exe, *args],
                capture_output=True,
                check=False,
                env=full_env,
                stdin=subprocess.DEVNULL,
                timeout=TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired:
            raise UpstreamUnreachable(repo, f"no answer in {TIMEOUT_SECONDS} seconds") from None
        except OSError as error:
            raise UpstreamUnreachable(repo, f"git could not be run ({error.strerror})") from error
        if result.returncode != 0:
            raise _GitFailed(_text(result.stderr))
        return result.stdout

    def _place(self, repo: str) -> Path:
        if not is_repo(repo):  # the manifest is hand-editable: never a path outside the cache
            raise Refusal(f"'{repo}' is not a GitHub repo. Give it as owner/repo.")
        owner, name = repo.split("/")
        return self.cache_dir / owner / name

    def _copy(self, repo: str, *, refresh: bool) -> Path:
        copy = self._place(repo) / "copy"
        if not (copy / ".git").exists():
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.rmtree(copy, ignore_errors=True)  # scraps of a download that stopped part way
            url = f"{self.base_url}/{repo}.git"
            cloned = False
            try:
                self._git(
                    repo, "clone", "--quiet", "--filter=blob:none", "--no-checkout", url, str(copy)
                )
                cloned = True
            except _GitFailed as failed:
                raise UpstreamUnreachable(repo, _reason(failed.said)) from None
            finally:
                if not cloned:  # also when git was stopped part way: never leave half a copy
                    shutil.rmtree(copy, ignore_errors=True)
        elif refresh:
            try:
                self._git(repo, "-C", str(copy), "fetch", "--quiet", "--prune", "origin")
                self._git(repo, "-C", str(copy), "remote", "set-head", "origin", "--auto")
            except _GitFailed as failed:
                raise UpstreamUnreachable(repo, _reason(failed.said)) from None
        return copy

    def _has(self, repo: str, copy: Path, version: str) -> bool:
        try:
            self._git(repo, "-C", str(copy), "cat-file", "-e", f"{version}^{{commit}}")
        except _GitFailed:
            return False
        return True

    def current_version(self, repo: str) -> str:
        copy = self._copy(repo, refresh=True)
        try:
            ref = "refs/remotes/origin/HEAD^{commit}"
            version = self._git(repo, "-C", str(copy), "rev-parse", "--verify", ref).strip()
        except _GitFailed:
            raise UpstreamUnreachable(repo, "it has nothing in it yet") from None
        return version

    def fetch(self, repo: str, version: str) -> Path:
        if not _VERSION.match(version):
            raise UpstreamUnreachable(repo, f"'{version}' is not a full version")
        versions = self._place(repo) / "versions"
        tree = versions / version
        if tree.is_dir():
            return tree
        copy = self._copy(repo, refresh=False)
        # The copy is partial, so a version it lacks is asked for from the upstream right here.
        if not self._has(repo, copy, version):
            raise UpstreamUnreachable(repo, f"it has no version {version[:12]}")
        try:
            self._write_out(repo, copy, version, versions)
        except OSError as error:
            reason = (
                f"version {version[:12]} could not be saved on this computer ({error.strerror})"
            )
            raise UpstreamUnreachable(repo, reason) from None
        return tree

    def check_whole(self, repo: str, version: str, paths: Iterable[str] | None = None) -> None:
        """Refuse if this disk changed a skill at `paths`, or any skill when None, in writing
        `version` out. A version that isn't written out has nothing to check.

        A disk that takes SKILL.md and skill.md for one name, as a Mac's usually does, keeps only
        the last of them, and puts the files of folders x and X together.
        """
        tree = self._place(repo) / "versions" / version
        if not tree.is_dir():
            return
        copy = self._copy(repo, refresh=False)
        try:
            said = self._git_bytes(
                repo, "-C", str(copy), "ls-tree", "-r", "-t", "-z", "--full-tree", version
            )
        except _GitFailed:
            raise UpstreamUnreachable(repo, f"version {version[:12]} could not be read") from None
        entries = [entry.partition("\t") for entry in os.fsdecode(said).split("\0") if entry]
        kinds = {name: about.split(" ")[1] for about, _, name in entries}
        held = _held(tree, kinds)
        first: dict[tuple[int, int], str] = {}
        merged = [
            (first[thing], name)
            for name, thing in held.items()
            if first.setdefault(thing, name) != name
        ]
        if not merged:
            return
        if paths is None:
            files = [PurePosixPath(name) for name in kinds]
            paths = [str(file.parent) for file in files if file.name.casefold() == "skill.md"]
        # By what the disk holds; where two pairs meet, the outermost one, listed first, stands.
        clash = {held[pair[0]]: pair for pair in reversed(merged)}
        holds_clash = {
            held[folder]: pair
            for pair in reversed(merged)
            for name in pair
            for folder in (name, *map(str, PurePosixPath(name).parents))
            if folder in held
        }
        for path in paths:
            *leading, end = _passed(tree, path)
            found = merged[0] if end == tree else _at(end, holds_clash)
            gone = path in kinds and path not in held
            for place in leading:
                name = place.relative_to(tree).as_posix() if place.is_relative_to(tree) else ""
                whole = place.is_dir() and not place.is_symlink() and kinds.get(name) != "blob"
                found = found or (None if whole and not gone else _at(place, clash))
            if found:
                raise UpstreamUnreachable(repo, _cannot_hold(*found))

    def changed_paths(self, repo: str, old: str, new: str) -> list[str]:
        """Every file that differs between versions `old` and `new`, sorted.

        A renamed file shows as its old path and its new one, as `pile.py`'s `--no-renames` gives.
        """
        for version in (old, new):
            if not _VERSION.match(version):
                raise UpstreamUnreachable(repo, f"'{version}' is not a full version")
        copy = self._copy(repo, refresh=False)
        for version in (old, new):
            if not self._has(repo, copy, version):
                raise UpstreamUnreachable(repo, f"it has no version {version[:12]}")
        try:
            said = self._git(
                repo, "-C", str(copy), "diff-tree", "-r", "--name-only", "--no-renames", "-z",
                old, new,
            )  # fmt: skip
        except _GitFailed:
            raise UpstreamUnreachable(
                repo, f"versions {old[:12]} and {new[:12]} could not be compared"
            ) from None
        return sorted(name for name in said.split("\0") if name)

    def resolve(self, repo: str, given: str) -> list[str]:
        """Every version upstream that `given`, a full version or its first 12 or more
        characters, could mean: one when it is clear, none when there is no such version.

        The copy is refreshed first, so a version newer than the last look is found.
        """
        if not VERSION_START.match(given):
            raise UpstreamUnreachable(repo, f"'{given}' is not a version")
        copy = self._copy(repo, refresh=True)
        if _VERSION.match(given):
            said = given
        else:
            try:
                said = self._git(repo, "-C", str(copy), "rev-parse", f"--disambiguate={given}")
            except _GitFailed:  # git refuses a prefix that names nothing at all
                return []
        found = (self._commit_of(repo, copy, name) for name in said.split())
        return sorted({version for version in found if version is not None})

    def version_on(self, repo: str, day: date) -> str | None:
        """The newest version the repo had by the end of `day` (UTC); None when it had none yet.

        Only the repo's main line of versions counts, so the answer is a state the repo itself
        was in, never one that only a side line of work ever held. The copy is refreshed first.
        """
        copy = self._copy(repo, refresh=True)
        try:
            said = self._git(
                repo, "-C", str(copy), "rev-list", "-1", "--first-parent",
                f"--before={day.isoformat()}T23:59:59Z", "refs/remotes/origin/HEAD",
            )  # fmt: skip
        except _GitFailed:
            raise UpstreamUnreachable(repo, "it has nothing in it yet") from None
        return said.strip() or None

    def _commit_of(self, repo: str, copy: Path, name: str) -> str | None:
        """The version `name` stands for, a tag followed to what it tags; None if it is none."""
        try:
            said = self._git(
                repo, "-C", str(copy), "rev-parse", "--verify", "--quiet", f"{name}^{{commit}}"
            )
        except _GitFailed:
            return None
        return said.strip()

    def read_file(self, repo: str, version: str, path: str) -> bytes | None:
        """The bytes of the file at `path` in `version`; None when no file is there.

        Raises Refusal when `path` names a folder or anything else that is not a file.
        """
        if not _VERSION.match(version):
            raise UpstreamUnreachable(repo, f"'{version}' is not a full version")
        copy = self._copy(repo, refresh=False)
        if not self._has(repo, copy, version):
            raise UpstreamUnreachable(repo, f"it has no version {version[:12]}")
        try:
            listed = self._git(
                repo, "-C", str(copy), "ls-tree", "-z", "--full-tree", version, "--", path
            )
            entry = listed.split("\0")[0]
            if not entry:
                return None
            meta, _, listed_path = entry.partition("\t")
            _, kind, found = meta.split(" ")
            if kind != "blob" or listed_path != path:
                raise Refusal(f"'{path}' is not a file at version {version[:12]} of {repo}.")
            return self._git_bytes(repo, "-C", str(copy), "cat-file", "blob", found)
        except _GitFailed:
            raise UpstreamUnreachable(
                repo, f"'{path}' could not be read at version {version[:12]}"
            ) from None

    def _write_out(self, repo: str, copy: Path, version: str, versions: Path) -> None:
        versions.mkdir(parents=True, exist_ok=True)
        incoming = Path(tempfile.mkdtemp(prefix=INCOMING, dir=versions))
        try:
            work = incoming / "tree"
            work.mkdir()
            env = {"GIT_INDEX_FILE": str(incoming / "index"), "GIT_ATTR_NOSYSTEM": "1"}
            where = ["--git-dir", str(copy / ".git"), "--work-tree", str(work)]
            try:
                # One read-tree -u asks the upstream for every missing file at once; checkout-index
                # would ask once per file.
                self._git(repo, *EXACT, *where, "read-tree", "-u", "--reset", version, env=env)
            except _GitFailed as failed:
                if failed.said.startswith("unknown option: --attr-source"):
                    found = self._git(repo, "--version").removeprefix("git version ").strip()
                    raise GitTooOld(found) from None
                raise UpstreamUnreachable(
                    repo, f"version {version[:12]} could not be read"
                ) from None
            _read_only(work)
            try:
                work.rename(versions / version)
            except OSError:
                if not (versions / version).is_dir():  # another run wrote it first: use that one
                    raise
        finally:
            shutil.rmtree(incoming, ignore_errors=True)
