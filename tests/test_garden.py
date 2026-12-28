"""`compostskills garden`: every remix as a vegetable, in the files the command saves, read by a
parser. What the page does when somebody uses it is in `test_garden_page.py`."""

import json
import re
import shlex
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

from compostskills import garden, remixes, sources
from compostskills.errors import OK, PARTIAL, REFUSED
from compostskills.garden import Bed, Planted
from compostskills.garden.plant import WIDEST, Plant, alone, grow
from compostskills.garden.typeface import wrapped
from compostskills.garden.vegetables import VEGETABLES, Vegetable
from compostskills.manifest import Manifest
from compostskills.sources import Source
from compostskills.whose import Part, Whose
from tests.conftest import CliResult, RunCli, make_skill, tree_state
from tests.fixtures.acme import SKILL_X, acme, ok
from tests.fixtures.repos import commit
from tests.garden import (
    BODY,
    FERNS,
    FLOWERS,
    FRUITS,
    MOSS,
    STEPS,
    SVG,
    Draw,
    Mark,
    each,
    edit,
    fills,
    marks,
    outside_words,
)


@dataclass(frozen=True)
class Seen:
    """A plant as the page has it."""

    name: str
    said: str
    heard: str  # its name for a screen reader
    bed: int
    marks: list[Mark]
    told: list[tuple[str, str, str]]  # what the slip says of each mark


@dataclass(frozen=True)
class Page:
    beds: list[tuple[str, str, str]]  # vegetable, and the two lines of the sign
    plants: list[Seen]
    heap: list[str]  # what its list has, as read out
    text: str  # all of the page's words

    def names(self) -> list[list[str]]:
        return [[p.name for p in self.plants if p.bed == i] for i in range(len(self.beds))]

    def plant(self, name: str) -> Seen:
        [found] = [p for p in self.plants if p.name == name]
        return found


class _Tree(HTMLParser):
    """The page as a tree, by a parser that knows nothing of gardens."""

    EMPTY = frozenset({"meta"})

    def __init__(self, text: str) -> None:
        super().__init__()
        self.tags: list[tuple[str, dict[str, str]]] = []
        self.root = ElementTree.Element("page")
        self.open = [self.root]
        self.feed(text)
        assert len(self.open) == 1

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        kept = {name: value or "" for name, value in attrs}
        self.tags.append((tag, kept))
        in_svg = tag == "svg" or self.open[-1].tag.startswith(SVG)
        node = ElementTree.SubElement(self.open[-1], SVG + tag if in_svg else tag, kept)
        if tag not in self.EMPTY:
            self.open.append(node)

    def handle_endtag(self, tag: str) -> None:
        assert self.open.pop().tag.removeprefix(SVG) == tag

    def handle_data(self, data: str) -> None:
        node = self.open[-1]
        if len(node):
            node[-1].tail = (node[-1].tail or "") + data
        else:
            node.text = (node.text or "") + data


def words(node: ElementTree.Element) -> str:
    return " ".join("".join(node.itertext()).split())


def read(text: str) -> Page:
    root = _Tree(text).root
    beds, plants = [], []
    for i, bed in enumerate(e for e in root.iter("section") if "bed" in e.get("class", "")):
        title, under = bed.find("div/h2"), bed.find("div/p")
        assert title is not None and under is not None
        assert bed.attrib["aria-labelledby"] == title.attrib["id"]
        beds.append((bed.attrib["data-vegetable"], words(title), words(under)))
        for li in bed.iter("li"):
            [svg] = li.findall(f"{SVG}svg")
            tag = li.find("span")
            assert tag is not None and words(tag) == words_of(li.attrib["data-name"])
            found = marks(svg)
            told = [
                (
                    m.node.attrib["data-what"],
                    m.node.attrib["data-whose"],
                    m.node.attrib["data-where"],
                )
                for m in found
            ]
            plants.append(
                Seen(
                    li.attrib["data-name"],
                    li.attrib["data-said"],
                    svg.attrib["aria-label"],
                    i,
                    found,
                    told,
                )
            )
    [heap] = [e for e in root.iter("section") if e.get("id") == "heap"]
    [main] = root.iter("main")
    return Page(beds, plants, [words(a) for a in heap.iter("a")], words(main))


def words_of(text: str) -> str:
    return " ".join(text.split())


@pytest.fixture
def grown(run: RunCli, home: Path) -> Callable[[], str]:
    """Grows the garden through the command and gives its page."""

    def page() -> str:
        result = run("garden")
        assert result.code == OK, result.err
        return (home / "garden" / "garden.html").read_text(encoding="utf-8")

    return page


@pytest.fixture
def from_source(tmp_path: Path, run: RunCli) -> Callable[[str, str], None]:
    """Makes a remix from a source of its own."""

    def made(source: str, name: str) -> None:
        folder = tmp_path / "sources" / source
        if not folder.exists():
            make_skill(folder, f"skill-{source}", BODY)
            ok(run, "add", "--path", str(folder))
        ok(run, "remix", f"skill-{source}", "--as", name)

    return made


def record(home: Path, change: Callable[[Source], Source]) -> None:
    """Changes what pile.toml says of each source, as `add` from GitHub would have recorded it."""
    m = Manifest.load(home / "pile.toml")
    items = [{k: v for k, v in vars(change(s)).items() if v is not None} for s in sources.all(m)]
    m.replace(sources.TABLE, items)
    m.save()


def _refused(result: CliResult, *why: str) -> None:
    assert (result.code, result.out) == (REFUSED, "")
    for said in why:
        assert said in result.err


# The garden


@pytest.mark.parametrize(
    ("names", "changed", "said"),
    [
        ([], [], "1 plant."),
        ([], ["mine"], "1 plant. It holds words of yours."),
        (["b", "c"], [], "3 plants."),
        (["b", "c"], ["b"], "3 plants. 1 holds words of yours."),
        (["b", "c"], ["mine", "c"], "3 plants. 2 hold words of yours."),
    ],
)
def test_it_saves_the_page_and_says_where(
    run: RunCli, remixed, home: Path, names: list[str], changed: list[str], said: str
) -> None:
    remixed(BODY, None, *names)
    for name in changed:
        edit(home / "remixes" / name / "SKILL.md", "third pot", "blue pot")
    result = run("garden")
    assert (result.code, result.err) == (OK, "")
    file = home / "garden" / "garden.html"
    assert result.out.splitlines() == [str(file), said]
    page = read(file.read_text("utf-8"))
    assert page.names() == [["mine", *names]]
    count = len(names) + 1
    assert f"{count} skill{'s' if names else ''}. Leaves came with a skill" in page.text


