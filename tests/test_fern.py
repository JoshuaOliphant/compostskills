"""`compostskills fern`: a remix drawn as a fern, a leaflet per section, by whose words it is."""

import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from compostskills import fern, lineage, remixes, whose
from compostskills.errors import OK, REFUSED
from compostskills.fern import Part
from compostskills.manifest import Manifest
from compostskills.store import Store
from tests.conftest import CliResult, RunCli, make_skill, tree_state
from tests.fixtures.acme import SKILL_X, acme, ok
from tests.fixtures.repos import commit

SVG = "{http://www.w3.org/2000/svg}"


@dataclass(frozen=True)
class Mark:
    """A leaflet or a stub as the picture has it."""

    frond: str
    name: str
    said: str
    looks: str  # what its colors and spores say, read from the marks alone
    base: tuple[float, float]
    tip: tuple[float, float]
    length: float
    tint: str
    points: tuple[tuple[float, float], ...]


def points(path: ElementTree.Element) -> list[tuple[float, float]]:
    return [(float(x), float(y)) for x, y in re.findall(r"(-?[\d.]+) (-?[\d.]+)", path.attrib["d"])]


def is_violet(color: str) -> bool:
    red, green, blue = bytes.fromhex(color[1:])
    return blue > green and red > green


def looks(mark: ElementTree.Element) -> str:
    """Whose words a mark shows. Colors and spores must agree, so either alone can be read."""
    faces = [
        p.attrib["fill"] for p in mark.findall(f"{SVG}path") if p.get("fill", "none") != "none"
    ]
    rows = len(mark.findall(f"{SVG}g"))
    if not faces:
        assert rows == 0
        return "stub"
    by_color = {(False, False): "olive", (False, True): "half", (True, True): "violet"}
    by_spores = ["olive", "half", "violet"]
    color = by_color[is_violet(faces[0]), is_violet(faces[1])]
    assert color == by_spores[rows]
    return color


def marks(svg: str) -> list[Mark]:
    return marks_on(ElementTree.fromstring(svg))


def marks_on(fern: ElementTree.Element) -> list[Mark]:
    found = []
    for frond in fern.findall(f"{SVG}g"):
        for mark in frond.findall(f"{SVG}g"):
            name, _, said = (mark.findtext(f"{SVG}title") or "").rpartition(": ")
            paths = mark.findall(f"{SVG}path")
            rib = points(paths[-1])
            found.append(
                Mark(
                    frond.attrib["data-frond"],
                    name,
                    said,
                    looks(mark),
                    rib[0],
                    rib[-1],
                    sum(math.dist(a, b) for a, b in zip(rib, rib[1:], strict=False)),
                    paths[0].get("fill", ""),
                    tuple(p for path in paths for p in points(path)),
                )
            )
    return found


def stalk(svg: str, frond: str = "SKILL.md") -> list[tuple[float, float]]:
    found = [g for g in ElementTree.fromstring(svg) if g.get("data-frond") == frond]
    return points(found[0].findall(f"{SVG}path")[-1])


def side(mark: Mark) -> int:
    return 1 if mark.tip[0] > mark.base[0] else -1


Draw = Callable[..., str]


@pytest.fixture
def picture(run: RunCli, home: Path) -> Draw:
    """Draws a remix through the command and returns the picture's text."""

    def drawn(remix: str = "mine") -> str:
        result = run("fern", remix)
        assert result.code == OK, result.err
        return (home / "ferns" / f"{remix}.svg").read_text(encoding="utf-8")

    return drawn


@pytest.fixture
def remixed(tmp_path: Path, run: RunCli, home: Path) -> Callable[..., Path]:
    """Brings in skill `x` with a body and files, remixes it as `mine`, returns its SKILL.md."""

    def made(body: str, files: dict[str, str | bytes] | None = None, skill: str = "x") -> Path:
        folder = make_skill(tmp_path / f"pack-{skill}", skill, body)
        for rel, text in (files or {}).items():
            path = folder / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text if isinstance(text, bytes) else text.encode())
        ok(run, "add", "--path", str(folder.parent))
        ok(run, "remix", skill, "--as", "mine")
        return home / "remixes" / "mine" / "SKILL.md"

    return made


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_bytes().decode()
    assert old in text
    path.write_bytes(text.replace(old, new, 1).encode())


STEPS = "# Steps\nWalk to the end of the garden, then look under the third pot for it.\n"
FERNS = "# Ferns\nKeep them damp, out of the wind and away from the afternoon sun.\n"
MOSS = "# Moss\nLeave it alone; it does well enough on the north side of anything.\n"
BODY = "Read me first.\n" + STEPS + FERNS + MOSS


# What the command does


