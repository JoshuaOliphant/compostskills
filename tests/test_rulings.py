"""`compostskills rule` and `compostskills advance`: a ruling on each card, then moving on."""

import io
import tempfile
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest

from compostskills import lineage, pending, remixes, rulings, snapshots, sources
from compostskills.context import Context
from compostskills.errors import OK, PARTIAL, REFUSED, Refusal
from compostskills.manifest import Manifest
from compostskills.store import Store
from tests.conftest import RunCli, tree_state
from tests.fixtures.acme import SKILL_X, acme, ok, status, v
from tests.fixtures.repos import MIT, commit, git, make_repo

NOTE = "Upstream's wording is clearer."


@pytest.fixture
def repo(upstreams: Path, run: RunCli, tmp_path: Path) -> Path:
    return acme(upstreams, run, tmp_path)


@pytest.fixture
def remixed(home: Path) -> Path:
    return home / "remixes" / "myx"


def manifest(home: Path) -> Manifest:
    return Manifest.load(home / "pile.toml")


def rule(run: RunCli, *argv: str, note: str = NOTE) -> list[str]:
    result = run("rule", *argv, "--note", note)
    assert result.code == OK, result.err
    return result.out.splitlines()


def refused(run: RunCli, *argv: str) -> str:
    result = run(*argv)
    assert result.code == REFUSED
    assert result.out == ""
    return result.err


def snapshot_folders(home: Path) -> set[str]:
    return {p.name for p in (home / "snapshots").iterdir()}


def origins(home: Path, remix: str = "myx") -> dict[str, str]:
    """Each lineage origin of `remix`, by its key, to the snapshot it points at."""
    r = remixes.get(manifest(home), home, remix)
    return {o.key: o.snapshot for o in r.origins}


def pending_x(home: Path) -> str:
    found = pending.get(manifest(home), "acme/skills")
    assert found is not None
    return found.snapshots["x"]


@pytest.mark.parametrize(
    ("ruling", "mine", "did", "after"),
    [
        ("adopt", "Do it.", "Your remix now has upstream's change to it.", "Do it twice."),
        (
            "adapt",
            "Do it my way.",
            "Your remix is unchanged, for you to edit as you see fit.",
            "Do it my way.",
        ),
        ("ignore", "Do it my way.", "Your remix is unchanged.", "Do it my way."),
    ],
)
@pytest.mark.parametrize("replace", [[], ["--replace"]], ids=["plain", "replace"])
def test_a_ruling_is_logged_and_adopt_takes_upstreams_text(
    run: RunCli,
    repo: Path,
    home: Path,
    remixed: Path,
    ruling: str,
    mine: str,
    did: str,
    after: str,
    replace: list[str],
) -> None:  # AC-24; OLI-643 AC-7: --replace with nothing of the person's to replace changes nothing
    commit(repo, {"skills/x/SKILL.md": SKILL_X.replace("Do it.", "Do it twice.")})
    skill_md = remixed / "SKILL.md"
    skill_md.write_text(skill_md.read_text().replace("Do it.", mine))
    skill_md.chmod(0o640)
    status(run)
    old, kept = origins(home)["Steps"], snapshot_folders(home)

    assert rule(run, "myx", "Steps", ruling, *replace) == [
        f"Ruled {ruling} on myx, Steps: changed upstream. {did}",
        "Every card for acme/skills is ruled. Move it on with 'compostskills advance acme/skills'.",
    ]

    [record] = rulings.all(manifest(home))
    assert record.kept is None
    assert (record.remix, record.section, record.kind, record.ruling, record.note) == (
        "myx",
        "Steps",
        "changed",
        ruling,
        NOTE,
    )
    assert (record.old_snapshot, record.new_snapshot) == (old, pending_x(home))
    assert datetime.fromisoformat(record.at).utcoffset() is not None
    assert skill_md.read_text() == SKILL_X.replace("Do it.", after)
    assert snapshot_folders(home) == kept
    assert skill_md.stat().st_mode & 0o777 == 0o640  # adopt keeps the file's own mode
    shown = status(run)
    assert "    Ruled: " + ruling + "." in shown
    assert shown[1:3] == ["  myx, Steps: changed upstream", f"    Ruled: {ruling}."]


def test_a_heading_of_your_own_at_the_end_leaves_the_card_unedited_and_adopt_keeps_it_apart(
    run: RunCli, repo: Path, home: Path, remixed: Path
) -> None:  # OLI-608 AC-1, AC-3
    commit(repo, {"skills/x/SKILL.md": SKILL_X.replace("Keep.", "Hold.")})
    skill_md = remixed / "SKILL.md"
    skill_md.write_text(skill_md.read_text() + "\n## Mine\nMy note.\n")

    shown = status(run)
    assert shown[1:3] == [
        "  myx, Notes: changed upstream",
        "    You have not edited this section in your remix.",
    ]

    rule(run, "myx", "Notes", "adopt")

    assert skill_md.read_text() == SKILL_X.replace("Keep.", "Hold.") + "\n## Mine\nMy note.\n"


def test_adopt_takes_upstreams_ending_when_the_remix_had_no_blank_lines(
    run: RunCli, repo: Path, home: Path, remixed: Path
) -> None:  # OLI-608 AC-3
    commit(repo, {"skills/x/SKILL.md": SKILL_X.replace("Do it.", "Do it twice.\n")})
    skill_md = remixed / "SKILL.md"
    status(run)

    rule(run, "myx", "Steps", "adopt")

    assert skill_md.read_text() == SKILL_X.replace("Do it.", "Do it twice.\n")


def test_moving_on_waits_for_every_card(run: RunCli, repo: Path, home: Path) -> None:  # AC-25
    v1 = v(repo)
    commit(
        repo,
        {"skills/x/SKILL.md": SKILL_X.replace("Do it.", "Do it twice.").replace("Keep.", "Hold.")},
    )
    status(run)

    assert rule(run, "myx", "Steps", "ignore")[1] == "acme/skills has 1 more update card to rule."
    err = refused(run, "advance", "acme/skills")

    assert err.splitlines() == [
        "Source 'acme/skills' still has 1 update card with no ruling:",
        "  myx, Notes: changed upstream",
        "Rule on each with 'compostskills rule <remix> <section> adopt|adapt|ignore "
        '--note "<why>"\'. Nothing was changed.',
    ]
    m = manifest(home)
    assert sources.get(m, "acme/skills").version == v1
    assert pending.get(m, "acme/skills") is not None


def test_the_count_of_cards_left_is_plural(run: RunCli, repo: Path) -> None:
    changed = SKILL_X.replace("Do it.", "Twice.").replace("Keep.", "Hold.")
    commit(repo, {"skills/x/SKILL.md": changed.replace("Read me first.", "Read me.")})
    status(run)

    assert rule(run, "myx", "Steps", "ignore")[1] == "acme/skills has 2 more update cards to rule."
    assert "still has 2 update cards with no ruling" in refused(run, "advance", "acme/skills")


def test_moving_on_after_every_ruling(run: RunCli, repo: Path, home: Path, remixed: Path) -> None:
    v1 = v(repo)  # AC-26
    v2 = commit(repo, {"skills/x/SKILL.md": SKILL_X.replace("Do it.", "Do it twice.")})
    status(run)
    rule(run, "myx", "Steps", "adopt")
    at_v2 = pending_x(home)
    v3 = commit(repo, {"README.md": "Upstream moved on.\n"})  # after status: advance ignores it

    result = run("advance", "acme/skills")

    assert result.code == OK, result.err
    assert result.out.splitlines() == [f"acme/skills is now at version {v2[:12]}."]
    m = manifest(home)
    assert sources.get(m, "acme/skills").version == v2
    assert pending.get(m, "acme/skills") is None
    assert set(origins(home).values()) == {at_v2}
    [record] = [r for r in snapshots.for_source(m, "acme/skills") if r.id == at_v2]
    assert (record.skill, record.path, record.version) == ("x", "skills/x", v2)
    assert len(snapshots.for_source(m, "acme/skills")) == 3  # y did not change: no new record
    r = remixes.get(m, home, "myx")
    assert {e.status for e in lineage.classify(r, Store(home))} == {"unchanged"}
    assert status(run)[0] == f"acme/skills: version {v2[:12]} to {v3[:12]}, no update cards"
    assert v1 != v2


