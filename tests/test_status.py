"""`compostskills status`: update cards for what changed upstream of a remix, and the rest."""

import shutil
from pathlib import Path

import pytest

from compostskills import drift, pending, snapshots, sources
from compostskills.errors import OK, PARTIAL, REFUSED, Refusal
from compostskills.manifest import Manifest
from compostskills.store import SnapshotId, Store
from tests.conftest import OldGit, RunCli, make_skill
from tests.fixtures.acme import DIFF_HEAD, SKILL_X, SKILL_Y, acme, moved, ok, status, v
from tests.fixtures.repos import MIT, commit, git, make_repo


@pytest.fixture
def repo(upstreams: Path, run: RunCli, tmp_path: Path) -> Path:
    """acme/skills at V1, brought in, with remix `myx` of `x`; and a local source with a remix."""
    return acme(upstreams, run, tmp_path)


@pytest.mark.parametrize(
    ("mine", "edited"),
    [
        ("# Steps\nDo it.\n", False),
        ("# Steps\nDo it my way.\n", True),
        ("", True),
        ("# Mine\nSomething else of my own.\n", True),  # OLI-516 AC-7
    ],
    ids=["not-edited", "edited", "removed-from-the-remix", "replaced-by-one-of-your-own"],
)
def test_a_changed_section_that_fed_a_remix_is_one_card(
    run: RunCli, repo: Path, home: Path, mine: str, edited: bool
) -> None:  # AC-19
    v1 = v(repo)
    v2 = commit(repo, {"skills/x/SKILL.md": SKILL_X.replace("Do it.", "Do it twice.")})
    remixed = home / "remixes" / "myx" / "SKILL.md"
    remixed.write_text(remixed.read_text().replace("# Steps\nDo it.\n", mine))

    shown = status(run)

    assert shown == [
        moved(v1, v2, "1 update card"),
        "  myx, Steps: changed upstream",
        f"    You {'have' if edited else 'have not'} edited this section in your remix.",
        *DIFF_HEAD,
        "    @@ -1,2 +1,2 @@",
        "     # Steps",
        "    -Do it.",
        "    +Do it twice.",
        "pack: no upstream to watch",
    ]
    m = Manifest.load(home / "pile.toml")
    found = pending.get(m, "acme/skills")
    assert found is not None
    assert (found.source, found.version, sorted(found.snapshots)) == ("acme/skills", v2, ["x", "y"])
    at_v2 = Store(home).get(found.snapshots["x"])
    assert (at_v2 / "SKILL.md").read_text() == SKILL_X.replace("Do it.", "Do it twice.")
    [y_at_v1] = [r for r in snapshots.for_source(m, "acme/skills") if r.skill == "y"]
    assert found.snapshots["y"] == y_at_v1.id
    # Nothing moves on until the person rules and advances: the source stays at V1.
    assert sources.get(m, "acme/skills").version == v1
    assert len(snapshots.for_source(m, "acme/skills")) == 2
    assert status(run) == shown


def test_changes_that_feed_no_remix_are_listed_once_without_a_card(
    run: RunCli, repo: Path
) -> None:  # AC-20
    v1 = v(repo)
    (repo / "latest").symlink_to("README.md")
    v2 = commit(
        repo,
        {
            "skills/y/SKILL.md": SKILL_Y.replace("Why.", "Why not."),
            "README.md": "More skills.\n",
            "docs/new.md": "New.\n",
            "skills/x.md": "Beside x, not in it.\n",
            ".DS_Store": "junk\n",
            "skills/x/later.md": "A section for later.\n",  # inside x: a card, not listed here
        },
    )

    card = [
        moved(v1, v2, "1 update card"),
        "  myx, later.md: new in upstream",
        *DIFF_HEAD,
        "    @@ -0,0 +1 @@",
        "    +A section for later.",
    ]
    assert status(run) == [
        *card,
        "  5 changed files feed nothing of yours. 'compostskills status --all' lists them.",
        "pack: no upstream to watch",
    ]
    listed = run("status", "--all")  # OLI-611 AC-1
    assert listed.code == OK, listed.err
    assert listed.out.splitlines() == [
        *card,
        "  Changes that feed nothing of yours:",
        "    README.md",
        "    docs/new.md",
        "    latest",
        "    skills/x.md",
        "    skills/y/SKILL.md",
        "pack: no upstream to watch",
    ]