def test_it_saves_a_picture_and_says_where(run: RunCli, remixed, home: Path) -> None:
    remixed(BODY)
    result = run("fern", "mine")
    assert (result.code, result.err) == (OK, "")
    assert result.out.splitlines() == [
        str(home / "ferns" / "mine.svg"),
        "5 sections: 5 came with x.",
    ]
    assert (home / "ferns" / "mine.svg").is_file()


def test_every_part_is_on_it_once_in_lineages_order(run: RunCli, remixed, picture: Draw) -> None:
    mine = remixed(
        BODY,
        {"references/a.md": "A.\n", "scripts/run.sh": "echo\n", "notes.txt": "N.\n", "old.txt": ""},
    )
    edit(mine, "third pot", "fourth pot")
    edit(mine, FERNS, "# Slugs\nThey come at night.\n")
    (mine.parent / "old.txt").unlink()
    listed = json.loads(run("lineage", "mine", "--json").out)["sections"]
    present = [
        s["section"].removeprefix("file:")
        for s in listed
        if s["status"] not in ("removed", "no_longer")
    ]
    drawn = marks(picture())
    leaflets = [m for m in drawn if m.looks != "stub"]
    in_order = sorted(leaflets, key=lambda m: m.frond != "SKILL.md")
    assert sorted(m.name for m in in_order) == sorted(present)
    assert [m.name for m in in_order if m.frond == "SKILL.md"] == present[: len(present) - 3]
    assert [m.name for m in drawn if m.frond == "SKILL.md"] == [
        *("frontmatter", "intro", "Steps", "Ferns", "Slugs", "Moss")
    ]
    assert {m.name: (m.looks, m.said) for m in drawn} == {
        "frontmatter": ("olive", "came with x"),
        "intro": ("olive", "came with x"),
        "Steps": ("half", "came with x, changed by you"),
        "Slugs": ("violet", "yours"),
        "Ferns": ("stub", "came with x, now gone"),
        "Moss": ("olive", "came with x"),
        "notes.txt": ("olive", "came with x"),
        "old.txt": ("stub", "came with x, now gone"),
        "references/a.md": ("olive", "came with x"),
        "scripts/run.sh": ("olive", "came with x"),
    }


def test_the_same_remix_gives_the_same_bytes(remixed, picture: Draw) -> None:
    edit(remixed(BODY, {"a/b.md": "B.\n"}), "third pot", "fourth pot")
    assert picture() == picture()


def test_the_words_count_whose_parts_they_are(tmp_path: Path, run: RunCli, home: Path) -> None:
    body = "Intro.\n" + "".join(f"# Part {i}\nThe text of part number {i}.\n" for i in range(6))
    folder = make_skill(tmp_path / "pack", "review", body)
    for name in ("a.md", "b.md"):
        (folder / name).write_text(f"{name}\n")
    ok(run, "add", "--path", str(tmp_path / "pack"))
    ok(run, "remix", "review", "--as", "review")
    mine = home / "remixes" / "review" / "SKILL.md"
    edit(mine, "# Part 0\nThe text of part number 0.\n", "")
    edit(mine, "part number 1", "the first part")
    mine.write_text(mine.read_text() + "# Mine\nAll my own.\n# Also mine\nThis as well.\n")
    (mine.parent / "c.md").write_text("Another of my own.\n")
    said = (
        "9 sections: 6 came with review, 1 you edited, 2 are yours. 1 more is gone. "
        "3 files: 2 came with it, 1 is yours."
    )
    result = run("fern", "review")
    assert result.out.splitlines()[1:] == [said]
    drawn = ElementTree.parse(home / "ferns" / "review.svg").getroot()
    assert (drawn.findtext(f"{SVG}title"), drawn.findtext(f"{SVG}desc")) == ("review", said)
    assert drawn.attrib["role"] == "img"


@pytest.mark.parametrize(
    ("change", "said"),
    [
        pytest.param(
            lambda mine: mine.write_text("# Mine\n"),
            "1 section: 1 is yours. 5 more are gone. 1 file: 1 came with x.",
            id="one-of-each",
        ),
        pytest.param(
            lambda mine: mine.write_text(""),
            "5 sections are gone. 1 file: 1 came with x.",
            id="nothing-left-in-skill-md",
        ),
        pytest.param(
            lambda mine: (mine.write_text(BODY), (mine.parent / "a.md").unlink()),
            "4 sections: 4 came with x. 1 more is gone. 1 file is gone.",
            id="the-only-file-gone",
        ),
    ],
)
def test_the_words_leave_out_a_count_of_none(run: RunCli, remixed, change, said: str) -> None:
    change(remixed(BODY, {"a.md": "A.\n"}))
    assert run("fern", "mine").out.splitlines()[1] == said


