"""Whose words each part of a remix holds, read from the page that `compostskills view` saves."""

import re
from pathlib import Path

import pytest

from compostskills import lineage
from tests.conftest import RunCli
from tests.fixtures.acme import SKILL_X, acme, ok
from tests.fixtures.repos import commit
from tests.view import FERNS, FRONT, MOSS, OPENING, STEPS, Seen, SeenParts, edit


def kept_texts(home: Path) -> list[str]:
    """Every file of every kept version, as plain text."""
    return [p.read_bytes().decode() for p in (home / "snapshots").rglob("*") if p.is_file()]


def blocks(skill_md: Path) -> list[str]:
    """SKILL.md cut at its heading lines, knowing nothing of compostskills."""
    return re.split(r"(?m)^(?=#)", skill_md.read_bytes().decode())


def agrees_with_the_files(found: list[Seen], home: Path, remix: str) -> None:
    """The independent check: a part is upstream's exactly when a kept version holds its text."""
    here = [m for m in found if not m.is_file and m.whose != "gone"]
    headed = [m for m in here if m.name not in (FRONT, OPENING)]
    texts = blocks(home / "remixes" / remix / "SKILL.md")[1:]
    assert len(headed) == len(texts)
    for m, text in zip(headed, texts, strict=True):
        assert (m.whose == "upstream") == any(text.strip() in kept for kept in kept_texts(home)), m


UPSTREAM_CHANGED = SKILL_X.replace("Do it.", "Do it twice, slowly.")
UPSTREAM_ADDED = SKILL_X + "# Extra\nOne more thing to do.\n"
UPSTREAM_REMOVED = SKILL_X.replace("# Notes\nKeep.\n", "")


@pytest.mark.parametrize(
    ("upstream", "section", "ruling", "then_edit", "move_on", "whose"),
    [
        pytest.param(UPSTREAM_ADDED, "Extra", "adopt", None, False, "upstream", id="added-adopted"),
        pytest.param(
            UPSTREAM_CHANGED, "Steps", "adopt", None, False, "upstream", id="change-adopted"
        ),
        pytest.param(
            UPSTREAM_CHANGED,
            "Steps",
            "adopt",
            ("slowly", "at my own pace"),
            False,
            "changed",
            id="adopted-then-edited",
        ),
        pytest.param(
            UPSTREAM_CHANGED, "Steps", "ignore", None, True, "upstream", id="change-ignored"
        ),
        pytest.param(
            UPSTREAM_REMOVED, "Notes", "ignore", None, True, "upstream", id="removal-ignored"
        ),
        pytest.param(UPSTREAM_REMOVED, "Notes", "adopt", None, False, "gone", id="removal-adopted"),
        pytest.param(UPSTREAM_REMOVED, "Notes", "adopt", None, True, None, id="then-moved-on"),
    ],
)
def test_a_ruling_shows_whose_words_the_remix_has(
    run: RunCli,
    upstreams: Path,
    tmp_path: Path,
    home: Path,
    seen: SeenParts,
    upstream: str,
    section: str,
    ruling: str,
    then_edit: tuple[str, str] | None,
    move_on: bool,
    whose: str | None,
) -> None:
    repo = acme(upstreams, run, tmp_path)
    commit(repo, {"skills/x/SKILL.md": upstream})
    ok(run, "status")
    ok(run, "rule", "myx", section, ruling, "--note", "why")
    if move_on:
        ok(run, "advance", "acme/skills")
    if then_edit:
        edit(home / "remixes" / "myx" / "SKILL.md", *then_edit)
    found = seen("myx")
    assert {m.name: m.whose for m in found}.get(section) == whose
    agrees_with_the_files(found, home, "myx")


def test_text_adopted_from_a_version_upstream_has_left_is_still_upstreams(
    run: RunCli, upstreams: Path, tmp_path: Path, seen: SeenParts
) -> None:
    """Only the ruling names that version by then: a later status waits on a newer one."""
    repo = acme(upstreams, run, tmp_path)
    ok(run, "remix", "x", "--as", "untouched")
    commit(repo, {"skills/x/SKILL.md": UPSTREAM_CHANGED})
    ok(run, "status")
    ok(run, "rule", "myx", "Steps", "adopt", "--note", "why")
    commit(repo, {"skills/x/SKILL.md": SKILL_X.replace("Do it.", "Never do it.")})
    ok(run, "status")
    for remix in ("myx", "untouched"):
        assert {m.whose for m in seen(remix)} == {"upstream"}


