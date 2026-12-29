"""The plugin in `plugin/`, as Claude's plugin directory takes it (OLI-750).

The directory's own checks run only in its portal. These hold what it said about compost: from an
organization without Verified status it takes text, JSON and images, and nothing that runs or
installs. They also keep the plugin's words true to the commands the CLI has.
"""

import json
import re
import shlex
from pathlib import Path

import pytest

from compostskills.cli import build_parser
from tests.test_plain_words import git_words

ROOT = Path(__file__).parent.parent
PLUGIN = ROOT / "plugin"
MANIFEST = PLUGIN / ".claude-plugin" / "plugin.json"
SKILLS = sorted(PLUGIN.glob("skills/*/SKILL.md"))
PAGES = [PLUGIN / "README.md", *SKILLS]

# What fetches a program: the directory refuses these in a skill, and a README may ask for one.
INSTALLS = re.compile(r"\b(?:uvx|uv (?:tool|run|pip|add)|pipx?|npx|npm|bunx?|pnpm|yarn|brew)\b")
_FENCED = re.compile(r"^compostskills .+$", re.MULTILINE)
_INLINE = re.compile(r"`(compostskills [^`]+)`")


def commands(text: str) -> list[str]:
    return _FENCED.findall(text) + _INLINE.findall(text)


def page_id(page: Path) -> str:
    return str(page.relative_to(PLUGIN))


def test_holds_only_files_the_directory_takes() -> None:
    files = {p.relative_to(PLUGIN).as_posix() for p in PLUGIN.rglob("*") if not p.is_dir()}
    others = {f for f in files if not f.endswith(".md")}
    assert others == {".claude-plugin/plugin.json", ".claude-plugin/icon.png", "LICENSE"}
    assert not [p for p in PLUGIN.rglob("*") if p.is_symlink()]


def test_manifest_says_only_what_every_app_reads() -> None:
    manifest = json.loads(MANIFEST.read_text())
    assert set(manifest) == {"name", "displayName", "version", "description", "author", "license"}
    assert manifest["name"] == "compostskills"
    assert (PLUGIN / "LICENSE").read_text() == (ROOT / "LICENSE").read_text()


def test_icon_is_a_square_the_directory_takes() -> None:
    icon = (PLUGIN / ".claude-plugin" / "icon.png").read_bytes()
    assert icon.startswith(b"\x89PNG\r\n\x1a\n")
    width, height = (int.from_bytes(icon[at : at + 4]) for at in (16, 20))
    assert width == height and 512 <= width <= 2048 and len(icon) < 2_000_000


@pytest.mark.parametrize("skill", SKILLS, ids=page_id)
def test_skill_header_reads_as_yaml_and_runs_nothing(skill: Path) -> None:
    text = skill.read_text()
    header = dict(
        line.split(": ", 1) for line in text.split("---\n")[1].splitlines()
    )  # one line to a field
    assert set(header) == {"name", "description"}
    assert header["name"] == skill.parent.name
    assert json.loads(header["description"])  # in double quotes, so a colon or a # can't break it
    assert "!`" not in text  # a line Claude Code would run as the skill loads
    assert INSTALLS.findall(text) == []


@pytest.mark.parametrize("page", PAGES, ids=page_id)
def test_every_command_it_names_is_one_the_cli_takes(page: Path) -> None:
    for command in commands(page.read_text()):
        try:
            build_parser().parse_args(shlex.split(command)[1:])
        except SystemExit as stopped:  # --help stops with 0, a command it can't read with 2
            assert stopped.code == 0, command


def test_the_skill_names_the_commands_a_remix_needs() -> None:
    named = {shlex.split(c)[1] for skill in SKILLS for c in commands(skill.read_text())}
    assert {"add", "remix", "lineage", "status", "rule", "advance", "install"} <= named


@pytest.mark.parametrize("page", PAGES, ids=page_id)
def test_uses_no_git_words(page: Path) -> None:
    assert git_words(page.read_text()) == []