def test_an_empty_skill_still_has_a_fern(tmp_path: Path, run: RunCli, picture: Draw) -> None:
    (tmp_path / "pack" / "bare").mkdir(parents=True)
    (tmp_path / "pack" / "bare" / "SKILL.md").write_text("")
    ok(run, "add", "--path", str(tmp_path / "pack"))
    ok(run, "remix", "bare", "--as", "mine")
    assert run("fern", "mine").out.splitlines()[1] == "It has no text."
    drawn = picture()
    assert marks(drawn) == []
    assert len(stalk(drawn)) > 2


def test_a_terminal_gets_the_same_words(run: RunCli, remixed) -> None:
    remixed(BODY)
    plain = run("fern", "mine")
    assert run("fern", "mine", env={"FORCE_COLOR": "1"}) == plain
    assert "\x1b" not in plain.out


def test_drawing_changes_nothing_but_the_picture(run: RunCli, remixed, home: Path) -> None:
    remixed(BODY)
    before = tree_state(home)
    ok(run, "fern", "mine")
    after = [(name, data) for name, data in tree_state(home) if not name.startswith("ferns/")]
    assert after == before


def _no_remix(_: Path) -> None:
    """Asks for a remix that isn't there."""


def _folder_missing(home: Path) -> None:
    (home / "remixes" / "mine").rename(home / "moved")


def _damaged(home: Path) -> None:
    kept = next((home / "snapshots").glob("*/SKILL.md"))
    kept.write_text("Not what was stored.\n")


def _lost(home: Path) -> None:
    next((home / "snapshots").iterdir()).rename(home / "elsewhere")


def _a_file_in_the_way(home: Path) -> None:
    (home / "ferns").rename(home / "ferns-before")
    (home / "ferns").write_text("Not a folder.\n")


def _a_folder_in_the_way(home: Path) -> None:
    (home / "ferns" / "mine.svg").unlink()
    (home / "ferns" / "mine.svg").mkdir()


@pytest.mark.parametrize(
    ("name", "arrange", "why"),
    [
        pytest.param("other", _no_remix, "No remix named 'other'.", id="no-such-remix"),
        pytest.param("mine", _folder_missing, "The folder of remix 'mine' is missing", id="moved"),
        pytest.param("mine", _damaged, "damaged", id="kept-version-damaged"),
        pytest.param("mine", _lost, "damaged", id="kept-version-missing"),
        pytest.param("mine", _a_file_in_the_way, "ferns is a file", id="a-file-named-ferns"),
        pytest.param("mine", _a_folder_in_the_way, "mine.svg is a folder", id="a-folder-as-svg"),
    ],
)
def test_a_refusal_says_why_and_keeps_the_last_picture(
    run: RunCli, remixed, home: Path, name: str, arrange: Callable[[Path], None], why: str
) -> None:
    remixed(BODY)
    ok(run, "fern", "mine")
    arrange(home)
    before = tree_state(home)
    result = run("fern", name)
    assert (result.code, result.out) == (REFUSED, "")
    assert why in result.err
    assert tree_state(home) == before


