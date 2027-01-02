"""The page of a person's skills in a real browser: what a click, the keys and a screen reader get.

Run with `uv run pytest -m browser --no-cov`. It uses the Chrome on this computer, or the one that
`COMPOSTSKILLS_TEST_CHROME` names.
"""

import os
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Browser, Locator, Page, ViewportSize, sync_playwright

from compostskills import view
from compostskills.view import Skill
from compostskills.whose import Part, Whose

pytestmark = pytest.mark.browser

PHONE: ViewportSize = {"width": 390, "height": 844}
LAPTOP: ViewportSize = {"width": 1280, "height": 800}
BOTH = pytest.mark.parametrize("size", [PHONE, LAPTOP], ids=["phone", "laptop"])
SCREENS = [(320, 568), (390, 844), (768, 1024), (860, 700), (1280, 720), (1920, 1080)]
SCREEN = pytest.mark.parametrize("screen", SCREENS, ids=lambda s: f"{s[0]}x{s[1]}")


def part(key: str, whose: Whose = "upstream", words: int | None = 4) -> Part:
    """A part that says its own name and little else, however many words it is said to have."""
    was = f"{key} said this.\n" if whose == "changed" else None
    return Part(key, whose, None if whose == "yours" else key, words, f"{key} says this.\n", was)


def edited(key: str, before: str, now: str | None, original: str | None = None) -> Part:
    return Part(key, "changed", original or key, 3, now, before)


def skill(name: str, *parts: Part, source: str = "acme/skills") -> Skill:
    return Skill(name, source, "MIT license, © 2026 Someone", list(parts))


DIAGNOSE = skill(
    "diagnose",
    part("frontmatter"),
    part("Steps"),
    part("Steps > Reproduce it", "changed"),
    part("Steps > Old", "gone"),
    part("Mine", "yours"),
    part("After"),
    part("Minimise", "gone"),
    part("Post-mortem", "gone"),
    part("file:references/a.md"),
    part("file:references/b.md", "yours"),
)
SKILLS = [
    skill("plain", part("frontmatter"), part("One"), part("Two")),
    skill("light", part("frontmatter"), part("Rules", "changed"), source="other/pack"),
    DIAGNOSE,
    skill("own", part("frontmatter", "yours"), part("Rules", "yours"), source="my-skills"),
]
IN_ORDER = ["diagnose", "light", "own", "plain"]  # by how much of each the person changed


@dataclass
class Visit:
    page: Page
    asked: list[str] = field(default_factory=list)  # every address the page asked for
    wrong: list[str] = field(default_factory=list)  # everything the browser complained of

    def rows(self) -> list[str]:
        return self.page.locator(".row bdi").evaluate_all(
            "all => all.map(name => name.firstChild.textContent)"
        )

    def picked(self) -> str | None:
        title = self.page.locator("#detail h2:visible")
        return title.inner_text() if title.count() else None

    def pick(self, name: str) -> None:
        back = self.page.locator("#back")
        if back.is_visible():
            back.click()
        self.row(name).click()

    def row(self, name: str) -> Locator:
        return self.page.locator(".row").nth(self.rows().index(name))

    def parts(self) -> list[str]:
        """The parts listed, by name."""
        return self.page.locator(".part .name").evaluate_all(
            "all => all.map(name => name.firstChild.textContent)"
        )

    def part(self, name: str) -> Locator:
        return self.page.locator(".part").filter(
            has=self.page.locator("summary .name", has_text=re.compile(f"^{re.escape(name)}"))
        )

    def open(self) -> list[str]:
        return self.page.locator(".part[open] .name").evaluate_all(
            "all => all.map(name => name.firstChild.textContent)"
        )

    def says(self, name: str) -> list[str]:
        """The words shown of a part, each block and what is said beside it."""
        return self.part(name).locator(":is(.words, .note, h4):visible").all_inner_texts()

    def marked(self, name: str, how: str = "mark") -> list[str]:
        return self.part(name).locator(f"{how}:visible").all_inner_texts()

    def button(self, name: str) -> Locator:
        return self.page.get_by_role("button", name=name, exact=True)

    def search(self, words: str) -> None:
        self.page.get_by_label("Search names and every part").fill(words)

    def found(self) -> list[str]:
        """The words colored as what was searched for."""
        return self.page.evaluate("[...CSS.highlights.get('found')].map(String)")

    def checked(self) -> None:
        """An accessibility checker finds nothing, and nothing is wider than the screen."""
        found = Axe().run(self.page)
        assert found.violations_count == 0, found.generate_report()
        assert self.page.evaluate("document.documentElement.scrollWidth <= innerWidth")


Open = Callable[..., Visit]


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    path = os.environ.get("COMPOSTSKILLS_TEST_CHROME")
    with sync_playwright() as p:
        running = (
            p.chromium.launch(executable_path=path, args=["--no-sandbox"])
            if path
            else p.chromium.launch(channel="chrome")
        )
        yield running
        running.close()


@pytest.fixture
def visit(browser: Browser, tmp_path: Path) -> Iterator[Open]:
    """Opens the page of some skills, with no network, in a window of its own."""
    windows = []

    def opened(
        skills: list[Skill],
        size: ViewportSize = LAPTOP,
        at: str = "",
        missing: tuple[str, ...] = (),
        **how: object,
    ) -> Visit:
        file = tmp_path / "skills.html"
        file.write_text(view.page(skills, list(missing)), encoding="utf-8")
        window = browser.new_context(viewport=size, offline=True, **how)  # pyright: ignore
        windows.append(window)
        page = window.new_page()
        seen = Visit(page)
        page.on("request", lambda r: seen.asked.append(r.url))
        page.on("pageerror", lambda e: seen.wrong.append(str(e)))
        page.on("console", lambda m: complain(m.type, m.text))
        page.on("dialog", lambda d: d.dismiss())
        page.on("dialog", lambda d: seen.wrong.append(d.message))

        def complain(kind: str, words: str) -> None:
            if kind in ("error", "warning"):
                seen.wrong.append(words)

        page.goto(file.as_uri() + at)
        return seen

    yield opened
    for window in windows:
        window.close()


