"""compost's drift work that `pile.py` did and compostskills now does (OLI-480).

`status --paths --references`, `diff`, `advance --to` and `notice`, against local repos standing
in for compost's upstreams. Where `pile.py` did the same job, the result is checked against
`pile.py` itself, imported unedited.
"""

import os
import stat
from pathlib import Path

import pytest

from compostskills import paths
from compostskills.manifest import Manifest
from compostskills.upstream import UpstreamUnreachable, github
from tests.conftest import FILE_UPSTREAMS, RunCli
from tests.fixtures.compost_reference import load_pile_py
from tests.fixtures.repos import MIT, commit, git, make_repo
from tests.test_status_paths import pile_toml, source


@pytest.fixture
def repo(upstreams: Path) -> Path:
    return make_repo(
        upstreams,
        "acme/skills",
        {"LICENSE": MIT, "skills/x/SKILL.md": "one\ntwo\n", "old.md": "o\n"},
    )


def head(repo: Path) -> str:
    return git(repo, "rev-parse", "HEAD")


# ---- AC-1: references join on request.


def test_references_join_on_request_and_feed_nothing(
    run: RunCli, repo: Path, tmp_path: Path
) -> None:  # AC-1
    v1 = head(repo)
    v2 = commit(repo, {"skills/x/SKILL.md": "one\nthree\n"})
    pile = pile_toml(
        tmp_path,
        source("frozen-one", "acme/skills", v1, role="frozen"),
        source("ref-one", "acme/skills", v1, role="reference"),
        source("in-one", "acme/skills", v1, feeds={"skills": ["build"]}),
    )

    with_refs = run("--manifest", str(pile), "status", "--paths", "--references")
    without = run("--manifest", str(pile), "status", "--paths")

    assert with_refs.code == 0, with_refs.err
    assert with_refs.out == (
        f"ref-one (acme/skills, reference): version {v1[:12]} to {v2[:12]}\n"
        "  Feeds nothing in compost:\n"
        "    skills/x/SKILL.md\n"
        f"in-one (acme/skills): version {v1[:12]} to {v2[:12]}\n"
        "  Feeds build:\n"
        "    skills/x/SKILL.md\n"
    )
    assert without.out == (
        f"in-one (acme/skills): version {v1[:12]} to {v2[:12]}\n"
        "  Feeds build:\n"
        "    skills/x/SKILL.md\n"
    )


def test_references_alone_means_the_compost_view(
    run: RunCli, repo: Path, tmp_path: Path
) -> None:  # AC-1
    v1 = head(repo)
    pile = pile_toml(tmp_path, source("ref-one", "acme/skills", v1, role="reference"))

    result = run("--manifest", str(pile), "status", "--references")

    assert result.out == f"ref-one (acme/skills, reference): up to date at version {v1[:12]}\n"


def test_no_input_or_reference_sources(run: RunCli, repo: Path, tmp_path: Path) -> None:
    pile = pile_toml(tmp_path, source("frozen-one", "acme/skills", head(repo), role="frozen"))

    result = run("--manifest", str(pile), "status", "--paths", "--references")

    assert result.out == f"No compost input or reference sources in {pile}.\n"


# ---- AC-4: every compost source is checked, whatever its role.


@pytest.mark.parametrize(
    ("more", "message"),
    [
        pytest.param({"copyright": ""}, "(acme) with no 'copyright', which NOTICE carries for "
                     "frozen sources", id="no-copyright"),
        pytest.param({"license": ""}, "(acme) with no 'license'", id="no-license"),
        pytest.param({"role": "reference", "pin": "abc1234"}, "(acme) whose 'pin' is not a full "
                     "version", id="reference-short-version"),
        pytest.param({"role": "reference", "repo": "acme"}, "(acme) whose 'repo' is not "
                     "owner/repo", id="reference-bad-repo"),
    ],
)  # fmt: skip
def test_a_frozen_or_reference_source_is_checked_too(
    run: RunCli, tmp_path: Path, more: dict[str, object], message: str
) -> None:  # AC-4
    entry = source("acme", "acme/skills", "a" * 40, role="frozen") | more
    pile = pile_toml(tmp_path, entry)

    result = run("--manifest", str(pile), "status", "--paths", "--references")

    assert result.code == 1
    assert result.err == f"The manifest {pile} has a compost source {message}.\n"