def test_a_ferns_folder_that_cant_be_written_is_said_plainly(
    run: RunCli, remixed, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    remixed(BODY)
    ok(run, "fern", "mine")
    before = tree_state(home)

    def refused(*_: object, **__: object) -> None:  # root can write anywhere, so no chmod here
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr("compostskills.files.tempfile.mkstemp", refused)
    result = run("fern", "mine")
    assert (result.code, result.out) == (REFUSED, "")
    assert result.err.startswith(f"Can't use {home / 'ferns'}: permission denied.")
    assert tree_state(home) == before


def test_a_strangers_names_stay_text(remixed, picture: Draw) -> None:
    mine = remixed(
        '# <script>alert(1)</script> & "quotes"\nText.\n# Bell \x07 here\nText.\n',
        {"<b>&.md": "A.\n", "a\"b'/c.md": "C.\n"},
    )
    mine.write_bytes(mine.read_bytes() + b"# Not \xff text\nMine.\n")
    svg = picture()
    names = {m.name for m in marks(svg)}
    assert '<script>alert(1)</script> & "quotes"' in names
    assert {"Bell \ufffd here", "Not \ufffd text", "<b>&.md", "a\"b'/c.md"} <= names
    tags = {e.tag.removeprefix(SVG) for e in ElementTree.fromstring(svg).iter()}
    assert tags == {
        *("svg", "title", "desc", "defs", "filter", "feDropShadow", "rect", "g", "path", "circle")
    }
    outside = re.sub(r">[^<]*<", "><", svg).replace("http://www.w3.org/2000/svg", "", 1)
    assert not re.search(r"https?:|href|url\((?!#pressed\))| on\w+=", outside)


# Whose words


def kept_texts(home: Path) -> list[str]:
    """Every file of every kept version, as plain text."""
    return [p.read_bytes().decode() for p in (home / "snapshots").rglob("*") if p.is_file()]


def blocks(skill_md: Path) -> list[str]:
    """SKILL.md cut at its heading lines, knowing nothing of compostskills."""
    return re.split(r"(?m)^(?=#)", skill_md.read_bytes().decode())


def agrees_with_the_files(svg: str, home: Path, remix: str) -> None:
    """The independent check: a part is olive exactly when a kept version holds its text."""
    drawn = [m for m in marks(svg) if m.frond == "SKILL.md" and m.looks != "stub"]
    headed = [m for m in drawn if m.name not in ("frontmatter", "intro")]
    texts = blocks(home / "remixes" / remix / "SKILL.md")[1:]
    assert len(headed) == len(texts)
    for m, text in zip(headed, texts, strict=True):
        assert (m.looks == "olive") == any(text.strip() in kept for kept in kept_texts(home)), m


UPSTREAM_CHANGED = SKILL_X.replace("Do it.", "Do it twice, slowly.")
UPSTREAM_ADDED = SKILL_X + "# Extra\nOne more thing to do.\n"
UPSTREAM_REMOVED = SKILL_X.replace("# Notes\nKeep.\n", "")


@pytest.mark.parametrize(
    ("upstream", "section", "ruling", "then_edit", "move_on", "looks_like"),
    [
        pytest.param(UPSTREAM_ADDED, "Extra", "adopt", None, False, "olive", id="added-adopted"),
        pytest.param(UPSTREAM_CHANGED, "Steps", "adopt", None, False, "olive", id="change-adopted"),
        pytest.param(
            UPSTREAM_CHANGED,
            "Steps",
            "adopt",
            ("slowly", "at my own pace"),
            False,
            "half",
            id="adopted-then-edited",
        ),
        pytest.param(UPSTREAM_CHANGED, "Steps", "ignore", None, True, "olive", id="change-ignored"),
        pytest.param(
            UPSTREAM_REMOVED, "Notes", "ignore", None, True, "olive", id="removal-ignored"
        ),
        pytest.param(UPSTREAM_REMOVED, "Notes", "adopt", None, False, "stub", id="removal-adopted"),
        pytest.param(UPSTREAM_REMOVED, "Notes", "adopt", None, True, None, id="then-moved-on"),
    ],
)
def test_a_ruling_shows_whose_words_the_remix_has(
    run: RunCli,
    upstreams: Path,
    tmp_path: Path,
    home: Path,
    picture: Draw,
    upstream: str,
    section: str,
    ruling: str,
    then_edit: tuple[str, str] | None,
    move_on: bool,
    looks_like: str | None,
) -> None:
    repo = acme(upstreams, run, tmp_path)
    commit(repo, {"skills/x/SKILL.md": upstream})
    ok(run, "status")
    ok(run, "rule", "myx", section, ruling, "--note", "why")
    if move_on:
        ok(run, "advance", "acme/skills")
    if then_edit:
        edit(home / "remixes" / "myx" / "SKILL.md", *then_edit)
    svg = picture("myx")
    assert {m.name: m.looks for m in marks(svg)}.get(section) == looks_like
    agrees_with_the_files(svg, home, "myx")


def test_text_adopted_from_a_version_upstream_has_left_is_still_upstreams(
    run: RunCli, upstreams: Path, tmp_path: Path, picture: Draw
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
        assert {m.looks for m in marks(picture(remix))} == {"olive"}


def test_text_copied_by_hand_from_the_version_waiting_is_upstreams(
    run: RunCli, upstreams: Path, tmp_path: Path, home: Path, picture: Draw
) -> None:
    repo = acme(upstreams, run, tmp_path)
    commit(repo, {"skills/x/SKILL.md": UPSTREAM_CHANGED})
    ok(run, "status")
    edit(home / "remixes" / "myx" / "SKILL.md", "Do it.", "Do it twice, slowly.")
    assert {m.looks for m in marks(picture("myx"))} == {"olive"}


def test_the_copy_a_ruling_kept_of_the_remix_is_not_upstreams(
    run: RunCli, upstreams: Path, tmp_path: Path, home: Path, picture: Draw
) -> None:
    repo = acme(upstreams, run, tmp_path)
    mine = home / "remixes" / "myx" / "SKILL.md"
    edit(mine, "Do it.", "All in my own words.")
    commit(repo, {"skills/x/SKILL.md": UPSTREAM_CHANGED})
    ok(run, "status")
    ok(run, "rule", "myx", "Steps", "adopt", "--replace", "--note", "why")
    edit(mine, "Do it twice, slowly.", "All in my own words.")
    assert {m.name: m.looks for m in marks(picture("myx"))}["Steps"] == "half"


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
            {"Allotment": "half", "Allotment > Steps": "olive", "Allotment > Ferns": "olive"},
            id="first-heading-retitled",
        ),
        pytest.param(
            NESTED.replace("## Steps", "## Steps\nFirst of all,"),
            "# Garden\nWhat this whole skill is for, in one line.\n## Steps\nFirst of all,\nWalk",
            "# Allotment\nWhat this whole skill is for, in one line.\n## Steps\nFirst of all,\nRun",
            {"Allotment": "half", "Allotment > Steps": "half", "Allotment > Ferns": "olive"},
            id="retitled-and-a-part-under-it-edited",
        ),
        pytest.param(
            STEPS + "## Ferns\nKeep them damp.\n",
            "## Ferns",
            "# Mine\nMy own.\n## Ferns",
            {"Steps": "olive", "Mine": "violet", "Mine > Ferns": "olive"},
            id="own-heading-above-a-lower-one",
        ),
        pytest.param(
            STEPS,
            STEPS,
            STEPS + "# Slugs\nThey come at night.\n",
            {"Steps": "olive", "Slugs": "violet"},
            id="own-part",
        ),
        pytest.param(
            STEPS,
            "# Steps",
            "# Steps\nMy own way to do it.\n# Steps",
            {"Steps": "violet", "Steps #2": "olive"},
            id="own-part-with-upstreams-heading-above-it",
        ),
        pytest.param(
            EMPTY_HEADING + MOSS,
            EMPTY_HEADING + MOSS,
            EMPTY_HEADING.replace("# Tools\n", "") + "# Slugs\nThey come at night.\n" + MOSS,
            {
                "Tools": "stub",
                "Steps": "olive",
                "Ferns": "olive",
                "Slugs": "violet",
                "Moss": "olive",
            },
            id="empty-heading-gone-own-part-elsewhere",
        ),
        pytest.param(
            EMPTY_HEADING,
            "# Tools\n",
            "# Kit\n",
            {"Kit": "half", "Steps": "olive", "Ferns": "olive"},
            id="empty-heading-retitled-in-its-place",
        ),
        pytest.param(
            STEPS + FERNS + MOSS,
            STEPS + FERNS,
            FERNS + STEPS,
            {"Ferns": "olive", "Steps": "olive", "Moss": "olive"},
            id="parts-moved",
        ),
        pytest.param(
            STEPS + FERNS + MOSS,
            STEPS + FERNS + MOSS,
            FERNS + MOSS + STEPS.replace("# Steps", "# Way").replace("third", "fourth"),
            {"Steps": None, "Ferns": "olive", "Moss": "olive", "Way": "half"},
            id="moved-retitled-and-edited",
        ),
        pytest.param(
            "# Example\nThe first of the two examples.\n# Example\nAnd this is the second one.\n",
            "# Example\nThe first of the two examples.\n",
            "",
            {"Example": "stub", "Example ": "olive"},
            id="first-of-two-with-one-heading-gone",
        ),
        pytest.param(
            STEPS,
            STEPS,
            STEPS + STEPS,
            {"Steps": "olive", "Steps #2": "olive"},
            id="upstreams-text-twice",
        ),
        pytest.param(
            STEPS,
            STEPS,
            STEPS.replace("\n", "\r\n") + "\r\n\r\n",
            {"Steps": "olive"},
            id="line-endings-and-blank-lines",
        ),
    ],
)
def test_an_edit_shows_whose_words_each_part_holds(
    remixed, home: Path, picture: Draw, body: str, old: str, new: str, shows: dict[str, str | None]
) -> None:
    edit(remixed(body), old, new)
    svg = picture()
    drawn = [m for m in marks(svg) if m.name not in ("frontmatter", "intro")]
    expected = [(name.strip(), look) for name, look in shows.items() if look is not None]
    assert [(m.name, m.looks) for m in drawn] == expected
    if "\r\n" not in new:
        agrees_with_the_files(svg, home, "mine")


