"""`compostskills add --path <folder> --from owner/repo/<path>`: where a loose skill came from."""

import os
import tempfile
from pathlib import Path

import pytest

from compostskills import pending, remixes, snapshots, sources
from compostskills.errors import OK, REFUSED
from compostskills.manifest import Manifest
from compostskills.store import Store
from compostskills.upstream.github import GitHubAdapter
from tests.conftest import RunCli, make_skill, tree_state
from tests.fixtures.repos import MIT, commit, git, make_repo

FRONT = "---\nname: alpha\ndescription: alpha skill\n---\n"
UPSTREAM = FRONT + "Read me first.\n# Steps\nDo it.\n# Next moves\nThen.\n# Their extra\nX.\n"
LOCAL = FRONT + "Read me first.\n# Steps\nDo it my way.\n# Next moves\nThen.\n# My notes\nMine.\n"


FIRST_DAY = "2026-11-20T12:00:00Z"
SECOND_DAY = "2026-12-01T12:00:00Z"
# Upstream's second version: a change to a section LOCAL left alone.
UPSTREAM_2 = UPSTREAM.replace("# Next moves\nThen.\n", "# Next moves\nThen review.\n")

BETA = "---\nname: beta\ndescription: beta skill\n---\n# Steps\nBeta it.\n"
BETA_2 = BETA.replace("Beta it.", "Beta it twice.")


@pytest.fixture
def repo(upstreams: Path) -> Path:
    return make_repo(
        upstreams,
        "acme/skills",
        {
            "LICENSE": MIT,
            "skills/alpha/SKILL.md": UPSTREAM,
            "skills/alpha/run.sh": "echo hi\n",
        },
        when=FIRST_DAY,
    )


@pytest.fixture
def pair(upstreams: Path) -> Path:
    """acme/pair: two skills, alpha and beta, at its first version."""
    return make_repo(
        upstreams,
        "acme/pair",
        {
            "LICENSE": MIT,
            "README.md": "Two skills.\n",
            "skills/alpha/SKILL.md": UPSTREAM,
            "skills/alpha/run.sh": "echo hi\n",
            "skills/beta/SKILL.md": BETA,
        },
        when=FIRST_DAY,
    )


@pytest.fixture
def beta(user_home: Path) -> Path:
    """The loose skill `beta`, an unedited copy of acme/pair's skills/beta."""
    return make_skill_text(user_home / ".claude" / "skills" / "beta", BETA)


def make_skill_text(folder: Path, text: str) -> Path:
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(text)
    return folder


def moved_on(pair: Path) -> str:
    """acme/pair's second version: both skills changed, and one file outside them."""
    return commit(
        pair,
        {
            "README.md": "Two skills, revised.\n",
            "skills/alpha/SKILL.md": UPSTREAM_2,
            "skills/beta/SKILL.md": BETA_2,
        },
        when=SECOND_DAY,
    )


def link_pair(run: RunCli, folder: Path, *extra: str):
    return run("add", "--path", str(folder), "--from", f"acme/pair/skills/{folder.name}", *extra)


def recorded(home: Path) -> tuple[list[str], list[str], list[str]]:
    """The names of the sources and remixes on record, and the skills with a snapshot."""
    m = Manifest.load(home / "pile.toml")
    names = [s.name for s in sources.all(m)]
    held = [r.skill for name in names for r in snapshots.for_source(m, name)]
    return names, [r.name for r in remixes.all(m, home)], held


@pytest.fixture
def alpha(user_home: Path) -> Path:
    """The loose skill `alpha` (AC-1's), an edited copy of acme/skills' skills/alpha."""
    folder = user_home / ".claude" / "skills" / "alpha"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(LOCAL)
    (folder / "run.sh").write_text("echo hi\n")
    (folder / "notes.md").write_text("My own file.\n")
    return folder


def link(run: RunCli, alpha: Path, *extra: str):
    return run("add", "--path", str(alpha), "--from", "acme/skills/skills/alpha", *extra)