# Any collection, on any screen

HUGE = [part(f"Section {i}", words=i * 7) for i in range(100)] + [
    part(f"file:folder-{i}/{n}.md", "gone") for i in range(12) for n in range(1 + i % 3)
]
COLLECTIONS = {
    "one": [DIAGNOSE],
    "four": SKILLS,
    "a-hundred-and-twenty": [
        skill(f"skill-{i}", part("One"), part("Two", "changed" if i % 9 == 0 else "upstream"))
        for i in range(120)
    ],
    "a-huge-skill": [skill("huge", *HUGE), skill("bare")],
    "long-names": [
        skill("n" * 64, *DIAGNOSE.parts, source="o" * 39 + "/" + "r" * 100),
        skill("a-b-" * 16, part("h" * 200, "changed"), part("file:" + "deep/" * 30 + "x", "gone")),
    ],
}


@SCREEN
@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("collection", COLLECTIONS)
def test_every_collection_fits_and_can_be_read(
    visit: Open, collection: str, screen: tuple[int, int], scheme: str
) -> None:
    size = {"width": screen[0], "height": screen[1]}
    skills = COLLECTIONS[collection]
    seen = visit(skills, size, missing=("one", "n" * 64), color_scheme=scheme)
    seen.checked()
    assert sorted(seen.rows()) == sorted(s.name for s in skills)
    for s in {s.name: s for s in (skills[0], skills[-1])}.values():
        seen.pick(s.name)
        assert seen.picked() == s.name and len(seen.parts()) == len(s.parts)
        if 1 < len(s.parts) < 50:
            seen.button("Open all").click()
        seen.checked()
    for mark in seen.page.locator(".part .name, .row bdi").all()[:9]:
        assert mark.evaluate("e => e.scrollWidth <= e.clientWidth + 1 || e.offsetWidth == 0")
    assert seen.wrong == []


# The list


@BOTH
def test_the_skills_the_person_changed_come_first(visit: Open, size: ViewportSize) -> None:
    seen = visit(SKILLS, size)
    assert seen.rows() == IN_ORDER
    heads = seen.page.locator("#list h2").all_inner_texts()
    assert [" ".join(head.split()) for head in heads] == [
        "You changed 2 skills",
        "You wrote 1 skill",
        "Just as they came 1 skill",
    ]
    counts = {
        name: seen.row(name).locator(".n").all_inner_texts() for name in ("diagnose", "plain")
    }
    assert counts == {"diagnose": ["1", "2", "3"], "plain": ["", "", ""]}
    assert seen.row("diagnose").get_by_text("only in the original").text_content() == (
        ", 1 part edited, 2 parts written, 3 parts only in the original"
    )
    assert seen.page.locator("#heads > span").all_inner_texts() == [
        "Edited",
        "Wrote",
        "Original only",
    ]


def test_the_list_can_go_by_source(visit: Open) -> None:
    seen = visit(SKILLS)
    seen.page.get_by_label("Group the skills by").select_option("source")
    heads = seen.page.locator("#list h2").all_inner_texts()
    assert [" ".join(head.split()) for head in heads] == [
        f"{source} MIT license, © 2026 Someone"
        for source in ("acme/skills", "other/pack", "my-skills")
    ]
    assert seen.rows() == ["plain", "diagnose", "light", "own"]


def test_on_a_laptop_the_first_skill_is_open_beside_the_list(visit: Open) -> None:
    seen = visit(SKILLS)
    assert seen.picked() == "diagnose"
    assert seen.row("diagnose").get_attribute("aria-current") == "true"
    assert not seen.page.locator("#back").is_visible()
    assert "#" not in seen.page.url
    seen.pick("own")
    assert seen.picked() == "own" and seen.page.url.endswith("#skill-own")
    seen.page.reload()
    assert seen.picked() == "own"
    assert seen.page.locator("[aria-current]").count() == 1


def test_on_a_phone_a_skill_takes_the_screen_and_back_returns_to_the_list(visit: Open) -> None:
    skills = [skill(f"skill-{i}", part("One"), part("Two")) for i in range(60)]
    seen = visit(skills, PHONE)
    page = seen.page
    assert seen.picked() is None and page.locator("#list").is_visible()
    row = seen.row("skill-40")
    row.scroll_into_view_if_needed()
    there = page.evaluate("scrollY")
    assert there > 0
    for back in ("link", "browser"):
        row.click()
        assert seen.picked() == "skill-40" and not page.locator("#list").is_visible()
        assert page.evaluate("scrollY") == 0
        if back == "link":
            page.locator("#back").click()
        else:
            page.go_back()
        page.locator("#list").wait_for()
        assert page.evaluate("scrollY") == there
        assert row.evaluate("e => e === document.activeElement")
    page.go_forward()
    page.locator("#detail h2").wait_for()
    assert seen.picked() == "skill-40"


def test_a_phone_that_opens_on_a_skill_can_get_to_the_list(visit: Open) -> None:
    seen = visit(SKILLS, PHONE, "#skill-own")
    assert seen.picked() == "own"
    seen.page.locator("#back").click()
    seen.page.locator("#list").wait_for()
    assert seen.rows() == IN_ORDER and seen.picked() is None