def test_a_part_added_after_one_with_no_line_break_leaves_it_as_it_was(
    remixed, picture: Draw
) -> None:
    mine = remixed(STEPS + FERNS.rstrip("\n"))
    mine.write_text(mine.read_text() + "\n\n# Slugs\nThey come at night.\n")
    shown = {m.name: m.looks for m in marks(picture())}
    assert (shown["Ferns"], shown["Slugs"]) == ("olive", "violet")


GUIDE = "A long guide to keeping ferns alive through a dry summer, with notes on watering.\n"


@pytest.mark.parametrize(
    ("files", "change", "shows"),
    [
        pytest.param(
            {"a.md": GUIDE},
            lambda f: (f / "a.md").rename(f / "b.md"),
            {"b.md": "olive"},
            id="renamed",
        ),
        pytest.param(
            {"docs/a.md": GUIDE},
            lambda f: ((f / "docs/a.md").unlink(), (f / "b.md").write_text(GUIDE + "Mine.\n")),
            {"b.md": "half"},
            id="moved-out-of-its-folder-and-edited",
        ),
        pytest.param(
            {"a.md": "Short.\n"},
            lambda f: ((f / "a.md").unlink(), (f / "b.md").write_text("Short, and mine.\n")),
            {"a.md": "stub", "b.md": "violet"},
            id="too-short-to-know-again",
        ),
        pytest.param(
            {"a.png": b"\xff\xd8 one two three four five six seven eight nine"},
            lambda f: (
                (f / "a.png").unlink(),
                (f / "b.png").write_bytes(b"\xff\xd8 one two three four five six seven eight"),
            ),
            {"a.png": "stub", "b.png": "violet"},
            id="not-text",
        ),
        pytest.param(
            {"a/__init__.py": "", "b/__init__.py": ""},
            lambda f: (f / "b/__init__.py").write_text("import mine\n"),
            {"a/__init__.py": "olive", "b/__init__.py": "half"},
            id="one-of-two-alike-edited",
        ),
        pytest.param(
            {"a.md": GUIDE, "b.md": GUIDE},
            lambda f: (f / "b.md").unlink(),
            {"a.md": "olive", "b.md": "stub"},
            id="second-of-two-alike-gone",
        ),
        pytest.param(
            {"a.md": GUIDE, "b.md": GUIDE},
            lambda f: (f / "a.md").unlink(),
            {"a.md": "stub", "b.md": "olive"},
            id="first-of-two-alike-gone",
        ),
    ],
)
def test_files_show_whose_words_they_hold(remixed, picture: Draw, files, change, shows) -> None:
    change(remixed(STEPS, files).parent)
    assert {m.name: m.looks for m in marks(picture()) if m.frond != "SKILL.md"} == shows


