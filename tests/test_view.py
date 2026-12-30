"""`compostskills view`: the page it saves, read by a parser. What the page does when somebody uses
it is in `test_view_page.py`."""

import json
import re
import shutil
import time
from collections.abc import Callable
from dataclasses import replace
from html.parser import HTMLParser
from pathlib import Path

import pytest

from compostskills import remixes, sources, view
from compostskills.errors import OK, PARTIAL, REFUSED
from compostskills.manifest import Manifest
from compostskills.sources import Source
from compostskills.view import Skill
from compostskills.whose import Part, Whose
from tests import sample
from tests.conftest import CliResult, RunCli, make_skill, tree_state
from tests.fixtures.acme import SKILL_X, acme, ok
from tests.fixtures.repos import commit
from tests.view import BODY, FERNS, FRONT, MOSS, OPENING, STEPS, SeenParts, data, edit, parts

Viewed = Callable[[], str]  # saves the page and gives its text


class _Read(HTMLParser):
    """The page's tags, and the words a person can read before its script runs."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self.tags: list[tuple[str, dict[str, str]]] = []
        self.said: list[str] = []
        self.hidden = False
        self.feed(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag, {name: value or "" for name, value in attrs}))
        self.hidden = tag in ("script", "style")

    def handle_endtag(self, tag: str) -> None:
        self.hidden = False

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.said.append(data)

    @property
    def text(self) -> str:
        return " ".join("".join(self.said).split())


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


# The command


@pytest.mark.parametrize(
    ("names", "changed", "mine", "said"),
    [
        ([], [], [], "1 skill: 1 as it came."),
        ([], ["mine"], [], "1 skill: 1 you changed."),
        (["b", "c"], [], [], "3 skills: 3 as they came."),
        (["b", "c"], ["b"], ["c"], "3 skills: 1 you changed, 1 you wrote, 1 as it came."),
        (["b", "c"], ["mine", "b"], ["b", "c"], "3 skills: 1 you changed, 2 you wrote."),
    ],
)
def test_it_saves_the_page_and_says_where(
    run: RunCli,
    remixed,
    home: Path,
    names: list[str],
    changed: list[str],
    mine: list[str],
    said: str,
) -> None:
    remixed(BODY, None, *names)
    for name in changed:
        edit(home / "remixes" / name / "SKILL.md", "third pot", "blue pot")
    if mine:
        ok(run, "view", "--mine", *mine)
    result = run("view")
    assert (result.code, result.err) == (OK, "")
    file = home / "skills.html"
    assert result.out.splitlines() == [str(file), said]
    page = file.read_text("utf-8")
    assert [s["name"] for s in data(page)] == ["mine", *names]
    assert said in _Read(page).text


@pytest.mark.parametrize("asked", [[], ["mine"], ["no-such-remix"]], ids=["bare", "one", "wrong"])
def test_its_old_name_still_works_and_says_the_new_one(
    run: RunCli, remixed, home: Path, asked: list[str]
) -> None:
    remixed(BODY)
    new = run("view")
    page = (home / "skills.html").read_bytes()
    old = run("garden", *asked)
    assert (old.code, old.out) == (new.code, new.out)
    told = "'compostskills garden' is now 'compostskills view'."
    if asked:
        told += " It no longer draws one skill by itself: all of them are on its page."
    assert old.err == told + "\n"
    assert (home / "skills.html").read_bytes() == page
    assert not (home / "garden").exists()


def test_its_old_name_takes_the_old_marks(run: RunCli, remixed, seen: SeenParts) -> None:
    remixed(BODY)
    ok(run, "garden", "--mine", "mine")
    assert {p.whose for p in seen()} == {"yours"}
    ok(run, "garden", "--not-mine", "mine")
    assert {p.whose for p in seen()} == {"upstream"}


def test_help_names_only_the_new_one(run: RunCli) -> None:
    said = run("--help").out
    assert re.search(r"^    view +see each remix beside its original", said, re.M)
    assert "garden" not in said + run("view", "--help").out


def test_what_the_old_one_drew_stays_where_it_is(run: RunCli, remixed, home: Path) -> None:
    remixed(BODY)
    (home / "garden").mkdir()
    (home / "garden" / "garden.html").write_text("An old one.\n")
    ok(run, "view")
    assert (home / "garden" / "garden.html").read_text() == "An old one.\n"


# Where a skill came from


def test_each_skill_says_where_it_came_from(home: Path, from_source, viewed: Viewed) -> None:
    for source, name in [("pocock", "a"), ("obra", "b"), ("compost", "c")]:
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
    assert [(s["name"], s["source"], s["credit"]) for s in data(viewed())] == [
        ("a", "pocock", "From mattpocock/skills. MIT license, © 2026 Matt Pocock"),
        ("b", "obra", "No license found"),
        ("c", "compost", "A folder on this computer"),
    ]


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
def test_the_license_is_said_in_words(license_: str, notice: str | None, said: str) -> None:
    source = Source("a/b", "github", "a/b", "1", license_, notice)
    assert view.credit("a/b", source) == said


def test_a_source_that_was_taken_out_of_the_record_keeps_its_name(
    home: Path, from_source, viewed: Viewed
) -> None:
    from_source("one", "a")
    m = Manifest.load(home / "pile.toml")
    m.replace(sources.TABLE, [])
    m.save()
    [skill] = data(viewed())
    assert (skill["source"], skill["credit"]) == ("one", "No license found")


# What the page holds of each part


def test_it_holds_what_every_part_says(remixed, home: Path, viewed: Viewed) -> None:
    mine = remixed(BODY, {"references/a.md": "A secret garden.\n", "a.bin": b"\xff\x00"})
    edit(mine, FERNS, "")
    edit(mine, "third pot", "blue pot")
    page = viewed()
    steps = "Walk to the end of the garden, then look under the "
    assert {p.name: (p.runs(), p.runs("before")) for p in parts(page)} == {
        FRONT: (["name: x\ndescription: x skill"], None),
        OPENING: (["Read me first."], None),
        "Steps": ([steps, "blue", " pot for it."], [steps, "third", " pot for it."]),
        "Ferns": (["Keep them damp, out of the wind and away from the afternoon sun."], None),
        "Moss": (["Leave it alone; it does well enough on the north side of anything."], None),
        "a.bin": (None, None),
        "references/a.md": (["A secret garden."], None),
    }
    assert str(home) not in page and str(home.parent) not in page


def test_an_original_with_no_match_stands_where_it_was_read(remixed, seen: SeenParts) -> None:
    mine = remixed(BODY)
    edit(mine, FERNS, "# Slugs\nThey come at night.\n")
    edit(mine, "Read me first.\n", "")
    assert [(p.name, p.whose) for p in seen()] == [
        (FRONT, "upstream"),
        (OPENING, "gone"),
        ("Steps", "upstream"),
        ("Ferns", "gone"),
        ("Slugs", "yours"),
        ("Moss", "upstream"),
    ]


def test_words_are_counted_under_a_heading(remixed, seen: SeenParts) -> None:
    mine = remixed("# A long heading\nThree words here.\n# Bare\n# Out\nOnly two.\n# In\nA.\n")
    edit(mine, "# Out\nOnly two.\n", "")
    (mine.parent / "x.bin").write_bytes(b"\xff\xfe")
    counted = {p.name: p.told.get("words") for p in seen()}
    assert counted == {FRONT: 5, "A long heading": 3, "Bare": 0, "Out": 2, "In": 1, "x.bin": None}


def part(key: str, whose: Whose = "upstream") -> Part:
    return Part(key, whose, None if whose == "yours" else key, 3, "One two three.")


@pytest.mark.parametrize(
    ("keys", "what", "deep"),
    [
        (["Step #2"], "Step #2", 0),  # its own name, not a second "Step"
        (["Step", "Step #11"], "Step", 0),
        (["File > Save As"], "File > Save As", 0),  # one heading, not one under another
        (["A", "A > B", "A > B > C"], "C", 2),
        (["# intro"], "intro", 0),
        (["intro"], OPENING, 0),
        (["frontmatter"], FRONT, 0),
        ([""], "A heading with no words", 0),
        (["", " > B"], "B", 1),
        (["Rule", "Rule #1"], "Rule #1", 0),  # a number that is never given to a repeat
        (["Rule", "Rule #" + "9" * 4400], "Rule #" + "9" * 4400, 0),
        (["# file:a"], "file:a", 0),
    ],
)
def test_a_heading_is_told_by_its_own_name(keys: list[str], what: str, deep: int) -> None:
    [skill] = data(view.page([Skill("a", "b", "c", [part(key) for key in keys])], []))
    told = skill["parts"][-1]
    assert (told["what"], told.get("deep", 0), told.get("file")) == (what, deep, None)


def test_a_part_renamed_is_told_by_the_name_it_came_with(remixed, seen: SeenParts) -> None:
    mine = remixed("# Top\n## Under\nWalk to the very end of the garden path.\n")
    edit(mine, "## Under\nWalk", "## Below\nStroll")
    [found] = [p for p in seen() if p.name == "Top > Below"]
    assert (found.whose, found.told["was"]) == ("changed", "Under")
    assert found.told["says"]["blocks"] == [
        ["prose", "", "Stroll", " to the very end of the garden path."]
    ]


def test_a_long_part_says_it_goes_on(remixed, seen: SeenParts) -> None:
    lines = "".join(f"line {i}\n\n" for i in range(9000))
    mine = remixed("# Long\n" + lines + "The end.\n")
    edit(mine, "The end.\n", "")
    [long] = [p.told for p in seen() if p.name == "Long"]
    assert (long["says"]["cut"], long["before"]["cut"], long["before"]["more"]) == (True,) * 3
    assert "more" not in long["says"]
    assert (long["words"], long["plus"], long["minus"]) == (18000, 0, 2)


def test_an_original_that_isnt_text_leaves_nothing_to_compare(remixed, seen: SeenParts) -> None:
    mine = remixed(BODY, {"notes.md": b"caf\xe9"})
    (mine.parent / "notes.md").write_text("caf\u00e9, and more")
    [notes] = [p for p in seen() if p.is_file]
    assert (notes.whose, notes.runs(), "before" in notes.told) == (
        "changed",
        ["caf\u00e9, and more"],
        False,
    )


def test_a_change_of_spacing_is_told_from_one_of_a_heading(remixed, seen: SeenParts) -> None:
    mine = remixed(STEPS + FERNS + MOSS)
    edit(mine, "# Steps\n", "# Steps\n\n")
    edit(mine, "# Ferns", "## Ferns")
    told = {p.name: (p.whose, p.told.get("spaced")) for p in seen() if p.name != FRONT}
    assert told["Steps"] == ("changed", True)
    assert told["Steps > Ferns"] == ("changed", None)


def test_an_edited_part_is_told_from_the_version_the_remix_follows(
    run: RunCli, upstreams: Path, tmp_path: Path, home: Path, seen: SeenParts
) -> None:
    """Upstream has moved on since, and what the part said when it came is still what is shown."""
    repo = acme(upstreams, run, tmp_path)
    edit(home / "remixes" / "myx" / "SKILL.md", "Do it.", "Do it with care.")
    commit(repo, {"skills/x/SKILL.md": SKILL_X.replace("Do it.", "Do it twice, slowly.")})
    ok(run, "status")
    [steps] = [p for p in seen("myx") if p.name == "Steps"]
    assert (steps.runs(), steps.runs("before")) == (["Do it ", "with care", "."], ["Do it."])


@pytest.mark.parametrize(
    ("whose", "group"),
    [
        (["upstream", "upstream"], "upstream"),
        (["upstream", "changed"], "changed"),
        (["upstream", "gone"], "changed"),
        (["upstream", "yours"], "changed"),
        (["yours", "yours"], "yours"),
        (["yours", "gone"], "yours"),  # nothing of the original is left in it
        (["gone"], "changed"),
        ([], "upstream"),
    ],
)
def test_a_skill_is_changed_written_or_as_it_came(whose: list[Whose], group: str) -> None:
    skill = Skill("a", "b", "c", [part(f"P{i}", w) for i, w in enumerate(whose)])
    [told] = data(view.page([skill], []))
    assert (skill.group, told["group"]) == (group, group)


# The independent check: lineage says what a section is tracked against, the page whose words it has


def as_lineage_says(run: RunCli, name: str) -> dict[str, str]:
    kinds = {"unchanged": "upstream", "edited": "changed", "yours": "yours"}
    listed = json.loads(run("lineage", name, "--json").out)["sections"]
    named = {"frontmatter": FRONT, "intro": OPENING}
    shown = {}
    for s in listed:
        name = named.get(s["section"]) or s["section"].removeprefix("file:")
        shown[name] = kinds.get(s["status"], "gone")
    return shown


def test_the_parts_agree_with_the_record(run: RunCli, remixed, home: Path, viewed: Viewed) -> None:
    files = {"refs/a.md": "A.\n", "refs/b.md": "B b.\n", "refs/c.md": "C.\n", "run.sh": "ls\n"}
    remixed(BODY, files, "worked", "own")
    folder = home / "remixes" / "worked"
    edit(folder / "SKILL.md", "third pot", "blue pot")
    edit(folder / "SKILL.md", FERNS + MOSS, "# Mine\nAll of this is my own writing.\n")
    for gone in ("a.md", "b.md"):
        (folder / "refs" / gone).unlink()
    (folder / "own.md").write_text("Mine too.\n")
    ok(run, "view", "--mine", "own")
    page = viewed()
    for name in ("mine", "worked"):
        assert {p.name: p.whose for p in parts(page, name)} == as_lineage_says(run, name)
    assert {p.whose for p in parts(page, "own")} == {"yours"}
    assert {p.whose for p in parts(page, "worked")} == {"upstream", "changed", "yours", "gone"}


@pytest.fixture
def both(run: RunCli, seen: SeenParts) -> Callable[..., tuple[str | None, str | None]]:
    """What lineage says of a section, and what the page does."""

    def said(name: str, section: str) -> tuple[str | None, str | None]:
        shown = {p.name: p.whose for p in seen(name)}
        return as_lineage_says(run, name).get(section), shown.get(section)

    return said


def test_a_section_of_upstreams_came_with_it_however_it_is_tracked(
    run: RunCli, upstreams: Path, tmp_path: Path, both
) -> None:
    repo = acme(upstreams, run, tmp_path)
    commit(repo, {"skills/x/SKILL.md": SKILL_X.replace("Do it.", "Do it twice, slowly.")})
    ok(run, "status")
    ok(run, "rule", "myx", "Steps", "adopt", "--note", "why")
    assert both("myx", "Steps") == ("changed", "upstream")
    ok(run, "advance", "acme/skills")
    commit(repo, {"skills/x/SKILL.md": SKILL_X.replace("# Notes\nKeep.\n", "")})
    ok(run, "status")
    for remix, section in re.findall(r"^  (.+?), (.+?): \w", run("status").out, re.MULTILINE):
        ok(run, "rule", remix, section, "ignore", "--note", "why")
    ok(run, "advance", "acme/skills")
    assert both("myx", "Notes") == ("yours", "upstream")


def test_a_renamed_heading_leaves_no_original_without_a_match(remixed, both) -> None:
    nested = "# Top\nWhat this is for.\n## Under\nWalk to the very end of the garden path.\n"
    edit(remixed(nested), "# Top", "# Allotment")
    assert both("mine", "Allotment > Under") == ("yours", "upstream")
    assert both("mine", "Top > Under") == ("gone", None)
    assert both("mine", "Allotment") == ("yours", "changed")
    assert both("mine", "Top") == ("gone", None)


# Skills the person wrote


def test_a_skill_marked_as_mine_is_all_the_persons(
    run: RunCli, remixed, home: Path, viewed: Viewed
) -> None:
    remixed(BODY, {"a.md": "A.\n"}, "b", "c")
    edit(home / "remixes" / "b" / "SKILL.md", "third pot", "blue pot")
    result = run("view", "--mine", "b", "mine", "b")
    assert (result.code, result.out) == (OK, "b and mine are marked as yours.\n")
    page = viewed()
    assert {p.whose for name in ("mine", "b") for p in parts(page, name)} == {"yours"}
    assert {p.whose for p in parts(page, "c")} == {"upstream"}
    assert [s["group"] for s in data(page)] == ["yours", "yours", "upstream"]


def test_taking_the_mark_off_leaves_no_trace(
    run: RunCli, remixed, home: Path, viewed: Viewed
) -> None:
    remixed(BODY, None, "b")
    pile, page = (home / "pile.toml").read_bytes(), viewed()
    ok(run, "view", "--mine", "b")
    assert (home / "pile.toml").read_bytes() != pile
    result = run("view", "--not-mine", "b")
    assert (result.code, result.out) == (OK, "b is no longer marked as yours.\n")
    assert ((home / "pile.toml").read_bytes(), viewed()) == (pile, page)


def test_a_wrong_name_marks_nothing(run: RunCli, remixed, home: Path) -> None:
    remixed(BODY)
    before = tree_state(home)
    _refused(run("view", "--mine", "mine", "other"), "No remix named 'other'.")
    _refused(run("view", "--mine", "mine", "--not-mine", "mine"), "not allowed with argument")
    assert tree_state(home) == before


def test_the_mark_changes_no_notice(
    run: RunCli, remixed, home: Path, compost_pile_toml: Path
) -> None:
    remixed(BODY)
    with (home / "pile.toml").open("a", encoding="utf-8") as pile:
        pile.write("\n" + compost_pile_toml.read_text(encoding="utf-8"))
    ok(run, "notice")
    before = (home / "NOTICE").read_bytes()
    ok(run, "view", "--mine", "mine")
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
    ok(run, "view", "--mine", "mine")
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
    ok(run, "view", "--mine", "myx")
    commit(repo, {"skills/x/SKILL.md": SKILL_X.replace("# ", "# New ", 1)})
    ok(run, "status")
    for card in re.findall(r"^  (.+?): \w", run("status").out, re.MULTILINE):
        remix, _, section = card.partition(", ")
        ok(run, "rule", remix, section, "ignore", "--note", "why")
    ok(run, "advance", "acme/skills")
    assert remixes.get(Manifest.load(home / "pile.toml"), home, "myx").mine


# A stranger's names, and one file that asks for nothing


def test_a_strangers_names_stay_text(remixed, home: Path, viewed: Viewed) -> None:
    remixed(
        '# </script><script>alert(1)</script>\nT.\n# <img src=x onerror="alert(2)">\nT.\n'
        "# Bell \x07 'here'\nT.\n# Out <b>of</b> it\nT.\n",
        {"<b>&.md": "A <!-- of it.\n", "a\"b'/c.md": "C.\n"},
    )
    edit(home / "remixes" / "mine" / "SKILL.md", "# Out <b>of</b> it\nT.\n", "")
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
    text = viewed()
    [skill] = data(text)
    assert skill["credit"] == 'From <i>r</i>. Its license is in <u>x, © "><script>'
    assert {p.name for p in parts(text)} == {
        FRONT,
        "</script><script>alert(1)</script>",
        '<img src=x onerror="alert(2)">',
        "Bell \ufffd 'here'",
        "Out <b>of</b> it",
        "<b>&.md",
        "a\"b'/c.md",
    }
    tags = _Read(text).tags
    scripts = [attrs.get("type") for tag, attrs in tags if tag == "script"]
    assert scripts == ["application/json", None]  # what the parts say is data, which never runs
    assert not {"img", "b", "i", "u", "link", "iframe", "a"} & {tag for tag, _ in tags}
    names = [name for _, attrs in tags for name in attrs]
    assert not [n for n in names if n.startswith("on") or n in ("src", "href", "style")]
    [held] = re.findall(r'id="skills">(.*?)</script>', text)
    assert not set("<>&") & set(held)


def test_the_page_runs_only_its_own_script(remixed, viewed: Viewed) -> None:
    remixed(BODY)
    page = viewed()
    [policy] = [a["content"] for tag, a in _Read(page).tags if tag == "meta" and "http-equiv" in a]
    allowed = dict(rule.split(" ", 1) for rule in policy.split("; "))
    assert allowed["default-src"] == "'none'"
    for kind in ("style-src", "script-src"):
        assert re.fullmatch(r"'sha256-[\w+/]{43}='", allowed[kind])
    assert not re.search(r"https?://(?!www\.w3\.org/2000/svg)", page)


def test_the_same_remixes_give_the_same_bytes(remixed, viewed: Viewed) -> None:
    edit(remixed(BODY, {"a/b.md": "B.\n"}, "b"), "third pot", "blue pot")
    assert viewed() == viewed()


def test_it_changes_nothing_but_its_own_file(run: RunCli, remixed, home: Path) -> None:
    remixed(BODY, None, "b")
    before = tree_state(home)
    ok(run, "view")
    assert [(n, d) for n, d in tree_state(home) if n != "skills.html"] == before


def test_a_hundred_and_twenty_skills_are_quick_and_light(
    remixed, home: Path, viewed: Viewed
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
    page = viewed()
    assert time.monotonic() - began < 10
    assert len(data(page)) == 120
    assert len(page.encode()) < 2_000_000


def test_the_readmes_skills_have_every_kind_of_part(
    run: RunCli, upstreams: Path, tmp_path: Path, home: Path, viewed: Viewed
) -> None:
    sample.make(run, upstreams, tmp_path, home)
    page = viewed()
    assert "6 skills: 2 you changed, 1 you wrote, 3 as they came." in _Read(page).text
    whose = [p.whose for p in parts(page, "bug-hunt")]
    assert {kind: whose.count(kind) for kind in set(whose)} == {
        "upstream": 4,
        "changed": 2,
        "yours": 1,
        "gone": 3,
    }


# Remixes that can't be read


def test_one_damaged_skill_doesnt_empty_the_page(
    run: RunCli, home: Path, from_source, viewed: Viewed
) -> None:
    for source, name in [("one", "a"), ("two", "b"), ("three", "c")]:
        from_source(source, name)
    whole = data(viewed())
    (home / "remixes" / "a").rename(home / "elsewhere")
    result = run("view")
    assert result.code == PARTIAL
    assert result.err.startswith("'a' isn't on the page. ") and "is missing" in result.err
    assert result.out.splitlines()[1] == "2 skills: 2 as they came."
    page = (home / "skills.html").read_text("utf-8")
    said = "a isn't here: it couldn't be read. compostskills view says why."
    assert said in _Read(page).text
    assert data(page) == whole[1:]


def test_two_that_cant_be_read_are_both_named(run: RunCli, remixed, home: Path) -> None:
    remixed(BODY, None, "b", "c")
    for name in ("mine", "b"):
        shutil.rmtree(home / "remixes" / name)
    result = run("view")
    assert (result.code, len(result.err.splitlines())) == (PARTIAL, 2)
    page = (home / "skills.html").read_text("utf-8")
    assert "mine and b aren't here: they couldn't be read." in _Read(page).text


def test_a_name_that_cant_be_read_stays_text() -> None:
    page = view.page([Skill("a", "b", "c", [])], ["<b>x</b>"])
    assert "<b>x</b> isn't here" in _Read(page).text
    assert "b" not in {tag for tag, _ in _Read(page).tags}


def test_a_skill_the_computer_wont_open_is_left_off(
    run: RunCli, remixed, monkeypatch: pytest.MonkeyPatch
) -> None:
    remixed(BODY, None, "b")
    from compostskills.commands import view as command

    whole = command.whose.parts

    def closed(m: Manifest, store, r: remixes.Remix) -> list[Part]:
        if r.name == "b":
            raise PermissionError(13, "Permission denied", str(r.folder))
        return whole(m, store, r)

    monkeypatch.setattr(command.whose, "parts", closed)
    result = run("view")
    assert result.code == PARTIAL
    assert result.err.startswith("'b' isn't on the page. Can't use ")
    assert "permission denied" in result.err

    def broken(*_: object) -> list[Part]:
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(command.whose, "parts", broken)
    with pytest.raises(OSError, match="Input/output"):
        run("view")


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
    result = run("view")
    assert (result.code, result.out.splitlines()[1]) == (PARTIAL, "1 skill: 1 as it came.")
    assert why in result.err


# Refusals


def test_no_remixes_says_how_to_make_one(run: RunCli, home: Path) -> None:
    _refused(run("view"), "You have no remixes yet", "compostskills remix <skill> --as <name>")
    assert not (home / "skills.html").exists()


def _none_left(home: Path) -> None:
    for folder in list((home / "remixes").iterdir()):
        folder.rename(home / f"moved-{folder.name}")


def _a_folder_in_the_way(home: Path) -> None:
    (home / "skills.html").unlink()
    (home / "skills.html").mkdir()


def _damaged(home: Path) -> None:
    kept = next((home / "snapshots").glob("*/SKILL.md"))
    kept.write_text("Not what was stored.\n")


def _lost(home: Path) -> None:
    next((home / "snapshots").iterdir()).rename(home / "elsewhere")


@pytest.mark.parametrize(
    ("arrange", "why"),
    [
        (_none_left, ["None of your remixes can be read.", "'mine' is missing", "'b' is"]),
        (_damaged, ["None of your remixes can be read.", "damaged"]),
        (_lost, ["None of your remixes can be read.", "damaged"]),
        (_a_folder_in_the_way, ["skills.html is a folder", "Move the folder"]),
    ],
)
def test_a_refusal_says_why_and_keeps_the_last_one(
    run: RunCli, remixed, home: Path, arrange: Callable[[Path], None], why: list[str]
) -> None:
    remixed(BODY, None, "b")
    ok(run, "view")
    arrange(home)
    before = tree_state(home)
    _refused(run("view"), *why)
    assert tree_state(home) == before


def test_a_folder_that_cant_be_written_keeps_the_last_one(
    run: RunCli, remixed, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    remixed(BODY)
    ok(run, "view")
    before = tree_state(home)

    def refused(*_: object, **__: object) -> None:  # root can write anywhere, so no chmod here
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr("compostskills.files.tempfile.mkstemp", refused)
    _refused(run("view"), f"Can't use {home}: permission denied.")
    assert tree_state(home) == before