def test_a_bed_is_a_source(run: RunCli, home: Path, from_source, grown) -> None:
    for source, name in [("pocock", "a"), ("obra", "b"), ("pocock", "c"), ("compost", "d")]:
        from_source(source, name)

    def known(s: Source) -> Source:
        if s.name == "compost":
            return s
        ours = s.name == "pocock"
        return replace(
            s,
            kind="github",
            repo="mattpocock/skills" if ours else "obra",
            license="MIT" if ours else "none found",
            copyright="Copyright (c) 2026 Matt Pocock" if ours else None,
        )

    record(home, known)
    page = read(grown())
    assert page.beds == [
        ("tomato", "pocock", "From mattpocock/skills. MIT license, © 2026 Matt Pocock"),
        ("pea", "obra", "No license found"),
        ("pepper", "compost", "A folder on this computer"),
    ]
    assert page.names() == [["a", "c"], ["b"], ["d"]]


@pytest.mark.parametrize(
    ("license_", "notice", "said"),
    [
        ("MIT", "Copyright (c) 2026 Matt Pocock", "MIT license, © 2026 Matt Pocock"),
        ("MIT (by name only)", "© Somebody", "MIT license, © Somebody"),
        ("Apache-2.0", None, "Apache-2.0 license"),
        ("MIT and Apache-2.0", "Copyright 2020 A, B", "MIT and Apache-2.0 licenses, © 2020 A, B"),
        ("unrecognized (see COPYING)", "copyright © 2020 A", "Its license is in COPYING, © 2020 A"),
        ("MIT and unrecognized (see COPYING)", None, "MIT license, and see COPYING"),
        ("none found", None, "No license found"),
        ("unknown", "Copyright 2020 A", "No license found"),
    ],
)
def test_a_sign_says_the_license_in_words(license_: str, notice: str | None, said: str) -> None:
    source = Source("a/b", "github", "a/b", "1", license_, notice)
    assert garden.sign("a/b", source) == ("a/b", said)


def test_a_source_that_was_taken_out_of_the_record_keeps_its_bed(
    run: RunCli, home: Path, from_source, grown
) -> None:
    from_source("one", "a")
    from_source("two", "b")
    m = Manifest.load(home / "pile.toml")
    m.replace(sources.TABLE, [s for s in m.items(sources.TABLE) if s["name"] != "one"])
    m.save()
    assert read(grown()).beds[0] == ("tomato", "one", "No license found")


def test_more_sources_than_vegetables_start_over(from_source, grown) -> None:
    for i in range(6):
        from_source(f"s{i}", f"r{i}")
    assert [bed[0] for bed in read(grown()).beds] == [*VEGETABLES, "tomato", "pea"]


def test_a_new_skill_moves_nobody(from_source, grown) -> None:
    for i in range(9):
        from_source("abc"[i % 3], f"r{i}")
    before = read(grown())
    from_source("a", "new")
    from_source("d", "newer")
    after = read(grown())
    assert after.beds[:3] == before.beds and len(after.beds) == 4
    assert after.names() == [[*before.names()[0], "new"], *before.names()[1:], ["newer"]]
    for plant in before.plants:
        assert drawn(after.plant(plant.name)) == drawn(plant)


def drawn(plant: Seen | list[Mark]) -> list[tuple[str, str, str, bytes]]:
    """Each mark with exactly what is drawn for it."""
    found = plant.marks if isinstance(plant, Seen) else plant
    return [
        (m.stem, m.name, m.looks, b"".join(ElementTree.tostring(e) for e in list(m.node)[1:]))
        for m in found
    ]


def test_a_hundred_and_twenty_skills_are_quick_and_light(
    run: RunCli, remixed, home: Path, grown
) -> None:
    body = "".join(f"# Part {i}\n{'Some words to read here. ' * 20}\n" for i in range(12))
    remixed(body, {f"references/{i}.md": "Words.\n" for i in range(6)})
    m = Manifest.load(home / "pile.toml")
    [first] = m.items(remixes.TABLE)
    for i in range(119):
        shutil.copytree(home / "remixes" / "mine", home / "remixes" / f"r{i}")
    m.replace(remixes.TABLE, [first, *({**first, "name": f"r{i}"} for i in range(119))])
    m.save()
    began = time.monotonic()
    page = grown()
    assert time.monotonic() - began < 10
    assert len(read(page).plants) == 120
    assert len(page.encode()) < 9_000_000


# What a plant shows


def part(key: str, whose: Whose = "upstream", words: int | None = 120) -> Part:
    return Part(key, whose, None if whose == "yours" else key, words)


ALL_FOUR = [part("Came"), part("Edited", "changed"), part("Own", "yours"), part("Old", "gone", 0)]


def said_on(page: str) -> dict[str, dict[str, tuple[list[str] | None, list[str] | None]]]:
    """What the page's data has every part of every remix say, now and when it came: the words it
    came with and the person's by turns."""

    def runs(said: dict | None) -> list[str] | None:
        return [run for _, *block in said["blocks"] for run in block] if said else None

    [data] = re.findall(r'<script type="application/json" id="words">(.*?)</script>', page)
    return {
        plant.name: {p["what"]: (runs(p.get("says")), runs(p.get("before"))) for p in parts}
        for plant, parts in zip(read(page).plants, json.loads(data), strict=True)
    }


def picture_of(parts: list[Part], vegetable: Vegetable = "tomato", name: str = "mine") -> str:
    planted = Planted(name, "x", garden.sentence(parts, "x"), parts)
    return garden.picture(planted, vegetable)


@pytest.mark.parametrize("vegetable", VEGETABLES)
def test_what_each_mark_is(vegetable: Vegetable) -> None:
    found = {m.name: m for m in marks(picture_of(ALL_FOUR, vegetable))}
    looks = {name: m.looks for name, m in found.items()}
    assert looks == {"Came": "leaf", "Edited": "flower", "Own": "fruit", "Old": "cut"}
    assert FLOWERS[vegetable] in fills(found["Edited"].node, "flower")
    assert FRUITS[vegetable] in fills(found["Own"].node, "fruit")
    for name in ("Came", "Edited"):
        for color in fills(found[name].node, "leaf"):
            red, green, blue = bytes.fromhex(color[1:])
            assert green > red and green > blue


@pytest.mark.parametrize("vegetable", VEGETABLES)
def test_nothing_else_on_a_plant_looks_like_a_mark(vegetable: Vegetable) -> None:
    """A stem has its line, a cane and a small bud or tendril, and no shape that a mark has."""
    root = ElementTree.fromstring(
        picture_of([part("A"), part("file:a/b"), part("file:c")], vegetable)
    )
    stems = [g for g in root.iter(f"{SVG}g") if "data-stem" in g.attrib]
    assert len(stems) == 3
    for stem in stems:
        [bare] = [g for g in stem.findall(f"{SVG}g") if g.get("class") == "bare"]
        assert not [e for e in bare.iter() if e is not bare and "class" in e.attrib]
        filled = [e for e in bare.iter() if e.get("fill", "none") != "none"]
        assert len(filled) == (0 if vegetable == "pea" else 1)  # the bud, 12 units tall
        for bud in filled:
            at = [float(n) for n in re.findall(r"-?[\d.]+", bud.attrib["d"])]
            assert max(map(abs, at)) <= 12