def test_a_remix_of_the_whole_repo_leaves_nothing_that_feeds_nothing(
    run: RunCli, upstreams: Path
) -> None:
    solo = make_repo(upstreams, "acme/solo", {"LICENSE": MIT, "SKILL.md": SKILL_Y})
    ok(run, "add", "acme/solo")
    ok(run, "remix", "solo", "--as", "mysolo")
    v1 = v(solo)
    v2 = commit(solo, {"extra.md": "More.\n"})

    assert status(run) == [
        f"acme/solo: version {v1[:12]} to {v2[:12]}, 1 update card",
        "  mysolo, extra.md: new in upstream",
        "    --- solo as your remix took it",
        "    +++ solo upstream now",
        "    @@ -0,0 +1 @@",
        "    +More.",
    ]


@pytest.mark.parametrize(
    ("change", "executable", "card"),
    [
        (
            {"skills/x/run.sh": "echo bye\n"},
            {"skills/x/run.sh"},
            [
                "  myx, run.sh: changed upstream",
                "    You have not edited this section in your remix.",
                "    Adds or changes code: run.sh",
                "    --- x as your remix took it",
                "    +++ x upstream now",
                "    @@ -1 +1 @@",
                "    -echo hi",
                "    +echo bye",
            ],
        ),
        (
            {"skills/x/notes.txt": "plain\n"},
            {"skills/x/notes.txt"},
            [
                "  myx, notes.txt: changed upstream",
                "    You have not edited this section in your remix.",
                "    Adds or changes code: notes.txt",
                "    Whether the file can run changed: it now can.",
            ],
        ),
        (
            {"skills/x/notes.txt": "plainer\n"},
            {"skills/x/notes.txt"},
            [
                "  myx, notes.txt: changed upstream",
                "    You have not edited this section in your remix.",
                "    Adds or changes code: notes.txt",
                "    Whether the file can run changed: it now can.",
                "    --- x as your remix took it",
                "    +++ x upstream now",
                "    @@ -1 +1 @@",
                "    -plain",
                "    +plainer",
            ],
        ),
        (
            {"skills/x/notes.txt": "plainer\n"},
            set(),
            [
                "  myx, notes.txt: changed upstream",
                "    You have not edited this section in your remix.",
                "    --- x as your remix took it",
                "    +++ x upstream now",
                "    @@ -1 +1 @@",
                "    -plain",
                "    +plainer",
            ],
        ),
        (
            {"skills/x/notes.txt": b"\xff\xfe\n"},
            set(),
            [
                "  myx, notes.txt: changed upstream",
                "    You have not edited this section in your remix.",
                "    The file's bytes changed. They are not text, so no lines are shown.",
            ],
        ),
    ],
    ids=[
        "changes-an-executable-file",
        "made-executable",
        "edited-and-made-executable",
        "plain-text-file",
        "not-text",
    ],
)
def test_a_card_for_a_file_names_code(
    run: RunCli, repo: Path, change: dict, executable: set[str], card: list[str]
) -> None:  # AC-21
    v1 = v(repo)
    v2 = commit(repo, change, executable=executable)

    assert status(run) == [moved(v1, v2, "1 update card"), *card, "pack: no upstream to watch"]


def test_each_changed_section_is_its_own_card(run: RunCli, repo: Path) -> None:
    v1 = v(repo)
    v2 = commit(
        repo,
        {
            "skills/x/SKILL.md": SKILL_X.replace("Keep.", "Keep all."),
            "skills/x/notes.txt": "plainer\n",
        },
    )

    shown = status(run)

    assert shown[0] == moved(v1, v2, "2 update cards")
    assert [line for line in shown if line.startswith("  myx")] == [
        "  myx, Notes: changed upstream",
        "  myx, notes.txt: changed upstream",
    ]