def test_moving_on_with_no_cards_at_all(run: RunCli, repo: Path, home: Path) -> None:
    before = origins(home)
    v2 = commit(repo, {"README.md": "Changed.\n"})
    status(run)

    ok(run, "advance", "acme/skills")

    assert sources.get(manifest(home), "acme/skills").version == v2
    assert origins(home) == before  # x did not change: its origins stay where they were
    assert status(run)[0] == f"acme/skills: up to date at version {v2[:12]}"


def test_a_skill_gone_upstream_keeps_its_origins(run: RunCli, repo: Path, home: Path) -> None:
    before = origins(home)
    commit(repo, {"skills/x/SKILL.md": None})
    status(run)

    ok(run, "advance", "acme/skills")

    assert origins(home) == before


@pytest.mark.parametrize(
    ("change", "cards", "rulings_made", "after"),
    [
        pytest.param(
            {"skills/x/SKILL.md": SKILL_X.replace("# Notes", "# Troubleshooting\nCheck.\n# Notes")},
            ["myx, Troubleshooting: new in upstream"],
            [("Troubleshooting", "adopt")],
            SKILL_X.replace("# Notes", "# Troubleshooting\nCheck.\n# Notes"),
            id="adds-a-heading-after-its-upstream-neighbour",
        ),
        pytest.param(
            {"skills/x/SKILL.md": SKILL_X.replace("# Notes\nKeep.\n", "")},
            ["myx, Notes: removed upstream"],
            [("Notes", "adopt")],
            SKILL_X.replace("# Notes\nKeep.\n", ""),
            id="removes-a-section",
        ),
        pytest.param(
            {"skills/x/SKILL.md": SKILL_X.replace("# Steps", "# How to")},
            ["myx, Steps: removed upstream", "myx, How to: new in upstream"],
            [("Steps", "adopt"), ("How to", "adopt")],
            SKILL_X.replace("# Steps", "# How to"),
            id="a-rename-is-two-cards",
        ),
        pytest.param(
            {"skills/x/SKILL.md": SKILL_X.replace("# Steps", "# How to")},
            ["myx, Steps: removed upstream", "myx, How to: new in upstream"],
            [("How to", "adopt"), ("Steps", "ignore")],
            SKILL_X.replace("# Steps", "# How to\nDo it.\n# Steps"),
            id="each-card-of-a-rename-on-its-own",
        ),
    ],
)
def test_sections_added_or_removed_upstream_are_cards_adopt_applies(
    run: RunCli,
    repo: Path,
    home: Path,
    remixed: Path,
    change: dict,
    cards: list[str],
    rulings_made: list[tuple[str, str]],
    after: str,
) -> None:  # AC-35
    commit(repo, change)
    shown = status(run)
    assert [line[2:] for line in shown if line.startswith("  myx, ")] == cards

    for section, ruling in rulings_made:
        rule(run, "myx", section, ruling)
    ok(run, "advance", "acme/skills")

    assert (remixed / "SKILL.md").read_text() == after
    entries = lineage.classify(remixes.get(manifest(home), home, "myx"), Store(home))
    kept = {"yours"} if ("Steps", "ignore") in rulings_made else set()
    assert {e.status for e in entries} == {"unchanged", *kept}


@pytest.mark.parametrize(
    ("executable", "mode"), [(set(), 0o644), ({"skills/x/scripts/fetch.sh"}, 0o755)]
)
def test_adopting_an_added_file_adds_it(
    run: RunCli, repo: Path, remixed: Path, executable: set[str], mode: int
) -> None:  # AC-35
    commit(repo, {"skills/x/scripts/fetch.sh": "curl it\n"}, executable=executable)
    assert "  myx, scripts/fetch.sh: new in upstream" in status(run)

    assert rule(run, "myx", "scripts/fetch.sh", "adopt")[0].endswith(
        "new in upstream. Your remix now has it."
    )

    added = remixed / "scripts" / "fetch.sh"
    assert added.read_text() == "curl it\n"
    assert added.stat().st_mode & 0o777 == mode


@pytest.mark.parametrize("there", [True, False], ids=["in-the-remix", "already-gone"])
def test_adopting_a_removed_file_removes_it(
    run: RunCli, repo: Path, remixed: Path, there: bool
) -> None:  # AC-35
    if not there:
        (remixed / "notes.txt").unlink()
    commit(repo, {"skills/x/notes.txt": None})
    status(run)

    out = rule(run, "myx", "file:notes.txt", "adopt")

    assert (
        out[0] == "Ruled adopt on myx, notes.txt: removed upstream. It is gone from your remix too."
    )
    assert not (remixed / "notes.txt").exists()


@pytest.mark.parametrize(
    ("mine", "after"),
    [
        pytest.param(
            SKILL_X.replace("# Steps\nDo it.\n", ""),
            SKILL_X.replace("# Steps\nDo it.\n", "") + "# Troubleshooting\nCheck.\n",
            id="neighbour-gone-goes-at-the-end",
        ),
        pytest.param(
            SKILL_X.rstrip("\n"),
            SKILL_X.replace("# Notes", "# Troubleshooting\nCheck.\n# Notes").rstrip("\n"),
            id="no-final-newline-stays-none",
        ),
        pytest.param(None, "# Troubleshooting\nCheck.\n", id="no-skill-md-makes-one"),
    ],
)
def test_where_an_added_heading_goes(
    run: RunCli, repo: Path, remixed: Path, mine: str | None, after: str
) -> None:  # AC-35: after the section before it upstream, or at the end
    skill_md = remixed / "SKILL.md"
    if mine is None:
        skill_md.unlink()
    else:
        skill_md.write_text(mine)
    commit(
        repo,
        {"skills/x/SKILL.md": SKILL_X.replace("# Notes", "# Troubleshooting\nCheck.\n# Notes")},
    )
    status(run)

    rule(run, "myx", "Troubleshooting", "adopt")

    assert skill_md.read_text() == after


def test_an_added_heading_at_the_end_goes_after_a_last_section_with_no_newline(
    run: RunCli, repo: Path, remixed: Path
) -> None:
    skill_md = remixed / "SKILL.md"
    skill_md.write_text(SKILL_X.rstrip("\n"))
    commit(repo, {"skills/x/SKILL.md": SKILL_X + "# More\nLast.\n"})
    status(run)

    rule(run, "myx", "More", "adopt")

    assert skill_md.read_text() == SKILL_X + "# More\nLast.\n"


def test_an_added_section_the_remix_already_has_says_so(
    run: RunCli, repo: Path, remixed: Path
) -> None:
    (remixed / "SKILL.md").write_text(SKILL_X + "# Extra\nMine.\n")
    commit(repo, {"skills/x/SKILL.md": SKILL_X + "# Extra\nTheirs.\n"})

    assert status(run)[1:3] == [
        "  myx, Extra: new in upstream",
        "    Your remix already has a section with this name. Adopt stops if that "
        "would replace text of your own.",
    ]


WAYS_ON = (
    "To take upstream's version anyway, run the same command with --replace: compostskills keeps "
    "a snapshot of your remix first. To keep yours, rule adapt, then work in what you want from "
    "upstream."
)
STEPS_TWICE = {"skills/x/SKILL.md": SKILL_X.replace("Do it.", "Do it twice.")}

# What the person did to one file of the remix, what upstream did, the card's section, what the
# refusal shows, and that file once upstream's version is taken (None: it is gone).
OWN_TEXT = [
    pytest.param(
        "SKILL.md",
        SKILL_X.replace("Do it.", "Do it my way."),
        STEPS_TWICE,
        "Steps",
        ["replace it", " # Steps", "-Do it my way.", "+Do it twice."],
        SKILL_X.replace("Do it.", "Do it twice."),
        id="heading-changed",
    ),
    pytest.param(
        "SKILL.md",
        SKILL_X.replace("Do it.", "Do it my way."),
        {"skills/x/SKILL.md": SKILL_X.replace("# Steps\nDo it.\n", "")},
        "Steps",
        ["take it out", "-# Steps", "-Do it my way."],
        SKILL_X.replace("# Steps\nDo it.\n", ""),
        id="heading-removed",
    ),
    pytest.param(
        "SKILL.md",
        SKILL_X + "# Extra\nMine.\n",
        {"skills/x/SKILL.md": SKILL_X + "# Extra\nTheirs.\n"},
        "Extra",
        ["replace it", " # Extra", "-Mine.", "+Theirs."],
        SKILL_X + "# Extra\nTheirs.\n",
        id="heading-added",
    ),
    pytest.param(
        "notes.txt",
        "plain, and mine\n",
        {"skills/x/notes.txt": "plainer\n"},
        "notes.txt",
        ["replace it", "-plain, and mine", "+plainer"],
        "plainer\n",
        id="file-changed",
    ),
    pytest.param(
        "notes.txt",
        "plain, and mine\n",
        {"skills/x/notes.txt": None},
        "notes.txt",
        ["take it out", "-plain, and mine"],
        None,
        id="file-removed",
    ),
    pytest.param(
        "extra.txt",
        "mine\n",
        {"skills/x/extra.txt": "theirs\n"},
        "extra.txt",
        ["replace it", "-mine", "+theirs"],
        "theirs\n",
        id="file-added",
    ),
]