def test_a_loose_skill_is_linked_to_where_it_came_from(
    run: RunCli, repo: Path, alpha: Path, home: Path
) -> None:  # AC-34
    version = git(repo, "rev-parse", "HEAD")
    before = tree_state(alpha)

    result = link(run, alpha)

    assert result.code == OK, result.err
    m = Manifest.load(home / "pile.toml")
    [record] = snapshots.for_source(m, "acme/skills")
    assert (record.skill, record.path, record.version) == ("alpha", "skills/alpha", version)
    assert (Store(home).get(record.id) / "SKILL.md").read_text() == UPSTREAM
    remix = remixes.get(m, home, "alpha")
    assert (remix.skill, remix.source, remix.folder) == (
        "alpha",
        "acme/skills",
        home / "remixes" / "alpha",
    )
    assert tree_state(remix.folder) == before
    assert tree_state(alpha) == before
    assert result.out.splitlines() == [
        f"Added 'acme/skills' from acme/skills at version {version[:12]}, license MIT:",
        f"  alpha  {record.id}",
        f"Linked {alpha} as remix 'alpha' of alpha. Your folder was not changed; "
        f"the remix is a copy at {remix.folder}.",
        "'compostskills lineage alpha' shows what you changed.",
    ]
    assert run("lineage", "alpha").out.splitlines() == [
        "alpha, a remix of alpha from acme/skills:",
        "  frontmatter: from alpha, unchanged",
        "  intro: from alpha, unchanged",
        "  Steps: from alpha, edited",
        "  Next moves: from alpha, unchanged",
        "  Their extra: from alpha, removed from your remix",
        "  My notes: yours",
        "  file:notes.md: yours",
        "  file:run.sh: from alpha, unchanged",
    ]


def test_a_link_joins_a_source_that_already_holds_the_skill(
    run: RunCli, repo: Path, alpha: Path, home: Path
) -> None:  # OLI-511 AC-7
    version = git(repo, "rev-parse", "HEAD")
    assert run("add", "acme/skills").code == OK

    result = link(run, alpha)

    assert result.code == OK, result.err
    m = Manifest.load(home / "pile.toml")
    assert [s.name for s in sources.all(m)] == ["acme/skills"]
    [record] = snapshots.for_source(m, "acme/skills")
    assert remixes.get(m, home, "alpha").source == "acme/skills"
    assert result.out.splitlines()[:2] == [
        f"Joined 'acme/skills', which is at version {version[:12]}:",
        f"  alpha  {record.id}",
    ]


def test_a_link_can_have_a_source_of_its_own(
    run: RunCli, repo: Path, alpha: Path, home: Path
) -> None:
    assert run("add", "acme/skills").code == OK

    named = link(run, alpha, "--name", "acme-again")

    assert named.code == OK, named.err
    m = Manifest.load(home / "pile.toml")
    assert [s.name for s in sources.all(m)] == ["acme/skills", "acme-again"]
    assert remixes.get(m, home, "alpha").source == "acme-again"


@pytest.mark.parametrize(
    ("argv", "said"),
    [
        pytest.param(
            ["add", "acme/skills", "--from", "acme/skills/skills/alpha"],
            "Give --from with a folder in --path, not with a repo.",
            id="with-a-repo",
        ),
        pytest.param(
            ["add", "--from", "acme/skills/skills/alpha"],
            "--from links a skill folder to where it came from: give it with --path.",
            id="without-a-folder",
        ),
        pytest.param(
            ["add", "acme/skills", "--at", "2026-11-24"],
            "--at says where a copy linked with --from started: give it with --from.",
            id="at-with-a-repo",  # OLI-511 AC-4
        ),
        pytest.param(
            ["add", "--path", "anywhere", "--at", "2026-11-24"],
            "--at says where a copy linked with --from started: give it with --from.",
            id="at-with-a-folder-alone",  # OLI-511 AC-4
        ),
    ],
)
def test_from_needs_a_folder_and_no_repo(
    run: RunCli, repo: Path, home: Path, argv: list[str], said: str
) -> None:
    result = run(*argv)

    assert result.code == REFUSED
    assert said in result.err
    assert not home.exists()


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("acme", id="no-repo"),
        pytest.param("acme corp/skills/alpha", id="not-a-repo"),
        pytest.param("acme/skills/../alpha", id="dot-dot"),
        pytest.param("acme//skills/alpha", id="empty-part"),
        pytest.param("acme/skills/./alpha", id="dot"),
    ],
)
def test_from_takes_owner_repo_and_a_path(
    run: RunCli, repo: Path, alpha: Path, home: Path, text: str
) -> None:
    result = run("add", "--path", str(alpha), "--from", text)

    assert result.code == REFUSED
    assert f"'{text}' is not a skill in a GitHub repo" in result.err
    assert not home.exists()


