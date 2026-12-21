"""`compostskills remix` and `compostskills lineage`: your own version of a skill, and its story."""

import stat
from collections.abc import Callable
from pathlib import Path

import pytest
import tomlkit

from compostskills import lineage, remixes
from compostskills.errors import OK, REFUSED, Refusal
from compostskills.manifest import Manifest
from compostskills.store import Store, snapshot_id
from tests.conftest import RunCli, make_skill

BODY = "Read me first.\n# Steps\nDo it.\n# Next moves\nThen.\n"


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return tmp_path / "cs-home"


@pytest.fixture
def run(run_cli: RunCli, home: Path) -> RunCli:
    def run_in_home(*argv: str):
        return run_cli(*argv, env={"COMPOSTSKILLS_HOME": str(home)})

    return run_in_home


@pytest.fixture
def skill(tmp_path: Path, run: RunCli) -> Path:
    """Skill `x` in source `pack`, brought in once, with a SKILL.md and one other file."""
    folder = make_skill(tmp_path / "pack", "x", BODY)
    (folder / "scripts").mkdir()
    (folder / "scripts" / "run.sh").write_text("echo hi\n")
    added = run("add", "--path", str(tmp_path / "pack"))
    assert added.code == OK, added.err
    return folder


@pytest.fixture
def mine(run: RunCli, skill: Path, home: Path) -> Path:
    """Remix `mine` of `x`, made through the CLI; returns its SKILL.md."""
    made = run("remix", "x", "--as", "mine")
    assert made.code == OK, made.err
    return home / "remixes" / "mine" / "SKILL.md"


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new, 1))


def shown(run: RunCli) -> list[str]:
    result = run("lineage", "mine")
    assert result.code == OK, result.err
    return result.out.splitlines()