def test_how_a_plant_is_built(remixed, picture: Draw, home: Path) -> None:
    mine = remixed(
        BODY,
        {"references/a.md": "A.\n", "scripts/run.sh": "echo\n", "notes.txt": "N.\n", "old.txt": ""},
    )
    edit(mine, "third pot", "fourth pot")
    edit(mine, FERNS + MOSS, "# Slugs\nThey come at night.\n")
    (mine.parent / "old.txt").unlink()
    found = marks(picture())
    stems = list(dict.fromkeys(m.stem for m in found))
    assert stems[-1] == "SKILL.md" and set(stems) == {"SKILL.md", "", "references", "scripts"}
    assert [(m.name, m.looks, m.said) for m in found if m.stem == "SKILL.md"] == [
        ("frontmatter", "leaf", "came with x"),
        ("intro", "leaf", "came with x"),
        ("Steps", "flower", "came with x, you edited it"),
        ("Ferns, Moss", "cut", "from x, left out of yours"),
        ("Slugs", "fruit", "you wrote it"),
    ]
    assert [(m.name, m.looks) for m in found if m.stem == ""] == [
        ("notes.txt", "leaf"),
        ("old.txt", "cut"),
    ]


def size(mark: Mark, shape: str) -> float:
    """How large a mark is drawn: a leaf's scale, or a fruit's own height."""
    [node] = [e for e in mark.node.iter(f"{SVG}g") if e.get("class") == shape]
    if shape == "leaf":
        found = re.search(r"scale\(-?[\d.]+ ([\d.]+)\)", node.attrib["transform"])
        return float(found[1]) if found else 1
    paths = [e.attrib["d"] for e in node.iter(f"{SVG}path")]
    return max(float(n) for path in paths for n in re.findall(r"-?[\d.]+", path))


@pytest.mark.parametrize("vegetable", ["pea", "pepper", "eggplant"])
@pytest.mark.parametrize(("whose", "shape"), [("upstream", "leaf"), ("yours", "fruit")])
def test_more_words_are_never_a_smaller_leaf_or_fruit(vegetable, whose: Whose, shape: str) -> None:
    counts = [40, 900, 0, 7, 300, 300, 2500, 80]
    parts = [part(f"P{i}", whose, n) for i, n in enumerate(counts)]
    parts += [part(f"file:a/{i}", whose, n) for i, n in enumerate(counts)]
    found = marks(picture_of(parts, vegetable))
    for stem in ("SKILL.md", "a"):
        sizes = [size(m, shape) for m in found if m.stem == stem]
        for a, big in zip(counts, sizes, strict=True):
            for b, small in zip(counts, sizes, strict=True):
                assert a <= b or big >= small
        assert max(sizes) > 1.3 * min(sizes)


def height(plant: Plant, folder: str | None) -> float:
    [stem] = [s for s in plant.stems if s.folder == folder]
    line = next(d for d in re.findall(r'<path d="(M[^"]+)"', stem.bare) if d.count("L") == 30)
    ys = [float(y) for y in re.findall(r"[ML]-?[\d.]+ (-?[\d.]+)", line)]
    return max(ys) - min(ys)


@pytest.mark.parametrize("sections", [0, 1, 5, 12, 26, 60, 100])
@pytest.mark.parametrize(
    "folders",
    [
        {},
        {"a": 1},
        {"a": 61, "b": 3},
        {f"f{i}": 2 for i in range(12)},
        {"a": 150, "": 9},
        {f"f{i}": 1 for i in range(30)},
    ],
)
def test_every_shape_of_skill_stands_and_fits(sections: int, folders: dict[str, int]) -> None:
    parts = [part(f"S{i}") for i in range(sections)] + [
        part(f"file:{f}/{i}" if f else f"file:{i}") for f, n in folders.items() for i in range(n)
    ]
    for vegetable in VEGETABLES:
        plant = grow(vegetable, "x", parts)
        assert plant.box.width <= WIDEST
        assert plant.box.bottom <= 6, "nothing lies on the soil"
        assert all(height(plant, f) < height(plant, None) for f in folders)
        assert [len(s.marks) for s in reversed(plant.stems)][0] == sections


def test_a_longer_skill_is_taller_and_its_leaves_have_room() -> None:
    tall = [
        height(grow("tomato", "x", [part(f"S{i}") for i in range(n)]), None)
        for n in (3, 9, 40, 100)
    ]
    assert tall == sorted(tall) and tall[-1] / 100 > 9
    assert tall[1] > 1.5 * tall[0]


@settings(max_examples=60, deadline=None)
@given(
    st.lists(
        st.tuples(
            st.sampled_from(["", "file:", "file:a/", "file:b/", "file:c/", "file:d/", "file:e/"]),
            st.sampled_from(["upstream", "changed", "yours", "gone"]),
            st.none() | st.integers(0, 9000),
        ),
        max_size=50,
    ),
    st.sampled_from(VEGETABLES),
    st.text(max_size=5),
)
def test_any_skill_can_be_drawn(shape: list, vegetable: Vegetable, skill: str) -> None:
    parts = [part(f"{where}{i}", who, n) for i, (where, who, n) in enumerate(shape)]
    plant = grow(vegetable, skill, parts)
    assert plant.box.width <= WIDEST and plant.box.bottom <= 6
    said = garden.sentence(parts, skill)
    svg = garden.picture(Planted("r", skill, said, parts), vegetable)
    page = read(garden.page([Bed("s", "u", vegetable, [Planted("r", skill, said, parts)])], []))
    found = {p.name: p.looks for p in each(svg)}
    kinds = {"upstream": "leaf", "changed": "flower", "yours": "fruit", "gone": "cut"}
    assert found == {p.key.removeprefix("file:"): kinds[p.whose] for p in parts}
    assert drawn(page.plants[0]) == drawn(marks(svg))
    assert len(page.heap) == sum(p.whose == "gone" for p in parts)


def test_a_new_file_doesnt_make_two_stems_trade_places() -> None:
    def order(parts: list[Part]) -> list[str | None]:
        return [s.folder for s in grow("pea", "x", parts).stems]

    files = [part("file:a/1"), part("file:b/1")]
    more = [part(f"file:b/new{i}", "yours") for i in range(3)]
    assert order([part("p"), *files]) == order([part("p"), *files, *more])


# The independent check


def as_lineage_says(run: RunCli, name: str) -> dict[str, str]:
    kinds = {"unchanged": "leaf", "edited": "flower", "yours": "fruit"}
    listed = json.loads(run("lineage", name, "--json").out)["sections"]
    return {s["section"].removeprefix("file:"): kinds.get(s["status"], "cut") for s in listed}