def test_from_links_one_skill_folder(run: RunCli, repo: Path, tmp_path: Path, home: Path) -> None:
    pack = tmp_path / "pack"
    make_skill(pack, "alpha")

    result = run("add", "--path", str(pack), "--from", "acme/skills/skills/alpha")

    assert result.code == REFUSED
    assert f"No skill at {pack}: --from links one skill folder" in result.err
    assert not home.exists()


@pytest.mark.parametrize(
    "inside",
    [
        pytest.param("skills/beta", id="no-such-folder"),
        pytest.param("skills", id="a-folder-without-skill-md"),
        pytest.param("out/alpha", id="through-a-symlink-out-of-the-repo"),
        pytest.param("loop", id="a-loop-of-symlinks"),
    ],
)
def test_the_upstream_path_must_be_a_skill_in_the_repo(
    run: RunCli, repo: Path, alpha: Path, home: Path, tmp_path: Path, inside: str
) -> None:
    elsewhere = make_skill(tmp_path / "elsewhere", "alpha").parent
    (repo / "out").symlink_to(elsewhere, target_is_directory=True)
    (repo / "loop").symlink_to("loop")
    commit(repo, {})

    result = run("add", "--path", str(alpha), "--from", f"acme/skills/{inside}")

    assert result.code == REFUSED
    assert f"No skill at {inside} of acme/skills: no folder there holds a SKILL.md" in result.err
    assert not (home / "pile.toml").exists()
    assert not (home / "snapshots").exists()


def test_a_symlink_out_of_the_local_folder_is_refused(
    run: RunCli, repo: Path, alpha: Path, home: Path, tmp_path: Path
) -> None:
    (tmp_path / "secret").write_text("x\n")
    (alpha / "leak").symlink_to(tmp_path / "secret")

    result = link(run, alpha)

    assert result.code == REFUSED
    assert "leak in skill 'alpha' points outside the skill folder" in result.err
    assert not home.exists()


def test_a_symlink_out_of_the_upstream_skill_is_refused(
    run: RunCli, repo: Path, alpha: Path, home: Path
) -> None:
    (repo / "skills" / "alpha" / "license").symlink_to("../../LICENSE")
    commit(repo, {})

    result = link(run, alpha)

    assert result.code == REFUSED
    assert "license in skill 'alpha' points outside the skill folder" in result.err
    assert not (home / "pile.toml").exists()


def test_a_taken_remix_folder_adds_nothing(
    run: RunCli, repo: Path, alpha: Path, home: Path
) -> None:
    (home / "remixes" / "alpha").mkdir(parents=True)

    result = link(run, alpha)

    assert result.code == REFUSED
    assert f"Something is already at {home / 'remixes' / 'alpha'}" in result.err
    assert not (home / "pile.toml").exists()
    assert not list((home / "snapshots").rglob("SKILL.md"))


def test_a_refusal_keeps_a_snapshot_that_was_already_there(
    run: RunCli, repo: Path, alpha: Path, home: Path
) -> None:
    assert run("add", "acme/skills").code == OK
    [record] = snapshots.for_source(Manifest.load(home / "pile.toml"), "acme/skills")
    (home / "remixes" / "alpha").mkdir(parents=True)

    result = link(run, alpha, "--name", "again")

    assert result.code == REFUSED
    assert (Store(home).get(record.id) / "SKILL.md").read_text() == UPSTREAM


