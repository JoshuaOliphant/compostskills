"""`install --to <folder>`: a remix written into any tool's skills folder (OLI-588)."""

import json
from pathlib import Path

import pytest

from compostskills.errors import REFUSED
from compostskills.store import snapshot_id
from tests.conftest import RunCli, make_skill
from tests.test_install import (  # noqa: F401  (personal, remix and repo are fixtures)
    MARKER,
    add_git_folder,
    everything,
    expected_notice,
    installs_recorded,
    ok,
    personal,
    remix,
    repo,
    without_install_files,
)

__all__ = ["personal", "remix", "repo"]


@pytest.fixture
def skills(tmp_path: Path) -> Path:
    """Another tool's skills folder, already holding a skill of its own."""
    folder = tmp_path / "other-tool" / "skills"
    make_skill(folder, "theirs", "# Steps\nTheirs.\n")
    return folder


# AC-1: the remix, its NOTICE and the marker go into <folder>/<remix>, and the install is recorded


def test_install_to_writes_the_remix_its_notice_and_marker_into_the_folder(
    run: RunCli, repo: Path, remix: Path, skills: Path, home: Path, personal: Path
) -> None:
    out = ok(run, "install", "myx", "--to", str(skills))
    dest = skills / "myx"
    assert out == f"Installed remix 'myx' at {dest}\n"
    assert without_install_files(dest) == everything(remix)
    assert (dest / "NOTICE").read_text() == expected_notice(repo)
    marker = json.loads((dest / MARKER).read_text())
    assert marker["remix"] == "myx" and marker["installed"] == snapshot_id(
        dest, frozenset({MARKER})
    )
    assert installs_recorded(home) == [
        {
            "remix": "myx",
            "tool": "folder",
            "place": "folder",
            "path": str(dest),
            "folder": str(skills),
        }
    ]
    assert not personal.exists()  # Claude Code's own folder is left alone