@pytest.mark.parametrize("bed", range(4), ids=VEGETABLES)
def test_the_marks_agree_with_the_record_and_with_each_other(
    run: RunCli, remixed, home: Path, picture: Draw, grown, from_source, bed: int
) -> None:
    for i in range(bed):
        from_source(f"s{i}", f"before{i}")
    files = {"refs/a.md": "A.\n", "refs/b.md": "B b.\n", "refs/c.md": "C.\n", "run.sh": "ls\n"}
    remixed(BODY, files, "worked", "own")
    folder = home / "remixes" / "worked"
    edit(folder / "SKILL.md", "third pot", "blue pot")
    edit(folder / "SKILL.md", FERNS + MOSS, "# Mine\nAll of this is my own writing.\n")
    for gone in ("a.md", "b.md"):
        (folder / "refs" / gone).unlink()
    (folder / "own.md").write_text("Mine too.\n")
    ok(run, "garden", "--mine", "own")
    page = read(grown())
    assert [name for names in page.names()[:-1] for name in names] == [
        f"before{i}" for i in range(bed)
    ]
    assert page.names()[-1] == ["mine", "worked", "own"]
    assert page.beds[-1][0] == VEGETABLES[bed]
    for plant in page.plants:
        assert drawn(plant) == drawn(marks(picture(plant.name)))
        assert plant.said == run("garden", plant.name).out.splitlines()[1]
        assert plant.heard == f"{plant.name}. {plant.said}"
        if plant.name != "own":
            shown = [m for m in each(picture(plant.name))]
            assert {m.name: m.looks for m in shown} == as_lineage_says(run, plant.name)
    assert {m.looks for m in page.plant("own").marks} == {"fruit"}
    assert {m.looks for m in page.plant("worked").marks} == {"leaf", "flower", "fruit", "cut"}


# The known differences: lineage says what a section is tracked against, a plant whose words it has


@pytest.fixture
def both(run: RunCli, picture: Draw) -> Callable[..., tuple[str | None, str | None]]:
    """What lineage says of a section, and what the plant shows."""

    def said(name: str, section: str) -> tuple[str | None, str | None]:
        shown = {m.name: m.looks for m in each(picture(name))}
        return as_lineage_says(run, name).get(section), shown.get(section)

    return said


def test_a_section_of_upstreams_is_a_leaf_however_it_is_tracked(
    run: RunCli, upstreams: Path, tmp_path: Path, both
) -> None:
    repo = acme(upstreams, run, tmp_path)
    commit(repo, {"skills/x/SKILL.md": SKILL_X.replace("Do it.", "Do it twice, slowly.")})
    ok(run, "status")
    ok(run, "rule", "myx", "Steps", "adopt", "--note", "why")
    assert both("myx", "Steps") == ("flower", "leaf")
    ok(run, "advance", "acme/skills")
    commit(repo, {"skills/x/SKILL.md": SKILL_X.replace("# Notes\nKeep.\n", "")})
    ok(run, "status")
    for remix, section in re.findall(r"^  (.+?), (.+?): \w", run("status").out, re.MULTILINE):
        ok(run, "rule", remix, section, "ignore", "--note", "why")
    ok(run, "advance", "acme/skills")
    assert both("myx", "Notes") == ("fruit", "leaf")


def test_a_renamed_heading_leaves_no_cut_stem(remixed, both) -> None:
    nested = "# Top\nWhat this is for.\n## Under\nWalk to the very end of the garden path.\n"
    edit(remixed(nested), "# Top", "# Allotment")
    assert both("mine", "Allotment > Under") == ("fruit", "leaf")
    assert both("mine", "Top > Under") == ("cut", None)
    assert both("mine", "Allotment") == ("fruit", "flower")
    assert both("mine", "Top") == ("cut", None)


# What the slip says


def told(parts: list[Part], name: str = "diagnose", skill: str = "diagnosing-bugs") -> dict:
    planted = Planted(name, skill, "said", parts)
    [plant] = read(garden.page([Bed("s", "u", "tomato", [planted])], [])).plants
    return {m.name: said for m, said in zip(plant.marks, plant.told, strict=True)}


def test_the_slip_tells_what_a_mark_is() -> None:
    parts = [
        part("frontmatter", words=30),
        part("Steps", words=0),
        part("Steps > Reproduce it", "changed", words=1200),
        part("Steps > Example"),
        part("Steps > Example #2", "yours", words=1),
        part("Steps > Old", "gone"),
        part("After", words=12),
        part("Cut", "gone"),
        part("Cut > Example", "gone"),
        part("Cut too", "gone"),
        part("file:references/a.md"),
        part("file:references/deep/tracing.md", words=None),
        part("file:run.sh"),
    ]
    came, on, gone = (
        "Came with diagnosing-bugs",
        "of 6 sections",
        "From diagnosing-bugs, left out of yours",
    )
    assert told(parts) == {
        "frontmatter": ("Name and description", came, f"In diagnose. 1 {on}, about 30 words."),
        "Steps": ("Steps", came, f"In diagnose. 2 {on}. No words of its own."),
        "Steps > Reproduce it": (
            "Reproduce it",
            f"{came}, you edited it",
            f"In diagnose, under Steps. 3 {on}, about 1,200 words.",
        ),
        "Steps > Example": ("Example", came, f"In diagnose, under Steps. 4 {on}, about 120 words."),
        "Steps > Example #2": (
            "Example",
            "You wrote it",
            f"In diagnose, under Steps, the second of that name. 5 {on}, about 1 word.",
        ),
        "Steps > Old": ("Old", gone, "It's on the compost heap."),
        "After": ("After", came, f"In diagnose. 6 {on}, about 12 words."),
        "Cut, Cut > Example, Cut too": (
            "3 parts left out",
            gone,
            "Cut, Example and Cut too. They're on the compost heap.",
        ),
        "references/a.md": ("a.md", came, "In diagnose. 1 of 2 in references, about 120 words."),
        "references/deep/tracing.md": (
            "deep/tracing.md",
            came,
            "In diagnose. 2 of 2 in references. It isn't text.",
        ),
        "run.sh": ("run.sh", came, "In diagnose. 1 of 1 loose file, about 120 words."),
    }


def test_opening_words_are_told_as_such() -> None:
    assert told([part("intro", "yours", 9)])["intro"] == (
        "Opening words",
        "You wrote it",
        "In diagnose. 1 of 1 section, about 9 words.",
    )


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
        (["\u202eA", "\u202eA > B"], "B", ", under \u2068A\u2069"),
        (["\u05e9\u2069\u202e", "\u05e9\u2069\u202e > B"], "B", ", under \u2068\u05e9\u2069"),
        (["Rule", "Rule #1"], "Rule #1", ""),  # a number that is never given to a repeat
        (["Rule", "Rule #" + "9" * 4400], "Rule #" + "9" * 4400, ""),
        (["# file:a"], "file:a", ""),
    ],
)
def test_a_heading_is_told_by_its_own_name(keys: list[str], what: str, under: str) -> None:
    said = told([part(key) for key in keys])[keys[-1]]
    assert said[0] == what
    assert said[2].startswith(f"In diagnose{under}. ")


def test_words_are_counted_under_a_heading(remixed, grown) -> None:
    remixed("# A long heading\nThree words here.\n# Bare\n", {"x.bin": b"\xff\xfe"})
    [plant] = read(grown()).plants
    said = {m.name: told[2] for m, told in zip(plant.marks, plant.told, strict=True)}
    assert said["A long heading"].endswith("2 of 3 sections, about 3 words.")
    assert said["Bare"].endswith("No words of its own.")
    assert said["x.bin"].endswith("It isn't text.")