def test_a_copyright_that_is_not_text_is_refused(tmp_path: Path) -> None:  # AC-4
    pile = tmp_path / "pile.toml"
    pile.write_text(
        '[[source]]\nname = "acme"\nrepo = "acme/skills"\nrole = "reference"\n'
        f'license = "MIT"\npin = "{"a" * 40}"\ncopyright = 3\n'
    )

    with pytest.raises(paths.Refusal, match="whose 'copyright' is not text"):
        paths.sources(Manifest.load(pile))


def test_a_reference_needs_no_copyright(tmp_path: Path) -> None:  # AC-4
    pile = pile_toml(
        tmp_path, source("ref", "acme/skills", "a" * 40, role="reference", copyright="")
    )

    found = paths.sources(Manifest.load(pile))

    assert [(s.name, s.role, s.copyright) for s in found] == [("ref", "reference", "")]


# ---- AC-2, AC-9..12: advance --to.


@pytest.fixture
def pile_with_comments(repo: Path, tmp_path: Path) -> Path:
    v1 = head(repo)
    pile = tmp_path / "pile.toml"
    pile.write_text(
        "# compost's sources\n\n"
        '[[source]]\nname = "acme"\nrepo = "acme/skills"\nrole = "input"\nlicense = "MIT"\n'
        f'copyright = "Copyright (c) 2026 Skill Makers"\npin = "{v1}"  # ruled Dec 1\n'
        'note = "keep this"\n\n[source.feeds]\n"skills/x" = ["build"]\n'
    )
    return pile


