"""`compostskills add --path <folder> --from owner/repo/<path>`: where a loose skill came from."""

import os
from pathlib import Path

import pytest

from compostskills import remixes, snapshots, sources
from compostskills.commands import add as add_module
from compostskills.errors import OK, REFUSED
from compostskills.manifest import Manifest
from compostskills.store import Store
from tests.conftest import RunCli, make_skill, tree_state
from tests.fixtures.repos import MIT, commit, git, make_repo

FRONT = "---\nname: alpha\ndescription: alpha skill\n---\n"
UPSTREAM = FRONT + "Read me first.\n# Steps\nDo it.\n# Next moves\nThen.\n# Their extra\nX.\n"
LOCAL = FRONT + "Read me first.\n# Steps\nDo it my way.\n# Next moves\nThen.\n# My notes\nMine.\n"


@pytest.fixture
def upstreams(tmp_path: Path) -> Path:
    return tmp_path / "upstreams"


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return tmp_path / "cs-home"


@pytest.fixture
def run(run_cli: RunCli, home: Path, upstreams: Path) -> RunCli:
    def run_in_home(*argv: str):
        return run_cli(
            *argv,
            env={
                "COMPOSTSKILLS_HOME": str(home),
                "COMPOSTSKILLS_GITHUB_BASE": f"file://{upstreams}",
                "PATH": os.environ["PATH"],
            },
        )

    return run_in_home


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
    )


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
        "  Their extra: from alpha, no longer in your remix",
        "  My notes: yours",
        "  file:notes.md: yours",
        "  file:run.sh: from alpha, unchanged",
    ]


def test_the_source_can_take_another_name(run: RunCli, repo: Path, alpha: Path, home: Path) -> None:
    assert run("add", "acme/skills").code == OK

    refused = link(run, alpha)
    named = link(run, alpha, "--name", "acme-again")

    assert refused.code == REFUSED
    assert "A source named 'acme/skills' is already recorded" in refused.err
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

    with pytest.raises(OSError, match="No space left"):
        link(run, alpha)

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
    fetch = add_module._fetch

    def fetch_then_swap(*args, **kwargs):
        fetched = fetch(*args, **kwargs)
        (alpha / "notes.md").unlink()
        (alpha / "notes.md").symlink_to(tmp_path / "secret")
        return fetched

    monkeypatch.setattr(add_module, "_fetch", fetch_then_swap)

    result = link(run, alpha)

    assert result.code == REFUSED
    assert "notes.md points outside the skill folder" in result.err
    assert not (home / "remixes" / "alpha").exists()
    assert not (home / "pile.toml").exists()
