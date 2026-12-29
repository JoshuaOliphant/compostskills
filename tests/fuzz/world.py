"""One person's computer in a temporary folder: their compostskills home, an upstream that moves,
and commands run through `cli.main` with the things that go wrong on a real one.

A command can be stopped part way at any file it writes, moves or removes: by a full disk, by
Ctrl-C, or killed outright (in a process of its own, so nothing cleans up). A second command can
also run in the middle of the first. One that doesn't end by itself is stopped and reported.
Python announces each of those file operations to an audit hook, so nothing in compostskills is
replaced to get there.
"""

import errno
import hashlib
import io
import os
import pickle
import re
import shutil
import signal
import sys
import traceback
from collections.abc import Callable, Iterable, Mapping
from contextlib import suppress
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

from compostskills import upstream
from compostskills.cli import main
from tests.conftest import FILE_UPSTREAMS
from tests.fixtures import repos

Tree = dict[str, tuple[bytes, bool]]  # relative path to its bytes and whether it can run
Fault = Literal["full", "stop", "kill"]
REPO = "acme/skills"
KILLED = 86  # the exit code of a process killed on purpose
LIMIT = 20  # seconds a command may take; the slowest one here needs well under one

# --- faults ---------------------------------------------------------------------------------

_WRITES = os.O_WRONLY | os.O_RDWR | os.O_CREAT
_MOVES = ("os.rename", "os.remove", "os.mkdir", "os.rmdir", "os.chmod")
_on_write: Callable[[str, tuple[Any, ...]], None] | None = None
_root = ""


def _audit(event: str, args: tuple[Any, ...]) -> None:
    if _on_write is None or not (event == "open" or event in _MOVES):
        return
    if event == "open" and not (isinstance(args[2], int) and args[2] & _WRITES):
        return
    if any(str(a).startswith(_root) for a in args[:2] if isinstance(a, str | os.PathLike)):
        _on_write(event, args)


sys.addaudithook(_audit)


@dataclass(frozen=True)
class Ran:
    """How one command ended. `code` is None when it didn't get to the end."""

    argv: list[str]
    code: int | None
    out: str
    err: str
    crash: str | None = None  # "<exception> in <module>.<function>", for an error nobody caught
    trace: str = ""
    struck: bool = False  # the fault, or the command in the middle, really happened


class _Hung(BaseException):
    """Raised in a command that has run past `LIMIT`."""


def _hung(*_: object) -> None:
    raise _Hung


def _where(error: BaseException) -> str:
    frames = traceback.extract_tb(error.__traceback__)
    ours = [f for f in frames if "/compostskills/" in f.filename and "/tests/" not in f.filename]
    last = (ours or list(frames))[-1]
    return f"{type(error).__name__} in {Path(last.filename).stem}.{last.name}"


