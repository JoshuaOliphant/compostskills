"""Output a tester can read and an agent can pipe (OLI-611): JSON for status and lineage, and
color only for a person at a terminal."""

import errno
import io
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from compostskills import style
from compostskills.cli import main
from compostskills.context import Context
from compostskills.errors import OK, PARTIAL, READER_GONE, REFUSED
from compostskills.fit import record
from compostskills.manifest import Manifest
from tests.conftest import FILE_UPSTREAMS, RunCli, unbuffered
from tests.fixtures.acme import SKILL_X, SKILL_Y, acme, ok, v
from tests.fixtures.repos import MIT, commit, make_repo


@pytest.fixture
def repo(upstreams: Path, run: RunCli, tmp_path: Path) -> Path:
    return acme(upstreams, run, tmp_path)


def as_json(run: RunCli, *argv: str, code: int = OK) -> dict:
    result = run(*argv, "--json")
    assert result.code == code, result.err
    return json.loads(result.out)


# AC-4: status --json


def test_status_json_holds_each_source_its_cards_and_what_feeds_nothing(
    run: RunCli, repo: Path, home: Path
) -> None:
    v1 = v(repo)
    v2 = commit(
        repo,
        {"skills/x/SKILL.md": SKILL_X.replace("Keep.", "Hold."), "README.md": "Skills!\n"},
    )
    remixed = home / "remixes" / "myx" / "SKILL.md"
    remixed.write_text(remixed.read_text().replace("Do it.", "Do it my way."))
    ok(run, "status")
    ok(run, "rule", "myx", "Notes", "ignore", "--note", "not now")

    document = as_json(run, "status")

    acme_skills, pack = document["sources"]
    assert acme_skills == {
        "source": "acme/skills",
        "state": "changed",
        "version": v1,
        "new_version": v2,
        "error": None,
        "cards": [
            {
                "remix": "myx",
                "section": "Notes",
                "kind": "changed",
                "edited_in_remix": False,
                "code_files": [],
                "diff": acme_skills["cards"][0]["diff"],
                "ruling": {"ruling": "ignore", "note": "not now"},
            }
        ],
        "notes": [],
        "feeds_nothing": ["README.md"],
    }
    assert "+Hold." in acme_skills["cards"][0]["diff"]
    assert pack["source"] == "pack" and pack["state"] == "local"


def test_status_json_keeps_problems_on_stderr_and_the_same_exit_code(
    run: RunCli, repo: Path, upstreams: Path
) -> None:
    make_repo(upstreams, "acme/other", {"LICENSE": MIT, "skills/o/SKILL.md": SKILL_Y})
    ok(run, "add", "acme/other")
    shutil.rmtree(upstreams / "acme" / "other.git")

    result = run("status", "--json")

    assert result.code == PARTIAL
    gone = next(s for s in json.loads(result.out)["sources"] if s["source"] == "acme/other")
    assert gone["state"] == "unreachable" and gone["error"]
    assert result.err.splitlines() == [f"acme/other: {gone['error']}"]


def test_status_json_names_a_file_card_by_the_key_rule_takes(run: RunCli, repo: Path) -> None:
    commit(repo, {"skills/x/notes.txt": "plainer\n"})
    [card] = as_json(run, "status")["sources"][0]["cards"]
    assert card["section"] == "file:notes.txt"
    ok(run, "rule", "myx", card["section"], "adopt", "--note", "take it")


def test_status_json_with_a_manifest_option_is_still_for_programs(
    run: RunCli, repo: Path, home: Path
) -> None:
    for given in (["--manifest", str(home / "pile.toml")], [f"--manifest={home / 'pile.toml'}"]):
        document = as_json(run, *given, "status")
        assert [s["source"] for s in document["sources"]] == ["acme/skills", "pack"]


def test_status_json_shows_an_up_to_date_source(run: RunCli, repo: Path) -> None:
    up = next(s for s in as_json(run, "status")["sources"] if s["source"] == "acme/skills")
    assert (up["state"], up["version"], up["new_version"], up["cards"]) == (
        "up_to_date",
        v(repo),
        None,
        [],
    )


def test_status_json_with_no_sources_is_an_empty_list(run: RunCli) -> None:
    assert as_json(run, "status") == {"sources": []}


@pytest.mark.parametrize("flag", ["--json", "--all"])
@pytest.mark.parametrize("view", ["--paths", "--references"])
def test_json_and_all_are_refused_with_compost_paths(
    run: RunCli, flag: str, view: str
) -> None:  # AC-6
    result = run("status", view, flag)
    assert result.code == REFUSED
    assert (
        "--json and --all work with status alone, not with --paths or --references." in result.err
    )


