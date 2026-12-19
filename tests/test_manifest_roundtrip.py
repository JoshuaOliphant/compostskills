"""compost's own pile.toml, loaded and saved by compostskills, stays compost's (AC-14)."""

import io
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from compostskills import manifest, snapshots, sources
from compostskills.context import Context
from compostskills.errors import OK, REFUSED, Refusal
from compostskills.manifest import Manifest
from tests.conftest import RunCli, make_skill
from tests.fixtures.compost_reference import COMPOST_FIXTURE_DIR, COMPOST_FIXTURE_VERSION


def pile_py_loads(pile_py: Path, pile_toml: Path) -> list[str]:
    """Run compost's own `pile.load` on `pile_toml` in a fresh interpreter; its source names."""
    script = (
        "import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); import pile; "
        "print('\\n'.join(s.name for s in pile.load(Path(sys.argv[2])).sources))"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-c", script, str(pile_py.parent), str(pile_toml)],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.split()


def test_the_fixtures_are_composts_own_files_at_one_version() -> None:
    assert len(COMPOST_FIXTURE_VERSION) == 40
    assert set(COMPOST_FIXTURE_VERSION) <= set("0123456789abcdef")
    assert {p.name for p in COMPOST_FIXTURE_DIR.iterdir()} >= {
        "pile.toml",
        "pile.py",
        "claude_config.py",
        "VERSION",
        "LICENSE",
    }


def test_composts_pile_survives_a_round_trip(
    run_cli: RunCli, tmp_path: Path, compost_pile_toml: Path, compost_pile_py: Path
) -> None:  # AC-14
    original = compost_pile_toml.read_text()
    before = tomllib.loads(original)
    skill = make_skill(tmp_path / "pack", "alpha")

    result = run_cli(
        "--manifest",
        str(compost_pile_toml),
        "add",
        "--path",
        str(skill),
        env={"COMPOSTSKILLS_HOME": str(tmp_path / "cs-home")},
    )

    assert result.code == OK, result.err
    saved = compost_pile_toml.read_text()
    # every table, key and comment compost wrote is still there, byte for byte, in place
    assert saved.startswith(original)
    # and everything new sits in compostskills' own top-level table
    added = tomllib.loads(saved[len(original) :])
    assert set(added) == {"compostskills"}
    after = tomllib.loads(saved)
    assert {k: v for k, v in after.items() if k != "compostskills"} == before
    m = Manifest.load(compost_pile_toml)
    assert [s.name for s in sources.all(m)] == ["alpha"]
    assert [r.skill for r in snapshots.for_source(m, "alpha")] == ["alpha"]
    # and compost's own pile.py still loads it, with its sources as before
    assert pile_py_loads(compost_pile_py, compost_pile_toml) == [
        s["name"] for s in before["source"]
    ]


def test_a_second_save_keeps_compost_untouched_too(
    run_cli: RunCli, tmp_path: Path, compost_pile_toml: Path, compost_pile_py: Path
) -> None:  # AC-14
    original = compost_pile_toml.read_text()
    env = {"COMPOSTSKILLS_HOME": str(tmp_path / "cs-home")}
    for name in ("alpha", "beta"):
        skill = make_skill(tmp_path / name, name)
        result = run_cli("--manifest", str(compost_pile_toml), "add", "--path", str(skill), env=env)
        assert result.code == OK, result.err

    assert compost_pile_toml.read_text().startswith(original)
    assert [s.name for s in sources.all(Manifest.load(compost_pile_toml))] == ["alpha", "beta"]
    assert len(pile_py_loads(compost_pile_py, compost_pile_toml)) == len(
        tomllib.loads(original)["source"]
    )


def test_compost_sources_are_read_as_compost_wrote_them(compost_pile_toml: Path) -> None:
    expected = tomllib.loads(compost_pile_toml.read_text())["source"]

    found = Manifest.load(compost_pile_toml).compost_sources()

    assert found == expected
    assert Manifest.load(compost_pile_toml.parent / "missing.toml").compost_sources() == []


def test_compost_sources_that_are_not_a_list_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "pile.toml"
    path.write_text('source = "one"\n')
    with pytest.raises(Refusal, match="has 'source' that is not a list"):
        Manifest.load(path).compost_sources()


OLD_SOURCE = '[[compostskills.source]]\nname = "old"\nkind = "local"\n'


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        pytest.param("a = 1", "a = 1\n\n", id="no-final-newline"),
        pytest.param(
            "# note\na = 1\n\n# last words\n",
            "# note\na = 1\n\n# last words\n\n",
            id="comments-at-the-end",
        ),
        pytest.param(
            f"[x]\nb = 2\n\n{OLD_SOURCE}\n# about y\n[y]\nc = 3\n",
            "[x]\nb = 2\n\n\n# about y\n[y]\nc = 3\n\n",
            id="comment-above-a-later-compost-table",
        ),
        pytest.param(
            f"{OLD_SOURCE}# trailing note\n",
            "# trailing note\n\n",
            id="comment-after-ours-at-the-end",
        ),
        pytest.param(
            '[[compostskills.source]]\n# ours\nname = "old"\nkind = "local"\n[y]\nc = 3\n',
            "[y]\nc = 3\n\n",
            id="comment-inside-ours",
        ),
        pytest.param("# note\r\na = 1\r\n", "# note\r\na = 1\r\n\r\n", id="crlf"),
    ],
)
def test_saving_keeps_every_line_outside_compostskills(
    tmp_path: Path, text: str, kept: str
) -> None:
    path = tmp_path / "pile.toml"
    path.write_bytes(text.encode())
    m = Manifest.load(path)

    sources.add(m, sources.Source("new", "local", None, None, "unknown", None))
    m.save()

    saved = path.read_bytes().decode()
    assert saved.startswith(kept)
    assert saved[len(kept) :].startswith("[[compostskills.source]]")
    assert "new" in [s.name for s in sources.all(Manifest.load(path))]
    if "\r\n" in text:
        assert "\n" not in saved.replace("\r\n", "")