# A plant's sentence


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
        "9 sections: 6 came with review, 1 you edited, 2 you wrote. 1 more is left out. "
        "3 files: 2 came with it, 1 you wrote."
    )
    result = run("garden", "review")
    picture = home / "garden" / "review.svg"
    assert (result.code, result.err) == (OK, "")
    assert result.out.splitlines() == [str(picture), said]
    root = ElementTree.parse(picture).getroot()
    assert (root.findtext(f"{SVG}title"), root.findtext(f"{SVG}desc")) == ("review", said)
    assert root.attrib["role"] == "img"


@pytest.mark.parametrize(
    ("change", "said"),
    [
        pytest.param(
            lambda mine: mine.write_text("# Mine\n"),
            "1 section, yours. 5 more are left out. 1 file, from x.",
            id="one-of-each",
        ),
        pytest.param(
            lambda mine: mine.write_text(""),
            "5 sections are left out. 1 file, from x.",
            id="nothing-left-in-skill-md",
        ),
        pytest.param(
            lambda mine: (mine.write_text(BODY), (mine.parent / "a.md").unlink()),
            "4 sections, all from x. 1 more is left out. 1 file is left out.",
            id="the-only-file-left-out",
        ),
    ],
)
def test_the_words_leave_out_a_count_of_none(run: RunCli, remixed, change, said: str) -> None:
    change(remixed(BODY, {"a.md": "A.\n"}))
    assert run("garden", "mine").out.splitlines()[1] == said


@pytest.mark.parametrize(
    ("whose", "said"),
    [
        pytest.param(["upstream"] * 12, "12 sections, all from writing-plans.", id="all-came"),
        pytest.param(["changed"], "1 section, which you edited.", id="one-edited"),
        pytest.param(["changed"] * 2, "2 sections, which you edited.", id="all-edited"),
        pytest.param(["yours"] * 3, "3 sections, all yours.", id="all-written"),
        pytest.param(
            ["changed", "yours"], "2 sections: 1 you edited, 1 you wrote.", id="none-as-it-came"
        ),
    ],
)
def test_parts_all_of_one_kind_are_counted_once(whose: list[Whose], said: str) -> None:
    parts = [part(f"Part {i}", one) for i, one in enumerate(whose)]
    assert garden.sentence(parts, "writing-plans") == said


def test_a_name_that_runs_from_right_to_left_leaves_the_sentence_in_order() -> None:
    parts = [part("A"), part("B", "yours")]
    said = "2 sections: 1 came with \u2068\u05e9\u05dc\u05d5\u05dd\u2069, 1 you wrote."
    assert garden.sentence(parts, "\u05e9\u05dc\u05d5\u05dd") == said


def test_an_empty_skill_still_has_a_plant(
    tmp_path: Path, run: RunCli, picture: Draw, grown
) -> None:
    (tmp_path / "pack" / "bare").mkdir(parents=True)
    (tmp_path / "pack" / "bare" / "SKILL.md").write_text("")
    ok(run, "add", "--path", str(tmp_path / "pack"))
    ok(run, "remix", "bare", "--as", "mine")
    assert run("garden", "mine").out.splitlines()[1] == "It has no text."
    assert marks(picture()) == [] and read(grown()).plants[0].marks == []


# One plant as a picture


def test_a_picture_has_the_vegetable_of_the_page_and_a_key_to_its_marks(
    run: RunCli, home: Path, from_source, grown, picture: Draw
) -> None:
    from_source("one", "a")
    from_source("two", "b")
    edit(home / "remixes" / "b" / "SKILL.md", "third pot", "blue pot")
    edit(home / "remixes" / "b" / "SKILL.md", MOSS, "")
    assert [bed[0] for bed in read(grown()).beds] == ["tomato", "pea"]
    svg = picture("b")
    root = ElementTree.fromstring(svg)
    flower = next(m for m in marks(svg) if m.looks == "flower")
    assert FLOWERS["pea"] in fills(flower.node, "flower")
    texts = [t.text for t in root.iter(f"{SVG}text")]
    assert texts[0] == "b"
    assert " ".join(texts[1:-6]) == root.findtext(f"{SVG}desc")  # pyright: ignore
    assert texts[-6:] == ["Leaf", "came with it", "Flower", "you edited", "Cut stem", "left out"]
    assert "@font-face" in svg


@pytest.mark.parametrize(
    ("words", "room", "lines"),
    [
        ("one two three", 60, ["one two", "three"]),
        ("subagent-driven-development", 90, ["subagent-driven-", "development"]),
        ("a" * 24, 80, ["a" * 13, "a" * 11]),
        ("", 80, [""]),
        ("WWW", 1, ["W", "W", "W"]),
    ],
)
def test_a_picture_breaks_its_own_lines(words: str, room: float, lines: list[str]) -> None:
    assert wrapped(words, 10, room) == lines


def test_a_bed_makes_room_for_its_longest_name(remixed, grown) -> None:
    remixed(BODY, None, "a-name-that-is-long-enough-to-take-three-lines")
    assert "#bed-0{--rows:3}" in grown()


# The heap


def test_the_heap_holds_what_was_left_out(remixed, home: Path, grown) -> None:
    mine = remixed(BODY, {"docs/a.md": "A.\n"}, "b")
    assert "Nothing left out yet" in read(grown()).text
    edit(mine, STEPS, "")
    edit(home / "remixes" / "b" / "SKILL.md", FERNS + MOSS, "")
    (home / "remixes" / "b" / "docs" / "a.md").unlink()
    text = grown()
    page = read(text)
    assert page.heap == ["Steps from mine", "Ferns from b", "Moss from b", "a.md from b"]
    assert page.text.count("4 parts left out") == 2
    assert "Nothing left out yet" not in page.text
    tags = _Tree(text).tags
    assert ("a", {"id": "to-heap", "href": "#heap"}) in tags
    # each goes to the cut stem that has it, by its place among its plant's marks
    links = [attrs for tag, attrs in tags if tag == "a" and "data-mark" in attrs]
    assert [(a["href"], a["data-mark"]) for a in links] == [
        *(("#plant-0", "2"), ("#plant-1", "3"), ("#plant-1", "3"), ("#plant-1", "4"))
    ]


def test_a_full_heap_holds_only_so_many_leaves() -> None:
    def leaves(count: int) -> int:
        parts = [part(f"P{i}", "gone") for i in range(count)]
        page = garden.page([Bed("s", "u", "tomato", [Planted("a", "x", "said", parts)])], [])
        [first, _] = [e for e in _Tree(page).root.iter(f"{SVG}svg") if e.get("class") == "bin"]
        return len(first.findall(f"{SVG}g"))

    assert [leaves(n) for n in (0, 3, 40, 300)] == [0, 3, 40, 40]


