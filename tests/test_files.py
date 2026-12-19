"""Writing a file whole or not at all: the manifest, NOTICE and adopted skill files."""

import os
import stat
from pathlib import Path

import pytest

from compostskills.errors import describe
from compostskills.files import replace_whole, write_new


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_a_new_file_is_readable_by_everyone(tmp_path: Path) -> None:
    replace_whole(tmp_path / "NOTICE", b"x\n")

    assert (tmp_path / "NOTICE").read_bytes() == b"x\n"
    assert mode(tmp_path / "NOTICE") == 0o644


def test_a_new_file_gets_its_folder(tmp_path: Path) -> None:
    replace_whole(tmp_path / "a" / "b" / "SKILL.md", b"x\n")

    assert (tmp_path / "a" / "b" / "SKILL.md").read_bytes() == b"x\n"


def test_a_file_keeps_its_mode(tmp_path: Path) -> None:
    target = tmp_path / "pile.toml"
    target.write_text("before\n")
    target.chmod(0o600)

    replace_whole(target, b"after\n")

    assert target.read_text() == "after\n"
    assert mode(target) == 0o600


def test_a_given_mode_wins(tmp_path: Path) -> None:
    target = tmp_path / "run.sh"
    target.write_text("before\n")

    replace_whole(target, b"after\n", 0o755)

    assert mode(target) == 0o755


def test_a_link_stays_and_its_target_changes(tmp_path: Path) -> None:
    real = tmp_path / "real.toml"
    real.write_text("before\n")
    link = tmp_path / "pile.toml"
    link.symlink_to(real)

    replace_whole(link, b"after\n")

    assert link.is_symlink()
    assert real.read_text() == "after\n"


@pytest.mark.parametrize(
    ("error", "named"),
    [
        pytest.param(OSError("disk full"), None, id="no-error-number"),
        pytest.param(OSError(28, "No space left on device", "x"), "folder", id="names-the-folder"),
    ],
)
def test_a_failed_write_leaves_the_file_and_no_temporary_beside_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: OSError, named: str | None
) -> None:
    target = tmp_path / "pile.toml"
    target.write_text("before\n")

    def broken(src: str, dst: object) -> None:
        raise error

    monkeypatch.setattr(os, "replace", broken)
    with pytest.raises(OSError) as raised:
        replace_whole(target, b"after\n")

    assert target.read_text() == "before\n"
    assert [p.name for p in tmp_path.iterdir()] == ["pile.toml"]
    assert raised.value.filename == (None if named is None else str(tmp_path))


def test_writing_into_a_folder_being_filled_names_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # OLI-516 AC-3: a full disk while copying names where
    def full(self: Path, data: bytes) -> int:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "write_bytes", full)
    with pytest.raises(OSError) as raised:
        write_new(tmp_path / ".incoming-ab12" / "SKILL.md", b"x\n")

    assert describe(raised.value) == (
        f"Can't use {tmp_path}: no space left on device. Free some space there, then try again."
    )


@pytest.mark.parametrize(
    ("error", "said"),
    [
        pytest.param(
            PermissionError(13, "Permission denied", "/h/cs/snapshots/.incoming-ab12/x/SKILL.md"),
            "Can't use /h/cs/snapshots: permission denied. Check that you can read and write "
            "there, then try again.",
            id="a-folder-being-filled-is-named-by-its-parent",
        ),
        pytest.param(
            OSError(30, "Read-only file system", "/h/.claude/skills/.outgoing-cd34"),
            "Can't use /h/.claude/skills: read-only file system. That place can only be read. "
            "Use a place that can be written, then try again.",
            id="read-only",
        ),
        pytest.param(
            PermissionError(13, "Permission denied"),
            "compostskills stopped: permission denied. Check that you can read and write where "
            "compostskills keeps its files, then try again.",
            id="no-place-named",
        ),
        pytest.param(
            OSError(13, "Permission denied", ".incoming-ef56"),
            "Can't use .: permission denied. Check that you can read and write there, then try "
            "again.",
            id="a-folder-being-filled-here",
        ),
    ],
)
def test_a_person_is_told_the_place_and_why_in_one_line(
    error: OSError, said: str
) -> None:  # OLI-516 AC-1, AC-3
    assert describe(error) == said