def test_back_finds_the_row_when_the_list_has_changed_since(visit: Open) -> None:
    skills = [skill(f"skill-{i:02}", part("One"), part("Two")) for i in range(60)]
    skills[50] = skill("skill-50", part("Moss"), part("Two"))
    seen = visit(skills, PHONE)
    seen.search("moss")
    seen.pick("skill-50")
    seen.button("Show all 2").click()
    seen.page.locator("#back").click()
    seen.page.locator("#list").wait_for()
    assert len(seen.rows()) == 60
    box = seen.row("skill-50").bounding_box()
    assert box and 0 <= box["y"] <= PHONE["height"] - box["height"] + 1


def test_a_window_can_change_its_width_at_any_time(visit: Open) -> None:
    seen = visit(SKILLS)
    page = seen.page
    seen.pick("own")
    page.set_viewport_size(PHONE)
    assert page.locator("#list").is_visible() and seen.picked() is None
    seen.pick("light")
    page.locator("#back").click()
    page.locator("#list").wait_for()
    assert seen.picked() is None
    seen.pick("light")
    page.set_viewport_size(LAPTOP)
    assert page.locator("#list").is_visible() and seen.picked() == "light"
    page.keyboard.press("j")
    assert seen.row("own").evaluate("e => e === document.activeElement")
    seen.search("post-mortem")
    assert seen.picked() == "diagnose"
    seen.search("")
    page.set_viewport_size(PHONE)
    seen.pick("own")
    page.locator("#back").click()
    seen.search("post-mortem")
    page.set_viewport_size(LAPTOP)
    page.locator("#detail h2", has_text="diagnose").wait_for()
    assert seen.rows() == ["diagnose"] and seen.wrong == []


@pytest.mark.parametrize(("before", "after"), [(LAPTOP, PHONE), (PHONE, LAPTOP)])
def test_a_row_keeps_the_focus_when_the_width_changes(
    visit: Open, before: ViewportSize, after: ViewportSize
) -> None:
    seen = visit(SKILLS, before)
    row = seen.row("light")
    row.focus()
    old = row.element_handle()
    seen.page.set_viewport_size(after)
    seen.page.wait_for_function("old => !old.isConnected", arg=old)
    assert seen.row("light").evaluate("e => e === document.activeElement")


def resized(page: Page, size: ViewportSize) -> None:
    """Gives the window a size, and the page the time to lay itself out again."""
    page.set_viewport_size(size)
    frames(page)


def frames(page: Page) -> None:
    page.evaluate("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")


LONG_SKILL = skill(
    "a", *(replace(part(f"Part {n}."), text="A line of it.\n\n" * 30) for n in range(12))
)


def test_an_open_skill_stays_where_it_was_read_when_the_width_comes_back(visit: Open) -> None:
    seen = visit([LONG_SKILL])
    page, read = seen.page, seen.part("Part 7.")
    seen.button("Open all").click()
    read.locator("summary").focus()
    read.evaluate("e => { e.scrollIntoView(); document.getElementById('detail').scrollBy(0, 200) }")
    frames(page)
    was = read.bounding_box()
    resized(page, PHONE)
    assert not page.locator("#detail").is_visible()
    resized(page, LAPTOP)
    now = read.bounding_box()
    assert was and now and abs(was["y"] - now["y"]) <= 1 and len(seen.open()) == 12
    assert read.locator("summary").evaluate("e => e === document.activeElement")
    assert seen.wrong == []


def test_a_part_closed_while_the_width_changed_still_leads_to_its_change(visit: Open) -> None:
    far = "A line of it.\n\n" * 80
    seen = visit([skill("a", edited("Steps", far + "Then.", far + "Now."), part("Two"))])
    summary, to = seen.part("Steps").locator("summary"), seen.button("Go to the change")
    to.wait_for()
    summary.click()
    resized(seen.page, PHONE)
    resized(seen.page, LAPTOP)
    summary.click()
    to.wait_for()


def test_a_skill_read_on_a_small_screen_stays_there_when_the_list_fits_beside_it(
    visit: Open,
) -> None:
    seen = visit([LONG_SKILL], PHONE)
    page, read = seen.page, seen.part("Part 7.")
    seen.pick("a")
    seen.button("Open all").click()
    read.evaluate("e => { e.scrollIntoView(); scrollBy(0, 300) }")
    frames(page)
    resized(page, LAPTOP)
    pane, box = page.locator("#detail").bounding_box(), read.bounding_box()
    assert pane and box and box["y"] < pane["y"] < box["y"] + box["height"]
    assert len(seen.open()) == 12


def test_a_row_gone_up_to_isnt_under_the_lists_head(visit: Open) -> None:
    seen = visit([skill(f"skill-{i:02}", part("One")) for i in range(60)])
    for _ in range(40):
        seen.page.keyboard.press("j")
    for _ in range(30):
        seen.page.keyboard.press("k")
        row = seen.page.locator("[aria-current]").bounding_box()
        head = seen.page.locator("#heads").bounding_box()
        assert row and head and row["y"] >= head["y"] + head["height"] - 1


def test_two_names_with_the_same_letters_have_two_addresses(visit: Open) -> None:
    seen = visit([skill("a b", part("One")), skill("a/b", part("Two"))])
    for name, says in [("a/b", "Two"), ("a b", "One")]:
        seen.pick(name)
        seen.page.reload()
        assert (seen.picked(), seen.parts()) == (name, [says])


# A skill, part by part