@pytest.mark.parametrize(("rel", "mine", "change", "section", "shown", "after"), OWN_TEXT)
def test_adopt_stops_before_it_replaces_the_persons_own_text(
    run: RunCli,
    repo: Path,
    home: Path,
    remixed: Path,
    rel: str,
    mine: str,
    change: dict,
    section: str,
    shown: list[str],
    after: str | None,
) -> None:  # OLI-643 AC-1
    (remixed / rel).write_text(mine)
    commit(repo, change)
    status(run)
    before = tree_state(home)

    first, *diff, last = refused(run, "rule", "myx", section, "adopt", "--note", NOTE).splitlines()

    does, *lines = shown
    assert first == (
        f"Refused: remix 'myx' has your own version of {section}, and adopt would {does}. "
        "Nothing was changed."
    )
    assert diff[:2] == [f"--- {section} in your remix", f"+++ {section} after adopt"]
    assert diff[3:] == lines
    assert last == WAYS_ON
    assert tree_state(home) == before  # the remix, the log and the store
    assert rule(run, "myx", section, "adapt")  # the card is still open


@pytest.mark.parametrize(("rel", "mine", "change", "section", "shown", "after"), OWN_TEXT)
def test_replace_takes_upstreams_version_and_keeps_the_remix_as_it_was(
    run: RunCli,
    repo: Path,
    home: Path,
    remixed: Path,
    rel: str,
    mine: str,
    change: dict,
    section: str,
    shown: list[str],
    after: str | None,
) -> None:  # OLI-643 AC-4, AC-5
    (remixed / rel).write_text(mine)
    commit(repo, change)
    status(run)
    before = tree_state(remixed)

    out = rule(run, "myx", section, "adopt", "--replace")

    [record] = rulings.all(manifest(home))
    assert record.kept is not None
    copy = home / "snapshots" / record.kept.removeprefix("sha256:")
    assert out[0].startswith(f"Ruled adopt on myx, {section}: ")
    assert out[1] == f"Your remix as it was before is kept as a snapshot at {copy}."
    file = remixed / rel
    assert (file.read_text() if file.exists() else None) == after
    ok(run, "advance", "acme/skills")
    [record] = rulings.all(manifest(home))
    assert record.kept is not None
    assert tree_state(Store(home).get(record.kept)) == before  # get checks it against its id


@pytest.mark.parametrize(
    ("rel", "mine", "change", "section"),
    [
        pytest.param("SKILL.md", SKILL_X.encode(), STEPS_TWICE, "Steps", id="as-it-came"),
        pytest.param(
            "SKILL.md",
            SKILL_X.replace("Do it.\n", "Do it.\n\n \n").encode(),
            STEPS_TWICE,
            "Steps",
            id="blank-lines-at-its-end",
        ),
        pytest.param(
            "SKILL.md",
            SKILL_X.replace("Do it.", "Do it twice.").encode(),
            STEPS_TWICE,
            "Steps",
            id="already-upstreams-new-text",
        ),
        pytest.param(
            "SKILL.md",
            SKILL_X.replace("\n", "\r\n").encode(),
            STEPS_TWICE,
            "Steps",
            id="other-line-endings",
        ),
        pytest.param(
            "SKILL.md",
            SKILL_X.rstrip("\n").encode(),
            {"skills/x/SKILL.md": SKILL_X.replace("Keep.", "Hold.")},
            "Notes",
            id="no-last-line-break",
        ),
        pytest.param(
            "SKILL.md",
            SKILL_X.replace("# Steps\nDo it.\n", "").encode(),
            STEPS_TWICE,
            "Steps",
            id="taken-out",
        ),
        pytest.param(
            "notes.txt", b"plain", {"skills/x/notes.txt": "plainer\n"}, "notes.txt", id="file"
        ),
        pytest.param(
            "extra.txt", b"new\n", {"skills/x/extra.txt": "new\n"}, "extra.txt", id="file-added"
        ),
        pytest.param(
            "extra.txt", b"", {"skills/x/extra.txt": "new\n"}, "extra.txt", id="an-empty-file"
        ),
        pytest.param(
            "SKILL.md",
            SKILL_X.replace("Read me first.\n", "\n").encode(),
            {"skills/x/SKILL.md": SKILL_X.replace("Read me first.", "Read me.")},
            "intro",
            id="taken-out-but-a-blank-line",
        ),
    ],
)
def test_adopt_goes_ahead_when_nothing_of_the_persons_would_go(
    run: RunCli,
    repo: Path,
    home: Path,
    remixed: Path,
    rel: str,
    mine: bytes,
    change: dict,
    section: str,
) -> None:  # OLI-643 AC-2
    (remixed / rel).write_bytes(mine)
    commit(repo, change)
    status(run)
    kept = snapshot_folders(home)

    rule(run, "myx", section, "adopt")

    now = (remixed / rel).read_text()
    [new] = change.values()
    assert ("Do it twice." in now) if change is STEPS_TWICE else (now == new)
    assert snapshot_folders(home) == kept


@pytest.mark.parametrize("ruling", ["adopt", "ignore"])
@pytest.mark.parametrize(
    ("damaged", "stops"), [(False, False), (True, True)], ids=["known", "damaged"]
)
def test_text_from_an_earlier_ruling_is_upstreams_not_the_persons(
    run: RunCli, repo: Path, home: Path, remixed: Path, ruling: str, damaged: bool, stops: bool
) -> None:  # OLI-643 AC-2: adopted and not moved on yet, or kept by ignoring a change
    changed = SKILL_X.replace("Do it.", "Do it twice.")
    commit(repo, {"skills/x/SKILL.md": changed})
    status(run)
    held = pending_x(home) if ruling == "adopt" else origins(home)["Steps"]
    rule(run, "myx", "Steps", ruling)
    if ruling == "ignore":
        ok(run, "advance", "acme/skills")
    commit(repo, {"skills/x/SKILL.md": SKILL_X.replace("Do it.", "Do it thrice.")})
    status(run)
    if damaged:  # the only version that could say whose the text is
        (home / "snapshots" / held.removeprefix("sha256:") / "SKILL.md").write_text("?")

    result = run("rule", "myx", "Steps", "adopt", "--note", NOTE)

    assert (result.code == REFUSED) is stops, result.err
    assert ("Do it thrice." in (remixed / "SKILL.md").read_text()) is not stops
    assert ("has your own version of Steps" in result.err) is stops


def test_blank_lines_after_text_that_isnt_utf_8_are_not_the_persons_own(
    run: RunCli, repo: Path, remixed: Path
) -> None:  # OLI-643 AC-2
    def with_steps(text: bytes) -> bytes:
        return SKILL_X.encode().replace(b"Do it.\n", text)

    (repo / "skills/x/SKILL.md").write_bytes(with_steps(b"Caf\xe9.\n"))
    commit(repo, {"README.md": "Latin-1 now.\n"})
    status(run)
    rule(run, "myx", "Steps", "adopt")
    ok(run, "advance", "acme/skills")
    (remixed / "SKILL.md").write_bytes(with_steps(b"Caf\xe9.\n\n\n"))
    commit(repo, STEPS_TWICE)
    status(run)

    rule(run, "myx", "Steps", "adopt")

    assert "Do it twice." in (remixed / "SKILL.md").read_text()