def test_text_copied_by_hand_from_the_version_waiting_is_upstreams(
    run: RunCli, upstreams: Path, tmp_path: Path, home: Path, seen: SeenParts
) -> None:
    repo = acme(upstreams, run, tmp_path)
    commit(repo, {"skills/x/SKILL.md": UPSTREAM_CHANGED})
    ok(run, "status")
    edit(home / "remixes" / "myx" / "SKILL.md", "Do it.", "Do it twice, slowly.")
    assert {m.whose for m in seen("myx")} == {"upstream"}


def test_the_copy_a_ruling_kept_of_the_remix_is_not_upstreams(
    run: RunCli, upstreams: Path, tmp_path: Path, home: Path, seen: SeenParts
) -> None:
    repo = acme(upstreams, run, tmp_path)
    mine = home / "remixes" / "myx" / "SKILL.md"
    edit(mine, "Do it.", "All in my own words.")
    commit(repo, {"skills/x/SKILL.md": UPSTREAM_CHANGED})
    ok(run, "status")
    ok(run, "rule", "myx", "Steps", "adopt", "--replace", "--note", "why")
    edit(mine, "Do it twice, slowly.", "All in my own words.")
    assert {m.name: m.whose for m in seen("myx")}["Steps"] == "changed"


NESTED = (
    "# Garden\nWhat this whole skill is for, in one line.\n## Steps\nWalk to the end of it.\n"
    "## Ferns\nKeep them damp and out of the wind.\n"
)
EMPTY_HEADING = "# Tools\n# Steps\nWalk to the end of it.\n# Ferns\nKeep them damp.\n"


@pytest.mark.parametrize(
    ("body", "old", "new", "shows"),
    [
        pytest.param(
            NESTED,
            "# Garden\n",
            "# Allotment\n",
            {
                "Allotment": "changed",
                "Allotment > Steps": "upstream",
                "Allotment > Ferns": "upstream",
            },
            id="first-heading-retitled",
        ),
        pytest.param(
            NESTED.replace("## Steps", "## Steps\nFirst of all,"),
            "# Garden\nWhat this whole skill is for, in one line.\n## Steps\nFirst of all,\nWalk",
            "# Allotment\nWhat this whole skill is for, in one line.\n## Steps\nFirst of all,\nRun",
            {
                "Allotment": "changed",
                "Allotment > Steps": "changed",
                "Allotment > Ferns": "upstream",
            },
            id="retitled-and-a-part-under-it-edited",
        ),
        pytest.param(
            STEPS + "## Ferns\nKeep them damp.\n",
            "## Ferns",
            "# Mine\nMy own.\n## Ferns",
            {"Steps": "upstream", "Mine": "yours", "Mine > Ferns": "upstream"},
            id="own-heading-above-a-lower-one",
        ),
        pytest.param(
            STEPS,
            STEPS,
            STEPS + "# Slugs\nThey come at night.\n",
            {"Steps": "upstream", "Slugs": "yours"},
            id="own-part",
        ),
        pytest.param(
            STEPS,
            "# Steps",
            "# Steps\nMy own way to do it.\n# Steps",
            {"Steps": "yours", "Steps ": "upstream"},
            id="own-part-with-upstreams-heading-above-it",
        ),
        pytest.param(
            EMPTY_HEADING + MOSS,
            EMPTY_HEADING + MOSS,
            EMPTY_HEADING.replace("# Tools\n", "") + "# Slugs\nThey come at night.\n" + MOSS,
            {
                "Tools": "gone",
                "Steps": "upstream",
                "Ferns": "upstream",
                "Slugs": "yours",
                "Moss": "upstream",
            },
            id="empty-heading-gone-own-part-elsewhere",
        ),
        pytest.param(
            EMPTY_HEADING,
            "# Tools\n",
            "# Kit\n",
            {"Kit": "changed", "Steps": "upstream", "Ferns": "upstream"},
            id="empty-heading-retitled-in-its-place",
        ),
        pytest.param(
            STEPS + FERNS + MOSS,
            STEPS + FERNS,
            FERNS + STEPS,
            {"Ferns": "upstream", "Steps": "upstream", "Moss": "upstream"},
            id="parts-moved",
        ),
        pytest.param(
            STEPS + FERNS + MOSS,
            STEPS + FERNS + MOSS,
            FERNS + MOSS + STEPS.replace("# Steps", "# Way").replace("third", "fourth"),
            {"Steps": None, "Ferns": "upstream", "Moss": "upstream", "Way": "changed"},
            id="moved-retitled-and-edited",
        ),
        pytest.param(
            "# Example\nThe first of the two examples.\n# Example\nAnd this is the second one.\n",
            "# Example\nThe first of the two examples.\n",
            "",
            {"Example": "gone", "Example ": "upstream"},
            id="first-of-two-with-one-heading-gone",
        ),
        pytest.param(
            STEPS,
            STEPS,
            STEPS + STEPS,
            {"Steps": "upstream", "Steps ": "upstream"},
            id="upstreams-text-twice",
        ),
        pytest.param(
            STEPS,
            STEPS,
            STEPS.replace("\n", "\r\n") + "\r\n\r\n",
            {"Steps": "upstream"},
            id="line-endings-and-blank-lines",
        ),
    ],
)
def test_an_edit_shows_whose_words_each_part_holds(
    remixed,
    home: Path,
    seen: SeenParts,
    body: str,
    old: str,
    new: str,
    shows: dict[str, str | None],
) -> None:
    edit(remixed(body), old, new)
    parts = seen()
    found = [m for m in parts if m.name not in (FRONT, OPENING)]
    expected = [(name.strip(), whose) for name, whose in shows.items() if whose is not None]
    assert [(m.name, m.whose) for m in found] == expected
    if "\r\n" not in new:
        agrees_with_the_files(parts, home, "mine")


