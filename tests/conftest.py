"""Shared fixtures: run the CLI in-process against a temporary home, never the real ~/.claude."""

import io
import os
import shutil
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from compostskills.cli import main
from tests.fixtures.compost_reference import COMPOST_FIXTURE_DIR
from tests.view import SeenParts, parts


@dataclass(frozen=True)
class CliResult:
    code: int
    out: str
    err: str


RunCli = Callable[..., CliResult]

# Fixture upstreams answer at file://. Some git versions refuse that address when git itself
# asks for a version its kept copy lacks, which GitHub's https address never hits.
FILE_UPSTREAMS = {"GIT_ALLOW_PROTOCOL": "file"}


@pytest.fixture(autouse=True)
def refusals_use_plain_words(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every refusal built anywhere in the suite, through the CLI or the library, is checked
    for git words (AC-33): a refusal's message is always for a person."""
    from compostskills.errors import Refusal
    from tests.test_plain_words import git_words

    built = Refusal.__init__

    def checked(self: Refusal, message: str) -> None:
        found = git_words(message)
        assert not found, f"git words {found} in a refusal: {message}"
        built(self, message)

    monkeypatch.setattr(Refusal, "__init__", checked)


@pytest.fixture
def user_home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    return home


@pytest.fixture
def run_cli(user_home: Path) -> RunCli:
    """Runs the CLI and fails on any git word in what a person reads (AC-33). `answer` is what
    the person types when a command asks them something.

    `scan --json` and `status --json` are for programs: only their stderr is checked.
    """
    from tests.test_plain_words import git_words

    def run(*argv: str, env: dict[str, str] | None = None, answer: str = "") -> CliResult:
        out, err = io.StringIO(), io.StringIO()
        full_env = {"HOME": str(user_home), "PATH": ""} | (env or {})
        code = main(list(argv), env=full_env, stdout=out, stderr=err, stdin=io.StringIO(answer))
        result = CliResult(code, out.getvalue(), err.getvalue())
        # Only these print full-length versions in their JSON; fit --json's text is checked.
        rest = list(argv)  # the command, after the global option in either spelling
        if rest[:1] == ["--manifest"]:
            rest = rest[2:]
        elif rest[:1] and rest[0].startswith("--manifest="):
            rest = rest[1:]
        for_programs = "--json" in argv and rest[:1] in (["scan"], ["status"])
        read = result.err if for_programs else result.out + result.err
        found = git_words(read)
        assert not found, f"git words {found} in the output of {argv}:\n{read}"
        return result

    return run


@pytest.fixture
def upstreams(tmp_path: Path) -> Path:
    """Where fixture repos live; the CLI reads GitHub from here, never the network."""
    return tmp_path / "upstreams"


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return tmp_path / "cs-home"


@pytest.fixture
def run(run_cli: RunCli, home: Path, upstreams: Path) -> RunCli:
    """`run_cli` with a temporary compostskills home and GitHub served from `upstreams`."""

    def run_in_home(*argv: str, env: dict[str, str] | None = None, answer: str = "") -> CliResult:
        base = {
            "COMPOSTSKILLS_HOME": str(home),
            "COMPOSTSKILLS_GITHUB_BASE": f"file://{upstreams}",
            "PATH": os.environ["PATH"],
            **FILE_UPSTREAMS,
        }
        return run_cli(*argv, env=base | (env or {}), answer=answer)

    return run_in_home


@pytest.fixture
def closed_pipe() -> Iterator[io.TextIOWrapper]:
    """A pipe to write to whose reader has gone, as `head` goes once it has its lines. Closing it
    writes what is left, as Python does when it exits."""
    reader, writer = os.pipe()
    os.close(reader)
    with os.fdopen(writer, "w") as pipe:
        yield pipe


def unbuffered(pipe: io.TextIOWrapper) -> io.TextIOWrapper:
    """`pipe` as with PYTHONUNBUFFERED: it holds nothing back to show later that it broke."""
    return io.TextIOWrapper(io.FileIO(pipe.fileno(), "w", closefd=False), write_through=True)


@dataclass(frozen=True)
class OldGit:
    """A stand-in for a git from before 2.41: put `env` in a command's environment to use it."""

    env: dict[str, str]
    asked: Path  # one line for each time it was asked its version

    def times_asked(self) -> int:
        return len(self.asked.read_text().splitlines()) if self.asked.exists() else 0


@pytest.fixture
def old_git(tmp_path: Path) -> OldGit:
    """Ubuntu 22.04's git, 2.34.1: it turns down `--attr-source` with that git's own words and
    exit code, and hands everything else to the real git."""
    folder, asked = tmp_path / "old-git", tmp_path / "old-git-asked"
    folder.mkdir()
    script = folder / "git"
    script.write_text(
        "#!/bin/sh\n"
        'for arg in "$@"; do\n'
        '  case "$arg" in\n'
        f"    --version) echo asked >> '{asked}'; echo 'git version 2.34.1'; exit 0 ;;\n"
        '    --attr-source=*) echo "unknown option: $arg" >&2; exit 129 ;;\n'
        "  esac\n"
        "done\n"
        f"exec '{shutil.which('git')}' \"$@\"\n"
    )
    script.chmod(0o755)
    return OldGit({"PATH": f"{folder}{os.pathsep}{os.environ['PATH']}"}, asked)


def make_skill(root: Path, name: str, body: str = "") -> Path:
    """A skill folder `root/name` with a SKILL.md carrying frontmatter and `body`."""
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {name} skill\n---\n{body}")
    return folder


@pytest.fixture
def compost_pile_toml(tmp_path: Path) -> Path:
    """A temporary copy of compost's own `pile.toml`, safe to save over."""
    copy = tmp_path / "compost" / "pile.toml"
    copy.parent.mkdir()
    shutil.copyfile(COMPOST_FIXTURE_DIR / "pile.toml", copy)
    return copy


@pytest.fixture
def compost_pile_py() -> Path:
    """compost's own `pile.py`, as copied from `COMPOST_FIXTURE_VERSION`."""
    return COMPOST_FIXTURE_DIR / "pile.py"


def tree_state(folder: Path) -> list[tuple[str, bytes]]:
    """Every file under `folder`, by relative path, with its bytes."""
    return sorted(
        (str(p.relative_to(folder)), p.read_bytes()) for p in folder.rglob("*") if p.is_file()
    )


@pytest.fixture
def viewed(run: RunCli, home: Path) -> Callable[[], str]:
    """Saves the page through the command and gives its text."""

    def page() -> str:
        result = run("view")
        assert (result.code, result.err) == (0, "")
        return (home / "skills.html").read_text(encoding="utf-8")

    return page


@pytest.fixture
def seen(viewed: Callable[[], str]) -> SeenParts:
    """The parts of a remix as the page has them."""
    return lambda remix="mine": parts(viewed(), remix)


@pytest.fixture
def remixed(tmp_path: Path, run: RunCli, home: Path) -> Callable[..., Path]:
    """Brings in skill `x` with a body and files, remixes it as `mine` and as any other name given,
    and returns `mine`'s SKILL.md."""

    def made(body: str, files: dict[str, str | bytes] | None = None, *others: str) -> Path:
        folder = make_skill(tmp_path / "pack", "x", body)
        for rel, text in (files or {}).items():
            path = folder / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text if isinstance(text, bytes) else text.encode())
        assert run("add", "--path", str(folder.parent)).code == 0
        for name in ("mine", *others):
            assert run("remix", "x", "--as", name).code == 0
        return home / "remixes" / "mine" / "SKILL.md"

    return made
