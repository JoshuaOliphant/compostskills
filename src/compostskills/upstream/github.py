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
from collections.abc import Mapping
from pathlib import Path

from compostskills.upstream import UpstreamUnreachable

TIMEOUT_SECONDS = 300
_VERSION = re.compile(r"^[0-9a-f]{40}$")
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


def _read_only(tree: Path) -> None:
    """Take the write bits off every file, so a version read once can't be changed by hand."""
    for here, _, files in os.walk(tree):
        for name in files:
            path = Path(here) / name
            if not path.is_symlink():
                mode = path.stat().st_mode
                path.chmod(stat.S_IMODE(mode) & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))


class GitHubAdapter:
    def __init__(self, cache_dir: Path, base_url: str, *, env: Mapping[str, str]):
        self.cache_dir = cache_dir
        self.base_url = base_url.rstrip("/")
        self.env = dict(env)

    def _git(self, repo: str, *args: str, env: Mapping[str, str] | None = None) -> str:
        exe = shutil.which("git", path=self.env.get("PATH", ""))
        if exe is None:
            raise UpstreamUnreachable(repo, "git is needed to download it and is not installed")
        full_env = self.env | {"GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"} | dict(env or {})
        try:
            result = subprocess.run(
                [exe, *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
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
            raise _GitFailed(result.stderr)
        return result.stdout

    def _place(self, repo: str) -> Path:
        owner, name = repo.split("/")
        return self.cache_dir / owner / name

    def _copy(self, repo: str, *, refresh: bool) -> Path:
        copy = self._place(repo) / "copy"
        if not (copy / ".git").exists():
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.rmtree(copy, ignore_errors=True)  # scraps of a download that stopped part way
            url = f"{self.base_url}/{repo}.git"
            try:
                self._git(
                    repo, "clone", "--quiet", "--filter=blob:none", "--no-checkout", url, str(copy)
                )
            except _GitFailed as failed:
                shutil.rmtree(copy, ignore_errors=True)
                raise UpstreamUnreachable(repo, _reason(failed.said)) from None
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
            raise UpstreamUnreachable(repo, f"it has no version {version}")
        versions.mkdir(parents=True, exist_ok=True)
        incoming = Path(tempfile.mkdtemp(prefix=".incoming-", dir=versions))
        try:
            work = incoming / "tree"
            work.mkdir()
            index = {"GIT_INDEX_FILE": str(incoming / "index")}
            git_dir = ["--git-dir", str(copy / ".git"), "--work-tree", str(work)]
            try:
                self._git(repo, *git_dir, "read-tree", version, env=index)
                self._git(repo, *git_dir, "checkout-index", "--all", "--force", env=index)
            except _GitFailed:
                raise UpstreamUnreachable(repo, f"version {version} could not be read") from None
            _read_only(work)
            try:
                work.rename(tree)
            except OSError:
                if not tree.is_dir():  # another run wrote the same version first: use that one
                    raise
        finally:
            shutil.rmtree(incoming, ignore_errors=True)
        return tree