@pytest.mark.parametrize(
    ("theirs", "first"),
    [
        pytest.param("# B\na\n## S\ns2\n", ["A", "B"], id="heading-above-renamed"),
        pytest.param("# A\na\n# B\nb\n## S\ns2\n", ["B"], id="heading-put-in-above"),
    ],
)
def test_a_section_whose_place_an_earlier_adopt_changed_is_still_upstreams(
    run: RunCli, upstreams: Path, home: Path, theirs: str, first: list[str]
) -> None:  # OLI-643 AC-2: adopting B turns the remix's untouched "A > S" into "B > S"
    made = make_repo(
        upstreams, "acme/nest", {"LICENSE": MIT, "skills/n/SKILL.md": "# A\na\n## S\ns1\n"}
    )
    ok(run, "add", "acme/nest")
    ok(run, "remix", "n", "--as", "myn")
    commit(made, {"skills/n/SKILL.md": theirs})
    ok(run, "status")

    for section in [*first, "B > S"]:
        rule(run, "myn", section, "adopt")

    assert (home / "remixes" / "myn" / "SKILL.md").read_text() == theirs


def test_a_section_kept_when_its_namesake_was_taken_out_is_not_replaced(
    run: RunCli, upstreams: Path, home: Path
) -> None:  # OLI-643 AC-1: the second "# S" goes by the first one's name once that is gone
    made = make_repo(
        upstreams, "acme/twice", {"LICENSE": MIT, "skills/t/SKILL.md": "# S\na\n# S\nb\n"}
    )
    ok(run, "add", "acme/twice")
    ok(run, "remix", "t", "--as", "myt")
    skill_md = home / "remixes" / "myt" / "SKILL.md"
    skill_md.write_text("# S\nb\n")
    commit(made, {"skills/t/SKILL.md": "# S\na, again\n# S\nb\n"})
    ok(run, "status")

    assert "-b" in refused(run, "rule", "myt", "S", "adopt", "--note", NOTE).splitlines()
    assert skill_md.read_text() == "# S\nb\n"


def test_the_refusal_prints_no_bytes_of_a_file_that_isnt_text(
    run: RunCli, repo: Path, remixed: Path
) -> None:  # OLI-643 AC-3
    (remixed / "notes.txt").write_bytes(b"\xff\xfe mine")
    commit(repo, {"skills/x/notes.txt": "plainer\n"})
    status(run)

    assert refused(run, "rule", "myx", "notes.txt", "adopt", "--note", NOTE).splitlines()[1:] == [
        "The file's bytes changed. They are not text, so no lines are shown.",
        WAYS_ON,
    ]


@pytest.mark.parametrize(
    ("mine", "mode", "theirs", "runs", "after", "after_mode"),
    [
        pytest.param("plain\n", 0o755, "plainer\n", False, "plainer\n", 0o755, id="mine-runs"),
        pytest.param("mine\n", 0o644, "plain\n", True, "mine\n", 0o755, id="only-running-changed"),
        pytest.param("plain\n", 0o644, "plainer\n", True, "plainer\n", 0o755, id="both-changed"),
    ],
)
def test_adopt_takes_only_what_upstream_changed_in_a_file(
    run: RunCli,
    repo: Path,
    remixed: Path,
    mine: str,
    mode: int,
    theirs: str,
    runs: bool,
    after: str,
    after_mode: int,
) -> None:  # OLI-643 AC-8
    notes = remixed / "notes.txt"
    notes.write_text(mine)
    notes.chmod(mode)
    path = "skills/x/notes.txt"
    commit(repo, {path: theirs}, executable={path} if runs else set())
    status(run)

    rule(run, "myx", "notes.txt", "adopt")

    assert (notes.read_text(), notes.stat().st_mode & 0o777) == (after, after_mode)


RUN = {"skills/x/notes.txt"}


@pytest.mark.parametrize(
    ("steps", "after", "after_mode"),
    [
        pytest.param(
            [("plain\n", True, "ignore", None), ("two\n", True, "adopt", None)],
            "two\n",
            0o644,
            id="an-ignored-run-setting-stays-ignored",
        ),
        pytest.param(
            [("two\n", False, "ignore", None), ("two\n", True, "adopt", None)],
            "plain\n",
            0o755,
            id="ignored-text-stays-ignored",
        ),
        pytest.param(
            [("two\n", False, "adopt", 0o755), ("three\n", False, "adopt", None)],
            "three\n",
            0o755,
            id="made-runnable-after-an-adopt",
        ),
        pytest.param(
            [("two\n", False, "adopt", 0o600), ("three\n", False, "adopt", None)],
            "three\n",
            0o600,
            id="kept-private",
        ),
    ],
)
def test_adopt_leaves_what_earlier_rulings_settled(
    run: RunCli,
    repo: Path,
    remixed: Path,
    steps: list[tuple[str, bool, str, int | None]],
    after: str,
    after_mode: int,
) -> None:  # OLI-643 AC-8, over two rounds with a move on between them
    notes = remixed / "notes.txt"
    for text, runs, ruling, mode in steps:
        commit(repo, {"skills/x/notes.txt": text}, executable=RUN if runs else set())
        status(run)
        rule(run, "myx", "notes.txt", ruling)
        ok(run, "advance", "acme/skills")
        if mode is not None:
            notes.chmod(mode)

    assert (notes.read_text(), notes.stat().st_mode & 0o777) == (after, after_mode)


@pytest.mark.parametrize("damaged", [False, True], ids=["known", "damaged"])
def test_a_file_adopted_but_not_moved_on_takes_upstreams_next_version_whole(
    run: RunCli, repo: Path, home: Path, remixed: Path, damaged: bool
) -> None:  # OLI-643 AC-2, AC-8: V1 to V3 changed the text only, but V2 made it run
    notes = remixed / "notes.txt"
    commit(repo, {"skills/x/notes.txt": "between\n"})
    status(run)
    rule(run, "myx", "notes.txt", "ignore")
    commit(repo, {"skills/x/notes.txt": "two\n"}, executable=RUN)
    status(run)
    rule(run, "myx", "notes.txt", "adopt")
    if damaged:
        held = home / "snapshots" / pending_x(home).removeprefix("sha256:")
        (held / "notes.txt").write_text("?")
    (repo / "skills/x/notes.txt").chmod(0o644)
    commit(repo, {"skills/x/notes.txt": "three\n", **STEPS_TWICE})
    status(run)
    rule(run, "myx", "Steps", "adopt")  # a later ruling, on another section

    result = run("rule", "myx", "notes.txt", "adopt", "--note", NOTE)

    state = (notes.read_text(), notes.stat().st_mode & 0o777)
    if damaged:  # nothing can say the text is upstream's
        assert (result.code, state) == (REFUSED, ("two\n", 0o755))
        assert "has your own version of notes.txt" in result.err
    else:
        assert (result.code, state) == (OK, ("three\n", 0o644))


@pytest.mark.parametrize(
    ("rel", "steps", "mine", "after_mode"),
    [
        pytest.param(
            "notes.txt", [("plain\n", 0o755, "ignore")], 0o755, 0o755, id="made-runnable-by-hand"
        ),
        pytest.param(
            "new.txt",
            [("one\n", 0o755, "adopt"), ("two\n", 0o755, "ignore")],
            None,
            0o644,
            id="adopted-before-the-ignored-one",
        ),
    ],
)
def test_an_ignored_version_is_not_where_the_file_came_from(
    run: RunCli,
    repo: Path,
    remixed: Path,
    rel: str,
    steps: list[tuple[str, int, str]],
    mine: int | None,
    after_mode: int,
) -> None:  # OLI-643 AC-2, AC-8, over several rounds with no move on
    theirs = repo / "skills/x" / rel
    for text, mode, ruling in [*steps, ("last\n", 0o644, "adopt")]:
        if theirs.exists():
            theirs.chmod(mode)
        commit(
            repo, {f"skills/x/{rel}": text}, executable={f"skills/x/{rel}"} if mode & 1 else set()
        )
        status(run)
        if ruling == "adopt" and mine is not None:
            (remixed / rel).chmod(mine)
        rule(run, "myx", rel, ruling)

    file = remixed / rel
    assert (file.read_text(), file.stat().st_mode & 0o777) == ("last\n", after_mode)