def test_a_bare_heap_leads_nowhere(remixed, grown) -> None:
    remixed(BODY)
    tags = _Tree(grown()).tags
    assert [tag for tag, attrs in tags if attrs.get("id") == "to-heap"] == ["p"]


# Skills the person wrote


def test_a_skill_marked_as_mine_is_all_fruit(run: RunCli, remixed, home: Path, grown) -> None:
    remixed(BODY, {"references/a.md": "A.\n", "run.sh": "ls\n"}, "b", "c")
    edit(home / "remixes" / "b" / "SKILL.md", MOSS, "")
    edit(home / "remixes" / "b" / "SKILL.md", "third pot", "blue pot")
    before = read(grown())
    result = run("garden", "--mine", "b", "mine", "b")
    assert (result.code, result.out, result.err) == (OK, "b and mine are marked as yours.\n", "")
    result = run("garden")
    assert result.out.splitlines()[1] == "3 plants. 2 hold words of yours."
    after = read((home / "garden" / "garden.html").read_text("utf-8"))
    assert after.names() == before.names()
    assert {m.looks for m in after.plant("mine").marks} == {"fruit"}
    assert {m.looks for m in after.plant("b").marks} == {"fruit", "cut"}
    assert drawn(after.plant("c")) == drawn(before.plant("c"))
    assert after.plant("mine").said == "5 sections, all yours. 2 files, all yours."
    assert after.plant("b").said == "4 sections, all yours. 1 more is left out. 2 files, all yours."
    assert {whose for _, whose, _ in after.plant("mine").told} == {"You wrote it"}


def test_one_section_marked_as_mine_is_said_plainly(run: RunCli, tmp_path: Path) -> None:
    skill = make_skill(tmp_path / "pack", "x")
    (skill / "SKILL.md").write_text("---\nname: x\ndescription: d\n---\n")
    ok(run, "add", "--path", str(skill.parent))
    ok(run, "remix", "x", "--as", "mine")
    assert run("garden", "--mine", "mine").out == "mine is marked as yours.\n"
    assert run("garden", "mine").out.splitlines()[1] == "1 section, yours."


def test_taking_the_mark_off_leaves_no_trace(run: RunCli, remixed, home: Path, grown) -> None:
    remixed(BODY, None, "b", "c")
    page, before = grown(), tree_state(home)
    ok(run, "garden", "--mine", "mine", "b", "c")
    assert grown() != page
    result = run("garden", "--not-mine", "mine", "b", "c")
    assert (result.code, result.out) == (OK, "mine, b and c are no longer marked as yours.\n")
    assert run("garden", "--not-mine", "b").out == "b is no longer marked as yours.\n"
    assert grown() == page
    assert tree_state(home) == before


def test_a_wrong_name_marks_nothing(run: RunCli, remixed, home: Path) -> None:
    remixed(BODY)
    before = tree_state(home)
    _refused(run("garden", "--mine", "mine", "mina"), "No remix named 'mina'.")
    assert tree_state(home) == before


def test_a_name_and_a_mark_dont_go_together(run: RunCli, remixed) -> None:
    remixed(BODY)
    _refused(run("garden", "mine", "--mine", "mine"), "not allowed with argument")


def test_the_mark_changes_no_notice(
    run: RunCli, remixed, home: Path, compost_pile_toml: Path
) -> None:
    remixed(BODY)
    with (home / "pile.toml").open("a", encoding="utf-8") as pile:
        pile.write("\n" + compost_pile_toml.read_text(encoding="utf-8"))
    ok(run, "notice")
    before = (home / "NOTICE").read_bytes()
    ok(run, "garden", "--mine", "mine")
    ok(run, "notice", "--check")
    ok(run, "notice")
    assert (home / "NOTICE").read_bytes() == before


def test_the_mark_changes_no_other_command(run: RunCli, remixed, home: Path) -> None:
    edit(remixed(BODY, None, "b"), "third pot", "blue pot")

    def heard() -> list[tuple[int, str, str]]:
        place = home.parent / "installed"
        shutil.rmtree(place, ignore_errors=True)
        commands = [
            ("lineage", "mine"),
            ("lineage", "mine", "--json"),
            ("status",),
            ("status", "--json"),
            ("install", "mine", "--to", str(place)),
        ]
        said = [(r.code, r.out, r.err) for r in (run(*c) for c in commands)]
        return [*said, *((0, n, d.decode()) for n, d in tree_state(place))]

    before = heard()
    ok(run, "garden", "--mine", "mine")
    marked = remixes.get(Manifest.load(home / "pile.toml"), home, "mine")
    after = heard()
    assert [(c, _no_times(o), e) for c, o, e in after] == [
        (c, _no_times(o), e) for c, o, e in before
    ]
    assert marked.mine
    assert remixes.get(Manifest.load(home / "pile.toml"), home, "mine").mine


def _no_times(said: str) -> str:
    return re.sub(r"\d{4}-\d\d-\d\dT[\d:.+Z-]+", "", said)


def test_the_mark_stays_when_the_source_moves_on(
    run: RunCli, upstreams: Path, tmp_path: Path, home: Path
) -> None:
    repo = acme(upstreams, run, tmp_path)
    ok(run, "garden", "--mine", "myx")
    commit(repo, {"skills/x/SKILL.md": SKILL_X.replace("# ", "# New ", 1)})
    ok(run, "status")
    for card in re.findall(r"^  (.+?): \w", run("status").out, re.MULTILINE):
        remix, _, section = card.partition(", ")
        ok(run, "rule", remix, section, "ignore", "--note", "why")
    ok(run, "advance", "acme/skills")
    assert remixes.get(Manifest.load(home / "pile.toml"), home, "myx").mine


# The ferns are gone


def test_the_command_took_the_ferns_place(run: RunCli, remixed, home: Path) -> None:
    remixed(BODY)
    (home / "ferns").mkdir()
    (home / "ferns" / "mine.svg").write_text("An old one.\n")
    asked = run("--help").out
    assert "garden" in asked and "grow your remixes as vegetables" in asked
    ok(run, "garden")
    ok(run, "garden", "mine")
    assert (home / "ferns" / "mine.svg").read_text() == "An old one.\n"
    said = (
        asked + run("garden", "--help").out + (home / "garden" / "garden.html").read_text("utf-8")
    )
    assert not re.search(r"\b(fern|frond|leaflet|gully|violet)", said.replace(FERNS[2:7], ""), re.I)
    _refused(run("fern"), "invalid choice: 'fern'")


# A stranger's names