def test_a_file_that_can_no_longer_run_is_a_code_change(run: RunCli, repo: Path) -> None:
    v1 = v(repo)
    (repo / "skills/x/run.sh").chmod(0o644)
    v2 = commit(repo, {})

    assert status(run)[1:5] == [
        "  myx, run.sh: changed upstream",
        "    You have not edited this section in your remix.",
        "    Adds or changes code: run.sh",
        "    Whether the file can run changed: it no longer can.",
    ]
    assert status(run)[0] == moved(v1, v2, "1 update card")


@pytest.mark.parametrize(
    ("rel", "added", "executable", "code"),
    [
        ("scripts/setup.txt", True, False, True),
        ("tool.py", True, False, True),
        ("tool.sh", True, False, True),
        ("tool.js", True, False, True),
        ("tool.ts", True, False, True),
        ("run", True, True, True),
        ("run", False, True, True),
        ("notes.md", True, False, False),
        ("tool.py", False, False, False),
        ("scripts/setup.txt", False, False, False),
        ("myscripts/setup.txt", True, False, False),
    ],
    ids=[
        "adds-under-scripts",
        "adds-py",
        "adds-sh",
        "adds-js",
        "adds-ts",
        "adds-executable",
        "changes-executable",
        "adds-plain-file",
        "changes-plain-py",
        "changes-plain-under-scripts",
        "adds-under-another-folder",
    ],
)
def test_what_counts_as_code(rel: str, added: bool, executable: bool, code: bool) -> None:  # AC-21
    assert drift.code_flag(rel, added=added, executable=executable) is code


def test_an_unreachable_upstream_takes_one_line_and_the_rest_still_show(
    run: RunCli, repo: Path, upstreams: Path
) -> None:  # AC-22
    make_repo(upstreams, "acme/other", {"LICENSE": MIT, "skills/o/SKILL.md": SKILL_Y})
    ok(run, "add", "acme/other")
    shutil.rmtree(upstreams / "acme" / "other.git")
    v1 = v(repo)
    v2 = commit(repo, {"skills/x/SKILL.md": SKILL_X.replace("Keep.", "Keep it.")})

    result = run("status")

    assert result.code == PARTIAL
    assert result.out.splitlines() == [
        moved(v1, v2, "1 update card"),
        "  myx, Notes: changed upstream",
        "    You have not edited this section in your remix.",
        *DIFF_HEAD,
        "    @@ -1,2 +1,2 @@",
        "     # Notes",
        "    -Keep.",
        "    +Keep it.",
        "pack: no upstream to watch",
    ]
    [line] = result.err.splitlines()
    assert line.startswith("acme/other: Could not read acme/other: ")


def test_a_git_too_old_to_read_a_new_version_is_named_once(
    run: RunCli, repo: Path, upstreams: Path, home: Path, old_git: OldGit
) -> None:  # OLI-467 AC-1, AC-2
    other = make_repo(upstreams, "acme/other", {"LICENSE": MIT, "z/SKILL.md": SKILL_Y})
    ok(run, "add", "acme/other")
    assert run("status", env=old_git.env).code == OK  # nothing new to read: any git will do
    for moving, path in ((repo, "skills/x/SKILL.md"), (other, "z/SKILL.md")):
        commit(moving, {path: SKILL_X + "More.\n"})
    before = (home / "pile.toml").read_bytes()

    result = run("status", env=old_git.env)

    assert (result.code, result.out) == (REFUSED, "")
    assert "git is version 2.34.1, and reading skills from GitHub needs git 2.41" in result.err
    assert len(result.err.splitlines()) == 1
    assert old_git.times_asked() == 1  # two sources need it, and git is asked once
    assert (home / "pile.toml").read_bytes() == before


def test_every_source_up_to_date(run: RunCli, repo: Path, home: Path) -> None:  # AC-23
    before = _written(home)

    assert status(run) == [
        f"acme/skills: up to date at version {v(repo)[:12]}",
        "pack: no upstream to watch",
    ]
    assert _written(home) == before  # nothing to record or clear


