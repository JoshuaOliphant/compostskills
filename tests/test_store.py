"""The content store: snapshot ids, safe paths, and checking snapshots on every read."""

import hashlib
import os
import shutil
import stat
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from compostskills import store as store_module
from compostskills.errors import Refusal
from compostskills.store import (
    DamagedSnapshot,
    SnapshotId,
    Store,
    UnsafePath,
    check_relpath,
    check_tree,
    snapshot_id,
)
from tests.conftest import make_skill


@pytest.fixture
def skill(tmp_path: Path) -> Path:
    folder = make_skill(tmp_path / "repo-a", "tidy", body="Keep it tidy.\n")
    (folder / "scripts").mkdir()
    (folder / "scripts" / "run.sh").write_text("echo hi\n")
    (folder / "scripts" / "run.sh").chmod(0o755)
    return folder


def _copy(folder: Path, dest: Path) -> Path:
    shutil.copytree(folder, dest)
    return dest


def _change_a_byte(f: Path) -> None:
    (f / "SKILL.md").write_bytes((f / "SKILL.md").read_bytes().replace(b"tidy.", b"tidy!"))


def _rename_a_file(f: Path) -> None:
    (f / "scripts" / "run.sh").rename(f / "scripts" / "go.sh")


def _add_ds_store(f: Path) -> None:
    (f / ".DS_Store").write_bytes(b"\x00\x01finder")
    (f / "scripts" / ".DS_Store").write_bytes(b"more")


def _add_dot_git(f: Path) -> None:
    (f / ".git").mkdir()
    (f / ".git" / "HEAD").write_text("ref: x\n")


def _add_dot_git_file(f: Path) -> None:
    (f / ".git").write_text("gitdir: ../.git/modules/tidy\n")  # a vendored submodule's pointer


def _unchanged(f: Path) -> None:
    pass


def _add_linked_dot_git(f: Path) -> None:  # a worktree's .git can lead anywhere: never stored
    (f / ".git").symlink_to("/etc/hostname")


def _drop_execute_bit(f: Path) -> None:
    (f / "scripts" / "run.sh").chmod(0o644)


@pytest.mark.parametrize(
    ("change", "same"),
    [
        (_unchanged, True),
        (_change_a_byte, False),
        (_rename_a_file, False),
        (_add_ds_store, True),
        (_add_dot_git, True),
        (_add_dot_git_file, True),
        (_add_linked_dot_git, True),
        (_drop_execute_bit, False),
    ],
    ids=[
        "byte-identical-copy-from-another-repo",
        "one-byte-changed",
        "one-file-renamed",
        "plus-ds-store",
        "plus-dot-git",
        "plus-dot-git-file",
        "plus-linked-dot-git",
        "execute-bit-dropped",
    ],
)
def test_snapshot_ids_follow_content_only(
    skill: Path, tmp_path: Path, change: Callable[[Path], None], same: bool
) -> None:  # AC-8
    other = _copy(skill, tmp_path / "repo-b" / "tidy")
    change(other)

    assert (snapshot_id(skill) == snapshot_id(other)) is same


def test_the_listing_format_is_fixed(tmp_path: Path) -> None:  # AC-8: ids can never change
    folder = tmp_path / "s"
    (folder / "b").mkdir(parents=True)
    (folder / "a.md").write_bytes(b"A")
    (folder / "b" / "x.sh").write_bytes(b"X")
    (folder / "b" / "x.sh").chmod(0o700)
    sha = lambda data: hashlib.sha256(data).hexdigest()  # noqa: E731
    listing = f"a.md\0-\0{sha(b'A')}\nb/x.sh\0x\0{sha(b'X')}\n".encode()

    assert snapshot_id(folder) == "sha256:" + sha(listing)


@pytest.mark.parametrize(
    "path",
    ["../x", "a/../../x", "/etc/passwd", "a\\..\\b"],
    ids=["parent", "nested-parent", "absolute", "backslash"],
)
def test_paths_that_step_out_are_refused(path: str) -> None:  # AC-11
    with pytest.raises(UnsafePath, match=r"Refused: .* is not a plain path inside the skill"):
        check_relpath(path)


def test_plain_relative_paths_pass(tmp_path: Path) -> None:
    check_relpath("scripts/run.sh")
    check_relpath("a..b/c")  # dots inside a name are not a step up