def test_a_strangers_names_stay_text(
    run: RunCli, remixed, home: Path, grown, picture: Draw
) -> None:
    remixed(
        '# </script><script>alert(1)</script>\nT.\n# <img src=x onerror="alert(2)">\nT.\n'
        "# Bell \x07 'here'\nT.\n# Left <b>out</b>\nT.\n",
        {"</svg><b>&.md": "A.\n", "a\"b'/c.md": "C.\n"},
    )
    edit(home / "remixes" / "mine" / "SKILL.md", "# Left <b>out</b>\nT.\n", "")
    record(
        home,
        lambda s: replace(
            s,
            kind="github",
            repo="<i>r</i>",
            license="unrecognized (see <u>x)",
            copyright='"><script>',
        ),
    )
    text = grown()
    page = read(text)
    assert page.beds[0][2] == 'From <i>r</i>. Its license is in <u>x, © "><script>'
    assert page.heap == ["Left <b>out</b> from mine"]
    assert {what for what, _, _ in page.plants[0].told} >= {
        "</script><script>alert(1)</script>",
        '<img src=x onerror="alert(2)">',
        "Bell \ufffd 'here'",
        "c.md",
    }
    tags = _Tree(text).tags
    scripts = [attrs.get("type") for tag, attrs in tags if tag == "script"]
    assert scripts == ["application/json", None]  # what the parts say is data, which never runs
    assert not {"img", "i", "u", "link", "iframe", "image", "use"} & {tag for tag, _ in tags}
    names = [name for _, attrs in tags for name in attrs]
    assert not [n for n in names if n.startswith("on") or n in ("src", "style")]
    assert {a["href"][0] for _, a in tags if "href" in a} == {"#"}

    svg = picture()
    assert "<script>alert(1)</script>" not in svg
    kinds = {e.tag.removeprefix(SVG) for e in ElementTree.fromstring(svg).iter()}
    assert kinds <= {
        *("svg", "title", "desc", "style", "defs", "linearGradient", "stop", "rect", "g", "path"),
        *("circle", "ellipse", "text"),
    }
    markup = outside_words(svg).replace("http://www.w3.org/2000/svg", "", 1)
    assert not re.search(r"https?:|href|url\((?!#air\))| on\w+=", markup)


def test_the_page_holds_what_every_part_says(run: RunCli, remixed, home: Path, grown) -> None:
    mine = remixed(BODY, {"references/a.md": "A secret garden.\n", "a.bin": b"\xff\x00"})
    edit(mine, FERNS, "")
    edit(mine, "third pot", "blue pot")
    page = grown()
    steps = "Walk to the end of the garden, then look under the "
    assert said_on(page)["mine"] == {
        "Name and description": (["name: x\ndescription: x skill"], None),
        "Opening words": (["Read me first."], None),
        "Steps": ([steps, "blue", " pot for it."], [steps, "third", " pot for it."]),
        "Ferns": (["Keep them damp, out of the wind and away from the afternoon sun."], None),
        "Moss": (["Leave it alone; it does well enough on the north side of anything."], None),
        "a.bin": (None, None),
        "a.md": (["A secret garden."], None),
    }
    assert str(home) not in page and str(home.parent) not in page


def test_a_part_renamed_is_told_by_the_name_it_came_with(remixed, grown) -> None:
    mine = remixed("# Top\n## Under\nWalk to the very end of the garden path.\n")
    edit(mine, "## Under\nWalk", "## Below\nStroll")
    [data] = re.findall(r'id="words">(.*?)</script>', grown())
    [part] = [p for p in json.loads(data)[0] if p["what"] == "Below"]
    assert (part["whose"], part["was"], part["deep"]) == ("changed", "Under", 1)
    assert part["says"]["blocks"] == [
        ["prose", "", "Stroll", " to the very end of the garden path."]
    ]


def test_a_long_part_says_it_goes_on(remixed, grown) -> None:
    lines = "".join(f"line {i}\n\n" for i in range(9000))
    mine = remixed("# Long\n" + lines + "The end.\n")
    edit(mine, "The end.\n", "")
    [data] = re.findall(r'id="words">(.*?)</script>', grown())
    [part] = [p for p in json.loads(data)[0] if p["what"] == "Long"]
    assert (part["says"]["cut"], part["before"]["cut"], part["before"]["more"]) == (True,) * 3
    assert "more" not in part["says"]


def test_an_edited_part_is_told_from_the_version_the_remix_follows(
    run: RunCli, upstreams: Path, tmp_path: Path, home: Path, grown
) -> None:
    """Upstream has moved on since, and what the part said when it came is still what is shown."""
    repo = acme(upstreams, run, tmp_path)
    edit(home / "remixes" / "myx" / "SKILL.md", "Do it.", "Do it with care.")
    commit(repo, {"skills/x/SKILL.md": SKILL_X.replace("Do it.", "Do it twice, slowly.")})
    ok(run, "status")
    assert said_on(grown())["myx"]["Steps"] == (
        ["Do it ", "with care", "."],
        ["Do it."],
    )


# Predictable


def test_the_same_remixes_give_the_same_bytes(remixed, grown, picture: Draw) -> None:
    edit(remixed(BODY, {"a/b.md": "B.\n"}, "b"), "third pot", "blue pot")
    assert grown() == grown()
    assert picture() == picture()


def test_growing_it_changes_nothing_but_its_own_file(run: RunCli, remixed, home: Path) -> None:
    remixed(BODY, None, "b")
    ok(run, "garden", "b")
    before = tree_state(home)
    ok(run, "garden")
    after = [(name, data) for name, data in tree_state(home) if name != "garden/garden.html"]
    assert after == before
    page = (home / "garden" / "garden.html").read_bytes()
    ok(run, "garden", "b")
    assert (home / "garden" / "garden.html").read_bytes() == page


def test_a_terminal_gets_the_same_words(run: RunCli, remixed) -> None:
    remixed(BODY)
    plain = run("garden", "mine")
    assert run("garden", "mine", env={"FORCE_COLOR": "1"}) == plain
    assert "\x1b" not in plain.out


def test_one_damaged_skill_doesnt_empty_the_garden(
    run: RunCli, home: Path, from_source, grown
) -> None:
    for source, name in [("one", "a"), ("two", "b"), ("three", "c")]:
        from_source(source, name)
    whole = read(grown())
    (home / "remixes" / "a").rename(home / "elsewhere")
    result = run("garden")
    assert result.code == PARTIAL
    why = run("garden", "a").err.strip()
    assert "is missing" in why
    assert result.err == f"'a' isn't in the garden. {why}\n"
    assert result.out.splitlines()[1] == "2 plants."
    page = read((home / "garden" / "garden.html").read_text("utf-8"))
    assert "a isn't here: it couldn't be read. Run compostskills garden a to see why." in page.text
    assert page.beds == whole.beds[1:] and page.names() == [["b"], ["c"]]
    for plant in page.plants:
        assert drawn(plant) == drawn(whole.plant(plant.name))


def test_two_that_cant_be_read_are_both_named(run: RunCli, remixed, home: Path) -> None:
    remixed(BODY, None, "b", "c")
    for name in ("mine", "b"):
        shutil.rmtree(home / "remixes" / name)
    result = run("garden")
    assert (result.code, len(result.err.splitlines())) == (PARTIAL, 2)
    page = read((home / "garden" / "garden.html").read_text("utf-8"))
    said = (
        "mine and b aren't here: they couldn't be read. Run compostskills garden mine to see why."
    )
    assert said in page.text