def _written(home: Path) -> tuple[int, int]:
    """Which file pile.toml is, and when it was written: a save replaces the file."""
    found = (home / "pile.toml").stat()
    return found.st_ino, found.st_mtime_ns


def test_a_second_status_on_the_same_upstream_version_writes_nothing(
    run: RunCli, repo: Path, home: Path
) -> None:
    commit(repo, {"README.md": "More.\n"})
    first = status(run)
    before = _written(home)

    assert status(run) == first
    assert _written(home) == before  # the same pending version, already recorded


def test_a_local_folder_has_no_upstream_to_watch(run: RunCli, tmp_path: Path, home: Path) -> None:
    # AC-9
    make_skill(tmp_path / "alpha", "alpha", "# Steps\nGo.\n")
    ok(run, "add", "--path", str(tmp_path / "alpha"))

    assert status(run) == ["alpha: no upstream to watch"]
    m = Manifest.load(home / "pile.toml")
    [source] = sources.all(m)
    assert (source.kind, source.repo, source.version) == ("local", None, None)
    assert len(snapshots.for_source(m, "alpha")) == 1


def test_no_sources_yet(run: RunCli) -> None:
    assert status(run) == ["No sources yet. Bring skills in with 'compostskills add'."]


def _link_out_of_y(repo: Path) -> None:
    (repo / "skills/y/link").symlink_to("../../README.md")


def _y_as_a_link(repo: Path) -> None:
    shutil.rmtree(repo / "skills/y")
    (repo / "skills/y").symlink_to("x")


def _y_as_a_link_to_a_folder_without_a_skill(repo: Path) -> None:
    shutil.rmtree(repo / "skills/y")
    (repo / "skills/y").symlink_to("..")


def _skills_under_a_link(repo: Path) -> None:
    (repo / "skills").rename(repo / "real")
    (repo / "skills").symlink_to("real")


@pytest.mark.parametrize(
    ("make", "why"),
    [
        (_link_out_of_y, "link in skill 'y' points outside the skill folder"),
        (_y_as_a_link, "skill 'y' is a link"),
        (_y_as_a_link_to_a_folder_without_a_skill, "skill 'y' is a link"),
        (_skills_under_a_link, "skill 'x' sits under a link"),
    ],
    ids=[
        "link-out-of-a-skill",
        "skill-is-a-link",
        "skill-is-a-link-to-no-skill",
        "skill-under-a-link",
    ],
)
def test_a_new_version_whose_skills_cant_be_read_is_one_line(
    run: RunCli, repo: Path, home: Path, make, why: str
) -> None:
    make(repo)
    v2 = commit(repo, {})

    assert status(
        run, PARTIAL, [f"acme/skills: Could not read acme/skills: at version {v2[:12]}, {why}."]
    ) == ["pack: no upstream to watch"]
    assert pending.get(Manifest.load(home / "pile.toml"), "acme/skills") is None


def test_skills_the_source_was_not_taken_for_can_hold_anything(run: RunCli, repo: Path) -> None:
    v1 = v(repo)
    (repo / "more").mkdir()
    (repo / "more/w").symlink_to("../skills/y")
    v2 = commit(repo, {"more/x/SKILL.md": SKILL_Y})  # a second skill named x

    assert status(run) == [
        moved(v1, v2, "no update cards"),
        "  2 changed files feed nothing of yours. 'compostskills status --all' lists them.",
        "pack: no upstream to watch",
    ]
    assert run("status", "--all").out.splitlines()[1:4] == [
        "  Changes that feed nothing of yours:",
        "    more/w",
        "    more/x/SKILL.md",
    ]


