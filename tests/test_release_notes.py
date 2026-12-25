"""Each version's CHANGELOG.md entry is its GitHub release's notes, and a version without a dated
entry can't be released (OLI-630). The scripts run as the release workflow runs them."""

import os
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
NOTES = REPO / "scripts" / "release_notes.py"
GITHUB_RELEASE = REPO / "scripts" / "github-release"

CHANGELOG = """# Changelog

## 0.3.0 - 2026-12-19

A paragraph that is
wrapped, naming `status
--all` in it.

### Fixed

- An item that is
  wrapped too.
- `--at` works
  again.

1. Install it.
2. Run it.

```sh
## 0.2.9 - 2026-12-18
compostskills status
compostskills advance
```

| Command | Does |
| --- | --- |

## 0.2.0

No day.

## 0.1.2 - 2026-13-16

No such month.

## 0.1.1 - 2026-12-16

### Fixed

## 0.1.0 - 2026-12-15

The oldest one.
"""

NOTES_0_3_0 = """A paragraph that is wrapped, naming `status --all` in it.

### Fixed

- An item that is wrapped too.
- `--at` works again.

1. Install it.
2. Run it.

```sh
## 0.2.9 - 2026-12-18
compostskills status
compostskills advance
```

| Command | Does |
| --- | --- |
"""

# Stands in for GitHub's own command line tool. It keeps releases as files, and refuses what the
# real one refuses: showing a release that isn't there, and making one twice.
FAKE_GH = """#!/usr/bin/env bash
set -eu
[ "$1" = release ]
release="$FAKE_GH_RELEASES/$3"
case "$2" in
  view) [ -e "$release" ] || { echo "release not found" >&2; exit 1; } ;;
  create)
    [ ! -e "$release" ] || { echo "a release with the same tag name already exists" >&2; exit 1; }
    [ "$4 $5 $6 $7 $8" = "--verify-tag --title $3 --notes-file -" ]
    cat > "$release" ;;
  *) exit 1 ;;
esac
"""


def run(cwd: Path, *argv: str | Path, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(a) for a in argv],
        cwd=cwd,
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.fixture
def project(tmp_path: Path) -> Path:
    (tmp_path / "CHANGELOG.md").write_text(CHANGELOG)
    (tmp_path / "scripts").symlink_to(REPO / "scripts")
    return tmp_path


def test_every_version_here_has_a_dated_entry() -> None:
    version = tomllib.loads((REPO / "pyproject.toml").read_text())["project"]["version"]
    changelog = (REPO / "CHANGELOG.md").read_text().replace("## Not released yet\n", "")
    listed = re.findall(r"^## (\S+)", changelog, re.MULTILINE)
    results = [run(REPO, NOTES, v) for v in [version, *listed]]
    assert [r.stderr for r in results if r.returncode] == []


@pytest.mark.parametrize(
    ("version", "notes"),
    [
        pytest.param("0.3.0", NOTES_0_3_0, id="lines-joined-and-blocks-kept"),
        pytest.param("0.1.0", "The oldest one.\n", id="last-entry"),
    ],
)
def test_notes_are_that_versions_entry(project: Path, version: str, notes: str) -> None:
    result = run(project, NOTES, version)
    assert (result.returncode, result.stdout) == (0, notes)


@pytest.mark.parametrize(
    ("version", "problem"),
    [
        pytest.param("0.4.0", "0.4.0: no entry", id="missing"),
        pytest.param("0.2.0", "0.2.0: the entry has no day", id="undated"),
        pytest.param("0.1.2", "0.1.2: ", id="impossible-day"),
        pytest.param("0.1.1", "0.1.1: the entry says nothing", id="empty"),
    ],
)
def test_a_version_in_the_project_file_with_no_usable_entry_fails(
    project: Path, version: str, problem: str
) -> None:
    (project / "pyproject.toml").write_text(f'[project]\nname = "demo"\nversion = "{version}"\n')
    result = run(project, NOTES)
    assert (result.returncode, result.stdout) == (1, "")
    assert problem in result.stderr


def test_a_version_gets_its_github_release_once(project: Path) -> None:
    (project / "bin").mkdir()
    (project / "bin" / "gh").write_text(FAKE_GH)
    (project / "bin" / "gh").chmod(0o755)
    releases = project / "releases"
    releases.mkdir()

    def release(version: str) -> subprocess.CompletedProcess[str]:
        path = f"{project / 'bin'}:{os.environ['PATH']}"
        return run(project, GITHUB_RELEASE, version, PATH=path, FAKE_GH_RELEASES=str(releases))

    first = release("0.3.0")
    assert first.returncode == 0, first.stderr
    assert (releases / "v0.3.0").read_text() == NOTES_0_3_0

    again = release("0.3.0")
    assert (again.returncode, again.stdout) == (0, "v0.3.0 already has a GitHub release\n")

    assert release("0.4.0").returncode == 1
    assert [r.name for r in releases.iterdir()] == ["v0.3.0"]
