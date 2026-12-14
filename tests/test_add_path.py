"""`compostskills add --path`, and the manifest and records it writes."""

import io
import os
import shutil
import stat
from collections.abc import Callable
from pathlib import Path

import pytest
import tomlkit

from compostskills import manifest, snapshots, sources
from compostskills.commands import add as add_command
from compostskills.context import Context
from compostskills.errors import OK, REFUSED, Refusal
from compostskills.manifest import Manifest
from compostskills.store import Store, snapshot_id
from tests.conftest import RunCli, make_skill


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return tmp_path / "cs-home"


@pytest.fixture
def run(run_cli: RunCli, home: Path) -> RunCli:
    def run_in_home(*argv: str, env: dict[str, str] | None = None):
        return run_cli(*argv, env={"COMPOSTSKILLS_HOME": str(home)} | (env or {}))

    return run_in_home


def snapshot_files(home: Path) -> list[str]:
    root = home / "snapshots"
    return sorted(str(p.relative_to(root)) for p in root.rglob("*")) if root.exists() else []


def test_add_a_folder_of_skills_keeps_a_snapshot_of_each(
    run: RunCli, home: Path, tmp_path: Path
) -> None:  # AC-8
    pack = tmp_path / "pack"
    alpha, beta = make_skill(pack, "alpha"), make_skill(pack, "beta")

    result = run("add", "--path", str(pack))

    assert result.code == OK, result.err
    m = Manifest.load(home / "pile.toml")
    assert sources.all(m) == [sources.Source("pack", "local", None, None, "unknown", None)]
    records = snapshots.for_source(m, "pack")
    assert [(r.skill, r.path, r.id) for r in records] == [
        ("alpha", "alpha", snapshot_id(alpha)),
        ("beta", "beta", snapshot_id(beta)),
    ]
    assert (
        Store(home).get(records[0].id).joinpath("SKILL.md").read_bytes()
        == (alpha / "SKILL.md").read_bytes()
    )
    assert result.out.splitlines() == [
        f"Added 'pack' from {pack}:",
        f"  alpha  {snapshot_id(alpha)}",
        f"  beta  {snapshot_id(beta)}",
    ]


def test_add_one_skill_folder_and_name_the_source(run: RunCli, home: Path, tmp_path: Path) -> None:
    alpha = make_skill(tmp_path, "alpha")

    result = run("add", "--path", str(alpha), "--name", "mine")

    assert result.code == OK
    [record] = snapshots.for_skill(Manifest.load(home / "pile.toml"), "alpha")
    assert (record.source, record.path) == ("mine", ".")


def test_the_same_skill_from_two_sources_shares_one_snapshot(
    run: RunCli, home: Path, tmp_path: Path
) -> None:  # AC-8
    make_skill(tmp_path / "one", "alpha")
    make_skill(tmp_path / "two", "alpha")

    assert run("add", "--path", str(tmp_path / "one")).code == OK
    assert run("add", "--path", str(tmp_path / "two")).code == OK

    records = snapshots.for_skill(Manifest.load(home / "pile.toml"), "alpha")
    assert [r.source for r in records] == ["one", "two"]
    assert records[0].id == records[1].id
    assert len(list((home / "snapshots").iterdir())) == 1


@pytest.mark.parametrize(
    ("make_unsafe", "refusal"),
    [
        (
            lambda skill, outside: (skill / "leak").symlink_to(outside),
            "Refused: leak in skill 'beta' points outside the skill folder. Nothing was added.\n",
        ),
        (
            lambda skill, outside: (skill / "notes").symlink_to(outside.parent),
            "Refused: notes in skill 'beta' points outside the skill folder. Nothing was added.\n",
        ),
        (
            lambda skill, outside: (skill / "up").symlink_to(".."),
            "Refused: up in skill 'beta' points outside the skill folder. Nothing was added.\n",
        ),
        (
            lambda skill, outside: (
                shutil.rmtree(skill),
                skill.symlink_to(make_skill(outside.parent / "elsewhere", "beta")),
            ),
            "Refused: skill 'beta' is a link to a folder. Nothing was added.\n",
        ),
    ],
    ids=["link-to-outside-file", "link-to-outside-folder", "dot-dot-link", "skill-is-a-link"],
)
def test_unsafe_paths_are_refused_and_nothing_changes(
    run: RunCli, home: Path, tmp_path: Path, make_unsafe, refusal: str
) -> None:  # AC-11
    pack = tmp_path / "pack"
    make_skill(pack, "alpha")
    bad = make_skill(pack, "beta")
    outside = tmp_path / "secret.txt"
    outside.write_text("private")
    make_unsafe(bad, outside)
    assert run("add", "--path", str(make_skill(tmp_path / "earlier", "gamma"))).code == OK
    before = ((home / "pile.toml").read_bytes(), snapshot_files(home))

    result = run("add", "--path", str(pack))

    assert result.code == REFUSED
    assert result.err == refusal
    assert ((home / "pile.toml").read_bytes(), snapshot_files(home)) == before