def test_the_refusal_says_when_the_file_would_become_able_to_run(
    run: RunCli, repo: Path, remixed: Path
) -> None:  # OLI-643 AC-1
    (remixed / "notes.txt").write_text("mine\n")
    commit(repo, {"skills/x/notes.txt": "plainer\n"}, executable=RUN)
    status(run)

    shown = refused(run, "rule", "myx", "notes.txt", "adopt", "--note", NOTE).splitlines()

    assert shown[1] == "Whether the file can run changed: it now can."
    assert {"-mine", "+plainer"} <= set(shown)


def test_an_added_file_that_would_stop_the_persons_from_running_is_refused(
    run: RunCli, repo: Path, remixed: Path
) -> None:  # OLI-643 AC-1: the same text, but the person's can run
    (remixed / "go.sh").write_text("echo go\n")
    (remixed / "go.sh").chmod(0o755)
    commit(repo, {"skills/x/go.sh": "echo go\n"})
    status(run)

    assert refused(run, "rule", "myx", "go.sh", "adopt", "--note", NOTE).splitlines()[1:] == [
        "Whether the file can run changed: it no longer can.",
        WAYS_ON,
    ]


@pytest.mark.parametrize(
    ("ruling", "writes", "has_origin"),
    [
        pytest.param("adopt", False, True, id="adopt"),
        pytest.param("adapt", True, True, id="adapt-then-written"),
        pytest.param("adapt", False, False, id="adapt-not-written"),
        pytest.param("ignore", False, False, id="ignore"),
    ],
)
def test_an_added_section_gains_an_origin_once_the_remix_has_it(
    run: RunCli, repo: Path, home: Path, remixed: Path, ruling: str, writes: bool, has_origin: bool
) -> None:
    ok(run, "remix", "y", "--as", "myy")
    of_y = origins(home, "myy")
    commit(repo, {"skills/x/SKILL.md": SKILL_X + "# More\nLast.\n"})
    status(run)
    rule(run, "myx", "More", ruling)
    if writes:
        skill_md = remixed / "SKILL.md"
        skill_md.write_text(skill_md.read_text() + "# More\nMine.\n")
    at_v2 = pending_x(home)

    ok(run, "advance", "acme/skills")

    found = origins(home)
    assert ("More" in found) is has_origin
    assert set(found.values()) == {at_v2}
    assert origins(home, "myy") == of_y  # a ruling on myx's card gives myy nothing


@pytest.mark.parametrize(("ruling", "has_origin"), [("adopt", True), ("ignore", False)])
def test_ignoring_an_added_section_the_remix_already_has_keeps_it_yours(
    run: RunCli, repo: Path, home: Path, remixed: Path, ruling: str, has_origin: bool
) -> None:
    skill_md = remixed / "SKILL.md"
    skill_md.write_text(skill_md.read_text() + "# More\nMine.\n")
    commit(repo, {"skills/x/SKILL.md": SKILL_X + "# More\nLast.\n"})
    status(run)
    rule(run, "myx", "More", ruling, "--replace")

    ok(run, "advance", "acme/skills")

    assert ("More" in origins(home)) is has_origin


def test_a_second_advance_carries_only_its_own_rulings(
    run: RunCli, repo: Path, home: Path, remixed: Path
) -> None:
    commit(repo, {"skills/x/SKILL.md": SKILL_X + "# More\nLast.\n"})
    status(run)
    rule(run, "myx", "More", "adopt")
    ok(run, "advance", "acme/skills")
    commit(repo, {"skills/x/SKILL.md": SKILL_X + "# More\nLast, again.\n"})

    shown = status(run)

    assert [line for line in shown if line.startswith("  myx,")] == [
        "  myx, More: changed upstream"
    ]
    rule(run, "myx", "More", "adopt")
    at_v3 = pending_x(home)
    ok(run, "advance", "acme/skills")
    found = remixes.get(manifest(home), home, "myx").origins
    assert sorted(o.key for o in found) == sorted({o.key for o in found})  # no key twice
    assert {o.snapshot for o in found} == {at_v3}
    assert (remixed / "SKILL.md").read_text().endswith("# More\nLast, again.\n")
    assert status(run)[0].startswith("acme/skills: up to date")


def skill_x(steps: str, notes: str = "Keep.") -> dict[str, str]:
    """skills/x/SKILL.md with its Steps and Notes sections saying `steps` and `notes`."""
    return {"skills/x/SKILL.md": SKILL_X.replace("Do it.", steps).replace("Keep.", notes)}


def cards(shown: list[str]) -> list[str]:
    """Each of remix myx's cards in what status printed, with its ruling if it shows one."""
    found: list[str] = []
    for line in shown:
        if line.startswith("  myx, "):
            found.append(line.strip())
        elif line.startswith("    Ruled: "):
            found[-1] += f" ({line.strip()})"
    return found


STEPS_CARD = "myx, Steps: changed upstream"


@pytest.mark.parametrize("ruling", ["adopt", "adapt", "ignore"])
@pytest.mark.parametrize("same_versions", [False, True], ids=["new-versions", "same-versions"])
def test_a_change_upstream_undoes_and_makes_again_is_asked_about_again(
    run: RunCli, repo: Path, home: Path, remixed: Path, same_versions: bool, ruling: str
) -> None:  # OLI-672; an upstream can also go back to the very version it was at
    once = v(repo)
    twice = commit(repo, skill_x("Do it twice."))
    for undo in (False, True):
        if undo and same_versions:
            git(repo, "reset", "--quiet", "--hard", once)
        elif undo:
            commit(repo, skill_x("Do it."))
        status(run)
        rule(run, "myx", "Steps", ruling)
        ok(run, "advance", "acme/skills")
    if same_versions:
        git(repo, "reset", "--quiet", "--hard", twice)
    else:
        commit(repo, skill_x("Do it twice."))

    assert cards(status(run)) == [STEPS_CARD]
    assert "still has 1 update card with no ruling" in refused(run, "advance", "acme/skills")
    rule(run, "myx", "Steps", "adopt")
    assert cards(status(run)) == [f"{STEPS_CARD} (Ruled: adopt.)"]
    ok(run, "advance", "acme/skills")

    assert "Do it twice." in (remixed / "SKILL.md").read_text()
    assert status(run)[0].startswith("acme/skills: up to date")
    assert [r.ruling for r in rulings.all(manifest(home))] == [ruling, ruling, "adopt"]


@pytest.mark.parametrize("ruling", ["adopt", "adapt", "ignore"])
@pytest.mark.parametrize("gone", [False, True], ids=["undone", "skill-gone"])
def test_a_ruling_ends_when_the_source_moves_on_past_an_undone_change(
    run: RunCli, repo: Path, gone: bool, ruling: str
) -> None:  # OLI-672: the skill is back where the ruling was made, with nothing to card or record
    files = ["SKILL.md", "run.sh", "notes.txt"]
    held = {f"skills/x/{f}": (repo / "skills/x" / f).read_text() for f in files}
    commit(repo, skill_x("Do it twice."))
    status(run)
    rule(run, "myx", "Steps", ruling)
    commit(repo, dict.fromkeys(held) if gone else held)
    assert cards(status(run)) == []
    ok(run, "advance", "acme/skills")
    commit(repo, held | skill_x("Do it twice."), executable={"skills/x/run.sh"})

    assert cards(status(run)) == [STEPS_CARD]
    refused(run, "advance", "acme/skills")
    rule(run, "myx", "Steps", ruling)
    ok(run, "advance", "acme/skills")


def test_a_ruling_from_before_is_not_reused_for_the_change_after_next(
    run: RunCli, repo: Path, remixed: Path
) -> None:  # OLI-672, with no move on: adopting the second change took the first one out again
    for steps in ("Do it twice.", "Do it thrice."):
        commit(repo, skill_x(steps))
        status(run)
        rule(run, "myx", "Steps", "adopt")
    commit(repo, skill_x("Do it twice."))

    assert cards(status(run)) == [STEPS_CARD]
    rule(run, "myx", "Steps", "adopt")

    assert "Do it twice." in (remixed / "SKILL.md").read_text()


