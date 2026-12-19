"""`status --paths`: compost's own sources, the files changed upstream since each pin, by target.

These run offline against local repos. `test_pile_parity.py` runs the same view against
compost's real upstreams and checks it against `pile.py` itself.
"""

import os
from pathlib import Path

import pytest

from compostskills import paths
from compostskills.upstream import UpstreamUnreachable, github
from tests.conftest import FILE_UPSTREAMS, RunCli
from tests.fixtures.compost_reference import load_pile_py
from tests.fixtures.repos import MIT, commit, git, make_repo

FEEDS = {
    "skills/a": ["build"],
    "skills/b/": ["spec", "build"],
    "README.md": ["canon"],
    "skills/c/SKILL.md": ["spec"],
}


@pytest.mark.parametrize(
    "changed",
    [
        pytest.param(["skills/a/SKILL.md"], id="file-inside-a-folder"),
        pytest.param(["skills/a"], id="the-folder-path-itself"),
        pytest.param(["skills/ab/SKILL.md"], id="a-sibling-sharing-the-prefix-feeds-nothing"),
        pytest.param(["skills/b/x/y.md"], id="trailing-slash-key-two-targets"),
        pytest.param(["README.md", "README.md.bak"], id="exact-file-and-a-longer-name"),
        pytest.param(["skills/c/SKILL.md", "skills/c/other.md"], id="file-key-only-that-file"),
        pytest.param(["skills/a/1", "skills/b/2", "z"], id="mixed-order-kept"),
        pytest.param([], id="nothing-changed"),
    ],
)
def test_paths_map_to_targets_exactly_as_pile_py_maps_them(changed: list[str]) -> None:  # AC-13
    pile = load_pile_py()

    assert paths.map_changes(changed, FEEDS) == pile.map_changes(changed, FEEDS)


@pytest.fixture
def repo(upstreams: Path) -> Path:
    return make_repo(
        upstreams,
        "acme/skills",
        {"LICENSE": MIT, "skills/x/SKILL.md": "x\n", "skills/y/SKILL.md": "y\n", "old.md": "o\n"},
    )


def pile_toml(where: Path, *entries: dict[str, object]) -> Path:
    """A compost-style `pile.toml` with `entries` as its `[[source]]` tables."""
    lines: list[str] = []
    for entry in entries:
        lines.append("[[source]]")
        for key, value in entry.items():
            if key == "feeds":
                continue
            lines.append(f'{key} = "{value}"')
        feeds = entry.get("feeds")
        if isinstance(feeds, dict):
            lines.append("[source.feeds]")
            lines.extend(
                f'"{prefix}" = {targets!r}'.replace("'", '"') for prefix, targets in feeds.items()
            )
        elif feeds is not None:
            lines.append(f"feeds = {feeds!r}".replace("'", '"'))
        lines.append("")
    path = where / "pile.toml"
    path.write_text("\n".join(lines))
    return path


def source(
    name: str, repo: str, pin: str, role: str = "input", **more: object
) -> dict[str, object]:
    return {
        "name": name,
        "repo": repo,
        "role": role,
        "license": "MIT",
        "pin": pin,
        "copyright": "Copyright (c) 2026 Skill Makers",
    } | more


def test_changed_paths_by_target_and_the_rest_feed_nothing(
    run: RunCli, repo: Path, tmp_path: Path
) -> None:  # AC-13
    v1 = git(repo, "rev-parse", "HEAD")
    v2 = commit(
        repo,
        {"skills/x/SKILL.md": "x2\n", "skills/y/SKILL.md": "y2\n", "notes.md": "n\n"},
    )
    feeds = {"skills/x": ["build"], "skills/": ["spec"]}
    pile = pile_toml(tmp_path, source("acme", "acme/skills", v1, feeds=feeds))

    result = run("--manifest", str(pile), "status", "--paths")

    assert result.code == 0, result.err
    assert result.out == (
        f"acme (acme/skills): version {v1[:12]} to {v2[:12]}\n"
        "  Feeds build:\n"
        "    skills/x/SKILL.md\n"
        "  Feeds spec:\n"
        "    skills/x/SKILL.md\n"
        "    skills/y/SKILL.md\n"
        "  Feeds nothing in compost:\n"
        "    notes.md\n"
    )


