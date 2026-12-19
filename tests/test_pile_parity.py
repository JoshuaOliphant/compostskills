"""AC-13, the spec's independent check: `--manifest <compost's pile.toml> status --paths`
(with `--references`, OLI-480 AC-3) reports the same changes as compost's own `pile.py status`,
on compost's real upstreams.

Each input source's upstream is mirrored locally from GitHub at two fixed versions, recorded in
`tests/fixtures/compost/versions.toml`: the past one is written over the source's pin, and the
later one is what the mirror shows as newest. compostskills reads the mirrors through
`COMPOSTSKILLS_GITHUB_BASE`; `pile.py`, run unedited, reaches them through a git address
rewrite, with this computer's own git settings kept out. Building the mirrors needs the network,
so that test is marked `integration`; the check that the fixed versions cover every input source
runs offline with the rest.
"""

import io
import os
import subprocess
import tomllib
from pathlib import Path

import pytest
import tomlkit

from compostskills import paths
from compostskills.cli import main
from compostskills.manifest import Manifest
from tests.conftest import RunCli
from tests.fixtures.compost_reference import COMPOST_FIXTURE_DIR, load_pile_py

VERSIONS = tomllib.loads((COMPOST_FIXTURE_DIR / "versions.toml").read_text())


def _git(*args: str) -> str:
    env = os.environ | {"GIT_TERMINAL_PROMPT": "0"}
    result = subprocess.run(["git", *args], capture_output=True, text=True, check=True, env=env)
    return result.stdout.strip()


def input_sources() -> list[dict[str, str]]:
    return [s for s in tracked_sources() if s["role"] == "input"]


def tracked_sources() -> list[dict[str, str]]:
    """The sources `status --paths --references` reads: inputs and references."""
    sources = tomllib.loads((COMPOST_FIXTURE_DIR / "pile.toml").read_text())["source"]
    return [s for s in sources if s["role"] in ("input", "reference")]


