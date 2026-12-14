"""`compostskills add --path`, and the manifest and records it writes."""

from pathlib import Path

import pytest
import tomlkit

from compostskills import manifest, snapshots, sources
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
    ],
    ids=["link-to-outside-file", "link-to-outside-folder"],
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
    shutil_copy = tmp_path / "two" / "alpha"
    make_skill(tmp_path / "two", "alpha")
    before = (home / "pile.toml").read_bytes()

    result = run("add", "--path", str(shutil_copy.parent))

    assert result.code == REFUSED
    assert result.err == (
        f"Snapshot {sid} of skill 'alpha' is damaged: its files no longer match what was stored. "
        "It will not be used.\n"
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


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("not = [valid", "is not valid TOML"),
        ('compostskills = "a string"', "that is not a table"),
        ('[compostskills]\nsource = "a string"', "'compostskills.source' that is not a list"),
    ],
    ids=["not-toml", "root-not-a-table", "table-not-a-list"],
)
def test_a_broken_manifest_is_refused(tmp_path: Path, text: str, message: str) -> None:
    path = tmp_path / "pile.toml"
    path.write_text(text)

    with pytest.raises(Refusal, match=message):
        m = Manifest.load(path)
        sources.all(m)
        sources.add(m, sources.Source("s", "local", None, None, "unknown", None))


def test_an_unknown_source_is_refused(tmp_path: Path) -> None:
    m = Manifest.load(tmp_path / "pile.toml")
    sources.add(m, sources.Source("real", "local", None, None, "unknown", None))
    with pytest.raises(Refusal, match="No source named 'ghost'."):
        sources.get(m, "ghost")


def test_the_default_manifest_lives_in_the_home(run_cli: RunCli, tmp_path: Path) -> None:
    from compostskills.context import Context

    ctx = Context.from_env({"HOME": str(tmp_path)}, None, None)  # type: ignore[arg-type]
    assert manifest.default_path(ctx) == tmp_path / ".compostskills" / "pile.toml"
    assert manifest.open(ctx).path == manifest.default_path(ctx)