def test_a_section_gone_upstream_is_a_removed_card_and_a_skill_gone_a_note(
    run: RunCli, repo: Path
) -> None:  # AC-35
    v1 = v(repo)
    v2 = commit(
        repo,
        {"skills/x/SKILL.md": SKILL_X.replace("# Notes\nKeep.\n", ""), "skills/x/run.sh": None},
    )
    assert status(run) == [
        moved(v1, v2, "2 update cards"),
        "  myx, Notes: removed upstream",
        "    You have not edited this section in your remix.",
        *DIFF_HEAD,
        "    @@ -1,2 +0,0 @@",
        "    -# Notes",
        "    -Keep.",
        "  myx, run.sh: removed upstream",  # taking code away adds none
        "    You have not edited this section in your remix.",
        *DIFF_HEAD,
        "    @@ -1 +0,0 @@",
        "    -echo hi",
        "pack: no upstream to watch",
    ]

    v3 = commit(repo, {"skills/x/SKILL.md": None, "skills/x/notes.txt": None})
    assert status(run) == [
        moved(v1, v3, "no update cards"),
        "  x, which remix 'myx' came from, is no longer at skills/x upstream.",
        "pack: no upstream to watch",
    ]


def test_a_remix_from_a_snapshot_the_source_does_not_record_is_one_line(
    run: RunCli, repo: Path, home: Path
) -> None:
    m = Manifest.load(home / "pile.toml")
    m.replace("snapshot", [i for i in m.items("snapshot") if i["skill"] != "x"])
    m.save()
    commit(repo, {"README.md": "Changed.\n"})

    result = run("status")

    assert result.code == PARTIAL
    assert result.out.splitlines() == ["pack: no upstream to watch"]
    [line] = result.err.splitlines()
    assert line.startswith("acme/skills: Remix 'myx' came from snapshot sha256:")
    assert line.endswith("does not record for source 'acme/skills'.")
    assert pending.get(Manifest.load(home / "pile.toml"), "acme/skills") is None


@pytest.mark.parametrize("path", ["../elsewhere", "/elsewhere"], ids=["climbs-out", "absolute"])
def test_a_skill_recorded_outside_its_source_is_one_line(
    run: RunCli, repo: Path, home: Path, path: str
) -> None:
    m = Manifest.load(home / "pile.toml")
    m.replace(
        "snapshot",
        [i | {"path": path} if i["skill"] == "y" else i for i in m.items("snapshot")],
    )
    m.save()
    commit(repo, {"README.md": "Changed.\n"})

    assert status(
        run,
        PARTIAL,
        [f"acme/skills: The skill 'y' is recorded at {path}, which is outside its source."],
    ) == ["pack: no upstream to watch"]


def test_a_pending_version_is_cleared_when_upstream_goes_back(
    run: RunCli, repo: Path, home: Path
) -> None:
    v1 = v(repo)
    commit(repo, {"README.md": "Changed.\n"})
    status(run)
    assert pending.get(Manifest.load(home / "pile.toml"), "acme/skills") is not None
    git(repo, "reset", "--quiet", "--hard", v1)

    assert status(run)[0] == f"acme/skills: up to date at version {v1[:12]}"
    assert pending.get(Manifest.load(home / "pile.toml"), "acme/skills") is None


@pytest.mark.parametrize(
    ("rel", "executable", "code"),
    [
        ("scripts/fetch.txt", False, True),
        ("tool.py", False, True),
        ("go", True, True),
        ("plain.txt", False, False),
    ],
    ids=["adds-under-scripts", "adds-py", "adds-executable", "adds-plain-text"],
)
def test_code_added_to_a_remixed_skill_is_named(
    run: RunCli, repo: Path, rel: str, executable: bool, code: bool
) -> None:  # AC-21 and AC-35, end to end for the rows that add a file
    v1 = v(repo)
    v2 = commit(
        repo, {f"skills/x/{rel}": "run\n"}, executable={f"skills/x/{rel}"} if executable else set()
    )

    assert status(run) == [
        moved(v1, v2, "1 update card"),
        f"  myx, {rel}: new in upstream",
        *([f"    Adds or changes code: {rel}"] if code else []),
        *DIFF_HEAD,
        "    @@ -0,0 +1 @@",
        "    +run",
        "pack: no upstream to watch",
    ]