# AC-5: lineage --json


def test_lineage_json_lists_each_section_and_the_last_fit_test(
    run: RunCli, repo: Path, home: Path
) -> None:
    remixed = home / "remixes" / "myx" / "SKILL.md"
    remixed.write_text(remixed.read_text().replace("Do it.", "Do it my way.") + "# Mine\nMe.\n")

    document = as_json(run, "lineage", "myx")

    assert {k: document[k] for k in ("remix", "skill", "source", "last_fit")} == {
        "remix": "myx",
        "skill": "x",
        "source": "acme/skills",
        "last_fit": None,
    }
    shown = {s["section"]: s for s in document["sections"]}
    snapshot = shown["Steps"]["snapshot"]
    assert snapshot.startswith("sha256:")
    assert [shown[k] for k in ("Steps", "Notes", "Mine")] == [
        {
            "section": "Steps",
            "status": "edited",
            "from": "x",
            "upstream_section": "Steps",
            "snapshot": snapshot,
        },
        {
            "section": "Notes",
            "status": "unchanged",
            "from": "x",
            "upstream_section": "Notes",
            "snapshot": snapshot,
        },
        {
            "section": "Mine",
            "status": "yours",
            "from": None,
            "upstream_section": None,
            "snapshot": None,
        },
    ]

    m = Manifest.load(home / "pile.toml")
    m.append(
        record.TABLE,
        {
            "date": "2026-12-21",
            "project": "/p",
            "snapshots": ["abc"],
            "remix": "myx",
            "tasks": "t",
            "verdicts": {"upstream": "helps"},
            "report": "/r.txt",
        },
    )
    m.save()
    assert as_json(run, "lineage", "myx")["last_fit"] == {
        "date": "2026-12-21",
        "snapshots": ["abc"],
        "verdicts": {"upstream": "helps"},
    }


# AC-3: color


ESC = "\033["


def test_color_shows_with_force_color_and_not_without(run: RunCli, repo: Path) -> None:
    commit(repo, {"skills/x/SKILL.md": SKILL_X.replace("Keep.", "Hold.")})

    plain = run("status")
    colored = run("status", env={"FORCE_COLOR": "1"})
    off = run("status", env={"FORCE_COLOR": "1", "NO_COLOR": "1"})

    assert ESC not in plain.out and ESC not in off.out
    assert f"{ESC}1;33m  myx, Notes: changed upstream" not in colored.out  # indent stays plain
    assert f"  {ESC}1;33mmyx, Notes: changed upstream{ESC}0m" in colored.out
    assert f"{ESC}2mYou have not edited this section in your remix.{ESC}0m" in colored.out
    assert f"{ESC}31m-Keep.{ESC}0m" in colored.out and f"{ESC}32m+Hold.{ESC}0m" in colored.out
    assert f"{ESC}36m@@" in colored.out
    assert ESC not in run("status", "--json", env={"FORCE_COLOR": "1"}).out


def test_lineage_colors_each_status(run: RunCli, repo: Path, home: Path) -> None:
    remixed = home / "remixes" / "myx" / "SKILL.md"
    remixed.write_text(remixed.read_text().replace("Do it.", "Mine.").replace("# Notes\n", ""))
    remixed.write_text(remixed.read_text() + "# Extra\nMore.\n")

    out = run("lineage", "myx", env={"FORCE_COLOR": "yes"}).out

    assert f"{ESC}1mmyx{ESC}0m, a remix of x" in out
    assert f"from x, {ESC}33medited{ESC}0m" in out
    assert f"from x, {ESC}2munchanged{ESC}0m" in out
    assert f"Extra: {ESC}32myours{ESC}0m" in out
    assert f"from x, {ESC}31mremoved from your remix{ESC}0m" in out


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


@pytest.mark.parametrize(
    ("env", "out", "colored"),
    [
        ({}, io.StringIO(), False),
        ({}, Terminal(), True),
        ({"NO_COLOR": "1"}, Terminal(), False),
        ({"NO_COLOR": ""}, Terminal(), True),
        ({"FORCE_COLOR": "0"}, io.StringIO(), False),
        ({"FORCE_COLOR": "1"}, io.StringIO(), True),
    ],
    ids=["pipe", "terminal", "no-color", "empty-no-color", "force-color-0", "force-color"],
)
def test_color_is_for_a_terminal_unless_told_otherwise(
    env: dict[str, str], out: io.StringIO, colored: bool, tmp_path: Path
) -> None:
    ctx = Context.from_env({"HOME": str(tmp_path), **env}, out, io.StringIO())
    assert style.wanted(ctx) is colored