def test_a_failed_save_leaves_no_remix_and_no_snapshot(
    run: RunCli, repo: Path, alpha: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def save(self: Manifest) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Manifest, "save", save)

    result = link(run, alpha)

    assert (result.code, result.err) == (
        REFUSED,
        "compostskills stopped: no space left on device. Free some space, then try again.\n",
    )

    assert not (home / "remixes" / "alpha").exists()
    assert not list((home / "snapshots").rglob("SKILL.md"))


def test_linking_to_a_source_with_no_license_warns(
    run: RunCli, upstreams: Path, alpha: Path
) -> None:
    make_repo(upstreams, "acme/bare", {"skills/alpha/SKILL.md": UPSTREAM})

    result = run("add", "--path", str(alpha), "--from", "acme/bare/skills/alpha")

    assert result.code == OK, result.err
    assert result.err == (
        "Warning: 'acme/bare' has no license file. You can remix its skills for yourself, "
        "but remixes of it cannot be shared.\n"
    )


def test_as_names_the_remix(run: RunCli, repo: Path, alpha: Path, home: Path) -> None:
    (home / "remixes" / "alpha").mkdir(parents=True)

    result = link(run, alpha, "--as", "alpha-mine")

    assert result.code == OK, result.err
    remix = remixes.get(Manifest.load(home / "pile.toml"), home, "alpha-mine")
    assert remix.folder == home / "remixes" / "alpha-mine"
    assert "'compostskills lineage alpha-mine' shows what you changed." in result.out


def test_as_needs_from(run: RunCli, alpha: Path, home: Path) -> None:
    result = run("add", "--path", str(alpha), "--as", "mine")

    assert result.code == REFUSED
    assert "--as names the remix that --from makes: give it with --from." in result.err
    assert not home.exists()


def test_a_skill_at_the_top_of_a_repo_is_linked_by_owner_and_repo(
    run: RunCli, upstreams: Path, alpha: Path, home: Path
) -> None:
    make_repo(upstreams, "acme/alpha", {"LICENSE": MIT, "SKILL.md": UPSTREAM})

    result = run("add", "--path", str(alpha), "--from", "acme/alpha")

    assert result.code == OK, result.err
    [record] = snapshots.for_source(Manifest.load(home / "pile.toml"), "acme/alpha")
    assert (record.skill, record.path) == ("alpha", ".")


def test_a_symlinked_upstream_folder_is_recorded_where_it_leads(
    run: RunCli, repo: Path, alpha: Path, home: Path
) -> None:
    (repo / "skills" / "latest").symlink_to("alpha", target_is_directory=True)
    commit(repo, {})

    result = run("add", "--path", str(alpha), "--from", "acme/skills/skills/latest")

    assert result.code == OK, result.err
    [record] = snapshots.for_source(Manifest.load(home / "pile.toml"), "acme/skills")
    assert (record.skill, record.path) == ("alpha", "skills/alpha")


def test_what_a_snapshot_never_stores_is_not_copied_into_the_remix(
    run: RunCli, repo: Path, alpha: Path, home: Path, tmp_path: Path
) -> None:
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere" / "private").write_text("x\n")
    (alpha / ".git").symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    (alpha / ".DS_Store").write_text("x\n")

    assert link(run, alpha).code == OK

    remix = home / "remixes" / "alpha"
    assert not (remix / ".git").exists()
    assert not (remix / ".DS_Store").exists()
    assert (remix / "notes.md").is_file()


def test_a_repo_with_no_skill_at_its_top_is_refused(
    run: RunCli, repo: Path, alpha: Path, home: Path
) -> None:
    result = run("add", "--path", str(alpha), "--from", "acme/skills")

    assert result.code == REFUSED
    assert "No skill at the top of acme/skills: no folder there holds a SKILL.md." in result.err


def test_an_empty_remix_name_is_refused(run: RunCli, repo: Path, alpha: Path, home: Path) -> None:
    result = link(run, alpha, "--as", "")

    assert result.code == REFUSED
    assert "'' can't be a remix name" in result.err
    assert not (home / "remixes" / "alpha").exists()


