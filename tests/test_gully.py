"""`compostskills fern` with no name: every remix's fern in one gully, read as a page is, without a
browser. What it does when somebody uses it is in `test_gully_page.py`."""

import re
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from compostskills import gully, remixes
from compostskills.errors import OK, PARTIAL, REFUSED
from compostskills.fern import Part
from compostskills.gully.planting import BANKS, Seedling, Spot, ground, plant
from compostskills.manifest import Manifest
from tests.conftest import CliResult, RunCli, make_skill, tree_state
from tests.fixtures.acme import SKILL_X, acme, ok
from tests.fixtures.repos import commit
from tests.test_fern import SVG, Mark, edit, marks, marks_on

STEPS = "# Steps\nWalk to the end of the garden, then look under the third pot for it.\n"
FERNS = "## Ferns\nKeep them damp, out of the wind and away from the afternoon sun.\n"
MOSS = "# Moss\nLeave it alone; it does well enough on the north side of anything.\n"
BODY = "Read me first.\n" + STEPS + FERNS + MOSS


@dataclass(frozen=True)
class Fern:
    """A fern as the page has it."""

    name: str
    said: str
    x: float
    y: float
    marks: list[Mark]
    told: dict[str, tuple[str, str, str]]  # a leaflet's name to what the slip says of it