@BOTH
def test_a_skill_has_every_part_where_it_is_read(visit: Open, size: ViewportSize) -> None:
    seen = visit(SKILLS, size)
    seen.pick("diagnose")
    rows = seen.page.locator(".part > summary").all_inner_texts()
    assert [" ".join(row.split()) for row in rows] == [
        "Name and description 4 words Came with it",
        "Steps 4 words Came with it",
        "Reproduce it +1 −1 words You edited",
        "Old 4 words Original only",
        "Mine 4 words You wrote",
        "After 4 words Came with it",
        "Minimise 4 words Original only",
        "Post-mortem 4 words Original only",
        "references/a.md 4 words Came with it",
        "references/b.md 4 words You wrote",
    ]
    assert seen.page.locator("#detail h3").all_inner_texts() == ["In SKILL.md", "Other files"]
    split = seen.page.locator(".split button").all_inner_texts()
    assert split == ["You edited 1", "You wrote 2", "Original only 3", "Came with it 4"]
    key = seen.page.locator(".key span").all_inner_texts()
    assert key == [
        "19 words kept from the original",
        "9 words of yours",
        "13 words only in the original",
    ]
    assert seen.open() == ["Reproduce it"]
    left = "e => parseFloat(getComputedStyle(e).paddingLeft)"
    deep = [seen.part(name).locator(".name").evaluate(left) for name in ("Steps", "Old")]
    assert deep[1] > deep[0] == 0


@BOTH
def test_an_original_with_no_match_can_be_read_whole_and_isnt_called_gone(
    visit: Open, size: ViewportSize
) -> None:
    seen = visit(SKILLS, size)
    seen.pick("diagnose")
    seen.page.locator(".split").get_by_role("button", name="Original only").click()
    assert seen.parts() == ["Old", "Minimise", "Post-mortem"]
    seen.button("Open all").click()
    for name, key in [("Old", "Steps > Old"), ("Minimise", "Minimise")]:
        assert seen.says(name) == [
            "No part of your version matches this one. What it says may still be there, in other "
            "words, in another part.",
            f"{key} says this.",
        ]
    rest = seen.page.locator(".rest")
    assert rest.inner_text().startswith("7 other parts hidden by the search or filter.")
    rest.get_by_role("button", name="Show all 10").click()
    assert len(seen.parts()) == 10 and seen.open() == ["Reproduce it"]
    seen.checked()


def test_one_kind_can_be_shown_and_let_go(visit: Open) -> None:
    seen = visit(SKILLS)
    kinds = seen.page.locator("#kinds button")
    assert kinds.all_inner_texts() == [
        "All parts 17",
        "You edited 2",
        "You wrote 4",
        "Original only 3",
        "Came with it 8",
    ]
    kinds.nth(1).click()
    assert seen.rows() == ["diagnose", "light"]
    assert (seen.picked(), seen.parts()) == ("diagnose", ["Reproduce it"])
    mine = seen.page.locator(".split [data-whose=changed]")
    assert mine.get_attribute("aria-pressed") == "true"
    mine.click()
    assert seen.rows() == IN_ORDER and kinds.first.get_attribute("aria-pressed") == "true"
    assert mine.evaluate("e => e === document.activeElement")


def test_a_kind_that_no_part_has_says_so(visit: Open) -> None:
    seen = visit([skill("plain", part("One"))])
    seen.page.locator("#kinds button").nth(1).click()
    assert seen.page.locator("#none p").inner_text() == "Nothing is under “You edited”."
    seen.button("Clear the search and filter").click()
    assert seen.rows() == ["plain"] and seen.picked() == "plain"


def test_what_was_open_is_open_again(visit: Open) -> None:
    seen = visit(SKILLS)
    for name in ("Mine", "Reproduce it"):
        seen.part(name).locator("summary").click()
    seen.pick("own")
    seen.search("says")
    seen.search("")
    seen.pick("diagnose")
    assert seen.open() == ["Mine"]
    seen.button("Open all").click()
    assert len(seen.open()) == 10
    seen.button("Close all").click()
    assert seen.open() == []
    seen.button("Open all").wait_for()


def test_from_one_change_to_the_next(visit: Open) -> None:
    seen = visit(SKILLS)
    here = "document.activeElement.querySelector('.name').firstChild.textContent"
    order = ["Old", "Mine", "Minimise", "Post-mortem", "references/b.md", "Reproduce it", "Old"]
    for name in order:
        seen.button("Next change").click()
        assert seen.page.evaluate(here) == name and name in seen.open()
        box = seen.part(name).locator("summary").bounding_box()
        assert box and box["y"] < LAPTOP["height"]
    seen.button("Previous").click()
    assert seen.page.evaluate(here) == "Reproduce it"


# What a part says

ONLY_OUT = "You only took words out. They're marked under “As it came”."
ALSO_OUT = "You also took words out. They're marked under “As it came”."
LONG = "A line.\n\n" * 9000


def test_a_laptop_shows_both_versions_side_by_side(visit: Open) -> None:
    seen = visit([skill("a", edited("Steps", "One. Two. Three.", "One. Three. Four."))])
    assert seen.says("Steps") == ["As it came", "One. Two. Three.", "Your version"] + [
        "One. Three. Four."
    ]
    assert (seen.marked("Steps"), seen.marked("Steps", "del")) == (["Four."], ["Two."])
    before, now = [box.bounding_box() for box in seen.page.locator(".both > div").all()]
    assert before and now and before["y"] == now["y"] and before["x"] < now["x"]
    seen.button("Your version").click()
    assert seen.says("Steps") == [ALSO_OUT, "One. Three. Four."]
    line = "e => getComputedStyle(e).textDecorationLine"
    seen.button("As it came").click()
    assert seen.says("Steps") == ["One. Two. Three."]
    assert seen.page.locator("del").evaluate(line) == "line-through"


def test_a_phone_shows_one_version_at_a_time(visit: Open) -> None:
    seen = visit([skill("a", edited("Steps", "One. Two.", "One."))], PHONE)
    seen.pick("a")
    assert seen.button("Your version").get_attribute("aria-pressed") == "true"
    assert seen.says("Steps") == [ONLY_OUT, "One."]
    seen.button("Both").click()
    before, now = [box.bounding_box() for box in seen.page.locator(".both > div").all()]
    assert before and now and before["y"] < now["y"] and before["x"] == now["x"]