@pytest.mark.parametrize("ruling", ["adopt", "adapt", "ignore"])
@pytest.mark.parametrize("been_back", [False, True], ids=["first-time", "been-back"])
@pytest.mark.parametrize(
    "between",
    [
        pytest.param([], id="nothing-new"),
        pytest.param([{"README.md": "Better skills.\n"}], id="elsewhere"),
        pytest.param([{"skills/y/SKILL.md": SKILL_X}], id="another-skill"),
        pytest.param([skill_x("Do it."), skill_x("Do it twice.")], id="undone-and-made-again"),
    ],
)
def test_a_ruling_holds_until_the_source_moves_on(
    run: RunCli, repo: Path, ruling: str, been_back: bool, between: list[dict[str, str]]
) -> None:  # OLI-672: a change already ruled on is not asked about again
    if been_back:
        for steps in ("Do it twice.", "Do it."):
            commit(repo, skill_x(steps))
            status(run)
            rule(run, "myx", "Steps", "ignore")
            ok(run, "advance", "acme/skills")
    commit(repo, skill_x("Do it twice."))
    status(run)
    rule(run, "myx", "Steps", ruling)

    for files in between:
        commit(repo, files)
        status(run)

    assert cards(status(run)) == [f"{STEPS_CARD} (Ruled: {ruling}.)"]
    assert "already has a ruling" in refused(run, "rule", "myx", "Steps", "adopt", "--note", NOTE)
    ok(run, "advance", "acme/skills")
    assert status(run)[0].startswith("acme/skills: up to date")


def without_rounds(home: Path, *, moves: bool = False) -> None:
    """The manifest as 0.5.0 and earlier saved it: no ruling says which round it was made in, and
    no source how often it moved on, unless `moves`: then a later version has moved it on too."""
    m = manifest(home)
    if not moves:
        m.replace(
            sources.TABLE,
            [{k: v for k, v in i.items() if k != "moves"} for i in m.items(sources.TABLE)],
        )
    m.replace(
        rulings.TABLE,
        [{k: v for k, v in i.items() if k != "round"} for i in m.items(rulings.TABLE)],
    )
    m.save()


def test_a_ruling_saved_by_an_earlier_version_still_holds(
    run: RunCli, repo: Path, home: Path
) -> None:  # OLI-672
    commit(repo, skill_x("Do it.", notes="Hold."))
    status(run)
    rule(run, "myx", "Notes", "ignore")
    ok(run, "advance", "acme/skills")
    commit(repo, skill_x("Do it twice.", notes="Hold on."))
    status(run)
    rule(run, "myx", "Steps", "adapt")
    without_rounds(home)

    assert cards(status(run)) == [
        f"{STEPS_CARD} (Ruled: adapt.)",
        "myx, Notes: changed upstream",
    ]
    rule(run, "myx", "Notes", "ignore")
    ok(run, "advance", "acme/skills")


def test_a_ruling_saved_by_an_earlier_version_ends_at_the_first_move_on(
    run: RunCli, repo: Path, home: Path
) -> None:  # OLI-672
    commit(repo, skill_x("Do it twice."))
    status(run)
    rule(run, "myx", "Steps", "ignore")
    without_rounds(home)
    commit(repo, skill_x("Do it."))
    status(run)
    ok(run, "advance", "acme/skills")
    commit(repo, skill_x("Do it twice."))

    assert cards(status(run)) == [STEPS_CARD]


@pytest.mark.parametrize("moves", [False, True], ids=["upgraded", "both-in-use"])
def test_a_file_adopted_with_an_earlier_version_takes_upstreams_next_one_whole(
    run: RunCli, repo: Path, home: Path, remixed: Path, moves: bool
) -> None:  # OLI-672: the skill has been back, so the adopt can't answer a card, but the file is
    # still upstream's, not the person's
    for steps in ("Do it twice.", "Do it."):
        commit(repo, skill_x(steps))
        status(run)
        rule(run, "myx", "Steps", "ignore")
        ok(run, "advance", "acme/skills")
    commit(repo, {"skills/x/notes.txt": "two\n"})
    status(run)
    rule(run, "myx", "notes.txt", "adopt")
    without_rounds(home, moves=moves)
    commit(repo, {"skills/x/notes.txt": "plain\n"}, executable=RUN)
    status(run)

    rule(run, "myx", "notes.txt", "adopt")

    notes = remixed / "notes.txt"
    assert (notes.read_text(), notes.stat().st_mode & 0o777) == ("plain\n", 0o755)


def test_a_ruling_ends_when_an_earlier_version_moved_the_source_on(
    run: RunCli, repo: Path, home: Path
) -> None:  # OLI-672: 0.5.0 on the same manifest keeps `round` but adds nothing to `moves`
    for steps in ("Do it twice.", "Do it."):
        commit(repo, skill_x(steps))
        status(run)
        rule(run, "myx", "Steps", "ignore")
        ok(run, "advance", "acme/skills")
        m = manifest(home)
        m.replace(sources.TABLE, [i | {"moves": 0} for i in m.items(sources.TABLE)])
        m.save()
    commit(repo, skill_x("Do it twice."))

    assert cards(status(run)) == [STEPS_CARD]


@pytest.mark.parametrize("moved", [False, True], ids=["nothing-new", "upstream-moved"])
def test_status_still_reports_when_a_remix_record_is_bad(
    run: RunCli, repo: Path, home: Path, moved: bool
) -> None:
    if moved:
        commit(repo, skill_x("Do it twice."))
    m = manifest(home)
    items = m.items(remixes.TABLE)
    items[1]["lineage"][0]["snapshot"] = "nope"
    m.replace(remixes.TABLE, items)
    m.save()

    result = run("status")

    assert result.code == (PARTIAL if moved else OK)
    assert "no upstream to watch" in result.out
    assert ("bad snapshot id" in result.err) is moved


def test_a_source_whose_moves_are_no_number_is_refused(run: RunCli, repo: Path, home: Path) -> None:
    m = manifest(home)
    m.replace(sources.TABLE, [i | {"moves": "two"} for i in m.items(sources.TABLE)])
    m.save()

    assert "has a source whose 'moves' is not a whole number" in refused(run, "status")


def test_a_reused_ruling_an_earlier_version_left_is_asked_about_again(
    run: RunCli, repo: Path, home: Path
) -> None:  # OLI-672: upgraded while the change made again was waiting
    for steps in ("Do it twice.", "Do it."):
        commit(repo, skill_x(steps))
        status(run)
        rule(run, "myx", "Steps", "adopt")
        ok(run, "advance", "acme/skills")
    commit(repo, skill_x("Do it twice."))
    without_rounds(home)

    assert cards(status(run)) == [STEPS_CARD]
    rule(run, "myx", "Steps", "adopt")
    ok(run, "advance", "acme/skills")


@pytest.mark.parametrize("upgraded", [False, True], ids=["this-version", "upgraded"])
def test_a_run_setting_kept_from_an_earlier_round_stays(
    run: RunCli, repo: Path, home: Path, remixed: Path, upgraded: bool
) -> None:  # OLI-672: the file adopted before the last move on isn't where it stands now
    theirs, mine = repo / "skills/x/notes.txt", remixed / "notes.txt"
    for text, mode, ruling in [
        ("plain\n", 0o755, "adopt"),
        ("plain\n", 0o644, "ignore"),  # upstream undid it; the person kept it
        ("two\n", 0o644, "adopt"),
    ]:
        theirs.chmod(mode)
        commit(repo, {"skills/x/notes.txt": text})
        status(run)
        rule(run, "myx", "notes.txt", ruling)
        ok(run, "advance", "acme/skills")
        if upgraded:
            without_rounds(home)

    assert (mine.read_text(), mine.stat().st_mode & 0o777) == ("two\n", 0o755)


def test_a_file_label_or_its_key_names_the_card(run: RunCli, repo: Path) -> None:
    commit(
        repo,
        {
            "skills/x/SKILL.md": SKILL_X + "# notes.txt\nA heading named like the file.\n",
            "skills/x/notes.txt": "plainer\n",
        },
    )
    status(run)

    # The heading's own key wins over the file's label, and the file goes by its key.
    assert rule(run, "myx", "notes.txt", "ignore")[0].startswith(
        "Ruled ignore on myx, notes.txt: new"
    )
    assert "already has a ruling" in refused(
        run, "rule", "myx", "notes.txt", "adopt", "--note", NOTE
    )
    assert rule(run, "myx", "file:notes.txt", "ignore")[0].startswith(
        "Ruled ignore on myx, notes.txt: changed"
    )


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        pytest.param(
            ["rule", "nope", "Steps", "adopt", "--note", NOTE],
            "No remix named 'nope'.",
            id="unknown-remix",
        ),
        pytest.param(
            ["rule", "myx", "Steps", "adopt", "--note", NOTE],
            "No update cards are waiting for source 'acme/skills'. "
            "Run 'compostskills status' first to see what changed upstream.",
            id="rule-before-status",
        ),
        pytest.param(
            ["advance", "acme/skills"],
            "No update cards are waiting for source 'acme/skills'. "
            "Run 'compostskills status' first to see what changed upstream.",
            id="advance-before-status",
        ),
        pytest.param(["advance", "nope"], "No source named 'nope'.", id="unknown-source"),
        pytest.param(
            ["rule", "myx", "Steps", "adopt", "--note", "  "],
            "A ruling needs a note saying why. Nothing was changed.",
            id="blank-note",
        ),
    ],
)
def test_refusals_change_nothing(
    run: RunCli, repo: Path, home: Path, argv: list[str], message: str
) -> None:
    before = (home / "pile.toml").read_bytes()

    assert refused(run, *argv) == message + "\n"
    assert (home / "pile.toml").read_bytes() == before