def test_a_part_added_after_one_with_no_line_break_leaves_it_as_it_was(
    remixed, seen: SeenParts
) -> None:
    mine = remixed(STEPS + FERNS.rstrip("\n"))
    mine.write_text(mine.read_text() + "\n\n# Slugs\nThey come at night.\n")
    shown = {m.name: m.whose for m in seen()}
    assert (shown["Ferns"], shown["Slugs"]) == ("upstream", "yours")


GUIDE = "A long guide to keeping ferns alive through a dry summer, with notes on watering.\n"


@pytest.mark.parametrize(
    ("files", "change", "shows"),
    [
        pytest.param(
            {"a.md": GUIDE},
            lambda f: (f / "a.md").rename(f / "b.md"),
            {"b.md": "upstream"},
            id="renamed",
        ),
        pytest.param(
            {"docs/a.md": GUIDE},
            lambda f: ((f / "docs/a.md").unlink(), (f / "b.md").write_text(GUIDE + "Mine.\n")),
            {"b.md": "changed"},
            id="moved-out-of-its-folder-and-edited",
        ),
        pytest.param(
            {"a.md": "Short.\n"},
            lambda f: ((f / "a.md").unlink(), (f / "b.md").write_text("Short, and mine.\n")),
            {"a.md": "gone", "b.md": "yours"},
            id="too-short-to-know-again",
        ),
        pytest.param(
            {"a.png": b"\xff\xd8 one two three four five six seven eight nine"},
            lambda f: (
                (f / "a.png").unlink(),
                (f / "b.png").write_bytes(b"\xff\xd8 one two three four five six seven eight"),
            ),
            {"a.png": "gone", "b.png": "yours"},
            id="not-text",
        ),
        pytest.param(
            {"a/__init__.py": "", "b/__init__.py": ""},
            lambda f: (f / "b/__init__.py").write_text("import mine\n"),
            {"a/__init__.py": "upstream", "b/__init__.py": "changed"},
            id="one-of-two-alike-edited",
        ),
        pytest.param(
            {"a.md": GUIDE, "b.md": GUIDE},
            lambda f: (f / "b.md").unlink(),
            {"a.md": "upstream", "b.md": "gone"},
            id="second-of-two-alike-gone",
        ),
        pytest.param(
            {"a.md": GUIDE, "b.md": GUIDE},
            lambda f: (f / "a.md").unlink(),
            {"a.md": "gone", "b.md": "upstream"},
            id="first-of-two-alike-gone",
        ),
    ],
)
def test_files_show_whose_words_they_hold(remixed, seen: SeenParts, files, change, shows) -> None:
    change(remixed(STEPS, files).parent)
    assert {m.name: m.whose for m in seen() if m.is_file} == shows