@BOTH
@pytest.mark.parametrize(
    ("before", "text", "note", "added", "gone"),
    [
        pytest.param(
            "One. Two. Three.", "One. Three.", ONLY_OUT, [], ["Two."], id="only-taken-out"
        ),
        pytest.param(
            "One. Two. Three.", "One. Three. Four.", ALSO_OUT, ["Four."], ["Two."], id="both"
        ),
        pytest.param("One.", "One. Two.", None, ["Two."], [], id="only-added"),
        pytest.param(
            "Keep it dry, out of the wind, away from the cat and in the dark.",
            "Keep it dry.",
            ONLY_OUT,
            [],
            [", out of the wind, away from the cat and in the dark"],
            id="nearly-all-taken-out",
        ),
        pytest.param(
            LONG + "The end.",
            LONG,
            "You took words out farther down than this page shows.",
            [],
            [],
            id="past-what-the-page-shows",
        ),
        pytest.param(
            "Out.\n\n" + LONG,
            LONG,
            "You took words out. They're marked under “As it came”.",
            [],
            ["Out."],
            id="from-the-start-of-a-long-part",
        ),
        pytest.param(
            "Out.\n\n" + LONG + "The end.",
            LONG,
            "You took words out. They're marked under “As it came”, apart from some farther down "
            "than this page shows.",
            [],
            ["Out."],
            id="from-both-ends-of-a-long-part",
        ),
    ],
)
def test_words_taken_out_are_marked_where_they_were(
    visit: Open,
    size: ViewportSize,
    before: str,
    text: str,
    note: str | None,
    added: list[str],
    gone: list[str],
) -> None:
    seen = visit([skill("a", edited("Less", before, text))], size)
    seen.pick("a")
    seen.button("Your version").click()
    notes = [said for said in seen.says("Less") if "took words out" in said]
    assert notes == ([note] if note else [])
    assert (seen.marked("Less"), seen.marked("Less", "del")) == (added, [])
    seen.button("As it came").click()
    assert (seen.marked("Less"), seen.marked("Less", "del")) == ([], gone)
    assert ("You took no words out." in seen.says("Less")) == (note is None)
    if before.startswith(LONG):
        assert seen.says("Less")[-1] == "This is only the start of the original."


@pytest.mark.parametrize(
    ("changed", "said"),
    [
        (
            edited("New", "Same.", "Same.", "Old"),
            ["You changed only its heading. Its heading was “Old”.", "Same."],
        ),
        (edited("New", "Same.", "Same."), ["You changed only its heading.", "Same."]),
        (
            edited("New", "", "", "Then"),
            [
                "You changed only its heading. Its heading was “Then”.",
                "It has no words of its own.",
            ],
        ),
        (
            edited("New", "One.\nTwo.", "One.\n\nTwo."),
            ["You changed only its spacing.", "One.\n\nTwo."],
        ),
        (
            edited("New", "One.", "\nOne.\n"),
            ["You changed only its spacing.", "One."],
        ),
        (
            edited("New", "One.", "\nOne.", "Old"),
            ["You changed only its heading and its spacing. Its heading was “Old”.", "One."],
        ),
        (
            Part("New", "changed", "New", 2, "Now text.", None),
            ["Its original isn't text, so there is nothing to compare it with.", "Now text."],
        ),
        (
            edited("file:New", "Same it was.", "Same it is.", "file:a.md"),
            ["Its name was “a.md”.", ALSO_OUT, "Same it is."],
        ),
        (
            edited("file:New", "It was text.", None),
            ["It isn't text, so there is nothing to read."],
        ),
        (
            edited("New", "Keep it dry.\n\nThe end.", "Water twice a week, never at noon.\n\nEnd."),
            [
                "You wrote nearly all of this anew, so the words aren't marked.",
                "Water twice a week, never at noon.\n\nEnd.",
            ],
        ),
    ],
)
def test_what_else_an_edit_was(visit: Open, changed: Part, said: list[str]) -> None:
    seen = visit([skill("a", changed)], PHONE)
    seen.pick("a")
    assert seen.says("New") == said and seen.wrong == []


def test_a_part_with_no_words_and_one_that_isnt_text(visit: Open) -> None:
    bare = replace(part("Bare", words=0), text="")
    odd = replace(part("file:logo.png", words=None), text=None)
    long = replace(part("file:docs/long.md"), text=LONG)
    seen = visit([skill("a", bare, odd, long), skill("nothing")])
    seen.button("Open all").click()
    assert seen.says("Bare") == ["It has no words of its own."]
    assert seen.says("logo.png") == ["It isn't text, so there is nothing to read."]
    assert seen.says("docs/long.md")[-1] == (
        "This is only the start of it. The rest is in docs/long.md, in the skill's folder."
    )
    seen.pick("nothing")
    assert seen.page.locator("#detail .note").inner_text() == "It has no text."
    assert seen.wrong == []


@BOTH
def test_a_change_far_down_is_one_press_away(visit: Open, size: ViewportSize) -> None:
    filler = "".join(f"Line {n} of the steps.\n\n" for n in range(60))
    long = edited("Long", filler * 2 + "Old. Last.", filler + "Mine. " + filler + "Last.")
    short = edited("Short", "One.", "One. Two.")
    seen = visit([skill("a", short, long)], size)
    seen.pick("a")
    seen.button("Go to the change").wait_for(state="hidden")
    seen.part("Long").locator("summary").click()
    to = seen.part("Long").get_by_role("button", name="Go to the change")
    for how, mark in [("Your version", "mark"), ("As it came", "del")]:
        seen.part("Long").get_by_role("button", name=how).click()
        to.click()
        box = seen.part("Long").locator(mark).bounding_box()
        assert box and 0 < box["y"] < size["height"]
        to.scroll_into_view_if_needed()