def test_a_remix_that_cant_be_copied_for_want_of_space_names_where(
    run: RunCli, skill: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # OLI-516 AC-2, AC-3
    pile = (home / "pile.toml").read_bytes()
    written = Path.write_bytes

    def full(self: Path, data: bytes) -> int:
        if any(part.startswith(".incoming-") for part in self.parts):
            raise OSError(28, "No space left on device")  # as a write gives it: no file named
        return written(self, data)

    monkeypatch.setattr(Path, "write_bytes", full)

    result = run("remix", "x", "--as", "mine")

    assert (result.code, result.err) == (
        REFUSED,
        f"Can't use {home / 'remixes'}: no space left on device. Free some space there, then "
        "try again.\n",
    )
    assert list((home / "remixes").iterdir()) == []
    assert (home / "pile.toml").read_bytes() == pile


def test_remix_copies_the_skill_and_records_where_each_section_came_from(
    run: RunCli, skill: Path, home: Path
) -> None:  # AC-15
    result = run("remix", "x", "--as", "mine")

    assert result.code == OK, result.err
    folder = home / "remixes" / "mine"
    assert (folder / "SKILL.md").read_bytes() == (skill / "SKILL.md").read_bytes()
    assert (folder / "scripts" / "run.sh").read_text() == "echo hi\n"
    assert stat.S_IMODE(folder.stat().st_mode) == 0o755  # editable, not the store's private mode
    remix = remixes.get(Manifest.load(home / "pile.toml"), home, "mine")
    assert (remix.skill, remix.source, remix.folder) == ("x", "pack", folder)
    assert [(o.key, o.source_key, o.skill, o.snapshot) for o in remix.origins] == [
        (key, key, "x", snapshot_id(skill))
        for key in ["frontmatter", "intro", "Steps", "Next moves", "file:scripts/run.sh"]
    ]
    assert result.out.splitlines() == [
        f"Made remix 'mine' from x at {folder}",
        "Edit it with any editor. 'compostskills lineage mine' shows what you changed.",
    ]
    assert "sha256" not in result.out


def test_lineage_of_an_untouched_remix(run: RunCli, mine: Path) -> None:  # AC-15
    assert shown(run) == [
        "mine, a remix of x from pack:",
        "  frontmatter: from x, unchanged",
        "  intro: from x, unchanged",
        "  Steps: from x, unchanged",
        "  Next moves: from x, unchanged",
        "  file:scripts/run.sh: from x, unchanged",
    ]


Change = Callable[[Path], None]


@pytest.mark.parametrize(
    ("change", "line"),
    [
        pytest.param(lambda p: None, "  Steps: from x, unchanged", id="no-change"),
        pytest.param(
            lambda p: edit(p, "Do it.\n", "Do it twice.\n"), "  Steps: from x, edited", id="edited"
        ),
        pytest.param(
            lambda p: edit(p, "Then.\n", "Then.\n# My notes\nMine.\n"),
            "  My notes: yours",
            id="added-my-notes",
        ),
        pytest.param(
            lambda p: edit(p, "# Next moves\nThen.\n", ""),
            "  Next moves: from x, removed from your remix",
            id="deleted-next-moves",
        ),
        pytest.param(
            lambda p: (p.parent / "scripts" / "run.sh").unlink(),
            "  file:scripts/run.sh: from x, removed from your remix",
            id="deleted-file",
        ),
        pytest.param(
            lambda p: (p.parent / "scripts" / "run.sh").write_text("echo bye\n"),
            "  file:scripts/run.sh: from x, edited",
            id="edited-file",
        ),
    ],
)
def test_lineage_shows_what_you_did_to_each_section(
    run: RunCli, mine: Path, change: Change, line: str
) -> None:  # AC-16
    change(mine)

    assert line in shown(run)


@pytest.mark.parametrize(
    "ending",
    ["Then.\n\n# My notes\nMine.\n", "Then.\n\n\n# My notes\nMine.\n", "Then.\n \t\n# My notes\n"],
    ids=["one-blank-line", "two-blank-lines", "a-line-of-spaces"],
)
def test_blank_lines_before_a_heading_of_your_own_leave_the_section_above_unchanged(
    run: RunCli, mine: Path, ending: str
) -> None:  # OLI-608 AC-1
    edit(mine, "Then.\n", ending)

    assert shown(run)[3:6] == [
        "  Steps: from x, unchanged",
        "  Next moves: from x, unchanged",
        "  My notes: yours",
    ]


@pytest.mark.parametrize(
    "then",
    ["Then, later.\n", "Then.  \n", "\nThen.\n", "Then.\n\nAnd more.\n", "Then.\r\n"],
    ids=[
        "words",
        "spaces-in-a-line",
        "a-blank-line-in-the-middle",
        "more-text-after-a-blank-line",
        "a-crlf-line-ending",
    ],
)
def test_any_other_difference_still_reads_edited(
    run: RunCli, mine: Path, then: str
) -> None:  # OLI-608 AC-2
    edit(mine, "Then.\n", then)

    assert "  Next moves: from x, edited" in shown(run)


def test_a_section_losing_its_last_line_break_reads_edited(run: RunCli, mine: Path) -> None:
    # OLI-608 AC-2: a missing line ending is not a blank line.
    mine.write_text(mine.read_text().removesuffix("\n"))

    assert "  Next moves: from x, edited" in shown(run)


def test_crlf_blank_lines_before_a_heading_of_your_own_leave_the_section_unchanged(
    run: RunCli, tmp_path: Path, home: Path
) -> None:  # OLI-608 AC-1
    make_skill(tmp_path / "crlf", "w", "# Steps\r\nDo it.\r\n# Next\r\nThen.\r\n")
    assert run("add", "--path", str(tmp_path / "crlf")).code == OK
    assert run("remix", "w", "--as", "mine").code == OK
    remixed = home / "remixes" / "mine" / "SKILL.md"
    remixed.write_bytes(remixed.read_bytes() + b"\r\n## Mine\r\nMy note.\r\n")

    assert shown(run)[-2:] == ["  Next: from w, unchanged", "  Next > Mine: yours"]


def test_a_blank_line_at_the_end_of_another_file_is_still_an_edit(
    run: RunCli, mine: Path
) -> None:  # OLI-608: a file's bytes are its content, so only SKILL.md sections get the rule
    (mine.parent / "scripts" / "run.sh").write_text("echo hi\n\n")

    assert "  file:scripts/run.sh: from x, edited" in shown(run)


def test_a_renamed_section_is_yours_and_the_old_one_no_longer_in_your_remix(
    run: RunCli, mine: Path
) -> None:  # AC-17
    edit(mine, "# Steps\n", "# How to\n")

    assert shown(run)[3:] == [
        "  Steps: from x, no longer in your remix",
        "  How to: yours",
        "  Next moves: from x, unchanged",
        "  file:scripts/run.sh: from x, unchanged",
    ]


def test_a_duplicate_remix_name_is_refused_and_nothing_changes(
    run: RunCli, mine: Path, home: Path, tmp_path: Path
) -> None:  # AC-18
    make_skill(tmp_path / "other", "y")
    assert run("add", "--path", str(tmp_path / "other")).code == OK
    edit(mine, "Do it.\n", "Do it my way.\n")
    pile = (home / "pile.toml").read_bytes()

    result = run("remix", "y", "--as", "mine")

    assert result.code == REFUSED
    assert "A remix named 'mine' already exists (made from x)" in result.err
    assert "Nothing was changed." in result.err
    assert (home / "pile.toml").read_bytes() == pile
    assert "Do it my way.\n" in mine.read_text()
    assert sorted(p.name for p in (home / "remixes").iterdir()) == ["mine"]


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        pytest.param(
            ["remix", "nope", "--as", "a"],
            "No skill named 'nope' has been brought in. Bring it in with 'add'.",
            id="unknown-skill",
        ),
        pytest.param(
            ["remix", "x", "--as", "_a"], "can't be a remix name", id="leading-underscore"
        ),
        pytest.param(["remix", "x", "--as", "a/b"], "can't be a remix name", id="slash"),
        pytest.param(["remix", "x", "--as", ".."], "can't be a remix name", id="dot-dot"),
        pytest.param(["lineage", "nope"], "No remix named 'nope'.", id="unknown-remix"),
    ],
)
def test_refusals(run: RunCli, skill: Path, home: Path, argv: list[str], message: str) -> None:
    pile = (home / "pile.toml").read_bytes()

    result = run(*argv)

    assert result.code == REFUSED
    assert message in result.err
    assert (home / "pile.toml").read_bytes() == pile
    assert not (home / "remixes").exists()