def test_a_file_that_turns_into_a_symlink_out_before_the_copy_is_refused(
    run: RunCli,
    repo: Path,
    alpha: Path,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / "secret").write_text("x\n")
    fetch = GitHubAdapter.fetch

    def fetch_then_swap(*args, **kwargs):
        fetched = fetch(*args, **kwargs)
        (alpha / "notes.md").unlink()
        (alpha / "notes.md").symlink_to(tmp_path / "secret")
        return fetched

    monkeypatch.setattr(GitHubAdapter, "fetch", fetch_then_swap)

    result = link(run, alpha)

    assert result.code == REFUSED
    assert "notes.md points outside the skill folder" in result.err
    assert not (home / "remixes" / "alpha").exists()
    assert not (home / "pile.toml").exists()


def test_a_copy_links_at_the_version_it_started_from(
    run: RunCli, repo: Path, alpha: Path, home: Path
) -> None:  # OLI-511 AC-1
    first = git(repo, "rev-parse", "HEAD")
    second = commit(repo, {"skills/alpha/SKILL.md": UPSTREAM_2}, when=SECOND_DAY)

    result = link(run, alpha, "--at", first[:12])

    assert result.code == OK, result.err
    m = Manifest.load(home / "pile.toml")
    assert sources.get(m, "acme/skills").version == first
    [record] = snapshots.for_source(m, "acme/skills")
    assert record.version == first
    assert result.out.splitlines()[0] == (
        f"Added 'acme/skills' from acme/skills at version {first[:12]}, license MIT:"
    )
    lineage = run("lineage", "alpha").out.splitlines()
    assert "  Steps: from alpha, edited" in lineage
    assert "  Next moves: from alpha, unchanged" in lineage
    status = run("status").out.splitlines()
    assert status[:3] == [
        f"acme/skills: version {first[:12]} to {second[:12]}, 1 update card",
        "  alpha, Next moves: changed upstream",
        "    You have not edited this section in your remix.",
    ]


@pytest.mark.parametrize(
    ("day", "second"),
    [
        pytest.param("2026-11-24", False, id="between-two-versions"),
        pytest.param("2026-11-20", False, id="the-day-of-a-version-counts-whole"),
        pytest.param("2026-12-01", True, id="the-day-of-the-newer-version"),
        pytest.param("2027-01-01", True, id="after-the-newest"),
    ],
)
def test_at_takes_a_day_and_links_at_the_newest_version_by_then(
    run: RunCli, repo: Path, alpha: Path, home: Path, day: str, second: bool
) -> None:  # OLI-511 AC-2
    versions = [
        git(repo, "rev-parse", "HEAD"),
        commit(repo, {"skills/alpha/SKILL.md": UPSTREAM_2}, when=SECOND_DAY),
    ]
    expected = versions[second]

    result = link(run, alpha, "--at", day)

    assert result.code == OK, result.err
    assert sources.get(Manifest.load(home / "pile.toml"), "acme/skills").version == expected
    assert result.out.splitlines()[0] == (
        f"Added 'acme/skills' from acme/skills at version {expected[:12]} "
        f"(the newest on or before {day}), license MIT:"
    )


@pytest.mark.parametrize(
    ("given", "said"),
    [
        pytest.param("a" * 12, f"acme/skills has no version '{'a' * 12}'.", id="no-such-version"),
        pytest.param("yesterday", "'yesterday' is not a version or a day.", id="a-word"),
        pytest.param("abc1234", "'abc1234' is not a version or a day.", id="too-few-characters"),
        pytest.param("2026-13-40", "'2026-13-40' is not a real day.", id="not-a-real-day"),
        pytest.param(
            "2026-11-19",
            "acme/skills had no version on or before 2026-11-19.",
            id="a-day-before-the-first-version",
        ),
    ],
)
def test_a_bad_at_is_refused_and_adds_nothing(
    run: RunCli, repo: Path, alpha: Path, home: Path, given: str, said: str
) -> None:  # OLI-511 AC-3
    commit(repo, {"skills/alpha/SKILL.md": UPSTREAM_2}, when=SECOND_DAY)

    result = link(run, alpha, "--at", given)

    assert result.code == REFUSED
    assert said in result.err
    assert result.err.rstrip().endswith("Nothing was added.")
    assert not (home / "pile.toml").exists()
    assert not (home / "snapshots").exists()
    assert not (home / "remixes").exists()