@BOTH
def test_a_change_along_a_wide_table_is_led_to(visit: Open, size: ViewportSize) -> None:
    row = "| " + " | ".join(f"a long cell {n}" for n in range(30)) + " |"
    table = f"{row}\n|{'---|' * 30}\n{row}"
    seen = visit([skill("a", edited("T", table, table.replace("cell 29", "last", 1)))], size)
    seen.pick("a")
    seen.button("Your version").click()
    seen.button("Go to the change").click()
    mark = seen.page.locator("mark").bounding_box()
    box = seen.page.locator(".table:visible").bounding_box()
    assert mark and box and box["x"] <= mark["x"] < box["x"] + box["width"]


STYLED = """# A **title**

Some **bold**, *italic*, ***both*** and __more__ words, a snake_case_name, 2 * 3 * 4.

- in `a **b** c` an [address](https://example.com/a_b_c) and \\*no style\\*
1. ``a ` b`` and *open
> said by **another**"""


@BOTH
def test_markup_is_styled_and_every_character_stays(visit: Open, size: ViewportSize) -> None:
    seen = visit([skill("a", replace(part("Styled"), text=STYLED))], size)
    seen.pick("a")

    def looking(look: str) -> list[str]:
        return seen.page.locator(f".says .{look}:not(.faint)").all_text_contents()

    assert seen.page.locator(".words").text_content() == STYLED
    assert looking("bold") == [" A ", "title", "bold", "both", "more", "another"]
    assert looking("italic") == ["italic", "both"]
    assert looking("code") == ["a **b** c", "a ` b"]
    faint = seen.page.locator(".says .faint").all_text_contents()
    assert "".join(faint) == "#****************____-``[](https://example.com/a_b_c)1.````>****"
    assert seen.page.locator(".words a").count() == 0
    assert seen.wrong == []


@BOTH
@pytest.mark.parametrize("ends", ["| ", ""])
def test_a_wide_table_scrolls_in_a_box_of_its_own(
    visit: Open, size: ViewportSize, ends: str
) -> None:
    rows = [" | ".join(f"{word} {i}" * 6 for i in range(9)) for word in ("name", "value")]
    table = "\n".join(ends + row for row in [rows[0], " | ".join(["---"] * 9), rows[1]])
    seen = visit([skill("a", replace(part("Wide"), text=f"Look:\n\n{table}\n"))], size)
    seen.pick("a")
    box = seen.page.get_by_role("region", name="Table")
    assert box.inner_text() == table
    assert box.evaluate("e => e.scrollWidth > e.clientWidth && e.tabIndex == 0")
    line = "e => e.clientHeight < 5 * parseFloat(getComputedStyle(e).lineHeight)"
    assert box.evaluate(line), "a row takes more than one line"
    box.focus()
    seen.page.keyboard.press("ArrowRight")
    seen.page.wait_for_function("() => document.activeElement.scrollLeft > 0")
    seen.checked()


@pytest.mark.parametrize(
    "text",
    [
        "<img src=x onerror=alert(1)><script>alert(2)</script>\n[go](javascript:alert(3))",
        "*" * 39_999 + "a",
        "*a" * 20_000,
        "**a*b_c`" * 5_000,
        "[" * 20_000 + "](" * 10_000,
        "`" + " ``" * 13_000,
        "* " * 19_999 + "a",
    ],
    ids=["tags", "asterisks", "pairs", "unclosed", "brackets", "backticks", "bullets"],
)
def test_markup_is_never_more_than_text(visit: Open, text: str) -> None:
    seen = visit([skill("a", part("First"), replace(part("Odd"), text=text))])
    began = seen.page.evaluate("performance.now()")
    seen.part("Odd").locator("summary").click()
    took = seen.page.evaluate(
        "began => { document.body.offsetHeight; return performance.now() - began }", began
    )
    assert took < 3000
    assert seen.part("Odd").locator(".words").text_content() == text.rstrip()
    assert seen.page.locator("#detail :is(img, script)").count() == 0
    assert (seen.wrong, seen.asked[1:]) == ([], [])


# The search

SOUGHT = [
    skill(
        "tdd",
        replace(part("Red"), text="Write the test\nfirst, always. Then write the TEST first."),
        replace(part("Odd"), text="Use `.*` or <b>.\n"),
    ),
    skill(
        "own",
        replace(part("Rule", "yours"), text="I write the test first."),
        edited("Edited", "Only then.", "Now."),
        replace(part("Gone", "gone"), text="It said lichen."),
    ),
    skill("other", part("Write the test first"), source="c"),
]


@BOTH
def test_every_part_can_be_searched(visit: Open, size: ViewportSize) -> None:
    seen = visit(SOUGHT, size)
    seen.search("write the test first")
    assert sorted(seen.rows()) == ["other", "own", "tdd"]
    status = seen.page.locator("#found")
    assert status.inner_text() == "3 parts in 3 skills for “write the test first”"
    counts = seen.page.locator("#kinds small").all_inner_texts()
    assert counts == ["3", "0", "1", "0", "2"]
    seen.pick("tdd")
    assert (seen.parts(), seen.open()) == (["Red"], ["Red"])
    words = [w for w in seen.found() if w.isascii()]
    assert words[-2:] == ["Write the test first", "write the TEST first"]
    seen.checked()
    assert seen.wrong == []


@pytest.mark.parametrize(
    ("words", "skill_", "listed", "bit"),
    [
        pytest.param(".*", "tdd", ["Odd"], "Use `.*` or <b>.", id="a-pattern"),
        pytest.param("<b>", "tdd", ["Odd"], "Use `.*` or <b>.", id="a-tag"),
        pytest.param("lichen", "own", ["Gone"], "It said lichen.", id="no-match-in-yours"),
        pytest.param("only then", "own", ["Edited"], "As it came: Only then.", id="as-it-came"),
        pytest.param("tdd", "tdd", ["Red", "Odd"], None, id="a-skills-name"),
    ],
)
def test_a_search_reads_what_was_typed(
    visit: Open, words: str, skill_: str, listed: list[str], bit: str | None
) -> None:
    seen = visit(SOUGHT)
    seen.search(words)
    assert seen.rows() == [skill_] and seen.parts() == listed
    assert seen.page.locator(".bit").all_inner_texts() == ([bit] if bit else [])