def test_a_section_with_no_open_card_lists_the_open_ones(run: RunCli, repo: Path) -> None:
    commit(repo, {"skills/x/SKILL.md": SKILL_X.replace("Do it.", "Do it twice.")})
    status(run)

    assert refused(run, "rule", "myx", "Nope", "adopt", "--note", NOTE).splitlines() == [
        "No update card for 'Nope' in remix 'myx'. Its open cards:",
        "  myx, Steps: changed upstream",
    ]
    rule(run, "myx", "Steps", "ignore")
    assert refused(run, "rule", "myx", "Nope", "adopt", "--note", NOTE) == (
        "No update card for 'Nope' in remix 'myx'. Its open cards: none.\n"
    )
    assert refused(run, "rule", "myx", "Steps", "adopt", "--note", NOTE) == (
        "The card myx, Steps: changed upstream already has a ruling. "
        "Rulings are never changed. Nothing was changed.\n"
    )


def test_the_ruling_must_be_one_of_three(run: RunCli, repo: Path) -> None:
    result = run("rule", "myx", "Steps", "accept", "--note", NOTE)
    assert result.code != OK
    assert "invalid choice: 'accept'" in result.err


def test_the_library_refuses_a_ruling_it_does_not_know(home: Path, run: RunCli, repo: Path) -> None:
    ctx = Context(home=home, user_home=home, env={}, out=io.StringIO(), err=io.StringIO())
    with pytest.raises(Refusal, match="'accept' is not a ruling. Rule adopt, adapt or ignore."):
        rulings.rule(ctx, manifest(home), Store(home), "myx", "Steps", "accept", NOTE)  # type: ignore[arg-type]


def _link(remixed: Path, rel: str) -> None:
    """Make `rel` in the remix a link to a file of its own (links leading outside are refused
    before adopt is reached)."""
    inner = remixed / "inner.txt"
    inner.write_bytes((remixed / rel).read_bytes())
    (remixed / rel).unlink()
    (remixed / rel).symlink_to("inner.txt")


@pytest.mark.parametrize(
    ("change", "section", "prepare", "message"),
    [
        pytest.param(
            {"skills/x/notes.txt": "changed\n"},
            "notes.txt",
            lambda remixed: _link(remixed, "notes.txt"),
            "Refused: notes.txt in remix 'myx' is a link, so adopt won't write through it. "
            "Nothing was changed.",
            id="file-is-a-link",
        ),
        pytest.param(
            {"skills/x/SKILL.md": SKILL_X + "# More\nLast.\n"},
            "More",
            lambda remixed: _link(remixed, "SKILL.md"),
            "Refused: SKILL.md in remix 'myx' is a link, so adopt won't write through it. "
            "Nothing was changed.",
            id="skill-md-is-a-link",
        ),
        pytest.param(
            {"skills/x/notes.txt": None},
            "notes.txt",
            lambda remixed: (remixed / "notes.txt").unlink() or (remixed / "notes.txt").mkdir(),
            "Refused: notes.txt in remix 'myx' is a folder, so adopt won't remove it. "
            "Nothing was changed.",
            id="removed-file-is-a-folder",
        ),
    ],
)
def test_adopt_refuses_to_write_through_a_link_or_remove_a_folder(
    run: RunCli,
    repo: Path,
    home: Path,
    remixed: Path,
    change: dict,
    section: str,
    prepare: Callable[[Path], object],
    message: str,
) -> None:
    commit(repo, change)
    status(run)
    prepare(remixed)
    before = (home / "pile.toml").read_bytes(), tree_state(remixed)

    assert refused(run, "rule", "myx", section, "adopt", "--note", NOTE) == message + "\n"
    assert ((home / "pile.toml").read_bytes(), tree_state(remixed)) == before


@pytest.mark.parametrize(
    "item",
    [
        {"kind": "moved"},
        {"ruling": "merge"},
        {"old_snapshot": "sha256:nope"},
        {"new_snapshot": "nope"},
        {"kept": "nope"},
    ],
    ids=["kind", "ruling", "old-snapshot", "new-snapshot", "kept"],
)
def test_a_hand_edited_ruling_is_refused(run: RunCli, repo: Path, home: Path, item: dict) -> None:
    commit(repo, {"skills/x/SKILL.md": SKILL_X.replace("Do it.", "Do it twice.")})
    status(run)
    rule(run, "myx", "Steps", "ignore")
    m = manifest(home)
    m.replace(rulings.TABLE, [i | item for i in m.items(rulings.TABLE)])
    m.save()

    assert "has a ruling whose kind, ruling or snapshot ids compostskills does not know" in refused(
        run, "advance", "acme/skills"
    )


@pytest.mark.parametrize("own", [False, True], ids=["unedited", "own-text"])
@pytest.mark.parametrize(
    ("section", "ruling"),
    [
        pytest.param("Steps", "adopt", id="section-changed"),
        pytest.param("extra.txt", "adopt", id="file-added"),
        pytest.param("notes.txt", "adopt", id="file-removed"),
        pytest.param("Steps", "adapt", id="adapt"),
    ],
)
def test_a_failed_save_leaves_the_remix_as_it_was(
    run: RunCli,
    repo: Path,
    home: Path,
    remixed: Path,
    monkeypatch: pytest.MonkeyPatch,
    section: str,
    ruling: str,
    own: bool,
) -> None:  # OLI-643 AC-6: the copy kept for it goes too
    (remixed / "SKILL.md").chmod(0o640)
    if own:
        (remixed / "SKILL.md").write_text(SKILL_X.replace("Do it.", "Do it my way."))
        (remixed / "extra.txt").write_text("mine\n")
        (remixed / "notes.txt").write_text("mine\n")
    commit(
        repo,
        {
            "skills/x/SKILL.md": SKILL_X.replace("Do it.", "Do it twice."),
            "skills/x/extra.txt": "new\n",
            "skills/x/notes.txt": None,
        },
    )
    status(run)
    before, kept = tree_state(remixed), snapshot_folders(home)
    modes = {p.name: p.stat().st_mode for p in remixed.iterdir()}
    pile = (home / "pile.toml").read_bytes()

    def save(self: Manifest) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Manifest, "save", save)
    result = run("rule", "myx", section, ruling, "--note", NOTE, "--replace")
    assert (result.code, result.err) == (
        REFUSED,
        "compostskills stopped: no space left on device. Free some space, then try again.\n",
    )

    assert tree_state(remixed) == before
    assert {p.name: p.stat().st_mode for p in remixed.iterdir()} == modes
    assert (home / "pile.toml").read_bytes() == pile
    assert snapshot_folders(home) == kept


def _edited(remixed: Path) -> None:
    (remixed / "SKILL.md").write_text(SKILL_X.replace("Do it.", "Do it my way."))


def test_a_copy_the_store_already_held_stays_when_a_save_fails(
    run: RunCli, repo: Path, home: Path, remixed: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # OLI-643 AC-6
    _edited(remixed)
    commit(repo, STEPS_TWICE)
    status(run)
    held = Store(home).put(remixed)

    def save(self: Manifest) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Manifest, "save", save)
    run("rule", "myx", "Steps", "adopt", "--note", NOTE, "--replace")

    assert tree_state(Store(home).get(held)) == tree_state(remixed)