def test_making_skill_md_executable_is_a_note(run: RunCli, repo: Path) -> None:  # AC-21
    v1 = v(repo)
    v2 = commit(repo, {"skills/x/SKILL.md": SKILL_X}, executable={"skills/x/SKILL.md"})

    assert status(run) == [
        moved(v1, v2, "no update cards"),
        "  x: whether SKILL.md can run changed: it now can. It adds or changes code.",
        "pack: no upstream to watch",
    ]


def test_a_change_to_an_executable_skill_md_names_it_as_code(run: RunCli, repo: Path) -> None:
    v1 = v(repo)
    v2 = commit(
        repo,
        {"skills/x/SKILL.md": SKILL_X.replace("Keep.", "Keep it.")},
        executable={"skills/x/SKILL.md"},
    )

    shown = status(run)

    assert shown[:5] == [
        moved(v1, v2, "1 update card"),
        "  myx, Notes: changed upstream",
        "    You have not edited this section in your remix.",
        "    Adds or changes code: SKILL.md",
        DIFF_HEAD[0],  # the change to whether it can run is the skill's note, not this section's
    ]
    assert shown[-2:] == [
        "  x: whether SKILL.md can run changed: it now can. It adds or changes code.",
        "pack: no upstream to watch",
    ]


@pytest.mark.parametrize(
    ("untaken", "change", "note"),
    [
        (
            "Notes",
            {"skills/x/SKILL.md": SKILL_X.replace("Keep.", "Keep it.")},
            "  x: Notes changed upstream, in a part no remix of yours took.",
        ),
        (
            "file:run.sh",
            {"skills/x/run.sh": "echo bye\n"},
            "  x: run.sh changed upstream, in a part no remix of yours took. "
            "It adds or changes code.",
        ),
        (
            "file:notes.txt",
            {"skills/x/notes.txt": "plainer\n"},
            "  x: notes.txt changed upstream, in a part no remix of yours took. "
            "It adds or changes code.",
        ),
    ],
    ids=["a-section", "an-executable-file", "a-file-made-executable"],
)
def test_a_part_no_remix_took_still_shows(
    run: RunCli, repo: Path, home: Path, untaken: str, change: dict, note: str
) -> None:
    m = Manifest.load(home / "pile.toml")
    m.replace(
        "remix",
        [
            i | {"lineage": [o for o in i["lineage"] if o["source_key"] != untaken]}
            for i in m.items("remix")
        ],
    )
    m.save()
    v1 = v(repo)
    v2 = commit(repo, change, executable={"skills/x/run.sh", "skills/x/notes.txt"})

    assert status(run) == [
        moved(v1, v2, "no update cards"),
        note,
        "pack: no upstream to watch",
    ]


SKILL_R = "---\nname: r\ndescription: r skill\n---\n# Steps\nGo.\n# Notes\nKeep.\n"


@pytest.mark.parametrize(
    ("untaken", "change", "executable", "note"),
    [
        (
            "Notes",
            {"skills/r/SKILL.md": SKILL_R.replace("# Notes\nKeep.\n", "")},
            {"skills/r/SKILL.md"},
            "  r: Notes was removed upstream. It adds or changes code.",
        ),
        (
            "Notes",
            {"skills/r/SKILL.md": SKILL_R.replace("Keep.", "Keep it.")},
            {"skills/r/SKILL.md"},
            "  r: Notes changed upstream, in a part no remix of yours took. "
            "It adds or changes code.",
        ),
        (
            None,
            {"skills/r/SKILL.md": SKILL_R},
            set(),
            "  r: whether SKILL.md can run changed: it no longer can. It adds or changes code.",
        ),
    ],
    ids=[
        "a-section-no-remix-took-removed",
        "a-section-no-remix-took",
        "skill-md-can-no-longer-run",
    ],
)
def test_a_note_on_a_skill_md_that_can_run_names_it_as_code(
    upstreams: Path,
    run: RunCli,
    home: Path,
    untaken: str | None,
    change: dict,
    executable: set[str],
    note: str,
) -> None:  # AC-21 (Q4): SKILL.md can run at both versions, or only at the first
    made = make_repo(
        upstreams,
        "acme/run",
        {"LICENSE": MIT, "skills/r/SKILL.md": SKILL_R},
        executable={"skills/r/SKILL.md"},
    )
    ok(run, "add", "acme/run")
    ok(run, "remix", "r", "--as", "myr")
    m = Manifest.load(home / "pile.toml")
    m.replace(
        "remix",
        [
            i | {"lineage": [o for o in i["lineage"] if o["source_key"] != untaken]}
            for i in m.items("remix")
        ],
    )
    m.save()
    v1 = v(made)
    (made / "skills/r/SKILL.md").chmod(0o644)  # commit marks only `executable` as able to run
    v2 = commit(made, change, executable=executable)

    assert status(run) == [f"acme/run: version {v1[:12]} to {v2[:12]}, no update cards", note]