def test_paint_leaves_empty_text_and_no_styles_alone() -> None:
    assert style.paint(True, "", "red") == ""
    assert style.paint(True, "x") == "x"
    assert style.paint(False, "x", "red") == "x"


def test_a_real_terminal_gets_color(home: Path, repo: Path, upstreams: Path) -> None:
    out = Terminal()
    env = {
        "HOME": str(home.parent),
        "COMPOSTSKILLS_HOME": str(home),
        "COMPOSTSKILLS_GITHUB_BASE": f"file://{upstreams}",
    }
    code = main(["lineage", "myx"], env=env, stdout=out, stderr=io.StringIO())
    assert code == OK and ESC in out.getvalue()


# A reader that closes the pipe early (OLI-689)


LONG = "A line that upstream added.\n" * 1000  # more than Python holds back before it writes


@pytest.mark.parametrize(
    ("argv", "closed", "env"),
    [
        ([], "stdout", {}),
        (["--help"], "stdout", {}),
        (["status"], "stdout", {}),
        (["status", "--json"], "stdout", {}),
        (["lineage", "myx"], "stdout", {}),
        (["garden"], "stdout", {}),
        (["remix", "y", "--as", "myy"], "stdout", {}),
        (["remix", "nothing", "--as", "z"], "stderr", {}),
        (["no-such-command"], "stderr", {}),
        ([], "stdout", {"PYTHONUNBUFFERED": "1"}),
        (["--help"], "stdout", {"PYTHONUNBUFFERED": "1"}),
        (["no-such-command"], "stderr", {"PYTHONUNBUFFERED": "1"}),
        (["status"], "stdout", {"PYTHONUNBUFFERED": "1"}),
        (["remix", "nothing", "--as", "z"], "stderr", {"PYTHONUNBUFFERED": "1"}),
    ],
    ids=lambda given: given if isinstance(given, str) else " ".join(given) or "none",
)
def test_a_command_whose_reader_has_gone_stops_without_a_word(
    run: RunCli, repo: Path, upstreams: Path, home: Path, tmp_path: Path,
    closed_pipe: io.TextIOWrapper, argv: list[str], closed: str, env: dict[str, str],
) -> None:  # fmt: skip
    commit(repo, {"skills/x/SKILL.md": SKILL_X.replace("Keep.", LONG)})
    ok(run, "status")
    base = {
        "HOME": str(tmp_path),
        "COMPOSTSKILLS_HOME": str(home),
        "COMPOSTSKILLS_GITHUB_BASE": f"file://{upstreams}",
        "PATH": os.environ["PATH"],
        **FILE_UPSTREAMS,
    }
    out = closed_pipe if closed == "stdout" else subprocess.PIPE
    err = closed_pipe if closed == "stderr" else subprocess.PIPE

    # A program of its own, since Python complains about unwritten output only as it exits.
    program = Path(sys.executable).with_name("compostskills")
    result = subprocess.run([program, *argv], env=base | env, text=True, stdout=out, stderr=err)

    assert (result.stdout or "") + (result.stderr or "") == ""
    assert result.returncode == READER_GONE


def test_help_that_went_unread_says_so_when_nothing_is_held_back(
    closed_pipe: io.TextIOWrapper,
) -> None:
    assert main(["--help"], stdout=unbuffered(closed_pipe), stderr=io.StringIO()) == READER_GONE


class FullDisk(io.StringIO):
    """What holds text back and can't write it out."""

    def flush(self) -> None:
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))


class FullDiskUnbuffered(FullDisk):
    def write(self, text: str) -> int:
        self.flush()
        return len(text)


@pytest.mark.parametrize(
    ("argv", "stdout"),
    [(["scan"], None), (["scan"], FullDisk()), (["--help"], FullDiskUnbuffered())],
    ids=["no stdout", "full disk", "help on a full disk, unbuffered"],
)
def test_output_that_goes_nowhere_for_another_reason_is_not_a_closed_pipe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, argv: list[str], stdout: io.StringIO | None
) -> None:
    monkeypatch.setattr(sys, "stdout", stdout)  # None is Python's `>&-`
    assert main(argv, env={"HOME": str(tmp_path), "PATH": ""}) == OK