class _Scene(HTMLParser):
    """Finds the page's one drawing, by a parser that knows nothing of ferns."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self.text, self.starts, self.ends = text, [], []
        self.lines = [0]
        for line in text.splitlines(keepends=True):
            self.lines.append(self.lines[-1] + len(line))
        self.feed(text)

    def _here(self) -> int:
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "svg":
            self.starts.append(self._here())

    def handle_endtag(self, tag: str) -> None:
        if tag == "svg":
            self.ends.append(self._here() + len("</svg>"))


def scene(page: str) -> ElementTree.Element:
    found = _Scene(page)
    assert (len(found.starts), len(found.ends)) == (1, 1)
    drawing = page[found.starts[0] : found.ends[0]]
    return ElementTree.fromstring(drawing.replace("<svg", f'<svg xmlns="{SVG[1:-1]}"', 1))


def ferns_on(page: str) -> dict[str, Fern]:
    found = {}
    for node in scene(page).iter(f"{SVG}g"):
        if node.get("class") != "fern":
            continue
        moved = re.fullmatch(r"translate\((-?[\d.]+) (-?[\d.]+)\)", node.attrib["transform"])
        assert moved, "a fern is moved to its place and never scaled or turned"
        inner = node.find(f"{SVG}g")
        assert inner is not None and inner.attrib["transform"] == "translate(-360 -642)"
        told = {
            (leaflet.findtext(f"{SVG}title") or "").rpartition(": ")[0]: (
                leaflet.attrib["data-what"],
                leaflet.attrib["data-whose"],
                leaflet.attrib["data-where"],
            )
            for leaflet in inner.iter(f"{SVG}g")
            if leaflet.get("class") == "leaflet"
        }
        name = node.attrib["data-name"]
        assert name not in found
        found[name] = Fern(
            name, node.attrib["data-said"], float(moved[1]), float(moved[2]), marks_on(inner), told
        )
    return found


@pytest.fixture
def garden(tmp_path: Path, run: RunCli, home: Path) -> Callable[..., Path]:
    """Brings in skill `x` with files, remixes it under each name, and gives the remixes folder."""

    def made(*names: str, body: str = BODY, files: dict[str, str | bytes] | None = None) -> Path:
        folder = make_skill(tmp_path / "pack", "x", body)
        for rel, text in (files or {}).items():
            path = folder / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text if isinstance(text, bytes) else text.encode())
        ok(run, "add", "--path", str(folder.parent))
        for name in names:
            ok(run, "remix", "x", "--as", name)
        return home / "remixes"

    return made


@pytest.fixture
def grown(run: RunCli, home: Path) -> Callable[[], str]:
    """Grows the gully through the command and gives its page."""

    def page() -> str:
        result = run("fern")
        assert result.code == OK, result.err
        return (home / "ferns" / "gully.html").read_text(encoding="utf-8")

    return page


# What the command does


@pytest.mark.parametrize(
    ("names", "changed", "said"),
    [
        (["a"], [], "1 fern."),
        (["a"], ["a"], "1 fern. It holds words of yours."),
        (["a", "b", "c"], [], "3 ferns."),
        (["a", "b", "c"], ["b"], "3 ferns. 1 holds words of yours."),
        (["a", "b", "c"], ["a", "c"], "3 ferns. 2 hold words of yours."),
    ],
)
def test_it_saves_the_page_and_says_where(
    run: RunCli, garden, home: Path, names: list[str], changed: list[str], said: str
) -> None:
    folder = garden(*names)
    for name in changed:
        edit(folder / name / "SKILL.md", "third pot", "blue pot")
    result = run("fern")
    assert (result.code, result.err) == (OK, "")
    assert result.out.splitlines() == [str(home / "ferns" / "gully.html"), said]
    assert set(ferns_on((home / "ferns" / "gully.html").read_text("utf-8"))) == set(names)


def test_each_fern_is_the_one_its_own_picture_shows(run: RunCli, garden, home: Path, grown) -> None:
    folder = garden(
        "plain",
        "worked",
        files={"references/a.md": "A.\n", "references/b.md": "B b.\n", "run.sh": "ls\n"},
    )
    edit(folder / "worked" / "SKILL.md", "third pot", "blue pot")
    edit(folder / "worked" / "SKILL.md", MOSS, "# Mine\nAll of this is my own writing.\n")
    (folder / "worked" / "references" / "b.md").unlink()
    (folder / "worked" / "own.md").write_text("Mine too.\n")
    before = ferns_on(grown())
    assert set(before) == {"plain", "worked"}
    for name, fern in before.items():
        assert fern.said == run("fern", name).out.splitlines()[1]
        assert fern.marks == marks((home / "ferns" / f"{name}.svg").read_text("utf-8"))
    looks = {m.name: m.looks for m in before["worked"].marks}
    assert set(looks.values()) == {"olive", "half", "violet", "stub"}


def test_the_same_remixes_give_the_same_bytes(garden, grown) -> None:
    garden("a", "b")
    assert grown() == grown()


def test_growing_it_changes_nothing_but_the_page(run: RunCli, garden, home: Path) -> None:
    garden("a", "b")
    ok(run, "fern", "a")
    before = tree_state(home)
    ok(run, "fern")
    after = [(name, data) for name, data in tree_state(home) if name != "ferns/gully.html"]
    assert after == before
    page = (home / "ferns" / "gully.html").read_bytes()
    ok(run, "fern", "a")
    assert (home / "ferns" / "gully.html").read_bytes() == page


def test_the_page_holds_names_and_no_text(garden, grown) -> None:
    garden("a", files={"references/a.md": "A secret garden.\n"})
    page = grown()
    assert "references" in page and "Ferns" in page
    for words in ("secret garden", "third pot", "Read me first", "afternoon sun"):
        assert words not in page


def test_one_skill_that_cant_be_read_doesnt_stop_the_others(
    run: RunCli, garden, home: Path, grown
) -> None:
    folder = garden("a", "b", "c", "d", "e", "f", "g")
    whole = ferns_on(grown())
    (folder / "b").rename(home / "elsewhere")
    result = run("fern")
    assert result.code == PARTIAL
    why = run("fern", "b").err.strip()
    assert result.err == f"'b' isn't in the gully. {why}\n"
    assert result.out.splitlines()[1] == "6 ferns."
    page = (home / "ferns" / "gully.html").read_text("utf-8")
    assert "b isn't here: it couldn't be read." in page
    partly = ferns_on(page)
    assert set(partly) == set(whole) - {"b"}
    for name, fern in partly.items():  # the same bank and side; one farther out has moved in
        assert (fern.x > 0) == (whole[name].x > 0)
        assert abs(fern.x) <= abs(whole[name].x)
    (home / "elsewhere").rename(folder / "b")
    assert ferns_on(grown()) == whole


def test_two_that_cant_be_read_are_both_named(run: RunCli, garden, home: Path) -> None:
    folder = garden("a", "b", "c")
    for name in ("a", "b"):
        shutil.rmtree(folder / name)
    result = run("fern")
    assert (result.code, len(result.err.splitlines())) == (PARTIAL, 2)
    page = (home / "ferns" / "gully.html").read_text("utf-8")
    assert "a and b aren't here: they couldn't be read." in page


def test_a_skill_the_computer_wont_open_is_left_out(
    run: RunCli, garden, monkeypatch: pytest.MonkeyPatch
) -> None:
    garden("a", "b")
    from compostskills.commands import fern as command

    parts = command.whose.parts

    def closed(m: Manifest, store: object, r: remixes.Remix) -> list[Part]:
        if r.name == "a":
            raise PermissionError(13, "Permission denied", str(r.folder))
        return parts(m, store, r)  # pyright: ignore[reportArgumentType]

    monkeypatch.setattr(command.whose, "parts", closed)
    result = run("fern")
    assert result.code == PARTIAL
    assert result.err.startswith("'a' isn't in the gully. Can't use ")
    assert "permission denied" in result.err

    def broken(*_: object) -> list[Part]:
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(command.whose, "parts", broken)
    with pytest.raises(OSError, match="Input/output"):
        run("fern")


def _refused(result: CliResult, *why: str) -> None:
    assert (result.code, result.out) == (REFUSED, "")
    for words in why:
        assert words in result.err


def test_no_remixes_says_how_to_make_one(run: RunCli, home: Path) -> None:
    _refused(run("fern"), "You have no remixes yet", "compostskills remix <skill> --as <name>")
    assert not (home / "ferns").exists()


def _none_left(home: Path) -> None:
    for folder in list((home / "remixes").iterdir()):
        folder.rename(home / f"moved-{folder.name}")


def _a_file_in_the_way(home: Path) -> None:
    (home / "ferns").rename(home / "ferns-before")
    (home / "ferns").write_text("Not a folder.\n")


def _a_folder_in_the_way(home: Path) -> None:
    (home / "ferns" / "gully.html").unlink()
    (home / "ferns" / "gully.html").mkdir()


@pytest.mark.parametrize(
    ("arrange", "why"),
    [
        (_none_left, ["None of your remixes can be drawn.", "remix 'a' is missing", "'b' is"]),
        (_a_file_in_the_way, ["Can't save the gully", "ferns is a file", "Move the file"]),
        (_a_folder_in_the_way, ["gully.html is a folder", "Move the folder"]),
    ],
)
def test_a_refusal_says_why_and_keeps_the_last_page(
    run: RunCli, garden, home: Path, arrange: Callable[[Path], None], why: list[str]
) -> None:
    garden("a", "b")
    ok(run, "fern")
    arrange(home)
    before = tree_state(home)
    _refused(run("fern"), *why)
    assert tree_state(home) == before


def test_a_folder_that_cant_be_written_keeps_the_last_page(
    run: RunCli, garden, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    garden("a")
    ok(run, "fern")
    before = tree_state(home)

    def refused(*_: object, **__: object) -> None:  # root can write anywhere, so no chmod here
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr("compostskills.files.tempfile.mkstemp", refused)
    _refused(run("fern"), f"Can't use {home / 'ferns'}: permission denied.")
    assert tree_state(home) == before


def test_a_hundred_and_twenty_skills_are_quick_and_light(
    run: RunCli, garden, home: Path, grown
) -> None:
    body = "".join(f"# Part {i}\n{'Some words to read here. ' * 20}\n" for i in range(8))
    folder = garden("one", body=body, files={f"references/{i}.md": "Words.\n" for i in range(4)})
    m = Manifest.load(home / "pile.toml")
    [first] = m.items(remixes.TABLE)
    for i in range(119):
        shutil.copytree(folder / "one", folder / f"r{i}")
    m.replace(remixes.TABLE, [first, *({**first, "name": f"r{i}"} for i in range(119))])
    m.save()
    began = time.monotonic()
    page = grown()
    assert time.monotonic() - began < 10
    assert len(ferns_on(page)) == 120
    assert len(page.encode()) < 6_000_000


# What the slip says


def told(parts: list[Part], name: str = "diagnose", skill: str = "diagnosing-bugs") -> dict:
    fern = gully.Planted(0, name, skill, "said", parts)
    return ferns_on(gully.page([fern], []))[name].told


def part(key: str, whose: str = "upstream", words: int | None = 12) -> Part:
    return Part(key, whose, 600, key, None, words)  # pyright: ignore[reportArgumentType]


def test_the_slip_tells_what_a_leaflet_is() -> None:
    parts = [
        part("frontmatter", words=30),
        part("intro", words=1),
        part("Steps", words=0),
        part("Steps > Reproduce it", "changed", words=1200),
        part("Steps > Example"),
        part("Steps > Example #2", "yours"),
        part("Steps > Old", "gone"),
        part("file:references/a.md"),
        part("file:references/deep/tracing.md", words=None),
        part("file:run.sh"),
    ]
    came, on = "Came with diagnosing-bugs", "of 6 sections"
    assert told(parts) == {
        "frontmatter": ("Name and description", came, f"In diagnose. 1 {on}, about 30 words."),
        "intro": ("Opening words", came, f"In diagnose. 2 {on}, about 1 word."),
        "Steps": ("Steps", came, f"In diagnose. 3 {on}. No words of its own."),
        "Steps > Reproduce it": (
            "Reproduce it",
            f"{came}, changed by you",
            f"In diagnose, under Steps. 4 {on}, about 1,200 words.",
        ),
        "Steps > Example": (
            "Example",
            came,
            f"In diagnose, under Steps. 5 {on}, about 12 words.",
        ),
        "Steps > Example #2": (
            "Example",
            "Yours",
            f"In diagnose, under Steps, the second of that name. 6 {on}, about 12 words.",
        ),
        "Steps > Old": (
            "Old",
            f"{came}, now gone",
            "In diagnose, under Steps. A bare stub marks where it grew.",
        ),
        "references/a.md": ("a.md", came, "In diagnose. 1 of 2 in references, about 12 words."),
        "references/deep/tracing.md": (
            "deep/tracing.md",
            came,
            "In diagnose. 2 of 2 in references. It isn't text.",
        ),
        "run.sh": ("run.sh", came, "In diagnose. 1 of 1 loose file, about 12 words."),
    }


@pytest.mark.parametrize(
    ("keys", "what", "under"),
    [
        (["Step #2"], "Step #2", ""),  # its own name, not a second "Step"
        (["Step", "Step #11"], "Step", ", the 11th of that name"),
        (["Step", "Step #22"], "Step", ", the 22nd of that name"),
        (["File > Save As"], "File > Save As", ""),  # one heading, not one under another
        (["A", "A > B", "A > B > C"], "C", ", under B"),
        (["# intro"], "intro", ""),
        ([""], "A heading with no words", ""),
        (["", " > B"], "B", ", under A heading with no words"),
        (["\u202eA", "\u202eA > B"], "B", ", under \u2068\u202eA\u2069"),
        (["# file:a"], "file:a", ""),
    ],
)
def test_a_heading_is_told_by_its_own_name(keys: list[str], what: str, under: str) -> None:
    said = told([part(key) for key in keys])[keys[-1]]
    assert said[0] == what
    assert said[2].startswith(f"In diagnose{under}. ")


def test_a_skill_that_opens_with_its_first_heading_says_so() -> None:
    said = told([part("intro", words=0), part("A")])["intro"]
    assert said == (
        "Opening words",
        "Came with diagnosing-bugs",
        "In diagnose. 1 of 2 sections. There are none.",
    )


def test_words_are_counted_under_a_heading(garden, grown) -> None:
    garden("a", body="# A long heading\nThree words here.\n# Bare\n", files={"x.bin": b"\xff\xfe"})
    fern = ferns_on(grown())["a"]
    assert fern.told["A long heading"][2].endswith("2 of 3 sections, about 3 words.")
    assert fern.told["Bare"][2].endswith("No words of its own.")
    assert fern.told["x.bin"][2].endswith("It isn't text.")


def test_a_strangers_names_stay_text(garden, grown, home: Path) -> None:
    garden(
        "a",
        body='# </script><script>alert(1)</script>\nT.\n# <img src=x onerror="alert(2)">\nT.\n'
        "# Bell \x07 'here'\nT.\n",
        files={"</svg><b>&.md": "A.\n", "a\"b'/c.md": "C.\n"},
    )
    page = grown()
    fern = ferns_on(page)["a"]
    assert {told[0] for told in fern.told.values()} >= {
        "</script><script>alert(1)</script>",
        '<img src=x onerror="alert(2)">',
        "Bell \ufffd 'here'",
        "c.md",
    }
    seen: list[tuple[str, list[str]]] = []

    class Tags(HTMLParser):
        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            seen.append((tag, [name for name, _ in attrs]))

    Tags().feed(page)
    assert [tag for tag, _ in seen].count("script") == 1
    assert not {"img", "b", "a", "link", "iframe", "image", "use"} & {tag for tag, _ in seen}
    assert not [name for _, names in seen for name in names if name.startswith("on")]
    assert not [name for _, names in seen for name in names if name in ("src", "href", "style")]


# Where they stand


def test_the_first_three_stand_on_three_banks_and_both_sides() -> None:
    spots = plant([Seedling(i, str(i), 200) for i in range(6)])
    assert {s.bank for s in spots[:3]} == set(range(BANKS))
    assert {s.x > 0 for s in spots[:3]} == {True, False}
    assert len({(s.bank, s.x > 0) for s in spots}) == 6


seedlings = st.lists(st.floats(20, 700), min_size=1, max_size=40).map(
    lambda widths: [Seedling(i, f"skill-{i}", w) for i, w in enumerate(widths)]
)


@settings(max_examples=60, deadline=None)
@given(seedlings, st.floats(20, 700))
def test_a_new_fern_moves_nobody_and_stands_farthest_out(ferns: list[Seedling], w: float) -> None:
    before = plant(ferns)
    *after, new = plant([*ferns, Seedling(len(ferns), "new", w)])
    assert after == before
    beside = [s for s in before if beyond(s, new)]
    assert all(abs(s.x) < abs(new.x) for s in beside)


def beyond(a: Spot, b: Spot) -> bool:
    return a.bank == b.bank and (a.x > 0) == (b.x > 0)


@settings(max_examples=60, deadline=None)
@given(seedlings, st.data(), st.floats(20, 700))
def test_a_growing_fern_only_nudges_those_farther_out(
    ferns: list[Seedling], data: st.DataObject, w: float
) -> None:
    i = data.draw(st.integers(0, len(ferns) - 1))
    before = plant(ferns)
    after = plant([*ferns[:i], replace(ferns[i], width=w), *ferns[i + 1 :]])
    change = abs(w - ferns[i].width)
    for j, (was, now) in enumerate(zip(before, after, strict=True)):
        assert now.bank == was.bank and (now.x > 0) == (was.x > 0)
        if beyond(was, before[i]) and j >= i:
            assert abs(now.x - was.x) <= change + 1e-9
        else:
            assert now == was


@settings(max_examples=60, deadline=None)
@given(seedlings)
def test_every_fern_stands_on_its_own_bank(ferns: list[Seedling]) -> None:
    for spot in plant(ferns):
        assert spot.y > ground(spot.bank, spot.x)
        assert spot.y < (ground(spot.bank + 1, spot.x) if spot.bank < BANKS - 1 else 930)


def test_in_a_real_gully_one_more_skill_moves_nobody(run: RunCli, garden, grown) -> None:
    names = [f"r{i}" for i in range(8)]
    folder = garden(*names)
    before = ferns_on(grown())
    ok(run, "remix", "x", "--as", "new")
    after = ferns_on(grown())
    assert {n: (f.x, f.y) for n, f in after.items() if n != "new"} == {
        n: (f.x, f.y) for n, f in before.items()
    }
    edit(folder / "r1" / "SKILL.md", MOSS, MOSS + "# More\nOf my own.\n")
    grew = ferns_on(grown())
    moved = {n for n in after if (grew[n].x, grew[n].y) != (after[n].x, after[n].y)}
    assert moved <= {"r1", "r7"}


@pytest.mark.parametrize("sections", [0, 1, 8, 60])
@pytest.mark.parametrize("count", [1, 3, 29])
def test_no_fern_is_cut_off(count: int, sections: int) -> None:
    parts = [part(f"S{i}") for i in range(sections)] + [part(f"file:a/{i}") for i in range(5)]
    ferns = [gully.Planted(i, f"r{i}", "x", "said", parts) for i in range(count)]
    page = gully.page(ferns, [])
    left, top, width, height = map(float, scene(page).attrib["viewBox"].split())
    for fern in ferns_on(page).values():
        for x, y in (p for m in fern.marks for p in m.points):
            assert left < x - 360 + fern.x < left + width
            assert top < y - 642 + fern.y < top + height


# Skills the person wrote


def shades(fern: Fern) -> set[str]:
    return {m.looks for m in fern.marks}


def test_a_skill_marked_as_mine_is_violet_all_over(run: RunCli, garden, home: Path, grown) -> None:
    folder = garden("a", "b", "c", files={"references/a.md": "A.\n", "run.sh": "ls\n"})
    edit(folder / "b" / "SKILL.md", MOSS, "")
    edit(folder / "b" / "SKILL.md", "third pot", "blue pot")
    before = ferns_on(grown())
    result = run("fern", "--mine", "b", "a", "b")
    assert (result.code, result.out, result.err) == (OK, "b and a are marked as yours.\n", "")
    result = run("fern")
    assert result.out.splitlines()[1] == "3 ferns. 2 hold words of yours."
    after = ferns_on((home / "ferns" / "gully.html").read_text("utf-8"))
    assert shades(after["a"]) == {"violet"}
    assert shades(after["b"]) == {"violet", "stub"}
    assert after["c"] == before["c"]
    assert after["a"].said == "5 sections, all yours. 2 files, all yours."
    assert after["b"].said == "4 sections, all yours. 1 more is gone. 2 files, all yours."
    assert {told[1] for told in after["a"].told.values()} == {"Yours"}
    for name in ("a", "b"):  # the plant is the same one, in another color
        assert [m.points for m in after[name].marks] == [m.points for m in before[name].marks]
        assert run("fern", name).out.splitlines()[1] == after[name].said
        assert after[name].marks == marks((home / "ferns" / f"{name}.svg").read_text("utf-8"))


def test_one_section_marked_as_mine_is_said_plainly(run: RunCli, home: Path, tmp_path) -> None:
    skill = make_skill(tmp_path / "pack", "x")
    (skill / "SKILL.md").write_text("---\nname: x\ndescription: d\n---\n")
    ok(run, "add", "--path", str(skill.parent))
    ok(run, "remix", "x", "--as", "mine")
    assert run("fern", "--mine", "mine").out == "mine is marked as yours.\n"
    assert run("fern", "mine").out.splitlines()[1] == "1 section, yours."


def test_taking_the_mark_off_leaves_no_trace(run: RunCli, garden, home: Path, grown) -> None:
    garden("a", "b", "c")
    page, before = grown(), tree_state(home)
    ok(run, "fern", "--mine", "a", "b", "c")
    assert grown() != page
    result = run("fern", "--not-mine", "a", "b", "c")
    assert (result.code, result.out) == (OK, "a, b and c are no longer marked as yours.\n")
    assert run("fern", "--not-mine", "a").out == "a is no longer marked as yours.\n"
    assert grown() == page
    assert tree_state(home) == before


def test_a_wrong_name_marks_nothing(run: RunCli, garden, home: Path) -> None:
    garden("prune")
    before = tree_state(home)
    _refused(run("fern", "--mine", "prune", "prone"), "No remix named 'prone'.")
    assert tree_state(home) == before


@pytest.mark.parametrize("damage", ["another-key", "no-lineage"])
def test_a_record_changed_by_hand_doesnt_stop_the_others(
    run: RunCli, garden, home: Path, damage: str
) -> None:
    garden("a", "b")
    m = Manifest.load(home / "pile.toml")
    b = remixes.get(m, home, "b")
    if damage == "another-key":
        origins = [replace(b.origins[0], source_key="Zed"), *b.origins[1:]]
        why = "names 'Zed', which isn't in the version it came from"
        changed = replace(b, origins=origins)
    else:
        why = "names no version of the skill it came from"
        changed = replace(b, origins=[], source="local:elsewhere")
    remixes.save(m, changed)
    m.save()
    result = run("fern")
    assert (result.code, result.out.splitlines()[1]) == (PARTIAL, "1 fern.")
    assert why in result.err
    _refused(run("fern", "b"), why)


def test_a_name_and_a_mark_dont_go_together(run: RunCli, garden) -> None:
    garden("a")
    _refused(run("fern", "a", "--mine", "a"), "not allowed with argument")


def test_the_mark_changes_no_notice(
    run: RunCli, garden, home: Path, compost_pile_toml: Path
) -> None:
    garden("a")
    with (home / "pile.toml").open("a", encoding="utf-8") as pile:
        pile.write("\n" + compost_pile_toml.read_text(encoding="utf-8"))
    ok(run, "notice")
    before = (home / "NOTICE").read_bytes()
    ok(run, "fern", "--mine", "a")
    ok(run, "notice", "--check")
    ok(run, "notice")
    assert (home / "NOTICE").read_bytes() == before


def test_the_mark_changes_no_other_command(run: RunCli, garden, home: Path) -> None:
    folder = garden("a", "b")
    edit(folder / "a" / "SKILL.md", "third pot", "blue pot")

    def heard() -> list[tuple[int, str, str]]:
        place = home.parent / "installed"
        shutil.rmtree(place, ignore_errors=True)
        commands = [
            ("lineage", "a"),
            ("lineage", "a", "--json"),
            ("status",),
            ("status", "--json"),
            ("install", "a", "--to", str(place)),
        ]
        said = [(r.code, r.out, r.err) for r in (run(*c) for c in commands)]
        return [*said, *((0, n, d.decode()) for n, d in tree_state(place))]

    before = heard()
    ok(run, "fern", "--mine", "a")
    marked = remixes.get(Manifest.load(home / "pile.toml"), home, "a")
    after = heard()
    assert [(c, _no_times(o), e) for c, o, e in after] == [
        (c, _no_times(o), e) for c, o, e in before
    ]
    assert marked.mine
    assert remixes.get(Manifest.load(home / "pile.toml"), home, "a").mine


def _no_times(said: str) -> str:
    return re.sub(r"\d{4}-\d\d-\d\dT[\d:.+Z-]+", "", said)


def test_the_mark_stays_when_the_source_moves_on(
    run: RunCli, upstreams: Path, tmp_path: Path, home: Path
) -> None:
    repo = acme(upstreams, run, tmp_path)
    ok(run, "fern", "--mine", "myx")
    commit(repo, {"skills/x/SKILL.md": SKILL_X.replace("# ", "# New ", 1)})
    ok(run, "status")
    for card in re.findall(r"^  (.+?): \w", run("status").out, re.MULTILINE):
        remix, _, section = card.partition(", ")
        ok(run, "rule", remix, section, "ignore", "--note", "why")
    ok(run, "advance", "acme/skills")
    assert remixes.get(Manifest.load(home / "pile.toml"), home, "myx").mine