def test_a_phone_shows_the_original_when_only_that_holds_the_words(visit: Open) -> None:
    seen = visit(SOUGHT, PHONE)
    seen.search("only then")
    seen.pick("own")
    assert seen.says("Edited")[-1] == "Only then."
    assert seen.button("As it came").get_attribute("aria-pressed") == "true"


def test_the_original_gives_way_when_only_the_persons_version_holds_the_words(
    visit: Open,
) -> None:
    seen = visit([skill("a", edited("Steps", "Only then.", "Only now."), part("Two"))])
    seen.button("As it came").click()
    assert seen.says("Steps")[-1] == "Only then."
    seen.search("now")
    assert seen.says("Steps")[-1] == "Only now."
    assert seen.button("Your version").get_attribute("aria-pressed") == "true"
    seen.button("Next match").click()
    assert seen.page.evaluate("[...CSS.highlights.get('here')].map(String)") == ["now"]
    seen.button("As it came").click()
    assert seen.says("Steps")[-1] == "Only then."
    seen.search("")
    assert seen.says("Steps")[-1] == "Only then."


def test_a_search_and_a_kind_work_together(visit: Open) -> None:
    seen = visit(SOUGHT)
    seen.search("test")
    assert seen.rows() == ["own", "other", "tdd"]
    seen.page.locator("#kinds button").nth(2).click()
    assert (seen.rows(), seen.parts()) == (["own"], ["Rule"])
    seen.search("lichen")
    assert seen.rows() == []
    seen.page.locator("#kinds button").nth(3).click()
    assert (seen.rows(), seen.parts()) == (["own"], ["Gone"])
    seen.button("Show all 3").click()
    assert len(seen.rows()) == 3 and len(seen.parts()) == 3
    assert seen.page.evaluate("document.activeElement.dataset.whose") == "gone"


def test_a_skill_found_by_its_name_counts_all_it_shows(visit: Open) -> None:
    seen = visit(SOUGHT)
    seen.search("tdd")
    assert seen.page.locator("#found").inner_text() == "2 parts in 1 skill for “tdd”"
    assert seen.page.locator("#kinds small").all_inner_texts() == ["2", "0", "0", "0", "2"]
    assert seen.row("tdd").locator("small").inner_text() == "2 parts"


def test_a_skill_that_says_its_own_name_is_still_found_whole(visit: Open) -> None:
    named = replace(part("frontmatter"), text="name: moss\n")
    seen = visit([skill("moss", named, part("Rules", "changed"), part("Mine", "yours"))])
    seen.search("moss")
    counts = seen.page.locator("#kinds small").all_inner_texts()
    assert counts == ["3", "1", "1", "0", "1"] and len(seen.parts()) == 3
    for n, count in enumerate(counts):
        seen.page.locator("#kinds button").nth(n).click()
        assert str(len(seen.parts())) == count


def test_a_search_says_when_it_had_only_the_start_of_a_part(visit: Open) -> None:
    seen = visit([skill("a", replace(part("Long", "gone"), text=LONG + "Moss."))])
    seen.search("moss")
    said = "Nothing holds “moss”. Only the start of very long parts is searched."
    assert seen.page.locator("#none p").inner_text() == said


def test_nothing_found_says_so_and_can_be_cleared(visit: Open) -> None:
    seen = visit(SOUGHT)
    seen.search("n[o")
    assert seen.page.locator("#none p").inner_text() == "Nothing holds “n[o”."
    assert seen.picked() is None
    seen.page.locator("#kinds button").nth(2).click()
    said = "Nothing under “You wrote” holds “n[o”."
    assert seen.page.locator("#none p").inner_text() == said
    seen.checked()
    seen.button("Clear the search and filter").click()
    field = seen.page.get_by_label("Search names and every part")
    assert field.input_value() == "" and field.evaluate("e => e === document.activeElement")
    assert len(seen.rows()) == 3 and seen.picked() == "own"
    seen.search("   ")
    assert len(seen.rows()) == 3 and seen.page.locator("#found").inner_text() == ""


def test_from_one_match_to_the_next(visit: Open) -> None:
    filler = "A line of it.\n\n" * 60
    parts = [
        replace(part("One"), text=f"moss {filler} moss"),
        part("Two"),
        replace(part("Three"), text="Moss."),
    ]
    seen = visit([skill("a", *parts)])
    seen.search("moss")
    here = "[...CSS.highlights.get('here')][0]"
    for word, name in [("moss", "One"), ("moss", "One"), ("Moss", "Three"), ("moss", "One")]:
        seen.button("Next match").click()
        assert seen.page.evaluate(f"String({here})") == word
        top = seen.page.evaluate(f"{here}.getBoundingClientRect().top")
        assert 0 < top < LAPTOP["height"]
        assert seen.part(name).evaluate("e => e.contains(document.activeElement)")
    seen.button("Previous").click()
    assert seen.page.evaluate(f"String({here})") == "Moss"


def test_a_match_that_starts_a_part_or_is_only_its_old_name(visit: Open) -> None:
    renamed = edited("Now", "Same.", "Same.", "Once called this")
    seen = visit([skill("a", replace(part("One"), text="when moss grows"), renamed)])
    here = (
        "[...CSS.highlights.get('here') ?? []].map(r => r.startContainer.parentElement.className)"
    )
    seen.search("when")
    for _ in range(2):
        seen.button("Next match").click()
        assert seen.page.evaluate(here) == ["words prose"]
    seen.search("once called")
    seen.button("Next match").click()
    assert seen.page.evaluate("document.activeElement.innerText").startswith("Now")