@pytest.mark.parametrize(
    ("make", "why"),
    [
        (lambda f, out: (f / "leak").symlink_to(out / "secret"), "points outside the skill folder"),
        (lambda f, out: (f / "up").symlink_to(".."), "points outside the skill folder"),
        (lambda f, out: (f / "loop").symlink_to(f / "scripts"), "is a link to a folder"),
        (lambda f, out: (f / "loop").symlink_to(f / "loop"), "is a link that loops"),
        (lambda f, out: (f / "dangling").symlink_to(f / "missing"), "is not a regular file"),
        (lambda f, out: os.mkfifo(f / "pipe"), "is not a regular file"),
        (
            lambda f, out: (
                (f / ".git").mkdir(),
                (f / ".git" / "config").write_text("[remote]"),
                (f / "notes").symlink_to(f / ".git" / "config"),
            ),
            "points into a folder that is never stored",
        ),
    ],
    ids=[
        "link-outside",
        "link-to-parent",
        "link-to-inside-folder",
        "link-loop",
        "dangling-link",
        "fifo",
        "link-into-dot-git",
    ],
)
def test_unsafe_trees_are_refused_naming_the_path(
    skill: Path, tmp_path: Path, make: Callable[[Path, Path], object], why: str
) -> None:  # AC-11
    (tmp_path / "secret").write_text("private")
    make(skill, tmp_path)

    with pytest.raises(UnsafePath, match=why) as refused:
        check_tree(skill)
    assert refused.value.path in {"leak", "up", "loop", "dangling", "pipe", "notes"}


def test_a_skill_folder_that_is_itself_a_link_is_refused(skill: Path, tmp_path: Path) -> None:
    link = tmp_path / "linked-skill"  # AC-11: a fetched repo could point a skill at any folder
    link.symlink_to(skill)

    with pytest.raises(UnsafePath) as refused:
        check_tree(link)
    assert str(refused.value) == (
        "Refused: the skill folder is a link to a folder. Nothing was added."
    )
    assert str(refused.value.in_skill("tidy")) == (
        "Refused: skill 'tidy' is a link to a folder. Nothing was added."
    )


def test_a_path_that_is_not_utf8_is_refused() -> None:
    with pytest.raises(UnsafePath) as refused:
        check_relpath(os.fsdecode(b"scripts/caf\xe9.md"))
    assert str(refused.value) == (
        "Refused: scripts/caf\\udce9.md has a name that is not UTF-8. Nothing was added."
    )


@pytest.mark.skipif(sys.platform == "darwin", reason="a Mac's disk refuses such a name itself")
def test_a_file_name_that_is_not_utf8_is_refused(skill: Path) -> None:
    os.close(os.open(bytes(skill / "scripts") + b"/caf\xe9.md", os.O_CREAT | os.O_WRONLY))

    with pytest.raises(UnsafePath) as refused:
        check_tree(skill)
    assert str(refused.value) == (
        "Refused: scripts/caf\\udce9.md has a name that is not UTF-8. Nothing was added."
    )