def test_a_damaged_snapshot_is_reported_and_not_used(
    run: RunCli, home: Path, tmp_path: Path
) -> None:  # AC-12
    alpha = make_skill(tmp_path / "one", "alpha")
    assert run("add", "--path", str(tmp_path / "one")).code == OK
    sid = snapshot_id(alpha)
    stored = home / "snapshots" / sid.removeprefix("sha256:")
    (stored / "SKILL.md").write_text("edited by hand")
    make_skill(tmp_path / "two", "alpha")
    before = (home / "pile.toml").read_bytes()

    result = run("add", "--path", str(tmp_path / "two"))

    assert result.code == REFUSED
    assert result.err == (
        f"Snapshot {sid} of skill 'alpha' is damaged: its files no longer match what was stored. "
        f"It will not be used. To store a fresh copy, remove {stored} "
        "and bring the skill in again.\n"
    )
    assert (home / "pile.toml").read_bytes() == before


@pytest.mark.parametrize(
    ("setup", "message"),
    [
        (lambda t: t / "nowhere", "No folder at {}."),
        (lambda t: (t / "empty").mkdir() or t / "empty", "No skills in {}:"),
    ],
    ids=["missing-folder", "no-skills"],
)
def test_nothing_to_add_is_refused(run: RunCli, tmp_path: Path, setup, message: str) -> None:
    folder = setup(tmp_path)

    result = run("add", "--path", str(folder))

    assert result.code == REFUSED
    assert result.err.startswith(message.format(folder))


def test_a_second_source_with_the_same_name_is_refused(
    run: RunCli, home: Path, tmp_path: Path
) -> None:
    make_skill(tmp_path / "a" / "pack", "alpha")
    make_skill(tmp_path / "b" / "pack", "beta")
    assert run("add", "--path", str(tmp_path / "a" / "pack")).code == OK
    before = (home / "pile.toml").read_bytes()

    result = run("add", "--path", str(tmp_path / "b" / "pack"))

    assert result.code == REFUSED
    assert result.err == "A source named 'pack' is already recorded. Choose another name.\n"
    assert (home / "pile.toml").read_bytes() == before


def test_the_manifest_keeps_everything_it_does_not_own(tmp_path: Path) -> None:
    path = tmp_path / "pile.toml"
    original = '# compost pile\n[turn]\nrepos = ["a/b"]  # keep\n\n[[skill]]\nname = "x"\n'
    path.write_text(original)

    m = Manifest.load(path)
    sources.add(m, sources.Source("s", "github", "o/r", "v1", "MIT", "(c) O"))
    snapshots.record(m, snapshots.SnapshotRecord(snapshot_id(tmp_path), "s", "x", "x", "v1"))
    m.save()

    text = path.read_text()
    assert text.startswith(original)
    reread = Manifest.load(path)
    assert sources.get(reread, "s") == sources.Source("s", "github", "o/r", "v1", "MIT", "(c) O")
    assert snapshots.for_source(reread, "s")[0].version == "v1"
    assert tomlkit.parse(text)["turn"]["repos"] == ["a/b"]


def test_manifest_tables_can_be_replaced_and_emptied(tmp_path: Path) -> None:
    m = Manifest.load(tmp_path / "pile.toml")
    m.replace("thing", [{"a": 1}, {"a": 2}])
    m.replace("thing", [{"a": 3}])
    assert m.items("thing") == [{"a": 3}]
    m.replace("thing", [])
    m.replace("other", [])
    assert m.items("thing") == []
    m.save()
    assert Manifest.load(tmp_path / "pile.toml").items("thing") == []


GOOD_ID = "sha256:" + "0" * 64


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("not = [valid", "is not valid TOML"),
        ('compostskills = "a string"', "'compostskills' that is not a table"),
        ('[compostskills]\nsource = "a string"', "'compostskills.source' that is not a list"),
        ('[[compostskills.source]]\nkind = "local"', "'compostskills.source' entry with no 'name'"),
        ('[[compostskills.source]]\nname = "s"\nkind = "ftp"', "source of unknown kind 'ftp'"),
        (
            '[[compostskills.snapshot]]\nsource = "s"\nskill = "x"\npath = "x"',
            "'compostskills.snapshot' entry with no 'id'",
        ),
        (
            '[[compostskills.snapshot]]\nid = "sha256:../x"\nsource = "s"\nskill = "x"\npath = "x"',
            "snapshot record with a bad id 'sha256:../x'",
        ),
    ],
    ids=[
        "not-toml",
        "root-not-a-table",
        "table-not-a-list",
        "source-without-name",
        "source-of-unknown-kind",
        "snapshot-without-id",
        "snapshot-with-bad-id",
    ],
)
def test_a_broken_manifest_is_refused(tmp_path: Path, text: str, message: str) -> None:
    path = tmp_path / "pile.toml"
    path.write_text(text)

    with pytest.raises(Refusal, match=message):
        m = Manifest.load(path)
        sources.all(m)
        snapshots.for_skill(m, "x")