def test_a_relative_folder_is_recorded_as_where_it_is(
    run: RunCli, remix: Path, skills: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(skills.parent)
    ok(run, "install", "myx", "--to", "skills")
    assert installs_recorded(home)[0]["path"] == str(skills.resolve() / "myx")


# AC-2: installing again matches the remix and touches nothing else in the folder


def test_install_to_again_after_edits_matches_the_remix_and_touches_nothing_else(
    run: RunCli, remix: Path, skills: Path, home: Path
) -> None:
    ok(run, "install", "myx", "--to", str(skills))
    (remix / "notes.txt").unlink()
    (remix / "SKILL.md").write_text((remix / "SKILL.md").read_text() + "Mine.\n")
    theirs = everything(skills / "theirs")
    ok(run, "install", "myx", "--to", str(skills))
    assert without_install_files(skills / "myx") == everything(remix)
    assert everything(skills / "theirs") == theirs
    assert len(installs_recorded(home)) == 1


# AC-3: the same rules on what it may write over as --tool claude-code


def test_install_to_never_writes_over_a_skill_it_did_not_install(
    run: RunCli, remix: Path, skills: Path, home: Path
) -> None:
    theirs = make_skill(skills, "myx", "# Steps\nTheirs.\n")
    before = everything(theirs)
    result = run("install", "myx", "--to", str(skills))
    assert result.code == REFUSED
    assert result.err.startswith(f"{theirs} holds a skill compostskills didn't install.")
    assert everything(theirs) == before and installs_recorded(home) == []


def test_install_to_never_writes_over_an_install_changed_since(
    run: RunCli, remix: Path, skills: Path
) -> None:
    ok(run, "install", "myx", "--to", str(skills))
    (skills / "myx" / "notes.txt").write_text("changed by hand\n")
    result = run("install", "myx", "--to", str(skills))
    assert result.code == REFUSED
    assert "was changed after compostskills installed it" in result.err
    assert (skills / "myx" / "notes.txt").read_text() == "changed by hand\n"


def test_install_to_with_replace_keeps_a_snapshot_first(
    run: RunCli, remix: Path, skills: Path, home: Path
) -> None:
    theirs = make_skill(skills, "myx", "# Steps\nTheirs.\n")
    before, sid = everything(theirs), snapshot_id(theirs)
    out = ok(run, "install", "myx", "--to", str(skills), "--replace")
    kept = home / "snapshots" / sid.removeprefix("sha256:")
    assert out.splitlines() == [
        f"The folder that was at {theirs} is kept as snapshot {sid} "
        f"(source 'replaced:folder:{skills}:myx'). Its files are at {kept}.",
        f"Installed remix 'myx' at {theirs}",
    ]
    assert everything(kept) == before
    assert without_install_files(skills / "myx") == everything(remix)


@pytest.mark.parametrize("replace", [[], ["--replace"]], ids=["plain", "with-replace"])
def test_install_to_never_replaces_a_link_a_file_or_a_git_folder(
    run: RunCli, remix: Path, skills: Path, replace: list[str]
) -> None:
    dest = skills / "myx"
    dest.symlink_to(skills / "theirs")
    result = run("install", "myx", "--to", str(skills), *replace)
    assert (result.code, result.err.split(",")[0]) == (REFUSED, f"{dest} is a link")
    dest.unlink()
    dest.write_text("a file\n")
    result = run("install", "myx", "--to", str(skills), *replace)
    assert (result.code, result.err.split(",")[0]) == (REFUSED, f"{dest} is not a folder")
    dest.unlink()
    add_git_folder(make_skill(skills, "myx", "# Steps\nTheirs.\n"))
    result = run("install", "myx", "--to", str(skills), *replace)
    assert result.code == REFUSED and result.err.startswith(f"{dest} holds a .git")


# AC-4: exactly one of --tool and --to; --project only with --tool


def test_install_needs_exactly_one_of_tool_and_to(
    run: RunCli, remix: Path, skills: Path, tmp_path: Path
) -> None:
    neither = run("install", "myx")
    assert neither.code == REFUSED and "one of the arguments --tool --to is required" in neither.err
    both = run("install", "myx", "--tool", "claude-code", "--to", str(skills))
    assert both.code == REFUSED and "not allowed with argument" in both.err
    with_project = run("install", "myx", "--to", str(skills), "--project", str(tmp_path))
    assert (with_project.code, with_project.err) == (
        REFUSED,
        "--project goes with --tool. With --to, name the folder itself.\n",
    )
    assert not (skills / "myx").exists()


# AC-5: a missing folder, or one inside compostskills' own, is refused


def test_install_to_a_missing_folder_is_refused(run: RunCli, remix: Path, tmp_path: Path) -> None:
    result = run("install", "myx", "--to", str(tmp_path / "nope"))
    assert (result.code, result.err) == (
        REFUSED,
        f"No folder at {tmp_path / 'nope'}. Nothing was installed.\n",
    )
    assert not (tmp_path / "nope").exists()


@pytest.mark.parametrize("inside", ["", "remixes"], ids=["its-home", "a-folder-in-it"])
def test_install_to_compostskills_own_folder_is_refused(
    run: RunCli, remix: Path, home: Path, inside: str
) -> None:
    before = everything(home)
    result = run("install", "myx", "--to", str(home / inside), "--replace")
    assert result.code == REFUSED
    assert result.err == (
        f"{(home / inside).resolve()} is inside compostskills' own folder {home.resolve()}, "
        "where an install could write over its own copies. Nothing was installed. Name a folder "
        "outside it.\n"
    )
    assert everything(home) == before


@pytest.mark.parametrize("depth", [0, 1], ids=["is-it", "holds-it"])
def test_install_to_never_installs_over_compostskills_own_folder(
    run_cli: RunCli, user_home: Path, tmp_path: Path, depth: int
) -> None:
    # COMPOSTSKILLS_HOME at x/cs (or x/work/cs), and a remix named cs (or work) installed to x
    own = tmp_path / "x" / ("work/cs" if depth else "cs")
    env = {"COMPOSTSKILLS_HOME": str(own)}
    make_skill(tmp_path / "pack", "skill", "# Steps\nDo it.\n")
    name = "work" if depth else "cs"
    for argv in (["add", "--path", str(tmp_path / "pack")], ["remix", "skill", "--as", name]):
        assert run_cli(*argv, env=env).code == 0
    before = everything(own)
    result = run_cli("install", name, "--to", str(tmp_path / "x"), "--replace", env=env)
    assert (result.code, result.err) == (
        REFUSED,
        f"Installing remix '{name}' at {tmp_path / 'x' / name} would write over compostskills' "
        f"own folder {own}. Nothing was installed. Name another folder.\n",
    )
    assert everything(own) == before


def test_a_folder_finds_nothing_to_scan(tmp_path: Path) -> None:
    from compostskills.tools.folder import Folder

    make_skill(tmp_path / ".claude" / "skills", "seen", "# Steps\nx\n")
    assert Folder().find(tmp_path, [tmp_path], {}).skills == []