SID_A = SnapshotId("sha256:" + "a" * 64)
SID_B = SnapshotId("sha256:" + "b" * 64)


def test_a_pending_version_is_one_per_source(tmp_path: Path) -> None:
    m = Manifest.load(tmp_path / "pile.toml")
    pending.record(m, pending.Pending("one", "1" * 40, {"x": SID_A}))
    pending.record(m, pending.Pending("two", "2" * 40, {}))
    pending.record(m, pending.Pending("one", "3" * 40, {"x": SID_B, "y": SID_A}))
    m.save()

    m = Manifest.load(tmp_path / "pile.toml")
    assert pending.get(m, "one") == pending.Pending("one", "3" * 40, {"x": SID_B, "y": SID_A})
    assert pending.get(m, "two") == pending.Pending("two", "2" * 40, {})
    pending.clear(m, "one")
    assert pending.get(m, "one") is None
    assert pending.get(m, "two") is not None


@pytest.mark.parametrize("snaps", [{"x": "not-an-id"}, ["x"]], ids=["bad-id", "not-a-table"])
def test_a_hand_edited_pending_version_is_refused(tmp_path: Path, snaps: object) -> None:
    m = Manifest.load(tmp_path / "pile.toml")
    m.append("pending", {"source": "one", "version": "1" * 40, "snapshots": snaps})

    with pytest.raises(Refusal, match="pending version for 'one' whose snapshots"):
        pending.get(m, "one")


def test_a_section_an_executable_skill_md_gains_or_loses_is_code(
    upstreams: Path, run: RunCli, home: Path
) -> None:  # AC-21, AC-35: an added or removed heading changes what SKILL.md runs
    made = make_repo(
        upstreams,
        "acme/run",
        {"LICENSE": MIT, "skills/r/SKILL.md": SKILL_R},
        executable={"skills/r/SKILL.md"},
    )
    ok(run, "add", "acme/run")
    ok(run, "remix", "r", "--as", "myr")
    mine = home / "remixes" / "myr" / "SKILL.md"
    mine.write_text(mine.read_text().replace("Keep.", "Keep mine."))
    v1 = v(made)
    v2 = commit(
        made,
        {"skills/r/SKILL.md": SKILL_R.replace("# Notes\nKeep.\n", "# Later\nThen.\n")},
        executable={"skills/r/SKILL.md"},
    )

    shown = status(run)

    assert shown[0] == f"acme/run: version {v1[:12]} to {v2[:12]}, 2 update cards"
    assert shown[1:4] == [
        "  myr, Notes: removed upstream",
        "    You have edited this section in your remix.",
        "    Adds or changes code: SKILL.md",
    ]
    later = shown.index("  myr, Later: new in upstream")
    assert shown[later + 1] == "    Adds or changes code: SKILL.md"


def test_a_remix_of_a_skill_that_did_not_change_is_not_read(
    run: RunCli, repo: Path, home: Path
) -> None:
    shutil.rmtree(home / "remixes" / "myx")  # a remix status would refuse to read
    v1 = v(repo)
    v2 = commit(repo, {"README.md": "Changed.\n"})

    assert status(run)[0] == moved(v1, v2, "no update cards")