def test_when_every_change_feeds_something_targets_show_in_order_and_no_unmapped_list(
    run: RunCli, repo: Path, tmp_path: Path
) -> None:  # AC-13
    v1 = git(repo, "rev-parse", "HEAD")
    v2 = commit(repo, {"skills/x/SKILL.md": "x3\n", "skills/y/SKILL.md": "y3\n"})
    feeds = {"skills/x": ["verify"], "skills/y": ["spec"]}
    pile = pile_toml(tmp_path, source("acme", "acme/skills", v1, feeds=feeds))

    result = run("--manifest", str(pile), "status", "--paths")

    assert result.out == (
        f"acme (acme/skills): version {v1[:12]} to {v2[:12]}\n"
        "  Feeds spec:\n"
        "    skills/y/SKILL.md\n"
        "  Feeds verify:\n"
        "    skills/x/SKILL.md\n"
    )


def test_a_rename_shows_as_the_old_path_and_the_new_one(
    run: RunCli, repo: Path, tmp_path: Path
) -> None:  # AC-13
    v1 = git(repo, "rev-parse", "HEAD")
    commit(repo, {"old.md": None, "new.md": "o\n"})
    pile = pile_toml(tmp_path, source("acme", "acme/skills", v1))

    result = run("--manifest", str(pile), "status", "--paths")

    assert result.out.splitlines()[1:] == [
        "  Feeds nothing in compost:",
        "    new.md",
        "    old.md",
    ]


def test_only_input_sources_are_checked_and_an_up_to_date_one_says_so(
    run: RunCli, repo: Path, tmp_path: Path
) -> None:
    v1 = git(repo, "rev-parse", "HEAD")
    commit(repo, {"notes.md": "n\n"})
    head = git(repo, "rev-parse", "HEAD")
    pile = pile_toml(
        tmp_path,
        source("frozen-one", "acme/skills", v1, role="frozen"),
        source("ref-one", "acme/skills", v1, role="reference"),
        source("current", "acme/skills", head),
    )

    result = run("--manifest", str(pile), "status", "--paths")

    assert result.code == 0, result.err
    assert result.out == f"current (acme/skills): up to date at version {head[:12]}\n"


def test_no_input_sources(run: RunCli, repo: Path, tmp_path: Path) -> None:
    v1 = git(repo, "rev-parse", "HEAD")
    pile = pile_toml(tmp_path, source("frozen-one", "acme/skills", v1, role="frozen"))

    result = run("--manifest", str(pile), "status", "--paths")

    assert result.code == 0
    assert result.out == f"No compost input sources in {pile}.\n"


@pytest.mark.parametrize(
    ("repo_name", "pin", "reason"),
    [
        pytest.param("acme/missing", "a" * 40, github.NOT_FOUND, id="no-such-repo"),
        pytest.param("acme/skills", "b" * 40, f"it has no version {'b' * 12}", id="unknown-pin"),
    ],
)
def test_a_source_it_cannot_check_takes_one_line_and_the_rest_still_show(
    run: RunCli, repo: Path, tmp_path: Path, repo_name: str, pin: str, reason: str
) -> None:
    v1 = git(repo, "rev-parse", "HEAD")
    commit(repo, {"notes.md": "n\n"})
    pile = pile_toml(tmp_path, source("broken", repo_name, pin), source("fine", "acme/skills", v1))

    result = run("--manifest", str(pile), "status", "--paths")

    assert result.code == 2
    assert result.err == f"broken: Could not read {repo_name}: {reason}.\n"
    assert result.out.startswith("fine (acme/skills): version")