@pytest.mark.parametrize(
    "place",
    [
        pytest.param(lambda p: p.write_text("not mine to replace"), id="file"),
        pytest.param(lambda p: p.symlink_to(p.parent / "nowhere"), id="dangling-link"),
    ],
)
def test_remix_refuses_when_something_is_already_at_its_folder(
    run: RunCli, skill: Path, home: Path, place: Callable[[Path], None]
) -> None:
    stray = home / "remixes" / "mine"
    stray.parent.mkdir()
    place(stray)

    result = run("remix", "x", "--as", "mine")

    assert result.code == REFUSED
    assert f"Something is already at {stray}" in result.err
    assert stray.is_symlink() or stray.read_text() == "not mine to replace"
    assert remixes.all(Manifest.load(home / "pile.toml"), home) == []


def test_remix_starts_from_the_newest_snapshot_of_the_skill(
    run: RunCli, skill: Path, home: Path, tmp_path: Path
) -> None:
    newer = make_skill(tmp_path / "newer", "x", "Newer.\n")
    assert run("add", "--path", str(tmp_path / "newer")).code == OK

    assert run("remix", "x", "--as", "mine").code == OK

    folder = home / "remixes" / "mine"
    assert (folder / "SKILL.md").read_bytes() == (newer / "SKILL.md").read_bytes()
    assert remixes.get(Manifest.load(home / "pile.toml"), home, "mine").source == "newer"


