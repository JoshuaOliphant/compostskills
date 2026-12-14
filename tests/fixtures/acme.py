"""acme/skills: a fixture upstream with a remix of one of its skills, for status and rulings."""

from pathlib import Path

from compostskills.errors import OK
from tests.conftest import RunCli, make_skill
from tests.fixtures.repos import MIT, git, make_repo

SKILL_X = (
    "---\nname: x\ndescription: x skill\n---\nRead me first.\n# Steps\nDo it.\n# Notes\nKeep.\n"
)
SKILL_Y = "---\nname: y\ndescription: y skill\n---\n# Steps\nWhy.\n"


def ok(run: RunCli, *argv: str) -> None:
    result = run(*argv)
    assert result.code == OK, result.err


def acme(upstreams: Path, run: RunCli, tmp_path: Path) -> Path:
    """acme/skills at V1, brought in, with remix `myx` of `x`; and a local source with a remix."""
    made = make_repo(
        upstreams,
        "acme/skills",
        {
            "LICENSE": MIT,
            "README.md": "Skills.\n",
            "skills/x/SKILL.md": SKILL_X,
            "skills/x/run.sh": "echo hi\n",
            "skills/x/notes.txt": "plain\n",
            "skills/y/SKILL.md": SKILL_Y,
        },
        executable={"skills/x/run.sh"},
    )
    ok(run, "add", "acme/skills")
    ok(run, "remix", "x", "--as", "myx")
    make_skill(tmp_path / "pack", "local", "# Steps\nMine.\n")
    ok(run, "add", "--path", str(tmp_path / "pack"))
    ok(run, "remix", "local", "--as", "mylocal")
    return made


def v(repo: Path) -> str:
    return git(repo, "rev-parse", "HEAD")


def moved(old: str, new: str, cards: str) -> str:
    return f"acme/skills: version {old[:12]} to {new[:12]}, {cards}"


DIFF_HEAD = ["    --- x as your remix took it", "    +++ x upstream now"]


def status(run: RunCli, code: int = OK, err: list[str] | None = None) -> list[str]:
    """What status prints, after checking its exit code and that it prints `err` and no more."""
    result = run("status")
    assert result.code == code, result.err
    assert result.err.splitlines() == (err or [])
    return result.out.splitlines()