def test_a_section_taken_out_to_a_file_and_edited_is_the_persons(remixed, seen: SeenParts) -> None:
    mine = remixed(STEPS + MOSS)
    edit(mine, STEPS, "")
    (mine.parent / "steps.md").write_text(STEPS.replace("third", "fourth"))
    shown = {m.name: m.whose for m in seen()}
    assert (shown["Steps"], shown["steps.md"]) == ("gone", "yours")


def test_a_long_original_goes_to_the_closest_part(remixed, seen: SeenParts) -> None:
    """Two parts keep half of it: the one that keeps more is it, whichever comes first."""
    mine = remixed(STEPS + MOSS)
    half = "# Half\nWalk to the end of the garden, then look at the sky.\n"
    most = STEPS.replace("# Steps", "# Most").replace("third", "fourth")
    edit(mine, STEPS, half + most)
    shown = {m.name: m.whose for m in seen()}
    assert (shown["Half"], shown["Most"]) == ("yours", "changed")


def test_a_renamed_folder_of_long_edited_files_is_matched_quickly(
    remixed, seen: SeenParts, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every file shares most of its words with every other, so comparing each pair word by word
    would take minutes for a big folder. Each needs it once."""
    lined_up = []
    share_kept = lineage.share_kept

    def counted(gone: str, mine: str) -> float:
        lined_up.append(gone)
        return share_kept(gone, mine)

    monkeypatch.setattr("compostskills.lineage.share_kept", counted)
    files = {
        f"refs/{i}.md": " ".join(f"word{(i * 7 + n * n) % 97}" for n in range(200)) + f" file{i}\n"
        for i in range(20)
    }
    folder = remixed(STEPS, files).parent
    (folder / "refs").rename(folder / "docs")
    for path in (folder / "docs").iterdir():
        path.write_text(path.read_text() + "And a line of mine.\n")
    shown = {m.name: m.whose for m in seen() if m.is_file}
    assert shown == {f"docs/{i}.md": "changed" for i in range(20)}
    assert len(lined_up) <= 2 * len(files)


def test_a_long_table_of_numbers_is_known_by_the_words_it_shares(
    remixed, seen: SeenParts, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("compostskills.lineage.share_kept", None)  # lining it up takes too long
    table = "1,2,3,4,5\n" * 1500
    folder = remixed(STEPS, {"a.csv": table}).parent
    (folder / "a.csv").unlink()
    (folder / "b.csv").write_text(table + "6,7,8,9,10\n")
    assert {m.name: m.whose for m in seen()}["b.csv"] == "changed"


# A blank opening (OLI-715)

BLANK = "\n" + STEPS + MOSS


@pytest.mark.parametrize(
    ("old", "new", "shows"),
    [
        pytest.param("\n# Steps", "\n# Steps", None, id="nothing"),
        pytest.param("\n# Steps", "# Steps", None, id="blank-line-deleted"),
        pytest.param("\n# Steps", "\n\n \n# Steps", None, id="more-blank-lines"),
        pytest.param("\n# Steps", "\nStart here.\n# Steps", "yours", id="opening-words-written"),
    ],
)
def test_a_blank_opening_is_not_a_part(
    remixed, seen: SeenParts, old: str, new: str, shows: str | None
) -> None:
    edit(remixed(BLANK), "---\n" + old, "---\n" + new)
    found = {m.name: m.whose for m in seen()}
    assert found.pop(OPENING, None) == shows
    assert found == {FRONT: "upstream", "Steps": "upstream", "Moss": "upstream"}


def test_opening_words_that_were_there_can_be_left_out(remixed, seen: SeenParts) -> None:
    edit(remixed("Read me first.\n" + STEPS), "Read me first.\n", "\n")
    assert {m.name: m.whose for m in seen()}[OPENING] == "gone"