@pytest.mark.parametrize(
    ("make", "message"),
    [
        pytest.param(lambda p: p.mkdir(), "could not be read (Is a directory)", id="a-folder"),
        pytest.param(
            lambda p: p.write_bytes('name = "caf\u00e9"'.encode("latin-1")),
            "is not UTF-8 text",
            id="not-utf8",
        ),
    ],
)
def test_a_manifest_that_cannot_be_read_is_refused(
    tmp_path: Path, make: Callable[[Path], object], message: str
) -> None:
    path = tmp_path / "pile.toml"
    make(path)

    with pytest.raises(Refusal) as raised:
        Manifest.load(path)
    assert raised.value.message == f"The manifest {path} {message}."


def test_a_broken_manifest_stops_add_cleanly(run: RunCli, home: Path, tmp_path: Path) -> None:
    home.mkdir()
    (home / "pile.toml").write_text('[[compostskills.source]]\nkind = "local"\n')

    result = run("add", "--path", str(make_skill(tmp_path, "alpha")))

    assert result.code == REFUSED
    assert result.err.endswith("has a 'compostskills.source' entry with no 'name'.\n")
    assert not (home / "snapshots").exists()


def test_a_refused_skill_takes_back_what_this_run_stored(
    run: RunCli, home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept = make_skill(tmp_path / "earlier", "kept")
    assert run("add", "--path", str(kept.parent)).code == OK
    pack = tmp_path / "pack"
    shutil.copytree(kept, pack / "kept")
    make_skill(pack, "new")
    bad = make_skill(pack, "zeta")
    (bad / "leak").symlink_to(tmp_path / "secret")
    (tmp_path / "secret").write_text("private")
    # The links appear after the up-front check, as if the folder changed while add ran.
    monkeypatch.setattr(add_command, "check_tree", lambda folder: None)
    before = ((home / "pile.toml").read_bytes(), snapshot_files(home))

    result = run("add", "--path", str(pack))

    assert result.code == REFUSED
    assert result.err == (
        "Refused: leak in skill 'zeta' points outside the skill folder. Nothing was added.\n"
    )
    assert ((home / "pile.toml").read_bytes(), snapshot_files(home)) == before


def test_saving_keeps_the_manifests_mode_and_link(tmp_path: Path) -> None:
    real = tmp_path / "dotfiles" / "pile.toml"
    real.parent.mkdir()
    real.write_text("# mine\n")
    real.chmod(0o600)
    link = tmp_path / "home" / "pile.toml"
    link.parent.mkdir()
    link.symlink_to(real)

    m = Manifest.load(link)
    sources.add(m, sources.Source("s", "local", None, None, "unknown", None))
    m.save()

    assert link.is_symlink()
    assert stat.S_IMODE(real.stat().st_mode) == 0o600
    assert sources.get(Manifest.load(link), "s").kind == "local"


def test_a_new_manifest_is_readable_by_others_like_any_config(tmp_path: Path) -> None:
    m = Manifest.load(tmp_path / "pile.toml")
    m.save()
    assert stat.S_IMODE((tmp_path / "pile.toml").stat().st_mode) == 0o644


def test_a_failed_save_leaves_the_old_manifest_and_no_scraps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "pile.toml"
    path.write_text("# old\n")
    m = Manifest.load(path)
    sources.add(m, sources.Source("new", "local", None, None, "unknown", None))
    monkeypatch.setattr(os, "replace", lambda source, target: 1 / 0)

    with pytest.raises(ZeroDivisionError):
        m.save()
    assert path.read_text() == "# old\n"
    assert os.listdir(tmp_path) == ["pile.toml"]


def test_an_unknown_source_is_refused(tmp_path: Path) -> None:
    m = Manifest.load(tmp_path / "pile.toml")
    sources.add(m, sources.Source("real", "local", None, None, "unknown", None))
    with pytest.raises(Refusal, match="No source named 'ghost'."):
        sources.get(m, "ghost")


def test_the_default_manifest_lives_in_the_home(tmp_path: Path) -> None:
    ctx = Context.from_env({"HOME": str(tmp_path)}, io.StringIO(), io.StringIO())
    assert manifest.default_path(ctx) == tmp_path / ".compostskills" / "pile.toml"
    assert manifest.open(ctx).path == manifest.default_path(ctx)