def test_a_name_a_shell_would_read_as_more_is_quoted() -> None:
    page = garden.page([Bed("s", "u", "tomato", [Planted("a", "x", "said", [])])], ["b; ls 'c'"])
    command = shlex.quote("b; ls 'c'")
    assert f"Run compostskills garden {command} to see why." in read(page).text


def test_the_foot_says_what_to_do_next(remixed, home: Path, grown) -> None:
    remixed(BODY)
    page = grown()
    code = [e.text for e in _Tree(page).root.iter("code")]
    assert code == [
        "compostskills add owner/repo",
        "compostskills remix <skill> --as <name>",
        "compostskills status",
        "compostskills garden",
    ]
    said = "Nothing left out yet. Take a part out of your version, draw the garden again, and"
    assert f"{said} it's named here." in read(page).text
    assert str(home) not in page


def test_a_skill_the_computer_wont_open_is_left_out(
    run: RunCli, remixed, monkeypatch: pytest.MonkeyPatch
) -> None:
    remixed(BODY, None, "b")
    from compostskills.commands import garden as command

    parts = command.whose.parts

    def closed(m: Manifest, store, r: remixes.Remix) -> list[Part]:
        if r.name == "b":
            raise PermissionError(13, "Permission denied", str(r.folder))
        return parts(m, store, r)

    monkeypatch.setattr(command.whose, "parts", closed)
    result = run("garden")
    assert result.code == PARTIAL
    assert result.err.startswith("'b' isn't in the garden. Can't use ")
    assert "permission denied" in result.err

    def broken(*_: object) -> list[Part]:
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(command.whose, "parts", broken)
    with pytest.raises(OSError, match="Input/output"):
        run("garden")


@pytest.mark.parametrize("damage", ["another-key", "no-lineage"])
def test_a_record_changed_by_hand_doesnt_stop_the_others(
    run: RunCli, remixed, home: Path, damage: str
) -> None:
    remixed(BODY, None, "b")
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
    result = run("garden")
    assert (result.code, result.out.splitlines()[1]) == (PARTIAL, "1 plant.")
    assert why in result.err
    _refused(run("garden", "b"), why)


# Refusals


def test_no_remixes_says_how_to_make_one(run: RunCli, home: Path) -> None:
    _refused(run("garden"), "You have no remixes yet", "compostskills remix <skill> --as <name>")
    assert not (home / "garden").exists()


def _none_left(home: Path) -> None:
    for folder in list((home / "remixes").iterdir()):
        folder.rename(home / f"moved-{folder.name}")


def _a_file_in_the_way(home: Path) -> None:
    (home / "garden").rename(home / "garden-before")
    (home / "garden").write_text("Not a folder.\n")


def _a_folder_as(name: str) -> Callable[[Path], None]:
    def arrange(home: Path) -> None:
        (home / "garden" / name).unlink()
        (home / "garden" / name).mkdir()

    return arrange


def _damaged(home: Path) -> None:
    kept = next((home / "snapshots").glob("*/SKILL.md"))
    kept.write_text("Not what was stored.\n")


def _lost(home: Path) -> None:
    next((home / "snapshots").iterdir()).rename(home / "elsewhere")


@pytest.mark.parametrize(
    ("asked", "arrange", "why"),
    [
        ([], _none_left, ["None of your remixes can be drawn.", "'mine' is missing", "'b' is"]),
        ([], _a_file_in_the_way, ["Can't save the garden", "garden is a file", "Move the file"]),
        ([], _a_folder_as("garden.html"), ["garden.html is a folder", "Move the folder"]),
        (["other"], lambda _: None, ["No remix named 'other'."]),
        (["mine"], _none_left, ["The folder of remix 'mine' is missing"]),
        (["mine"], _damaged, ["damaged"]),
        (["mine"], _lost, ["damaged"]),
        (["mine"], _a_file_in_the_way, ["Can't save the picture", "garden is a file"]),
        (["mine"], _a_folder_as("mine.svg"), ["mine.svg is a folder"]),
    ],
)
def test_a_refusal_says_why_and_keeps_the_last_one(
    run: RunCli,
    remixed,
    home: Path,
    asked: list[str],
    arrange: Callable[[Path], None],
    why: list[str],
) -> None:
    remixed(BODY, None, "b")
    ok(run, "garden")
    ok(run, "garden", "mine")
    arrange(home)
    before = tree_state(home)
    _refused(run("garden", *asked), *why)
    assert tree_state(home) == before


@pytest.mark.parametrize("asked", [[], ["mine"]])
def test_a_folder_that_cant_be_written_keeps_the_last_one(
    run: RunCli, remixed, home: Path, monkeypatch: pytest.MonkeyPatch, asked: list[str]
) -> None:
    remixed(BODY)
    ok(run, "garden", *asked)
    before = tree_state(home)

    def refused(*_: object, **__: object) -> None:  # root can write anywhere, so no chmod here
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr("compostskills.files.tempfile.mkstemp", refused)
    _refused(run("garden", *asked), f"Can't use {home / 'garden'}: permission denied.")
    assert tree_state(home) == before


def contrast(one: str, other: str) -> float:
    """How far apart two colors are, as WCAG 2 counts it."""

    def light(color: str) -> float:
        channels = [c / 255 for c in bytes.fromhex(color[1:])]
        red, green, blue = [
            c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels
        ]
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    dark, bright = sorted([light(one), light(other)])
    return (bright + 0.05) / (dark + 0.05)


def test_a_white_flower_stands_out_from_the_grass_and_its_leaf() -> None:
    [flower] = [m for m in marks(picture_of(ALL_FOUR, "pepper")) if m.looks == "flower"]
    white = FLOWERS["pepper"]
    outlines = {e.attrib["stroke"] for e in flower.node.iter() if e.get("fill") == white}
    assert outlines and white in fills(flower.node, "flower")
    for ground in ("#e2ebee", "#e9eedd", "#dfe6cd"):
        assert all(contrast(outline, ground) >= 3 for outline in outlines)
    assert all(contrast(white, leaf) >= 3 for leaf in fills(flower.node, "leaf"))


@pytest.mark.parametrize("vegetable", VEGETABLES)
def test_the_key_draws_what_the_plants_have(vegetable: Vegetable) -> None:
    for whose in ("upstream", "changed", "yours", "gone"):
        svg, box = alone(vegetable, whose)
        assert box.width > 20 and box.height > 20
        shown = "".join(re.findall(r'fill="#\w+"', svg))
        assert (FLOWERS[vegetable] in shown) == (whose == "changed")
        assert (FRUITS[vegetable] in shown) == (whose == "yours")


def test_a_name_too_long_for_a_picture_is_refused_and_still_grows(
    run: RunCli, remixed, home: Path
) -> None:
    name = "n" * 245
    remixed("---\nname: x\n---\n# One\n\nwords\n", None, name)
    result = run("garden", name)
    assert result.code == 1
    assert result.err.startswith("Can't save the picture: the name 'nnn")
    assert "Traceback" not in result.err and not list((home / "garden").glob("*.svg"))
    assert run("garden").code == 0