def test_a_section_taken_out_to_a_file_and_edited_is_the_persons(remixed, picture: Draw) -> None:
    mine = remixed(STEPS + MOSS)
    edit(mine, STEPS, "")
    (mine.parent / "steps.md").write_text(STEPS.replace("third", "fourth"))
    shown = {m.name: m.looks for m in marks(picture())}
    assert (shown["Steps"], shown["steps.md"]) == ("stub", "violet")


def test_upstreams_part_keeps_its_green_when_its_name_changes(remixed, picture: Draw) -> None:
    mine = remixed(STEPS + MOSS)
    before = {m.name: m.tint for m in marks(picture())}
    edit(mine, "# Steps", "# Steps\nMy own way.\n# Steps")
    after = {m.name: m.tint for m in marks(picture())}
    assert after["Steps #2"] == before["Steps"]


def test_only_a_part_on_its_own_frond_keeps_its_place(run: RunCli, remixed, home: Path) -> None:
    mine = remixed(STEPS, {"docs/a.md": GUIDE, "docs/b.md": "B.\n"})
    (mine.parent / "docs/a.md").rename(mine.parent / "a.md")
    m = Manifest.load(home / "pile.toml")
    parts = whose.parts(m, Store(home), remixes.get(m, home, "mine"))
    assert {p.key: p.place for p in parts} == {
        "frontmatter": 0,
        "Steps": 1,
        "file:a.md": None,
        "file:docs/b.md": 1,
    }


def test_a_long_original_goes_to_the_closest_part(remixed, picture: Draw) -> None:
    """Two parts keep half of it: the one that keeps more is it, whichever comes first."""
    mine = remixed(STEPS + MOSS)
    half = "# Half\nWalk to the end of the garden, then look at the sky.\n"
    most = STEPS.replace("# Steps", "# Most").replace("third", "fourth")
    edit(mine, STEPS, half + most)
    shown = {m.name: m.looks for m in marks(picture())}
    assert (shown["Half"], shown["Most"]) == ("violet", "half")


