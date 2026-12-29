"""`compostskills scan` on Claude Code's personal and project skills folders."""

from pathlib import Path

import pytest

from compostskills import tools
from compostskills.errors import OK, REFUSED, Refusal
from tests.conftest import RunCli, make_skill


def tree(root: Path) -> dict[str, bytes | None]:
    """Every file's bytes and every folder (as None) under `root`."""
    return {
        str(p.relative_to(root)): p.read_bytes() if p.is_file() else None for p in root.rglob("*")
    }


def test_personal_skills_are_listed_with_unknown_origin_and_disk_untouched(
    run_cli: RunCli, user_home: Path
) -> None:  # AC-1
    skills = user_home / ".claude" / "skills"
    make_skill(skills, "alpha")
    make_skill(skills, "beta")
    (skills / "not-a-skill").mkdir()  # a folder without SKILL.md is not a skill
    before = tree(user_home)

    result = run_cli("scan")

    assert result.code == OK
    lines = result.out.splitlines()
    assert "alpha  [Claude Code, personal]  origin: unknown" in lines
    assert "beta  [Claude Code, personal]  origin: unknown" in lines
    assert "not-a-skill" not in result.out
    assert tree(user_home) == before


def test_project_skills_are_listed_with_the_project_folder_name(
    run_cli: RunCli, tmp_path: Path
) -> None:  # AC-2
    project = tmp_path / "shop"
    make_skill(project / ".claude" / "skills", "gamma")

    result = run_cli("scan", "--project", str(project))

    assert result.code == OK
    assert "gamma  [Claude Code, project shop]  origin: unknown" in result.out.splitlines()


def test_nothing_installed_says_so_and_names_every_place_looked(
    run_cli: RunCli, user_home: Path, tmp_path: Path
) -> None:  # AC-5
    project = tmp_path / "empty-project"
    project.mkdir()

    result = run_cli("scan", "--project", str(project))

    assert result.code == OK
    assert result.out.splitlines()[0] == "No skills found. Looked in:"
    assert f"Claude Code, personal ({user_home / '.claude' / 'skills'})" in result.out
    assert f"Claude Code, project empty-project ({project / '.claude' / 'skills'})" in result.out


def test_usage_errors_and_help_go_to_the_callers_streams(run_cli: RunCli) -> None:
    error = run_cli("no-such-command")
    assert error.code == REFUSED
    assert "invalid choice: 'no-such-command'" in error.err

    help_ = run_cli("--help")
    assert help_.code == OK
    assert "usage: compostskills" in help_.out


@pytest.mark.parametrize(
    "argv",
    [pytest.param([], id="bare"), pytest.param(["--manifest", "pile.toml"], id="only-an-option")],
)
def test_no_command_shows_the_help_page(run_cli: RunCli, argv: list[str]) -> None:
    result = run_cli(*argv)

    assert result.code == OK
    assert result.err == ""
    assert result.out == run_cli("--help").out


def test_the_help_page_ends_with_the_command_to_start_with(run_cli: RunCli) -> None:
    ending = run_cli("--help").out.split("\n\n")[-1]
    assert "Start with the scan command" in " ".join(ending.split())


def test_a_missing_project_folder_is_refused(run_cli: RunCli, tmp_path: Path) -> None:
    result = run_cli("scan", "--project", str(tmp_path / "nowhere"))

    assert result.code == REFUSED
    assert result.err == f"No project folder at {tmp_path / 'nowhere'}.\n"
    assert result.out == ""


def test_an_unknown_tool_is_refused_with_the_supported_tools() -> None:
    with pytest.raises(Refusal, match=r"Unknown tool 'notatool'\. Supported tools: claude-code\."):
        tools.get("notatool")