def test_at_that_could_mean_two_versions_is_refused(
    run: RunCli, repo: Path, alpha: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # OLI-511 AC-3
    monkeypatch.setattr(
        GitHubAdapter, "resolve", lambda self, repo, given: ["a" * 40, "a" * 39 + "b"]
    )

    result = link(run, alpha, "--at", "a" * 12)

    assert result.code == REFUSED
    assert f"More than one version of acme/skills starts with '{'a' * 12}'; give more." in (
        result.err
    )
    assert not (home / "pile.toml").exists()


def test_at_a_version_before_the_skill_existed_is_refused(
    run: RunCli, pair: Path, beta: Path, home: Path, upstreams: Path
) -> None:  # OLI-511 AC-3
    first = git(pair, "rev-parse", "HEAD")
    commit(pair, {"skills/gamma/SKILL.md": BETA.replace("beta", "gamma")}, when=SECOND_DAY)
    gamma = make_skill_text(beta.parent / "gamma", BETA.replace("beta", "gamma"))

    result = link_pair(run, gamma, "--at", first[:12])

    assert result.code == REFUSED
    assert (
        f"No skill at skills/gamma of acme/pair at version {first[:12]}: no folder there holds"
        in result.err
    )
    assert not (home / "pile.toml").exists()


def test_an_upstream_that_cannot_be_read_for_a_day_adds_nothing(
    run: RunCli, alpha: Path, home: Path
) -> None:
    result = run(
        "add", "--path", str(alpha), "--from", "acme/gone/skills/alpha", "--at", "2026-11-24"
    )

    assert result.code == REFUSED
    assert "Could not read acme/gone" in result.err
    assert result.err.rstrip().endswith("Nothing was added.")
    assert not (home / "pile.toml").exists()


def test_a_second_skill_joins_the_source_at_the_sources_version(
    run: RunCli, pair: Path, alpha: Path, beta: Path, home: Path
) -> None:  # OLI-511 AC-6
    first = git(pair, "rev-parse", "HEAD")
    assert link_pair(run, alpha).code == OK
    moved_on(pair)

    result = link_pair(run, beta)

    assert result.code == OK, result.err
    m = Manifest.load(home / "pile.toml")
    [source] = sources.all(m)
    assert (source.name, source.version) == ("acme/pair", first)
    by_skill = {r.skill: r for r in snapshots.for_source(m, "acme/pair")}
    assert by_skill["beta"].version == first
    assert (Store(home).get(by_skill["beta"].id) / "SKILL.md").read_text() == BETA
    assert remixes.get(m, home, "beta").source == "acme/pair"
    assert result.out.splitlines()[:2] == [
        f"Joined 'acme/pair', which is at version {first[:12]}:",
        f"  beta  {by_skill['beta'].id}",
    ]
    assert run("lineage", "beta").out.splitlines()[1:] == [
        "  frontmatter: from beta, unchanged",
        "  Steps: from beta, unchanged",
    ]


def test_at_must_agree_with_the_source_being_joined(
    run: RunCli, pair: Path, alpha: Path, beta: Path, home: Path
) -> None:  # OLI-511 AC-8
    first = git(pair, "rev-parse", "HEAD")
    assert link_pair(run, alpha).code == OK
    second = moved_on(pair)

    refused = link_pair(run, beta, "--at", second[:12])
    by_version = link_pair(run, beta, "--at", first[:12])
    by_day = link_pair(run, beta, "--at", "2026-11-24", "--as", "beta-again")

    assert refused.code == REFUSED
    assert refused.err == (
        f"'acme/pair' is at version {first[:12]}, and every skill linked to a source shares "
        f"its version; --at '{second[:12]}' is version {second[:12]}. Leave --at out to link "
        "at the source's version, or give this link its own source with --name. "
        "Nothing was added.\n"
    )
    assert by_version.code == OK, by_version.err
    assert by_day.code == OK, by_day.err
    assert recorded(home) == (["acme/pair"], ["alpha", "beta", "beta-again"], ["alpha", "beta"])


@pytest.mark.parametrize("held_by", ["a-local-folder", "another-repo"])
def test_a_name_held_by_something_else_is_still_refused(
    run: RunCli, repo: Path, pair: Path, beta: Path, home: Path, tmp_path: Path, held_by: str
) -> None:  # OLI-511 AC-9
    if held_by == "a-local-folder":
        make_skill(tmp_path / "pack", "local")
        assert run("add", "--path", str(tmp_path / "pack"), "--name", "taken").code == OK
    else:
        assert run("add", "acme/skills", "--name", "taken").code == OK
    before = recorded(home)

    result = link_pair(run, beta, "--name", "taken")

    assert result.code == REFUSED
    assert "A source named 'taken' is already recorded. Choose another name." in result.err
    assert recorded(home) == before
    assert not (home / "remixes").exists()


def test_two_folders_of_one_name_cannot_share_a_source(
    run: RunCli, pair: Path, alpha: Path, home: Path
) -> None:  # OLI-511, found while building: a source knows its skills by name
    commit(pair, {"more/alpha/SKILL.md": UPSTREAM})
    assert link_pair(run, alpha).code == OK
    before = recorded(home)

    result = run(
        "add", "--path", str(alpha), "--from", "acme/pair/more/alpha", "--as", "other-alpha"
    )

    assert result.code == REFUSED
    assert result.err == (
        "'acme/pair' already holds a skill named 'alpha', from skills/alpha. Give this link "
        "its own source with --name. Nothing was added.\n"
    )
    assert recorded(home) == before
    assert not (home / "remixes" / "other-alpha").exists()


def test_joining_a_compared_source_makes_moving_on_wait_for_a_new_status(
    run: RunCli, pair: Path, alpha: Path, beta: Path, home: Path
) -> None:  # OLI-511 AC-10 and AC-11
    first = git(pair, "rev-parse", "HEAD")
    assert link_pair(run, alpha).code == OK
    second = moved_on(pair)
    assert run("status").code == OK
    assert run("rule", "alpha", "Next moves", "ignore", "--note", "mine is fine").code == OK

    assert link_pair(run, beta).code == OK
    waiting = run("advance", "acme/pair")
    status = run("status").out.splitlines()

    assert waiting.code == REFUSED
    assert "No update cards are waiting for source 'acme/pair'." in waiting.err
    assert sources.get(Manifest.load(home / "pile.toml"), "acme/pair").version == first
    assert status[0] == f"acme/pair: version {first[:12]} to {second[:12]}, 2 update cards"
    assert [line for line in status if not line.startswith("    ")] == [
        status[0],
        "  alpha, Next moves: changed upstream",
        "  beta, Steps: changed upstream",
        "  1 changed file feeds nothing of yours. 'compostskills status --all' lists them.",
    ]
    assert status[status.index("  alpha, Next moves: changed upstream") + 1] == (
        "    Ruled: ignore."
    )
    assert run("status", "--all").out.splitlines()[-2:] == [
        "  Changes that feed nothing of yours:",
        "    README.md",
    ]
    assert run("rule", "beta", "Steps", "adopt", "--note", "take it").code == OK
    assert run("advance", "acme/pair").code == OK
    assert sources.get(Manifest.load(home / "pile.toml"), "acme/pair").version == second


def test_a_join_that_fails_to_save_leaves_the_source_as_it_was(
    run: RunCli,
    pair: Path,
    alpha: Path,
    beta: Path,
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # OLI-511 AC-12
    assert link_pair(run, alpha).code == OK
    moved_on(pair)
    assert run("status").code == OK
    before = (home / "pile.toml").read_bytes()
    stored = sorted(p.parent.name for p in (home / "snapshots").rglob("SKILL.md"))

    def save(self: Manifest) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Manifest, "save", save)

    result = link_pair(run, beta)

    assert (result.code, result.err) == (
        REFUSED,
        "compostskills stopped: no space left on device. Free some space, then try again.\n",
    )

    assert (home / "pile.toml").read_bytes() == before
    assert pending.get(Manifest.load(home / "pile.toml"), "acme/pair") is not None
    assert not (home / "remixes" / "beta").exists()
    assert sorted(p.parent.name for p in (home / "snapshots").rglob("SKILL.md")) == stored


@pytest.fixture
def joined_then_blocked(
    run: RunCli, pair: Path, alpha: Path, home: Path
) -> tuple[bytes, list[str]]:
    """alpha linked from acme/pair, and what the compostskills folder holds before beta joins."""
    assert link_pair(run, alpha).code == OK
    stored = sorted(p.parent.name for p in (home / "snapshots").rglob("SKILL.md"))
    return (home / "pile.toml").read_bytes(), stored


@pytest.mark.parametrize(
    ("error", "said"),
    [
        pytest.param(
            PermissionError(13, "Permission denied"),
            "permission denied. Check that you can read and write there, then try again.",
            id="no-permission",
        ),
        pytest.param(  # OLI-516 AC-3
            OSError(28, "No space left on device"),
            "no space left on device. Free some space there, then try again.",
            id="no-space",
        ),
    ],
)
def test_a_join_that_cant_save_says_why_in_one_line(
    run: RunCli,
    beta: Path,
    home: Path,
    joined_then_blocked: tuple[bytes, list[str]],
    monkeypatch: pytest.MonkeyPatch,
    error: OSError,
    said: str,
) -> None:  # OLI-516 AC-1
    made = tempfile.mkstemp

    def mkstemp(prefix: str, dir: Path) -> tuple[int, str]:
        if Path(dir) == home:  # where pile.toml is saved, as the computer refuses it
            raise type(error)(error.errno, error.strerror, str(Path(dir) / f"{prefix}x1y2"))
        return made(prefix=prefix, dir=dir)

    monkeypatch.setattr(tempfile, "mkstemp", mkstemp)

    result = link_pair(run, beta)

    assert (result.code, result.err) == (REFUSED, f"Can't use {home}: {said}\n")
    before, stored = joined_then_blocked
    assert (home / "pile.toml").read_bytes() == before
    assert not (home / "remixes" / "beta").exists()
    assert sorted(p.parent.name for p in (home / "snapshots").rglob("SKILL.md")) == stored
    assert not [p for p in home.rglob(".*") if p.name.startswith((".pile", ".incoming-"))]


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write a read-only folder")
def test_a_join_into_a_read_only_folder_says_why_in_one_line(
    run: RunCli, beta: Path, home: Path, joined_then_blocked: tuple[bytes, list[str]]
) -> None:  # OLI-516 AC-1, for real
    before, stored = joined_then_blocked
    folders = [home, *(p for p in home.rglob("*") if p.is_dir())]
    for folder in folders:
        folder.chmod(0o555)
    try:
        result = link_pair(run, beta)
    finally:
        for folder in folders:
            folder.chmod(0o755)

    assert (result.code, result.err) == (  # storing the snapshot is the first write
        REFUSED,
        f"Can't use {home / 'snapshots'}: permission denied. Check that you can read and write "
        "there, then try again.\n",
    )
    assert (home / "pile.toml").read_bytes() == before
    assert not (home / "remixes" / "beta").exists()
    assert sorted(p.parent.name for p in (home / "snapshots").rglob("SKILL.md")) == stored


@pytest.mark.parametrize(
    "bug",
    [
        pytest.param(RuntimeError("a bug"), id="not-a-file-error"),
        pytest.param(FileNotFoundError(2, "No such file or directory", "/x"), id="a-wrong-path"),
        pytest.param(BrokenPipeError(32, "Broken pipe"), id="a-closed-pipe"),
    ],
)
def test_an_error_that_is_not_the_computers_still_shows_its_traceback(
    run: RunCli,
    beta: Path,
    joined_then_blocked: tuple[bytes, list[str]],
    monkeypatch: pytest.MonkeyPatch,
    bug: Exception,
) -> None:  # OLI-516 AC-4
    def save(self: Manifest) -> None:
        raise bug

    monkeypatch.setattr(Manifest, "save", save)

    with pytest.raises(type(bug)):
        link_pair(run, beta)