def test_versions_that_cannot_be_compared_take_one_line(
    run: RunCli, repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    v1 = git(repo, "rev-parse", "HEAD")
    v2 = commit(repo, {"notes.md": "n\n"})
    real = github.GitHubAdapter._git

    def failing(self: github.GitHubAdapter, repo: str, *args: str, **kw: object) -> str:
        if "diff-tree" in args:
            raise github._GitFailed("fatal: bad object")
        return real(self, repo, *args, **kw)  # type: ignore[arg-type]

    monkeypatch.setattr(github.GitHubAdapter, "_git", failing)
    pile = pile_toml(tmp_path, source("acme", "acme/skills", v1))

    result = run("--manifest", str(pile), "status", "--paths")

    assert result.code == 2
    versions = f"versions {v1[:12]} and {v2[:12]}"
    assert result.err == f"acme: Could not read acme/skills: {versions} could not be compared.\n"


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        pytest.param({"name": "acme", "role": "input"}, "(acme) with no 'repo'", id="no-repo"),
        pytest.param(
            {"name": "acme", "role": "input", "repo": "acme/skills"},
            "(acme) with no 'pin'",
            id="no-pin",
        ),
        pytest.param(
            {"role": "input", "repo": "acme/skills"}, "(unnamed) with no 'name'", id="no-name"
        ),
        *(
            pytest.param(
                {"name": "acme", "role": "input", "repo": bad, "pin": "a" * 40},
                "(acme) whose 'repo' is not owner/repo",
                id=f"repo-{label}",
            )
            for bad, label in [
                ("acme", "one-part"),
                ("acme/skills/", "trailing-slash"),
                ("acme/..", "dot-dot"),
                ("https://github.com/acme/skills", "an-address"),
            ]
        ),
        pytest.param(
            {"name": "acme", "role": "inputs", "repo": "acme/skills", "pin": "a" * 40},
            "(acme) whose 'role' is not one of input, frozen, reference",
            id="role-misspelt",
        ),
        pytest.param(
            {"name": "acme", "repo": "acme/skills", "pin": "a" * 40},
            "(acme) whose 'role' is not one of input, frozen, reference",
            id="no-role",
        ),
        pytest.param(
            {"name": "acme", "role": "input", "repo": "acme/skills", "pin": "abc1234"},
            "(acme) whose 'pin' is not a full version",
            id="short-pin",
        ),
        pytest.param(
            {"name": "acme", "role": "input", "repo": "acme/skills", "pin": "A" * 40},
            "(acme) whose 'pin' is not a full version",
            id="uppercase-pin",
        ),
        pytest.param(
            {"name": "acme", "role": "input", "repo": "acme/skills", "pin": "a" * 40, "feeds": "x"},
            "(acme) whose 'feeds' is not a table of lists of targets",
            id="feeds-not-a-table",
        ),
        pytest.param(
            {"name": "acme", "role": "input", "repo": "acme/skills", "pin": "a" * 40,
             "feeds": {"skills": "build"}},
            "(acme) whose 'feeds' is not a table of lists of targets",
            id="targets-not-a-list",
        ),
        pytest.param(
            {"name": "acme", "role": "input", "repo": "acme/skills", "pin": "a" * 40,
             "feeds": {"skills": [1]}},
            "(acme) whose 'feeds' is not a table of lists of targets",
            id="target-not-text",
        ),
    ],
)  # fmt: skip
def test_a_compost_source_missing_what_it_needs_is_refused(
    run: RunCli, tmp_path: Path, entry: dict[str, object], message: str
) -> None:
    pile = pile_toml(tmp_path, entry)

    result = run("--manifest", str(pile), "status", "--paths")

    assert result.code == 1
    assert result.err == f"The manifest {pile} has a compost source {message}.\n"


def test_one_unreadable_source_refuses_the_manifest_before_anything_shows(
    run: RunCli, repo: Path, tmp_path: Path
) -> None:
    v1 = git(repo, "rev-parse", "HEAD")
    commit(repo, {"notes.md": "n\n"})
    pile = pile_toml(
        tmp_path, source("fine", "acme/skills", v1), source("broken", "acme", "a" * 40)
    )

    result = run("--manifest", str(pile), "status", "--paths")

    assert result.code == 1
    assert result.out == ""
    assert result.err == (
        f"The manifest {pile} has a compost source (broken) whose 'repo' is not owner/repo.\n"
    )


def test_a_manifest_that_is_not_there_is_refused(run: RunCli, tmp_path: Path) -> None:
    missing = tmp_path / "pile.tmol"

    result = run("--manifest", str(missing), "status", "--paths")

    assert result.code == 1
    assert result.err == f"The manifest {missing} does not exist.\n"


@pytest.mark.parametrize("version", ["abc1234", "--output=x", "A" * 40])
def test_changed_paths_takes_only_full_versions(
    repo: Path, upstreams: Path, tmp_path: Path, version: str
) -> None:
    v1 = git(repo, "rev-parse", "HEAD")
    adapter = github.GitHubAdapter(
        tmp_path / "cache",
        f"file://{upstreams}/",
        env={"PATH": os.environ["PATH"]} | FILE_UPSTREAMS,
    )

    with pytest.raises(UpstreamUnreachable, match="is not a full version"):
        adapter.changed_paths("acme/skills", v1, version)