def test_a_renamed_folder_of_long_edited_files_is_matched_quickly(
    remixed, picture: Draw, monkeypatch: pytest.MonkeyPatch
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
    shown = {m.name: m.looks for m in marks(picture()) if m.frond != "SKILL.md"}
    assert shown == {f"docs/{i}.md": "half" for i in range(20)}
    assert len(lined_up) <= 2 * len(files)


def test_a_long_table_of_numbers_is_known_by_the_words_it_shares(
    remixed, picture: Draw, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("compostskills.lineage.share_kept", None)  # lining it up takes too long
    table = "1,2,3,4,5\n" * 1500
    folder = remixed(STEPS, {"a.csv": table}).parent
    (folder / "a.csv").unlink()
    (folder / "b.csv").write_text(table + "6,7,8,9,10\n")
    assert {m.name: m.looks for m in marks(picture())}["b.csv"] == "half"


# The plant


def part(name: str, whose: fern.Whose = "upstream", size: int = 600, place: int | None = 0) -> Part:
    return Part(name, whose, size, None if whose == "yours" else name, place)


def untouched(sections: int, files: int, size: int = 600) -> list[Part]:
    """A skill as it was brought in, its files in three folders and loose."""
    folders = ("references/", "scripts/", "assets/", "")
    return [part(f"Part {i}", size=size, place=i) for i in range(sections)] + [
        part(f"file:{folders[i % 4]}{i}.md", size=size, place=i // 4) for i in range(files)
    ]


def draw(parts: list[Part], skill: str = "x") -> str:
    return fern.draw("mine", skill, "said", parts)


def test_leaflets_go_up_the_stalk_in_order_on_alternate_sides() -> None:
    drawn = marks(draw(untouched(5, 0)))
    assert [m.name for m in drawn] == [f"Part {i}" for i in range(5)]
    heights = [m.base[1] for m in drawn]
    assert heights == sorted(heights, reverse=True)
    assert [side(m) for m in drawn[:4]] in ([1, -1, 1, -1], [-1, 1, -1, 1])
    svg = draw(untouched(5, 0))
    assert min(y for _, y in drawn[-1].points) == min(y for m in drawn for _, y in m.points)
    assert math.dist(drawn[-1].base, min(stalk(svg), key=lambda p: p[1])) < 3  # the tip


def test_a_longer_part_has_a_longer_leaflet_and_the_rest_dont_move() -> None:
    def with_words(count: int) -> list[Mark]:
        parts = untouched(9, 3)
        parts[4] = part("Part 4", size=count * 6, place=4)
        return marks(draw(parts))

    short, long = with_words(50), with_words(1000)
    assert long[[m.name for m in long].index("Part 4")].length >= 1.2 * (
        short[[m.name for m in short].index("Part 4")].length
    )
    assert [m for m in long if m.name != "Part 4"] == [m for m in short if m.name != "Part 4"]


@pytest.mark.parametrize("sections", [1, 3, 12])
def test_each_folder_is_a_shorter_paler_frond_from_the_same_root(sections: int) -> None:
    files = ["file:references/a.md", "file:scripts/b.sh", "file:c.txt"]
    svg = draw(untouched(sections, 0) + [part(f) for f in files])
    fronds = {f: stalk(svg, f) for f in ("SKILL.md", "references", "scripts", "")}
    assert all(math.dist(points[0], fern.ROOT) < 6 for points in fronds.values())
    top = {f: min(y for _, y in points) for f, points in fronds.items()}
    assert min(top, key=lambda f: top[f]) == "SKILL.md"

    def light(m: Mark) -> int:
        return sum(bytes.fromhex(m.tint[1:]))

    assert min(light(m) for m in marks(svg) if m.frond != "SKILL.md") > max(
        light(m) for m in marks(svg) if m.frond == "SKILL.md"
    )


def test_skill_mds_frond_is_the_tallest_even_with_nothing_on_it() -> None:
    svg = draw(untouched(0, 61))
    top = {f: min(y for _, y in stalk(svg, f)) for f in ("SKILL.md", "references", "scripts")}
    assert min(top, key=lambda f: top[f]) == "SKILL.md"


def on_the_sheet(svg: str) -> None:
    for m in marks(svg):
        for x, y in m.points:
            assert 8 < x < fern.WIDTH - 8 and 8 < y < fern.HEIGHT - 8, m.name
        if m.looks != "stub":
            assert max(y for _, y in m.points) <= fern.ROOT[1] + 1, m.name


@pytest.mark.parametrize("size", [0, 600, 20_000])
@pytest.mark.parametrize(
    ("sections", "files"), [(0, 0), (1, 0), (5, 61), (12, 129), (26, 150), (60, 0)]
)
def test_every_real_shape_fits_the_sheet(sections: int, files: int, size: int) -> None:
    svg = draw(untouched(sections, files, size))
    on_the_sheet(svg)
    drawn = marks(svg)
    assert len(drawn) == sections + files
    assert len({(m.base, m.tip) for m in drawn}) == len(drawn)
    assert all(m.length > 7 for m in drawn)  # it shows at the size of a laptop screen


@given(
    st.lists(
        st.tuples(
            st.sampled_from(["", "file:", "file:a/", "file:b/", "file:c/", "file:d/", "file:e/"]),
            st.sampled_from(["upstream", "changed", "yours", "gone"]),
            st.integers(0, 50_000),
            st.none() | st.integers(0, 40),
        ),
        max_size=60,
    ),
    st.text(max_size=5),
)
@settings(max_examples=60, deadline=None)
def test_any_skill_fits_the_sheet(shape: list, skill: str) -> None:
    parts = [Part(f"{where}{i}", who, n, None, p) for i, (where, who, n, p) in enumerate(shape)]
    svg = draw(parts, skill)
    on_the_sheet(svg)
    assert len(marks(svg)) == len(parts)


@pytest.mark.parametrize("sections", [5, 9])
@pytest.mark.parametrize("folders", [4, 6, 7, 8, 9, 13, 30])
def test_a_skill_with_many_folders_shows_them_all(sections: int, folders: int) -> None:
    svg = draw(untouched(sections, 0) + [part(f"file:folder{i}/a.md") for i in range(folders)])
    on_the_sheet(svg)
    ends = [m.tip for m in marks(svg) if m.frond != "SKILL.md"]
    apart = [math.dist(a, b) for i, a in enumerate(ends) for b in ends[:i]]
    assert min(apart) > (3 if folders <= 13 else 1)


@pytest.mark.parametrize("files", [60, 150])
def test_one_very_full_folder_still_shows_each_file(files: int) -> None:
    svg = draw(untouched(3, 0) + [part(f"file:a/{i}", place=i) for i in range(files)])
    on_the_sheet(svg)
    feet = [m.base for m in marks(svg) if m.frond == "a"][:-1]
    assert min(math.dist(a, b) for a, b in zip(feet, feet[1:], strict=False)) > 0.7


def test_one_new_part_is_one_new_leaflet() -> None:
    before = untouched(9, 4)
    after = [*before[:4], part("Mine", "yours", place=None), *before[4:]]
    old, new = marks(draw(before)), marks(draw(after))
    added = [m for m in new if m.name == "Mine"]
    assert [m.looks for m in added] == ["violet"]
    assert [m.name for m in new if m.frond == "SKILL.md"].index("Mine") == 4
    rest = {m.name: m for m in new if m.name != "Mine"}
    assert rest.keys() == {m.name for m in old}
    for m in old:
        now = rest[m.name]
        assert (now.looks, now.tint) == (m.looks, m.tint)
        if m.name != "Part 8":  # the tip, which has no side
            assert side(now) == side(m), m.name
        assert abs(now.length - m.length) <= 0.1 * m.length, m.name


@pytest.mark.parametrize("prefix", ["", "file:a/"], ids=["sections", "files"])
@pytest.mark.parametrize("count", [5, 6, 9, 12, 19, 20, 40])
def test_the_rest_barely_move_wherever_a_part_is_added(count: int, prefix: str) -> None:
    """No proportion jumps at any size. Only right under the tip, where a frond narrows fastest,
    do the neighbors move more than a tenth."""
    before = [part(f"{prefix}{i}", place=i) for i in range(count)]
    around = untouched(9, 0) if prefix else []
    tip = before[-1].key.removeprefix("file:")
    old = {m.name: m.length for m in marks(draw(around + before)) if m.name != tip}
    for at in range(count):
        mine = part(f"{prefix}Mine", "yours", place=None)
        new = {m.name: m.length for m in marks(draw([*around, *before[:at], mine, *before[at:]]))}
        most = max(abs(new[name] / length - 1) for name, length in old.items())
        assert most <= (0.1 if at <= count / 2 else 0.25), at


def test_a_new_file_doesnt_make_two_fronds_trade_places() -> None:
    files = [part("file:a/1", place=0), part("file:b/1", place=0)]
    more = [part(f"file:b/new{i}", "yours", place=None) for i in range(3)]

    def leaning(svg: str) -> dict[str, bool]:
        return {f: stalk(svg, f)[50][0] > fern.ROOT[0] for f in ("a", "b")}

    assert leaning(draw([part("p"), *files])) == leaning(draw([part("p"), *files, *more]))


def test_two_remixes_of_one_skill_are_kin() -> None:
    def edited(*which: int) -> str:
        return draw(
            [part(f"Part {i}", "changed" if i in which else "upstream", place=i) for i in range(9)]
        )

    mine, yours = edited(2), edited(5, 6)
    assert stalk(mine) == stalk(yours)
    differ = [a.name for a, b in zip(marks(mine), marks(yours), strict=True) if a.looks != b.looks]
    assert differ == ["Part 2", "Part 5", "Part 6"]
    assert stalk(mine) != stalk(draw(untouched(9, 0), skill="another"))


def test_the_command_is_listed(run_cli: Callable[..., CliResult]) -> None:
    assert "draw a remix as a fern" in run_cli("--help").out