def test_a_remix_that_cant_be_put_back_keeps_its_copy_and_says_where(
    run: RunCli, repo: Path, home: Path, remixed: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # OLI-643 AC-6: the save fails, and then so does the undo
    _edited(remixed)
    commit(repo, STEPS_TWICE)
    status(run)
    before, held = tree_state(remixed), snapshot_folders(home)
    made = tempfile.mkstemp

    def save(self: Manifest) -> None:
        def full(prefix: str, dir: Path) -> tuple[int, str]:
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(tempfile, "mkstemp", full)
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Manifest, "save", save)
    result = run("rule", "myx", "Steps", "adopt", "--note", NOTE, "--replace")
    monkeypatch.setattr(tempfile, "mkstemp", made)

    [copy] = snapshot_folders(home) - held
    assert (result.code, result.out, result.err) == (
        REFUSED,
        "",
        "The ruling could not be saved, and remix 'myx' could not be put back as it was: No space "
        f"left on device. A snapshot of it as it was is at {home / 'snapshots' / copy}.\n",
    )
    assert tree_state(home / "snapshots" / copy) == before


def test_an_adopt_stopped_right_after_it_wrote_puts_the_remix_back(
    run: RunCli, repo: Path, home: Path, remixed: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # OLI-643 AC-6
    _edited(remixed)
    commit(repo, STEPS_TWICE)
    status(run)
    before, wrote = tree_state(home), rulings.replace_whole

    def stopped(path: Path, data: bytes, mode: int) -> None:
        monkeypatch.setattr(rulings, "replace_whole", wrote)
        wrote(path, data, mode)
        raise KeyboardInterrupt

    monkeypatch.setattr(rulings, "replace_whole", stopped)
    with pytest.raises(KeyboardInterrupt):
        run("rule", "myx", "Steps", "adopt", "--note", NOTE, "--replace")

    assert tree_state(home) == before


@pytest.mark.parametrize("own", [False, True], ids=["unedited", "own-text"])
def test_a_ruling_that_cant_write_the_remix_names_its_folder(
    run: RunCli, repo: Path, home: Path, remixed: Path, monkeypatch: pytest.MonkeyPatch, own: bool
) -> None:  # OLI-516 AC-2, OLI-643 AC-6
    if own:
        _edited(remixed)
    commit(repo, STEPS_TWICE)
    status(run)
    before, pile = tree_state(remixed), (home / "pile.toml").read_bytes()
    kept = snapshot_folders(home)
    made = tempfile.mkstemp

    def mkstemp(prefix: str, dir: Path) -> tuple[int, str]:
        if Path(dir) == remixed:  # the remix's folder, as the computer refuses it
            raise PermissionError(13, "Permission denied", str(Path(dir) / f"{prefix}x1y2"))
        return made(prefix=prefix, dir=dir)

    monkeypatch.setattr(tempfile, "mkstemp", mkstemp)

    result = run("rule", "myx", "Steps", "adopt", "--note", NOTE, "--replace")

    assert (result.code, result.err) == (
        REFUSED,
        f"Can't use {remixed}: permission denied. Check that you can read and write there, "
        "then try again.\n",
    )
    assert (tree_state(remixed), (home / "pile.toml").read_bytes()) == (before, pile)
    assert snapshot_folders(home) == kept


@pytest.mark.parametrize(
    ("edit", "outcome"),
    [
        pytest.param(
            lambda t: t.replace("# Steps\n", "# Doing\n"),
            None,
            id="renamed",
        ),
        pytest.param(
            lambda t: t.replace("# Steps\nDo it.\n", "# Doing\nDo it now.\n"),
            None,
            id="renamed-and-edited",
        ),
        pytest.param(
            lambda t: t.replace("# Steps\nDo it.\n", "# Mine\nSomething else of my own.\n"),
            None,
            id="replaced-by-your-own",
        ),
        pytest.param(
            lambda t: t.replace("# Steps\nDo it.\n", ""),
            SKILL_X.replace("Do it.", "Do it twice."),
            id="removed",
        ),
    ],
)
def test_adopting_a_change_to_a_heading_the_person_renamed_is_refused(
    run: RunCli,
    repo: Path,
    home: Path,
    remixed: Path,
    edit: Callable[[str], str],
    outcome: str | None,
) -> None:
    skill_md = remixed / "SKILL.md"
    skill_md.write_text(edit(skill_md.read_text()))
    commit(repo, {"skills/x/SKILL.md": SKILL_X.replace("Do it.", "Do it twice.")})
    status(run)
    before, pile = tree_state(remixed), (home / "pile.toml").read_bytes()

    if outcome is None:
        assert refused(run, "rule", "myx", "Steps", "adopt", "--note", NOTE) == (
            "Refused: Steps in remix 'myx' looks like a heading you renamed or replaced with one "
            "of your own, so adopt can't tell which of your sections to change. Rule adapt and "
            "edit your section yourself, or put the heading back first. Nothing was changed.\n"
        )
        assert (tree_state(remixed), (home / "pile.toml").read_bytes()) == (before, pile)
        rule(run, "myx", "Steps", "adapt")
    else:  # a section the person removed comes back where upstream has it
        rule(run, "myx", "Steps", "adopt")
        assert skill_md.read_text() == outcome


def test_two_skills_with_the_same_files_each_get_their_own_cards(
    run: RunCli, upstreams: Path, home: Path
) -> None:  # their snapshot ids match; a change to one must still reach its remix
    same = "# Steps\nDo it.\n"
    twins = make_repo(
        upstreams,
        "acme/twins",
        {"LICENSE": MIT, "skills/a/SKILL.md": same, "skills/b/SKILL.md": same},
    )
    ok(run, "add", "acme/twins")
    ok(run, "remix", "a", "--as", "mya")
    commit(twins, {"skills/a/SKILL.md": "# Steps\nDo it twice.\n"})

    out = run("status")

    assert out.code == OK, out.err
    assert "  mya, Steps: changed upstream" in out.out.splitlines()
    assert "Changes that feed nothing of yours:" not in out.out
    rule(run, "mya", "Steps", "adopt")
    ok(run, "advance", "acme/twins")
    assert (home / "remixes" / "mya" / "SKILL.md").read_text() == "# Steps\nDo it twice.\n"


def test_a_remix_made_after_upstream_went_back_takes_upstreams_current_files(
    run: RunCli, repo: Path, home: Path
) -> None:  # the same snapshot comes back: it is the newest again
    commit(repo, {"skills/x/SKILL.md": SKILL_X.replace("Do it.", "Do it twice.")})
    status(run)
    rule(run, "myx", "Steps", "ignore")
    ok(run, "advance", "acme/skills")
    commit(repo, {"skills/x/SKILL.md": SKILL_X})
    status(run)
    rule(run, "myx", "Steps", "ignore")
    ok(run, "advance", "acme/skills")

    ok(run, "remix", "x", "--as", "again")

    assert (home / "remixes" / "again" / "SKILL.md").read_text() == SKILL_X


def test_a_section_added_first_upstream_goes_first(
    run: RunCli, upstreams: Path, home: Path
) -> None:  # AC-35: frontmatter added upstream must open the file, not end it
    plain = "# Title\nHi.\n"
    with_front = "---\nname: p\ndescription: p skill\n---\n" + plain
    made = make_repo(upstreams, "acme/plain", {"LICENSE": MIT, "skills/p/SKILL.md": plain})
    ok(run, "add", "acme/plain")
    ok(run, "remix", "p", "--as", "myp")
    commit(made, {"skills/p/SKILL.md": with_front})
    ok(run, "status")

    rule(run, "myp", "frontmatter", "adopt")

    assert (home / "remixes" / "myp" / "SKILL.md").read_text() == with_front


def test_a_list_of_open_cards_names_the_code_they_add(run: RunCli, repo: Path) -> None:  # Q4
    commit(
        repo, {"skills/x/scripts/fetch.sh": "curl it\n"}, executable={"skills/x/scripts/fetch.sh"}
    )
    status(run)

    assert refused(run, "rule", "myx", "Nope", "adopt", "--note", NOTE).splitlines() == [
        "No update card for 'Nope' in remix 'myx'. Its open cards:",
        "  myx, scripts/fetch.sh: new in upstream. Adds or changes code: scripts/fetch.sh",
    ]
    assert refused(run, "advance", "acme/skills").splitlines()[1] == (
        "  myx, scripts/fetch.sh: new in upstream. Adds or changes code: scripts/fetch.sh"
    )