class World:
    def __init__(self, root: Path, *, git: bool = False) -> None:
        self.root = root.resolve()
        self.home = self.root / "home" / ".compostskills"
        self.git = git
        self.versions: list[tuple[str, dict[str, Tree]]] = []
        self.now = -1  # which of `versions` upstream is at
        (self.root / "home").mkdir(parents=True)
        (self.root / "work").mkdir()
        self.env = {
            "HOME": str(self.root / "home"),
            "PATH": os.environ["PATH"] if git else "",
            "COMPOSTSKILLS_GITHUB_BASE": f"file://{self.root / 'upstreams'}",
            **FILE_UPSTREAMS,
        }

    # --- upstream -----------------------------------------------------------------------------

    def publish(self, skills: Mapping[str, Tree]) -> None:
        """A new version upstream, holding `skills` under `skills/<name>/`."""
        held = {name: dict(tree) for name, tree in skills.items()}
        files = {f"skills/{s}/{rel}": f for s, tree in held.items() for rel, f in tree.items()}
        files["README.md"] = (f"version {len(self.versions)}\n".encode(), False)
        if self.git:
            version = self._git_version(files)
        else:
            version = hashlib.sha1(repr((len(self.versions), sorted(files))).encode()).hexdigest()
            write_tree(self.root / "upstreams" / version, files)
        self.versions.append((version, held))
        self.now = len(self.versions) - 1

    def _git_version(self, files: Tree) -> str:
        repo = self.root / "upstreams" / f"{REPO}.git"
        if not self.versions:
            repos.make_repo(self.root / "upstreams", REPO, {})
        for old in repo.iterdir():
            if old.name != ".git":
                shutil.rmtree(old) if old.is_dir() else old.unlink()
        write_tree(repo, files)
        return repos.commit(repo, {})

    def go_back(self, which: int) -> None:
        """Upstream's newest version is an earlier one again, as after its history is rewritten."""
        self.now = which % len(self.versions)
        if self.git:
            repo = self.root / "upstreams" / f"{REPO}.git"
            repos.git(repo, "reset", "--quiet", "--hard", self.versions[self.now][0])

    @property
    def skills(self) -> dict[str, Tree]:
        return self.versions[self.now][1]

    # The two calls compostskills makes on its GitHub adapter; git answers them when `git` is set.
    def current_version(self, repo: str) -> str:
        return self.versions[self.now][0]

    def fetch(self, repo: str, version: str) -> Path:
        return self.root / "upstreams" / version

    def check_whole(self, repo: str, version: str, paths: Iterable[str] | None = None) -> None:
        """Nothing to refuse: the folder `fetch` gives is the upstream itself, not a copy."""

    # --- commands -----------------------------------------------------------------------------

    def run(
        self,
        *argv: str,
        fault: tuple[Fault, int] | None = None,
        during: tuple[int, Callable[[], None]] | None = None,
    ) -> Ran:
        """Run one command, `fault` or `during` striking just before the nth file it writes."""
        if fault is not None and fault[0] == "kill":
            return self._killed(list(argv), fault[1])
        seen = 0
        hits: list[int] = []

        def strike(event: str, args: tuple[Any, ...]) -> None:
            nonlocal seen
            seen += 1
            if during is not None and seen == during[0]:
                hits.append(seen)
                with _quiet():
                    during[1]()
            if fault is None or seen < fault[1]:
                return
            if fault[0] == "stop" and seen == fault[1]:
                hits.append(seen)
                raise KeyboardInterrupt
            if fault[0] == "full" and event in ("open", "os.mkdir"):
                hits.append(seen)
                _empties(event, args)
                raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

        ran = self._main(list(argv), strike if fault or during else None)
        return replace(ran, struck=bool(hits))

    def _killed(self, argv: list[str], at: int) -> Ran:
        told, tell = os.pipe()
        child = os.fork()
        if child == 0:
            seen = 0

            def strike(event: str, args: tuple[Any, ...]) -> None:
                nonlocal seen
                seen += 1
                if seen == at:
                    _empties(event, args)
                    os._exit(KILLED)

            try:
                with os.fdopen(tell, "wb") as pipe:
                    pickle.dump(self._main(argv, strike), pipe)
            finally:
                os._exit(0)
        os.close(tell)
        with os.fdopen(told, "rb") as pipe:
            said = pipe.read()
        if os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]) == KILLED:
            return Ran(argv, None, "", "", trace="killed", struck=True)
        return pickle.loads(said)  # it ended before it got that far, as any other

    def _main(self, argv: list[str], strike: Callable[[str, tuple[Any, ...]], None] | None) -> Ran:
        global _on_write, _root
        # A terminal takes UTF-8 and nothing else, so printing what isn't text fails here too.
        out, err = (io.TextIOWrapper(io.BytesIO(), encoding="utf-8") for _ in range(2))
        real, before = upstream.github_adapter, (_on_write, _root)
        if not self.git:
            upstream.github_adapter = lambda ctx: self  # type: ignore[assignment,return-value]
        code: int | None = None
        crash, trace = None, ""
        first = _root == ""  # not one running in the middle of another
        try:
            if first:
                signal.signal(signal.SIGALRM, _hung)
                signal.setitimer(signal.ITIMER_REAL, LIMIT)
            _on_write, _root = strike, str(self.root)
            code = main(argv, env=self.env, stdout=out, stderr=err, stdin=io.StringIO())
        except KeyboardInterrupt:
            trace = "stopped"
        except _Hung:
            crash, trace = f"{argv[0]} never ended", traceback.format_exc()
        except Exception as error:
            crash, trace = _where(error), traceback.format_exc()
        finally:
            if first:
                signal.setitimer(signal.ITIMER_REAL, 0)
            _on_write, _root = before
            upstream.github_adapter = real
        return Ran(argv, code, _said(out), _said(err), crash, trace)


def _empties(event: str, args: tuple[Any, ...]) -> None:
    """A file opened to be written over is empty from then on, whatever happens next."""
    if event == "open" and args[2] & os.O_TRUNC and os.path.exists(args[0]):
        os.truncate(args[0], 0)


class _quiet:
    """No fault strikes inside: for a command that runs in the middle of another."""

    def __enter__(self) -> None:
        global _on_write
        self._was, _on_write = _on_write, None

    def __exit__(self, *_: object) -> None:
        global _on_write
        _on_write = self._was


def _said(stream: io.TextIOWrapper) -> str:
    with suppress(UnicodeEncodeError):
        stream.flush()
    raw = stream.buffer
    assert isinstance(raw, io.BytesIO)
    return raw.getvalue().decode("utf-8")


# --- files ----------------------------------------------------------------------------------


def clashes(tree: Mapping[str, object], rel: str) -> bool:
    """Whether `rel` can't sit beside `tree`'s files: one of them would be a file and a folder."""
    return any(p.startswith(rel + "/") or rel.startswith(p + "/") for p in tree)


def write_tree(folder: Path, tree: Tree) -> None:
    for rel, (data, runs) in tree.items():
        path = folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod(0o755 if runs else 0o644)


def read_tree(folder: Path) -> Tree:
    return {
        str(p.relative_to(folder)): (p.read_bytes(), bool(p.stat().st_mode & 0o111))
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


# A word the person wrote, in a remix or by hand in an installed copy, unique in the whole case, so
# any that goes missing can be named.
MINE = re.compile(rb"mine\d+x")
BY_HAND = re.compile(rb"hand\d+x")


def words_in(*trees: Tree, who: re.Pattern[bytes] = MINE) -> set[bytes]:
    return {w for tree in trees for data, _ in tree.values() for w in who.findall(data)}