@pytest.fixture(scope="session")
def mirrors(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Each tracked source's GitHub repo, holding only its past and later versions' history."""
    root = tmp_path_factory.mktemp("mirrors")
    for source in tracked_sources():
        fixed = VERSIONS[source["name"]]
        mirror = root / f"{source['repo']}.git"
        url = f"https://github.com/{source['repo']}.git"
        # Whole copies: a blobless mirror can't hand on the files that a blobless clone
        # of it still asks for.
        _git("clone", "--quiet", "--bare", "--no-tags", url, str(mirror))
        _git("-C", str(mirror), "fetch", "--quiet", "origin", fixed["past"], fixed["later"])
        for ref in _git("-C", str(mirror), "for-each-ref", "--format=%(refname)").splitlines():
            _git("-C", str(mirror), "update-ref", "-d", ref)
        _git("-C", str(mirror), "update-ref", "refs/heads/main", fixed["later"])
        _git("-C", str(mirror), "update-ref", "refs/heads/past", fixed["past"])
        _git("-C", str(mirror), "symbolic-ref", "HEAD", "refs/heads/main")
        _git("-C", str(mirror), "config", "uploadpack.allowFilter", "true")
    return root


@pytest.fixture
def pinned_pile(compost_pile_toml: Path) -> Path:
    """compost's pile.toml, as committed, with each tracked source's pin set to its past version."""
    doc = tomlkit.parse(compost_pile_toml.read_text())
    for entry in doc["source"]:  # type: ignore[union-attr]
        if entry["role"] in ("input", "reference"):
            entry["pin"] = VERSIONS[entry["name"]]["past"]
    compost_pile_toml.write_text(tomlkit.dumps(doc))
    return compost_pile_toml


def parse_paths_report(text: str) -> dict[str, tuple[str, dict[str, list[str]], list[str]]]:
    """`status --paths` output, read back: each source's newest version, targets and the rest."""
    found: dict[str, tuple[str, dict[str, list[str]], list[str]]] = {}
    paths: list[str] = []
    name = ""
    for line in text.splitlines():
        if not line.startswith(" "):
            name, _, rest = line.partition(" (")
            new = rest.rsplit(" ", 1)[-1]
            found[name] = (new, {}, [])
        elif not line.startswith("    "):
            heading = line.strip()
            _, by_target, unmapped = found[name]
            if heading == "Feeds nothing in compost:":
                paths = unmapped
            else:
                paths = by_target.setdefault(heading.removeprefix("Feeds ").removesuffix(":"), [])
        else:
            paths.append(line.strip())
    return found


def test_the_fixed_versions_cover_every_input_and_reference_source() -> None:
    assert sorted(VERSIONS) == sorted(s["name"] for s in tracked_sources())


def test_composts_own_pile_toml_passes_every_check_offline(compost_pile_toml: Path) -> None:
    found = paths.sources(Manifest.load(compost_pile_toml), (paths.ROLE,))

    assert [s.name for s in found] == [s["name"] for s in input_sources()]


@pytest.mark.integration
def test_same_changes_as_pile_py_on_composts_real_pile_toml(
    run: RunCli,
    mirrors: Path,
    pinned_pile: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # AC-13, and OLI-480 AC-3 for references
    pile = load_pile_py()
    monkeypatch.setattr(pile, "CLONES", tmp_path / "pile-clones")
    # Both sides read only the local mirrors, so neither needs this computer's own git settings.
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", f"url.file://{mirrors}/.insteadOf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "https://github.com/")
    expected = {
        d.source.name: (d.head[:12], d.by_target, d.unmapped)
        for d in pile.drift(pile.load(pinned_pile).sources, ("input", "reference"))
    }

    result = run(
        "--manifest",
        str(pinned_pile),
        "status",
        "--paths",
        "--references",
        env={"COMPOSTSKILLS_GITHUB_BASE": f"file://{mirrors}"},
    )

    assert result.code == 0, result.err
    assert parse_paths_report(result.out) == expected
    assert {name: new for name, (new, _, _) in expected.items()} == {
        name: fixed["later"][:12] for name, fixed in VERSIONS.items()
    }
    assert all(by_target or unmapped for _, by_target, unmapped in expected.values())


@pytest.mark.integration
def test_a_copy_linked_at_a_past_version_gets_the_card_upstream_announced(
    mirrors: Path, tmp_path: Path
) -> None:  # OLI-511 AC-5, its independent check
    """mattpocock/skills' own change note says its tdd skill gained "Mock drift" between the two
    fixed versions. A copy of the skill from the past one, linked with `--at`, must get that
    card. The output is upstream's own text, so it is read here without the plain-words check.
    """
    past = VERSIONS["mattpocock"]["past"]
    mirror = mirrors / "mattpocock" / "skills.git"
    copy = tmp_path / "tdd"
    copy.mkdir()
    for name in _git(
        "-C", str(mirror), "ls-tree", "--name-only", f"{past}:skills/engineering/tdd"
    ).splitlines():
        if name.endswith(".md"):
            text = _git("-C", str(mirror), "show", f"{past}:skills/engineering/tdd/{name}")
            (copy / name).write_text(text + "\n")
    env = {
        "HOME": str(tmp_path / "user"),
        "PATH": os.environ["PATH"],
        "COMPOSTSKILLS_HOME": str(tmp_path / "cs-home"),
        "COMPOSTSKILLS_GITHUB_BASE": f"file://{mirrors}",
        "GIT_ALLOW_PROTOCOL": "file",
    }

    def cli(*argv: str) -> str:
        out, err = io.StringIO(), io.StringIO()
        assert main(list(argv), env=env, stdout=out, stderr=err) == 0, err.getvalue()
        return out.getvalue()

    cli(
        "add", "--path", str(copy), "--from", "mattpocock/skills/skills/engineering/tdd",
        "--at", past[:12],
    )  # fmt: skip
    status = cli("status").splitlines()

    card = status.index("  tdd, Test-Driven Development > Anti-patterns: changed upstream")
    assert status[card + 1] == "    You have not edited this section in your remix."
    added = [line for line in status[card:] if line.startswith("    +- **Mock drift**")]
    assert len(added) == 1