@pytest.mark.parametrize("given_length", [12, 20, 40])
def test_advance_to_moves_one_line_as_pile_py_does(
    run: RunCli,
    repo: Path,
    pile_with_comments: Path,
    tmp_path: Path,
    given_length: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # AC-2, AC-9, AC-10
    v1 = head(repo)
    v2 = commit(repo, {"old.md": "o2\n"})
    commit(repo, {"old.md": "o3\n"})
    by_pile_py = tmp_path / "by-pile-py.toml"
    by_pile_py.write_bytes(pile_with_comments.read_bytes())
    pile = load_pile_py()
    monkeypatch.setattr(pile, "sync_clone", lambda repo_name: repo)
    pile.advance(by_pile_py, "acme", v2)

    result = run(
        "--manifest", str(pile_with_comments), "advance", "acme", "--to", v2[:given_length]
    )

    assert result.code == 0, result.err
    assert result.out == f"acme is now at version {v2[:12]} (was {v1[:12]}).\n"
    assert pile_with_comments.read_bytes() == by_pile_py.read_bytes()


def test_advance_to_keeps_the_file_mode(
    run: RunCli, repo: Path, pile_with_comments: Path
) -> None:  # AC-9
    v2 = commit(repo, {"old.md": "o2\n"})
    pile_with_comments.chmod(0o640)

    run("--manifest", str(pile_with_comments), "advance", "acme", "--to", v2[:12])

    assert stat.S_IMODE(pile_with_comments.stat().st_mode) == 0o640
    assert [p.name for p in pile_with_comments.parent.iterdir() if p.name.startswith(".")] == []


@pytest.mark.parametrize(
    ("given", "message"),
    [
        pytest.param("abc1234", "'abc1234' is not a version. Give one as 'status --paths' "
                     "shows it (12 characters) or in full.", id="shorter-than-12"),
        pytest.param("main", "'main' is not a version. Give one as 'status --paths' "
                     "shows it (12 characters) or in full.", id="a-name"),
        pytest.param("f" * 12, f"acme/skills has no version '{'f' * 12}'.", id="not-upstream"),
        pytest.param("f" * 40, f"acme/skills has no version '{'f' * 40}'.", id="not-upstream-full"),
    ],
)  # fmt: skip
def test_advance_to_refuses_a_version_it_cannot_find_and_leaves_the_file(
    run: RunCli, repo: Path, pile_with_comments: Path, given: str, message: str
) -> None:  # AC-2, AC-11
    before = pile_with_comments.read_bytes()

    result = run("--manifest", str(pile_with_comments), "advance", "acme", "--to", given)

    assert result.code == 1
    assert result.err == message + "\n"
    assert pile_with_comments.read_bytes() == before


def test_a_prefix_of_something_that_is_not_a_version_is_not_one(
    run: RunCli, repo: Path, pile_with_comments: Path
) -> None:  # AC-2
    tree = git(repo, "rev-parse", "HEAD^{tree}")

    result = run("--manifest", str(pile_with_comments), "advance", "acme", "--to", tree[:12])

    assert result.err == f"acme/skills has no version '{tree[:12]}'.\n"


def test_a_prefix_that_names_more_than_one_version_is_refused(
    run: RunCli, repo: Path, pile_with_comments: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # AC-2
    monkeypatch.setattr(
        github.GitHubAdapter, "resolve", lambda self, repo, given: ["a" * 40, "a" * 39 + "b"]
    )

    result = run("--manifest", str(pile_with_comments), "advance", "acme", "--to", "a" * 12)

    assert result.err == (
        f"More than one version of acme/skills starts with '{'a' * 12}'; give more.\n"
    )


def test_a_failed_lookup_finds_no_version(
    repo: Path, upstreams: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # AC-2
    adapter = github.GitHubAdapter(
        tmp_path / "cache",
        f"file://{upstreams}/",
        env={"PATH": os.environ["PATH"]} | FILE_UPSTREAMS,
    )
    real = github.GitHubAdapter._git

    def failing(self: github.GitHubAdapter, repo: str, *args: str, **kw: object) -> str:
        if any(arg.startswith("--disambiguate") for arg in args):
            raise github._GitFailed("fatal: ambiguous argument")
        return real(self, repo, *args, **kw)  # type: ignore[arg-type]

    monkeypatch.setattr(github.GitHubAdapter, "_git", failing)

    assert adapter.resolve("acme/skills", head(repo)[:12]) == []


@pytest.mark.parametrize("given", ["abc1234", "main", "A" * 12])
def test_resolve_takes_only_what_could_be_a_version(
    repo: Path, upstreams: Path, tmp_path: Path, given: str
) -> None:
    adapter = github.GitHubAdapter(
        tmp_path / "cache",
        f"file://{upstreams}/",
        env={"PATH": os.environ["PATH"]} | FILE_UPSTREAMS,
    )

    with pytest.raises(UpstreamUnreachable, match="is not a version"):
        adapter.resolve("acme/skills", given)


@pytest.mark.parametrize(
    ("pin_line", "message"),
    [
        pytest.param("pin = '{v}'", "acme's version is not written on a line of its own in "
                     "{pile}; change its 'pin' there by hand.", id="written-another-way"),
    ],
)  # fmt: skip
def test_advance_to_refuses_a_version_line_it_cannot_find(
    run: RunCli, repo: Path, tmp_path: Path, pin_line: str, message: str
) -> None:  # AC-11
    v1 = head(repo)
    v2 = commit(repo, {"old.md": "o2\n"})
    pile = tmp_path / "pile.toml"
    pile.write_text(
        '[[source]]\nname = "acme"\nrepo = "acme/skills"\nrole = "input"\nlicense = "MIT"\n'
        f'copyright = "c"\n{pin_line.format(v=v1)}\n'
    )
    before = pile.read_bytes()

    result = run("--manifest", str(pile), "advance", "acme", "--to", v2[:12])

    assert result.code == 1
    assert result.err == message.format(pile=pile) + "\n"
    assert pile.read_bytes() == before


def test_advance_to_refuses_when_the_line_found_is_not_the_source_s_own(
    run: RunCli, repo: Path, tmp_path: Path
) -> None:  # AC-11
    v1 = head(repo)
    v2 = commit(repo, {"old.md": "o2\n"})
    pile = tmp_path / "pile.toml"
    pile.write_text(
        '[[source]]\nname = "acme"\nrepo = "acme/skills"\nrole = "input"\nlicense = "MIT"\n'
        f'copyright = "c"\npin="{v1}"\n\n[discover]\npin = "{v1}"\n'
    )
    before = pile.read_bytes()

    result = run("--manifest", str(pile), "advance", "acme", "--to", v2[:12])

    assert result.code == 1
    assert result.err == (
        f"acme's version is not written on a line of its own in {pile}; "
        "change its 'pin' there by hand.\n"
    )
    assert pile.read_bytes() == before


def test_advance_to_refuses_a_version_two_sources_share(
    run: RunCli, repo: Path, tmp_path: Path
) -> None:  # AC-11
    v1 = head(repo)
    v2 = commit(repo, {"old.md": "o2\n"})
    pile = pile_toml(
        tmp_path, source("acme", "acme/skills", v1), source("acme-too", "acme/skills", v1)
    )
    before = pile.read_bytes()

    result = run("--manifest", str(pile), "advance", "acme", "--to", v2[:12])

    assert result.code == 1
    assert result.err == (
        f"acme's version is written for another source too in {pile}; "
        "change its 'pin' there by hand.\n"
    )
    assert pile.read_bytes() == before


def test_advance_to_refuses_a_name_that_is_no_compost_source(
    run: RunCli, repo: Path, pile_with_comments: Path
) -> None:  # AC-11
    before = pile_with_comments.read_bytes()

    result = run("--manifest", str(pile_with_comments), "advance", "nobody", "--to", "a" * 12)

    assert result.code == 1
    assert result.err == (
        f"The manifest {pile_with_comments} has no compost source named 'nobody'.\n"
    )
    assert pile_with_comments.read_bytes() == before


@pytest.mark.parametrize(
    ("name", "repo_name"),
    [("mattpocock", "mattpocock/skills"), ("vercel-skills", "vercel-labs/skills")],
    ids=["input", "reference"],
)
def test_advance_to_on_compost_s_own_pile_matches_pile_py(
    run: RunCli,
    upstreams: Path,
    compost_pile_toml: Path,
    tmp_path: Path,
    name: str,
    repo_name: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # AC-10
    stand_in = make_repo(upstreams, repo_name, {"LICENSE": MIT})
    new = head(stand_in)
    by_pile_py = tmp_path / "by-pile-py.toml"
    by_pile_py.write_bytes(compost_pile_toml.read_bytes())
    pile = load_pile_py()
    monkeypatch.setattr(pile, "sync_clone", lambda _: stand_in)
    pile.advance(by_pile_py, name, new)

    result = run("--manifest", str(compost_pile_toml), "advance", name, "--to", new[:12])

    assert result.code == 0, result.err
    assert compost_pile_toml.read_bytes() == by_pile_py.read_bytes()


def test_advance_to_a_tag_writes_the_version_it_tags(
    run: RunCli, repo: Path, pile_with_comments: Path
) -> None:  # AC-9
    v2 = commit(repo, {"old.md": "o2\n"})
    git(repo, "tag", "--annotate", "--message", "release", "v2", v2)
    tag = git(repo, "rev-parse", "v2")
    assert tag != v2

    result = run("--manifest", str(pile_with_comments), "advance", "acme", "--to", tag)

    assert result.code == 0, result.err
    assert f'pin = "{v2}"' in pile_with_comments.read_text()


def test_advance_to_is_for_compost_sources_only(
    run: RunCli, repo: Path, pile_with_comments: Path
) -> None:  # AC-12
    with pile_with_comments.open("a") as out:
        out.write('\n[[compostskills.source]]\nname = "mine"\nkind = "local"\nlicense = "MIT"\n')

    result = run("--manifest", str(pile_with_comments), "advance", "mine", "--to", "a" * 12)

    assert result.code == 1
    assert result.err == (
        "--to is for compost's own sources. mine moves on to the version 'status' last "
        "compared against: run advance without --to.\n"
    )


# ---- AC-5..8: diff.


@pytest.mark.parametrize("given", ["main", "f" * 12])
def test_diff_refuses_a_to_that_is_no_upstream_version(
    run: RunCli, repo: Path, tmp_path: Path, given: str
) -> None:  # AC-8
    pile = pile_toml(tmp_path, source("acme", "acme/skills", head(repo)))

    result = run("--manifest", str(pile), "diff", "acme", "old.md", "--to", given)

    assert result.code == 1
    assert result.out == ""


@pytest.fixture
def at_v1(repo: Path, tmp_path: Path) -> tuple[Path, str]:
    v1 = head(repo)
    return pile_toml(tmp_path, source("acme", "acme/skills", v1)), v1


def test_diff_shows_how_a_file_changed_since_the_source_version(
    run: RunCli, repo: Path, at_v1: tuple[Path, str]
) -> None:  # AC-5
    pile, v1 = at_v1
    v2 = commit(repo, {"skills/x/SKILL.md": "one\nthree\n"})

    result = run("--manifest", str(pile), "diff", "acme", "skills/x/SKILL.md")

    assert result.code == 0, result.err
    assert result.out == (
        f"--- skills/x/SKILL.md at version {v1[:12]}\n"
        f"+++ skills/x/SKILL.md at version {v2[:12]}\n"
        "@@ -1,2 +1,2 @@\n"
        " one\n"
        "-two\n"
        "+three\n"
    )


def test_diff_to_stops_at_the_version_given(
    run: RunCli, repo: Path, at_v1: tuple[Path, str]
) -> None:  # AC-6
    pile, v1 = at_v1
    v2 = commit(repo, {"skills/x/SKILL.md": "one\nthree\n"})
    commit(repo, {"skills/x/SKILL.md": "four\n"})

    short = run("--manifest", str(pile), "diff", "acme", "skills/x/SKILL.md", "--to", v2[:12])
    full = run("--manifest", str(pile), "diff", "acme", "skills/x/SKILL.md", "--to", v2)

    assert short.out == full.out
    assert full.out.splitlines()[1] == f"+++ skills/x/SKILL.md at version {v2[:12]}"
    assert full.out.splitlines()[-1] == "+three"


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        pytest.param({"new.md": "n\n"}, ["--- no new.md at version {v1}",
                     "+++ new.md at version {v2}", "@@ -0,0 +1 @@", "+n"], id="new"),
        pytest.param({"old.md": None}, ["--- old.md at version {v1}",
                     "+++ no old.md at version {v2}", "@@ -1 +0,0 @@", "-o"], id="removed"),
    ],
)  # fmt: skip
def test_diff_of_a_new_or_removed_file(
    run: RunCli,
    repo: Path,
    at_v1: tuple[Path, str],
    files: dict[str, str | None],
    expected: list[str],
) -> None:  # AC-7
    pile, v1 = at_v1
    v2 = commit(repo, files)
    path = next(iter(files))

    result = run("--manifest", str(pile), "diff", "acme", path)

    assert result.out.splitlines() == [line.format(v1=v1[:12], v2=v2[:12]) for line in expected]


def test_diff_of_an_unchanged_file_says_so(
    run: RunCli, repo: Path, at_v1: tuple[Path, str]
) -> None:  # AC-7
    pile, v1 = at_v1
    v2 = commit(repo, {"old.md": "o2\n"})

    result = run("--manifest", str(pile), "diff", "acme", "LICENSE")

    assert result.out == f"LICENSE is the same at versions {v1[:12]} and {v2[:12]}.\n"


@pytest.mark.parametrize("content", [b"o\r\n", b"o"], ids=["crlf", "no-last-line-ending"])
def test_diff_of_a_change_only_in_line_endings_says_so(
    run: RunCli, repo: Path, at_v1: tuple[Path, str], content: bytes
) -> None:  # AC-7
    pile, v1 = at_v1
    v2 = commit(repo, {"old.md": content})

    result = run("--manifest", str(pile), "diff", "acme", "old.md")

    assert result.out == (
        f"old.md changed only in its line endings between versions {v1[:12]} and {v2[:12]}.\n"
    )


def test_diff_of_a_new_empty_file_says_so(
    run: RunCli, repo: Path, at_v1: tuple[Path, str]
) -> None:  # AC-7
    pile, _ = at_v1
    v2 = commit(repo, {"empty.md": ""})

    result = run("--manifest", str(pile), "diff", "acme", "empty.md")

    assert result.out == f"empty.md is new at version {v2[:12]}; it is empty.\n"


def test_diff_of_a_removed_empty_file_says_so(
    run: RunCli, repo: Path, tmp_path: Path
) -> None:  # AC-7
    v1 = commit(repo, {"empty.md": ""})
    v2 = commit(repo, {"empty.md": None})
    pile = pile_toml(tmp_path, source("acme", "acme/skills", v1))

    result = run("--manifest", str(pile), "diff", "acme", "empty.md")

    assert result.out == f"empty.md is gone at version {v2[:12]}; it was empty.\n"


@pytest.mark.parametrize(
    "content", [b"\x00\x01binary", b"\xff\xfe not utf-8"], ids=["nul", "not-utf-8"]
)
def test_diff_of_a_file_that_is_not_text_says_so(
    run: RunCli, repo: Path, at_v1: tuple[Path, str], content: bytes
) -> None:  # AC-7
    pile, v1 = at_v1
    v2 = commit(repo, {"old.md": content})

    result = run("--manifest", str(pile), "diff", "acme", "old.md")

    assert (
        result.out == f"old.md changed between versions {v1[:12]} and {v2[:12]}; it is not text.\n"
    )


@pytest.mark.parametrize("now_a_folder", [True, False], ids=["file-to-folder", "folder-to-file"])
def test_diff_of_a_file_that_is_a_folder_at_the_other_version(
    run: RunCli, repo: Path, tmp_path: Path, now_a_folder: bool
) -> None:  # AC-7
    v1 = commit(repo, {"notes": "n\n"} if now_a_folder else {"notes/a.md": "a\n"})
    if now_a_folder:
        v2 = commit(repo, {"notes": None, "notes/a.md": "a\n"})
    else:
        commit(repo, {"notes/a.md": None})
        (repo / "notes").rmdir()
        v2 = commit(repo, {"notes": "n\n"})
    pile = pile_toml(tmp_path, source("acme", "acme/skills", v1))

    result = run("--manifest", str(pile), "diff", "acme", "notes")

    assert result.code == 0, result.err
    if now_a_folder:
        assert result.out.splitlines()[:2] == [
            f"--- notes at version {v1[:12]}",
            f"+++ no notes at version {v2[:12]}",
        ]
    else:
        assert result.out.splitlines()[:2] == [
            f"--- no notes at version {v1[:12]}",
            f"+++ notes at version {v2[:12]}",
        ]


def test_diff_refuses_when_one_version_cannot_be_read(
    run: RunCli, repo: Path, tmp_path: Path
) -> None:  # AC-8
    commit(repo, {"old.md": "o2\n"})
    pile = pile_toml(tmp_path, source("acme", "acme/skills", "f" * 40))

    result = run("--manifest", str(pile), "diff", "acme", "old.md")

    assert result.code != 0
    assert result.out == ""
    assert "no version ffffffffffff" in result.err


def test_diff_splits_lines_only_at_line_endings(
    run: RunCli, repo: Path, at_v1: tuple[Path, str]
) -> None:  # AC-5
    pile, _ = at_v1
    commit(repo, {"old.md": "a\x0cb\n"})
    commit(repo, {"old.md": "a\nb\n"})

    result = run("--manifest", str(pile), "diff", "acme", "old.md")

    assert result.out.splitlines()[2:] == ["@@ -1 +1,2 @@", "-o", "+a", "+b"]


@pytest.mark.parametrize(
    ("path", "message"),
    [
        pytest.param("missing.md", "acme/skills has no file 'missing.md' at version {v1} or {v2}.",
                     id="no-such-file"),
        pytest.param("skills/x", "'skills/x' is not a file at version {v1} of acme/skills.",
                     id="a-folder"),
        pytest.param("./old.md", "'./old.md' is not a file at version {v1} of acme/skills.",
                     id="not-as-listed"),
    ],
)  # fmt: skip
def test_diff_refuses_what_is_not_a_file(
    run: RunCli, repo: Path, at_v1: tuple[Path, str], path: str, message: str
) -> None:  # AC-8
    pile, v1 = at_v1
    v2 = commit(repo, {"notes.md": "n\n"})

    result = run("--manifest", str(pile), "diff", "acme", path)

    assert result.code == 1
    assert result.err == message.format(v1=v1[:12], v2=v2[:12]) + "\n"


def test_diff_refuses_a_name_that_is_no_compost_source(
    run: RunCli, at_v1: tuple[Path, str]
) -> None:  # AC-8
    pile, _ = at_v1

    result = run("--manifest", str(pile), "diff", "nobody", "old.md")

    assert result.err == f"The manifest {pile} has no compost source named 'nobody'.\n"


def test_a_file_that_cannot_be_read_is_reported(
    repo: Path, upstreams: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # AC-8
    v1 = head(repo)
    adapter = github.GitHubAdapter(
        tmp_path / "cache",
        f"file://{upstreams}/",
        env={"PATH": os.environ["PATH"]} | FILE_UPSTREAMS,
    )
    adapter.resolve("acme/skills", v1)  # make the copy
    real = github.GitHubAdapter._git_bytes

    def failing(self: github.GitHubAdapter, repo: str, *args: str, **kw: object) -> bytes:
        if "cat-file" in args and "blob" in args:
            raise github._GitFailed("fatal: bad object")
        return real(self, repo, *args, **kw)  # type: ignore[arg-type]

    monkeypatch.setattr(github.GitHubAdapter, "_git_bytes", failing)

    with pytest.raises(UpstreamUnreachable, match="'old.md' could not be read at version"):
        adapter.read_file("acme/skills", v1, "old.md")


@pytest.mark.parametrize("version", ["abc1234", "A" * 40])
def test_read_file_takes_only_full_versions(
    repo: Path, upstreams: Path, tmp_path: Path, version: str
) -> None:
    adapter = github.GitHubAdapter(
        tmp_path / "cache",
        f"file://{upstreams}/",
        env={"PATH": os.environ["PATH"]} | FILE_UPSTREAMS,
    )

    with pytest.raises(UpstreamUnreachable, match="is not a full version"):
        adapter.read_file("acme/skills", version, "old.md")


def test_read_file_of_a_version_not_upstream(repo: Path, upstreams: Path, tmp_path: Path) -> None:
    adapter = github.GitHubAdapter(
        tmp_path / "cache",
        f"file://{upstreams}/",
        env={"PATH": os.environ["PATH"]} | FILE_UPSTREAMS,
    )
    adapter.resolve("acme/skills", head(repo))  # make the copy

    with pytest.raises(UpstreamUnreachable, match="has no version"):
        adapter.read_file("acme/skills", "f" * 40, "old.md")


# ---- AC-13, AC-14: notice.


def test_notice_is_byte_for_byte_what_pile_py_writes(
    run: RunCli, tmp_path: Path, compost_pile_toml: Path
) -> None:  # AC-13
    pile = load_pile_py()
    expected = pile.render_notice(pile.load(compost_pile_toml).sources)

    result = run("--manifest", str(compost_pile_toml), "notice")

    assert result.code == 0, result.err
    notice = compost_pile_toml.parent / "NOTICE"
    assert result.out == f"Wrote {notice}.\n"
    assert notice.read_bytes() == expected.encode("utf-8")


@pytest.mark.parametrize(
    "roles_and_licenses",
    [
        pytest.param([("input", "Apache-2.0"), ("reference", "MIT")], id="no-mit-listed"),
        pytest.param([("frozen", "MIT"), ("input", "BSD-3-Clause")], id="frozen-and-mit"),
    ],
)
def test_notice_matches_pile_py_without_mit_and_with_frozen(
    run: RunCli, tmp_path: Path, roles_and_licenses: list[tuple[str, str]]
) -> None:  # AC-13
    entries = [
        source(f"s{i}", "acme/skills", str(i) * 40, role=role, license=license_)
        for i, (role, license_) in enumerate(roles_and_licenses)
    ]
    toml = pile_toml(tmp_path, *entries)
    pile = load_pile_py()

    run("--manifest", str(toml), "notice")

    expected = pile.render_notice(pile.load(toml).sources)
    assert (tmp_path / "NOTICE").read_text() == expected


def test_notice_check_passes_when_up_to_date_and_writes_nothing(
    run: RunCli, compost_pile_toml: Path
) -> None:  # AC-14
    run("--manifest", str(compost_pile_toml), "notice")
    notice = compost_pile_toml.parent / "NOTICE"
    mtime = notice.stat().st_mtime_ns

    result = run("--manifest", str(compost_pile_toml), "notice", "--check")

    assert result.code == 0
    assert result.out == f"{notice} is up to date.\n"
    assert notice.stat().st_mtime_ns == mtime


@pytest.mark.parametrize(
    ("written", "state"),
    [(None, "is missing"), ("stale\n", "is out of date")],
    ids=["missing", "stale"],
)
def test_notice_check_fails_when_missing_or_out_of_date_and_writes_nothing(
    run: RunCli, compost_pile_toml: Path, written: str | None, state: str
) -> None:  # AC-14
    notice = compost_pile_toml.parent / "NOTICE"
    if written is not None:
        notice.write_text(written)

    result = run("--manifest", str(compost_pile_toml), "notice", "--check")

    assert result.code == 1
    assert result.err == (
        f"{notice} {state}. Write it with 'compostskills --manifest {compost_pile_toml} notice'.\n"
    )
    assert (notice.read_text() if notice.exists() else None) == written


def test_notice_check_reads_a_notice_checked_out_with_crlf(
    run: RunCli, compost_pile_toml: Path
) -> None:  # AC-14
    run("--manifest", str(compost_pile_toml), "notice")
    notice = compost_pile_toml.parent / "NOTICE"
    notice.write_bytes(notice.read_bytes().replace(b"\n", b"\r\n"))

    result = run("--manifest", str(compost_pile_toml), "notice", "--check")

    assert result.code == 0, result.err


def test_notice_needs_compost_sources(run: RunCli, tmp_path: Path) -> None:
    toml = tmp_path / "pile.toml"
    toml.write_text("")

    result = run("--manifest", str(toml), "notice")

    assert result.code == 1
    assert result.err == f"The manifest {toml} has no compost sources to write a NOTICE from.\n"
