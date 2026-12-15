"""Writing a file whole or not at all: the manifest, NOTICE and adopted skill files."""

import os
import stat
from pathlib import Path

import pytest

from compostskills.files import replace_whole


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


def test_a_failed_write_leaves_the_file_and_no_temporary_beside_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "pile.toml"
    target.write_text("before\n")

    def broken(src: str, dst: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", broken)
    with pytest.raises(OSError, match="disk full"):
        replace_whole(target, b"after\n")

    assert target.read_text() == "before\n"
    assert [p.name for p in tmp_path.iterdir()] == ["pile.toml"]