def test_reordered_sections_do_not_make_a_deleted_one_look_renamed(
    run: RunCli, tmp_path: Path, home: Path
) -> None:
    make_skill(tmp_path / "abcd", "w", "# A\na\n# B\nb\n# C\nc\n# D\nd\n")
    assert run("add", "--path", str(tmp_path / "abcd")).code == OK
    assert run("remix", "w", "--as", "mine").code == OK
    # B deleted, and A moved to the end.
    edit(home / "remixes" / "mine" / "SKILL.md", "# A\na\n# B\nb\n", "")
    (home / "remixes" / "mine" / "SKILL.md").write_text(
        (home / "remixes" / "mine" / "SKILL.md").read_text() + "# A\na\n"
    )

    assert "  B: from w, removed from your remix" in shown(run)


def test_a_failed_save_leaves_no_remix_folder(
    run: RunCli, skill: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(self: Manifest) -> None:
        raise Refusal("disk full")

    monkeypatch.setattr(Manifest, "save", refuse)

    result = run("remix", "x", "--as", "mine")

    assert result.code == REFUSED
    assert list((home / "remixes").iterdir()) == []


def test_a_failed_copy_leaves_nothing_behind(
    skill: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: object, **kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(remixes.shutil, "copymode", fail)
    m = Manifest.load(home / "pile.toml")

    with pytest.raises(OSError, match="disk full"):
        remixes.create(m, Store(home), home, "x", "mine")

    assert list((home / "remixes").iterdir()) == []
    assert remixes.all(m, home) == []


def test_lineage_refuses_when_the_remix_folder_is_gone(run: RunCli, mine: Path, home: Path) -> None:
    for path in sorted(mine.parent.rglob("*"), reverse=True):
        path.rmdir() if path.is_dir() else path.unlink()
    mine.parent.rmdir()

    result = run("lineage", "mine")

    assert result.code == REFUSED
    assert f"nothing is at {home / 'remixes' / 'mine'}" in result.err


def test_a_gone_file_is_removed_even_with_a_heading_of_yours_beside_it(
    run: RunCli, mine: Path
) -> None:
    (mine.parent / "scripts" / "run.sh").unlink()
    edit(mine, "Then.\n", "Then.\n# Extra\n")

    assert shown(run)[-2:] == [
        "  Extra: yours",
        "  file:scripts/run.sh: from x, removed from your remix",
    ]


def test_a_renamed_section_is_found_when_its_neighbours_swapped_places(
    run: RunCli, tmp_path: Path, home: Path
) -> None:
    make_skill(tmp_path / "abc", "z", "# A\na\n# B\nb\n# C\nc\n")
    assert run("add", "--path", str(tmp_path / "abc")).code == OK
    assert run("remix", "z", "--as", "first").code == OK
    assert run("remix", "z", "--as", "moved").code == OK
    skill_md = home / "remixes" / "moved" / "SKILL.md"
    # B renamed to Y, and A and C swapped around it.
    edit(skill_md, "# A\na\n# B\nb\n# C\nc\n", "# C\nc\n# Y\nb\n# A\na\n")

    result = run("lineage", "moved")

    assert result.out.splitlines()[1:] == [
        "  frontmatter: from z, unchanged",
        "  C: from z, unchanged",
        "  Y: yours",
        "  A: from z, unchanged",
        "  B: from z, no longer in your remix",
    ]


def test_save_replaces_the_record_of_the_same_name(run: RunCli, mine: Path, home: Path) -> None:
    m = Manifest.load(home / "pile.toml")
    remix = remixes.get(m, home, "mine")

    remixes.save(m, remixes.Remix("mine", "x", "elsewhere", remix.folder, remix.origins[:1]))

    [only] = remixes.all(m, home)
    assert (only.source, len(only.origins)) == ("elsewhere", 1)


@pytest.mark.parametrize(
    ("spoil", "message"),
    [
        pytest.param(
            lambda r: r["lineage"][0].__setitem__("snapshot", "nope"),
            "a lineage record with a bad snapshot id 'nope'",
            id="bad-snapshot-id",
        ),
        pytest.param(
            lambda r: r.__setitem__("lineage", "nope"),
            "remix 'mine' whose lineage is not a list",
            id="lineage-not-a-list",
        ),
    ],
)
def test_lineage_refuses_a_spoiled_record(
    run: RunCli, mine: Path, home: Path, spoil: Callable[[dict], None], message: str
) -> None:
    pile = home / "pile.toml"
    doc = tomlkit.parse(pile.read_text())
    spoil(doc["compostskills"]["remix"][0])  # type: ignore[index]
    pile.write_text(tomlkit.dumps(doc))

    result = run("lineage", "mine")

    assert result.code == REFUSED
    assert message in result.err


def test_classify_lists_gone_sections_where_they_were(run: RunCli, mine: Path, home: Path) -> None:
    edit(mine, "Read me first.\n", "")
    edit(mine, "# Next moves\nThen.\n", "# Next moves\nThen.\n# Mine\n")

    remix = remixes.get(Manifest.load(home / "pile.toml"), home, "mine")
    entries = [(e.key, e.status) for e in lineage.classify(remix, Store(home))]

    assert entries == [
        ("frontmatter", "unchanged"),
        ("intro", "removed"),
        ("Steps", "unchanged"),
        ("Next moves", "unchanged"),
        ("Mine", "yours"),
        ("file:scripts/run.sh", "unchanged"),
    ]


def test_a_renamed_heading_is_found_by_its_nearest_neighbours(
    run: RunCli, tmp_path: Path, home: Path
) -> None:
    make_skill(tmp_path / "five", "v", "# A\na\n# B\nb\n# C\nc\n# D\nd\n# E\ne\n")
    assert run("add", "--path", str(tmp_path / "five")).code == OK
    assert run("remix", "v", "--as", "mine").code == OK
    # C renamed to Y, and A moved down below D: B and D still sit either side of Y.
    (home / "remixes" / "mine" / "SKILL.md").write_text(
        "---\nname: v\ndescription: v skill\n---\n# B\nb\n# Y\nc\n# D\nd\n# A\na\n# E\ne\n"
    )

    assert "  C: from v, no longer in your remix" in shown(run)


def test_lineage_refuses_a_remix_holding_a_link_out_of_it(
    run: RunCli, mine: Path, tmp_path: Path
) -> None:
    (mine.parent / "notes.md").symlink_to(tmp_path / "pack" / "x" / "SKILL.md")

    result = run("lineage", "mine")

    assert result.code == REFUSED
    assert f"Can't read remix 'mine': notes.md in {mine.parent} points outside" in result.err
    assert "Nothing was added" not in result.err


def test_lineage_refuses_a_remix_whose_folder_is_a_link(
    run: RunCli, mine: Path, tmp_path: Path
) -> None:
    folder = mine.parent
    moved = tmp_path / "elsewhere"
    folder.rename(moved)
    folder.symlink_to(moved, target_is_directory=True)

    result = run("lineage", "mine")

    assert result.code == REFUSED
    assert f"Can't read remix 'mine': its folder {folder} is a link to a folder." in result.err
    assert "Put the folder itself back in its place" in result.err


def test_lineage_refuses_a_file_it_cannot_read(
    run: RunCli, mine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = Path.read_bytes

    def read_bytes(self: Path) -> bytes:  # what a file with no read permission gives
        if self.name == "run.sh":
            raise PermissionError(13, "Permission denied", str(self))
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)

    result = run("lineage", "mine")

    assert result.code == REFUSED
    assert f"scripts/run.sh in {mine.parent} could not be read. Fix or remove" in result.err


def test_the_record_keeps_lineage_under_the_remix(run: RunCli, mine: Path, home: Path) -> None:
    text = (home / "pile.toml").read_text()

    assert "[[compostskills.remix.lineage]]" in text
    assert "origin" not in text


def test_a_rename_at_the_very_start_is_found(run: RunCli, mine: Path) -> None:
    # Frontmatter and intro deleted, and Steps renamed: nothing of x survives before it.
    mine.write_text("# How to\nDo it.\n# Next moves\nThen.\n")

    assert shown(run)[1:4] == [
        "  frontmatter: from x, removed from your remix",
        "  intro: from x, removed from your remix",
        "  Steps: from x, no longer in your remix",
    ]


@pytest.mark.parametrize(
    ("replacement", "gone"),
    [
        pytest.param("# Later\nThen.\n", "no longer in your remix", id="renamed-text-kept"),
        pytest.param(
            "# Later\nThen, slowly.\n", "no longer in your remix", id="renamed-text-edited"
        ),
        pytest.param(
            "# Later\nThen. And after that, a good many more words of my own about it.\n",
            "no longer in your remix",
            id="renamed-text-kept-and-grown",
        ),
        pytest.param(  # OLI-516 AC-5: the last section deleted and a new one of the person's own
            "# Later\nMy own words about something else.\n",
            "removed from your remix",
            id="replaced-by-new-text",
        ),
    ],
)
def test_a_gone_heading_is_a_rename_only_when_its_text_stayed(
    run: RunCli, mine: Path, replacement: str, gone: str
) -> None:  # OLI-516 AC-5, AC-6
    edit(mine, "# Next moves\nThen.\n", replacement)

    assert shown(run)[4:6] == [f"  Next moves: from x, {gone}", "  Later: yours"]


@pytest.mark.parametrize(
    ("text", "gone"),
    [
        pytest.param("one two five six\n", "no longer in your remix", id="half-kept"),
        pytest.param("one five six seven\n", "removed from your remix", id="under-half-kept"),
    ],
)
def test_a_rename_keeps_at_least_half_of_the_words(
    run: RunCli, tmp_path: Path, home: Path, text: str, gone: str
) -> None:  # OLI-516 AC-6, at the threshold
    make_skill(tmp_path / "four", "u", "# A\none two three four\n# B\nb\n")
    assert run("add", "--path", str(tmp_path / "four")).code == OK
    assert run("remix", "u", "--as", "mine").code == OK
    edit(home / "remixes" / "mine" / "SKILL.md", "# A\none two three four\n", f"# Y\n{text}")

    assert shown(run)[2:4] == [f"  A: from u, {gone}", "  Y: yours"]


def test_a_heading_with_no_text_counts_as_renamed_by_one_of_yours_in_its_place(
    run: RunCli, tmp_path: Path, home: Path
) -> None:  # OLI-516: nothing under the heading, so nothing to have kept
    make_skill(tmp_path / "bare", "w", "# A\n# B\nb\n")
    assert run("add", "--path", str(tmp_path / "bare")).code == OK
    assert run("remix", "w", "--as", "mine").code == OK
    edit(home / "remixes" / "mine" / "SKILL.md", "# A\n", "# Y\n")

    assert shown(run)[2:4] == ["  A: from w, no longer in your remix", "  Y: yours"]


def test_a_rename_at_the_very_end_is_found(run: RunCli, mine: Path) -> None:
    # The file deleted, and Next moves renamed: nothing of x survives after it.
    (mine.parent / "scripts" / "run.sh").unlink()
    edit(mine, "# Next moves\n", "# Later\n")

    assert shown(run)[-3:] == [
        "  Next moves: from x, no longer in your remix",
        "  Later: yours",
        "  file:scripts/run.sh: from x, removed from your remix",
    ]