# With no mouse, and with no sight


def test_the_keys(visit: Open) -> None:
    seen = visit(SKILLS)
    keys = seen.page.keyboard
    keys.press("j")
    assert seen.picked() == "light" and seen.row("light").evaluate(
        "e => e === document.activeElement"
    )
    keys.press("ArrowDown")
    assert seen.picked() == "own"
    keys.press("ArrowUp")
    keys.press("k")
    keys.press("k")
    assert seen.picked() == "diagnose"
    keys.press("n")
    assert "Old" in seen.open()
    keys.press("p")
    assert seen.page.evaluate("document.activeElement.innerText").startswith("Reproduce it")
    keys.press("o")
    assert len(seen.open()) == 10
    keys.press("/")
    keys.type("j/no")
    field = seen.page.get_by_label("Search names and every part")
    assert field.input_value() == "j/no" and seen.rows() == []
    keys.press("Escape")
    assert field.input_value() == "" and seen.rows() == IN_ORDER
    keys.press("Enter")
    assert seen.page.evaluate("document.activeElement.className") == "row"
    keys.press("Enter")
    assert seen.page.evaluate("document.activeElement.id") == "detail"
    keys.press("Tab")
    assert seen.page.evaluate("document.activeElement.closest('.split') !== null")
    keys.press("Control+j")
    assert seen.picked() == "diagnose" and seen.wrong == []


def test_the_search_is_one_key_away_from_a_skill_that_fills_the_window(visit: Open) -> None:
    seen = visit(SKILLS, PHONE)
    seen.pick("own")
    seen.page.keyboard.press("j")
    assert seen.picked() == "plain" and seen.page.url.endswith("#skill-plain")
    assert seen.page.evaluate("document.activeElement.id") == "back"
    seen.page.keyboard.press("/")
    seen.page.wait_for_function("() => document.activeElement.id == 'q'")
    seen.page.keyboard.type("rules")
    assert seen.rows() == ["light", "own"]


def test_a_row_can_open_in_a_tab_of_its_own(visit: Open) -> None:
    seen = visit(SKILLS)
    with seen.page.context.expect_page() as other:
        seen.row("own").click(modifiers=["ControlOrMeta"])
    other.value.locator("#detail h2").wait_for()
    assert other.value.locator("#detail h2").inner_text() == "own"
    assert seen.picked() == "diagnose"


def test_what_has_focus_is_seen_under_the_bars(visit: Open) -> None:
    seen = visit([skill("huge", *HUGE)], PHONE)
    seen.pick("huge")
    for _ in range(30):
        seen.page.keyboard.press("Tab")
    for _ in range(12):
        seen.page.keyboard.press("Shift+Tab")
        assert seen.page.evaluate(
            """() => {
                const node = document.activeElement, box = node.getBoundingClientRect();
                const [x, y] = [box.x + box.width / 2, box.y + box.height / 2];
                return node.contains(document.elementFromPoint(x, y));
            }"""
        )


# Strangers' names, and no network


def test_a_strangers_names_are_shown_and_never_run(visit: Open) -> None:
    names = [
        "</script><script>alert(1)</script>",
        '<img src=x onerror="alert(2)">',
        "\"' onclick=alert(3) x='",
        "&lt;b&gt;",
        "Bell \x07 and \udcff",
    ]
    title, source = '"><script>alert(4)</script>', "<svg onload=alert(5)>"
    odd = Skill(title, source, names[1], [part(name) for name in names])
    seen = visit([odd, skill("other", part("One"))])
    seen.pick(title)
    assert seen.parts() == [re.sub("[\x07\udcff]", "\ufffd", name) for name in names]
    assert seen.page.locator("#detail h2 + p").inner_text() == f"{source}. {names[1]}"
    seen.button("Open all").click()
    seen.search("alert")
    seen.page.get_by_label("Group the skills by").select_option("source")
    assert seen.page.locator("img, script").count() == 2
    assert seen.wrong == []


def test_the_page_forbids_any_script_but_its_own(visit: Open) -> None:
    seen = visit(SKILLS)
    ran = seen.page.evaluate(
        """async () => {
            const script = document.createElement("script");
            script.textContent = "window.ran = true";
            document.body.append(script);
            document.body.insertAdjacentHTML("beforeend", "<img src=x onerror='window.ran = 1'>");
            await new Promise(r => setTimeout(r, 200));
            return window.ran ?? null;
        }"""
    )
    assert ran is None
    assert any("Content Security Policy" in line for line in seen.wrong)


def test_it_asks_for_nothing(visit: Open) -> None:
    seen = visit(SKILLS)
    seen.pick("own")
    seen.search("says")
    assert len(seen.asked) == 1 and seen.asked[0].endswith("/skills.html")
    assert seen.wrong == []


def test_the_top_says_how_old_the_page_is(visit: Open, tmp_path: Path) -> None:
    seen = visit(SKILLS, timezone_id="UTC")
    day = datetime(2026, 11, 3, 12)
    os.utime(tmp_path / "skills.html", (day.timestamp(), day.timestamp()))
    seen.page.reload()
    said = "Saved Nov 3, 2026. Run compostskills view again after a change."
    assert seen.page.locator("#top .small").first.inner_text() == said


def test_without_its_script_it_says_what_it_needs(visit: Open) -> None:
    seen = visit(SKILLS, java_script_enabled=False)
    assert seen.page.locator("h1").inner_text() == "Your skills"
    assert seen.page.get_by_text("4 skills: 2 you changed, 1 you wrote, 1 as it came.").is_visible()
    assert seen.page.get_by_text("This page needs JavaScript to show them.").is_visible()