def test_an_unreadable_folder_is_refused_not_skipped(
    skill: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = os.scandir

    def scandir(path):  # what os.walk sees when a folder has no read permission
        if Path(path) == skill / "scripts":
            raise PermissionError(13, "Permission denied", str(path))
        return real(path)

    monkeypatch.setattr(os, "scandir", scandir)

    with pytest.raises(UnsafePath, match=r"^Refused: scripts could not be read\."):
        snapshot_id(skill)


def test_an_unreadable_file_is_refused_not_a_crash(
    skill: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = Path.read_bytes

    def read_bytes(self: Path) -> bytes:
        if self.name == "run.sh":
            raise PermissionError(13, "Permission denied", str(self))
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)

    with pytest.raises(UnsafePath, match=r"^Refused: scripts/run.sh could not be read\."):
        snapshot_id(skill)


def test_a_file_that_vanishes_while_it_is_read_is_refused(
    skill: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_files, real_stat = store_module.files, Path.stat

    def stat(self: Path, *, follow_symlinks: bool = True) -> os.stat_result:
        if self.name == "run.sh":
            raise FileNotFoundError(2, "No such file or directory", str(self))
        return real_stat(self, follow_symlinks=follow_symlinks)

    def files(folder: Path) -> list[tuple[str, Path]]:
        listed = real_files(folder)
        monkeypatch.setattr(Path, "stat", stat)  # deleted after it was listed
        return listed

    monkeypatch.setattr(store_module, "files", files)

    with pytest.raises(UnsafePath, match=r"^Refused: scripts/run.sh could not be read\."):
        snapshot_id(skill)


@pytest.mark.parametrize(
    "sid",
    ["sha256:../../etc", "sha256:" + "A" * 64, "md5:" + "0" * 64, ""],
    ids=["steps-out", "upper-case", "other-hash", "empty"],
)
def test_only_well_formed_ids_reach_the_store(tmp_path: Path, sid: str) -> None:
    with pytest.raises(Refusal, match="is not a snapshot id"):
        Store(tmp_path / "home").get(SnapshotId(sid))


def test_a_link_to_a_file_inside_is_stored_as_that_file(skill: Path, tmp_path: Path) -> None:
    (skill / "alias.md").symlink_to(skill / "SKILL.md")
    plain = _copy(skill, tmp_path / "plain")
    (plain / "alias.md").unlink()
    shutil.copy(plain / "SKILL.md", plain / "alias.md")

    assert snapshot_id(skill) == snapshot_id(plain)


def test_put_stores_an_exact_copy_once_and_get_returns_it(skill: Path, tmp_path: Path) -> None:
    store = Store(tmp_path / "home")

    sid, created = store.keep(skill)
    again, created_again = store.keep(_copy(skill, tmp_path / "copy"))

    assert (again, created, created_again) == (sid, True, False)
    assert store.put(skill) == sid
    stored = store.get(sid)
    assert stored == tmp_path / "home" / "snapshots" / sid.removeprefix("sha256:")
    assert snapshot_id(stored) == sid
    assert os.access(stored / "scripts" / "run.sh", os.X_OK)
    assert stat.S_IMODE(stored.stat().st_mode) == 0o755
    assert [p.name for p in (tmp_path / "home" / "snapshots").iterdir()] == [stored.name]


@pytest.mark.parametrize(
    "damage",
    [
        lambda s: (s / "SKILL.md").write_text("changed by hand"),
        lambda s: (s / "extra.md").write_text("added by hand"),
        lambda s: (s / "scripts" / "run.sh").unlink(),
        lambda s: (s / "scripts" / "run.sh").chmod(0o644),
        lambda s: (s / "leak").symlink_to("/etc/hostname"),
    ],
    ids=["file-edited", "file-added", "file-deleted", "execute-bit-dropped", "link-added"],
)
def test_a_damaged_snapshot_is_caught_on_every_read(
    skill: Path, tmp_path: Path, damage: Callable[[Path], object]
) -> None:  # AC-12
    store = Store(tmp_path / "home")
    sid = store.put(skill)
    damage(store.get(sid))

    with pytest.raises(DamagedSnapshot) as caught:
        store.get(sid, "tidy")
    assert str(caught.value) == (
        f"Snapshot {sid} of skill 'tidy' is damaged: its files no longer match what was stored. "
        f"It will not be used. To store a fresh copy, remove {store.root / sid[7:]} "
        "and bring the skill in again."
    )
    with pytest.raises(DamagedSnapshot):
        store.put(skill, "tidy")  # storing the same skill again does not paper over the damage


def test_a_missing_snapshot_is_caught_and_storing_the_skill_again_restores_it(
    skill: Path, tmp_path: Path
) -> None:  # AC-12
    store = Store(tmp_path / "home")
    sid = store.put(skill)
    shutil.rmtree(store.get(sid))

    with pytest.raises(DamagedSnapshot, match=f"Snapshot {sid} of skill 'tidy' is damaged"):
        store.get(sid, "tidy")
    assert store.put(skill) == sid  # same content, same id: nothing else changes
    assert store.get(sid).joinpath("SKILL.md").read_bytes() == (skill / "SKILL.md").read_bytes()


def test_a_folder_that_changes_while_it_is_stored_is_refused(
    skill: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = store_module.snapshot_id
    monkeypatch.setattr(
        store_module,
        "snapshot_id",
        lambda f: real(f) if f == skill else SnapshotId("sha256:" + "0" * 64),
    )
    store = Store(tmp_path / "home")

    with pytest.raises(Refusal, match="changed while it was being stored"):
        store.put(skill)
    assert list((tmp_path / "home" / "snapshots").iterdir()) == []


def test_two_runs_storing_the_same_skill_at_once_both_succeed(
    skill: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = Store(tmp_path / "home")
    sid = snapshot_id(skill)
    real = Path.rename

    def rename(self: Path, target: Path) -> Path:
        shutil.copytree(self, target)  # the other run finished first
        return real(self, target)  # fails: the target is a folder that is not empty

    monkeypatch.setattr(Path, "rename", rename)

    assert store.keep(skill) == (sid, False)  # the other run stored it, so this one did not
    monkeypatch.undo()
    assert store.get(sid).joinpath("SKILL.md").read_bytes() == (skill / "SKILL.md").read_bytes()
    assert [p.name for p in store.root.iterdir()] == [sid.removeprefix("sha256:")]


def test_a_failed_move_into_place_is_not_hidden(
    skill: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def rename(self: Path, target: Path) -> Path:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "rename", rename)
    store = Store(tmp_path / "home")

    with pytest.raises(OSError, match="No space left"):
        store.put(skill)
    assert list(store.root.iterdir()) == []