def test_saving_again_changes_nothing(compost_pile_toml: Path) -> None:
    m = Manifest.load(compost_pile_toml)
    sources.add(m, sources.Source("new", "local", None, None, "unknown", None))
    m.save()
    first = compost_pile_toml.read_bytes()

    Manifest.load(compost_pile_toml).save()
    m.save()

    assert compost_pile_toml.read_bytes() == first


def test_a_manifest_with_nothing_of_ours_is_written_back_unchanged(
    compost_pile_toml: Path,
) -> None:
    original = compost_pile_toml.read_bytes()
    Manifest.load(compost_pile_toml).save()
    assert compost_pile_toml.read_bytes() == original


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(
            'notes = """\n[[compostskills.source]]\nname = "x"\n"""\n',
            id="lookalike-header-in-a-string-breaks-the-file",
        ),
        pytest.param(
            "notes = '''\n[[compostskills.x]]\n# '''\n",
            id="lookalike-header-in-a-string-changes-compost",
        ),
        pytest.param(
            '[["compostskills".source]]\nname = "old"\nkind = "local"\n',
            id="quoted-header-would-repeat-ours",
        ),
    ],
)
def test_a_save_that_would_change_composts_part_is_refused(tmp_path: Path, text: str) -> None:
    path = tmp_path / "pile.toml"
    path.write_text(text)
    m = Manifest.load(path)
    sources.add(m, sources.Source("new", "local", None, None, "unknown", None))

    with pytest.raises(Refusal, match="would change parts of .* that compostskills does not own"):
        m.save()
    assert path.read_text() == text
    assert [p.name for p in tmp_path.iterdir()] == ["pile.toml"]


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        pytest.param("a = 1\n", "a = 1\n", id="plain"),
        pytest.param("[compostskills]\nx = 1\n[y]\nz = 2\n", "[y]\nz = 2\n", id="table"),
        pytest.param("[[ compostskills.source ]]\nx = 1\n", "", id="spaced-header"),
        pytest.param(
            "[compostskills_extra]\nx = 1\n", "[compostskills_extra]\nx = 1\n", id="lookalike"
        ),
        pytest.param("[y.compostskills]\nx = 1\n", "[y.compostskills]\nx = 1\n", id="nested"),
    ],
)
def test_cutting_out_compostskills_tables(text: str, kept: str) -> None:
    assert manifest._without_ours(text) == kept


def test_compost_sources_written_inline_are_read_too(tmp_path: Path) -> None:
    path = tmp_path / "pile.toml"
    path.write_text('source = [{ name = "a", repo = "o/r" }]\n')
    assert Manifest.load(path).compost_sources() == [{"name": "a", "repo": "o/r"}]


def test_compost_sources_that_are_not_tables_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "pile.toml"
    path.write_text("source = [1, 2]\n")
    with pytest.raises(Refusal, match="'source' entries that are not tables"):
        Manifest.load(path).compost_sources()


def test_manifest_option_names_the_file_to_use(tmp_path: Path) -> None:
    path = tmp_path / "elsewhere.toml"
    path.write_text("# mine\n")
    ctx = Context.from_env(
        {"HOME": str(tmp_path)}, io.StringIO(), io.StringIO(), manifest_path=path
    )
    assert ctx.manifest_path == path
    assert manifest.open(ctx).path == path


def test_a_manifest_option_naming_no_file_is_refused(run_cli: RunCli, tmp_path: Path) -> None:
    skill = make_skill(tmp_path, "alpha")
    home = tmp_path / "cs-home"
    missing = tmp_path / "typo.toml"

    result = run_cli(
        "--manifest",
        str(missing),
        "add",
        "--path",
        str(skill),
        env={"COMPOSTSKILLS_HOME": str(home)},
    )

    assert result.code == REFUSED
    assert result.err.strip() == f"The manifest {missing} does not exist."
    assert not missing.exists()
    assert not home.exists()


def test_a_manifest_option_naming_a_folder_is_refused(run_cli: RunCli, tmp_path: Path) -> None:
    skill = make_skill(tmp_path, "alpha")
    folder = tmp_path / "a-folder"
    folder.mkdir()

    result = run_cli(
        "--manifest",
        str(folder),
        "add",
        "--path",
        str(skill),
        env={"COMPOSTSKILLS_HOME": str(tmp_path / "cs-home")},
    )

    assert result.code == REFUSED
    assert result.err.strip() == f"The manifest {folder} is not a file."
    assert list(folder.iterdir()) == []


def test_a_fit_record_keeps_compost_untouched(
    compost_pile_toml: Path, compost_pile_py: Path
) -> None:  # OLI-537: a fit record in compost's own pile.toml
    original = compost_pile_toml.read_text()
    before = tomllib.loads(original)
    m = Manifest.load(compost_pile_toml)
    verdicts = {"upstream": "helps", "remix against upstream": "too close to call"}
    m.append("fit", {"date": "2026-12-19", "remix": "myx", "verdicts": verdicts})
    m.save()
    saved = compost_pile_toml.read_text()
    assert saved.startswith(original)
    assert tomllib.loads(saved)["compostskills"]["fit"][0]["verdicts"] == verdicts
    assert pile_py_loads(compost_pile_py, compost_pile_toml) == [
        s["name"] for s in before["source"]
    ]
