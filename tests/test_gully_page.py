"""The gully's page in a real browser: what a tap, the arrow keys and a screen reader get.

Run with `uv run pytest -m browser --no-cov`. It uses the Chrome on this computer, or the one that
`COMPOSTSKILLS_TEST_CHROME` names.
"""

import os
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Browser, Page, sync_playwright

from compostskills import gully
from compostskills.commands.fern import say
from compostskills.fern import Part, Whose
from compostskills.gully import Planted

pytestmark = pytest.mark.browser

PHONE = {"width": 390, "height": 844}
LAPTOP = {"width": 1280, "height": 800}


def part(key: str, whose: Whose = "upstream", words: int = 120, place: int | None = None) -> Part:
    return Part(key, whose, words * 6, key, place, words)


def planted(number: int, name: str, parts: list[Part], skill: str = "x") -> Planted:
    return Planted(number, name, skill, say(parts, skill), parts)


DIAGNOSE = [
    part("frontmatter"),
    part("intro"),
    part("Steps"),
    part("Steps > Reproduce it", "changed"),
    part("Steps > Old", "gone"),
    part("Mine", "yours"),
    part("After"),
    part("file:references/a.md"),
    part("file:references/b.md", "yours"),
]
SIZES = [3, 9, 5, 14, 7, 26, 4, 6, 11, 2]


def garden(count: int) -> list[Planted]:
    """`diagnose` first, then skills of the sizes real ones have."""
    ferns = [planted(0, "diagnose", DIAGNOSE, "diagnosing-bugs")]
    for i in range(1, count):
        parts = [part(f"Part {n}", words=40 * (n % 5)) for n in range(SIZES[i % 10])]
        parts += [part(f"file:{'ab'[n % 2]}/{n}.md") for n in range(i % 4 * 3)]
        ferns.append(planted(i, f"skill-{i}", parts))
    return ferns


@dataclass
class Visit:
    page: Page
    asked: list[str] = field(default_factory=list)  # every address the page asked for
    wrong: list[str] = field(default_factory=list)  # everything the browser complained of

    def slip(self) -> list[str]:
        """What the slip says: a leaflet's name, whose it is (if anybody's), and where."""
        said = self.page.locator("#told").inner_text()
        return [line.strip() for line in said.splitlines() if line.strip()]

    def fern(self, name: str) -> str:
        return f'.fern[data-name="{name}"]'

    def leaflet(self, name: str, title: str) -> str:
        return f'{self.fern(name)} .leaflet:has(> title:text-is("{title}"))'

    def chosen(self) -> str | None:
        found = self.page.locator(".fern.is")
        return found.get_attribute("data-name") if found.count() else None

    def middle_of(self, leaflet: str) -> tuple[float, float]:
        """A spot on the leaflet itself, on its midrib."""
        x, y = self.page.locator(leaflet).evaluate(
            """leaflet => {
                const rib = [...leaflet.querySelectorAll(":scope > path")].pop();
                const p = rib.getPointAtLength(rib.getTotalLength() / 2);
                const at = p.matrixTransform(rib.getScreenCTM());
                return [at.x, at.y];
            }"""
        )
        return x, y

    def click(self, leaflet: str) -> None:
        self.page.mouse.click(*self.middle_of(leaflet))


START = ["Pick a leaflet", "Each is a section of a skill. Olive came with it, violet is yours."]
Open = Callable[..., Visit]


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    path = os.environ.get("COMPOSTSKILLS_TEST_CHROME")
    with sync_playwright() as p:
        if path:
            running = p.chromium.launch(executable_path=path, args=["--no-sandbox"])
        else:
            running = p.chromium.launch(channel="chrome")
        yield running
        running.close()


@pytest.fixture
def visit(browser: Browser, tmp_path: Path) -> Iterator[Open]:
    """Opens the gully of some ferns, with no network, in a window of its own."""
    windows = []

    def opened(ferns: list[Planted], size: dict = LAPTOP, **how: object) -> Visit:
        file = tmp_path / "gully.html"
        file.write_text(gully.page(ferns, []), encoding="utf-8")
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

        page.goto(file.as_uri())
        return seen

    yield opened
    for window in windows:
        window.close()


# Any collection, on any screen


@pytest.mark.parametrize("width", [320, 390, 1280, 1920])
@pytest.mark.parametrize("count", [1, 3, 29, 120])
def test_every_collection_makes_a_gully(visit: Open, count: int, width: int) -> None:
    seen = visit(garden(count), {"width": width, "height": 800}, reduced_motion="reduce")
    page = seen.page
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    frame = page.locator("#view").bounding_box()
    assert frame is not None and frame["width"] == width
    cut = page.evaluate(
        """() => {
            const view = document.getElementById("view"), from = view.getBoundingClientRect();
            const left = from.left - view.scrollLeft, right = left + view.scrollWidth;
            return [...document.querySelectorAll(".leaflet")].filter(one => {
                const box = one.getBoundingClientRect();
                return box.left < left || box.right > right || box.top < from.top
                    || box.bottom > from.bottom;
            }).length;
        }"""
    )
    assert cut == 0
    names = page.locator("#find button")
    for i in range(0, count, max(1, count // 6)):
        names.nth(i).click()
        name = seen.chosen()
        assert name
        box = page.locator(f"{seen.fern(name)} .room").bounding_box()
        assert box
        if box["width"] <= width:
            assert box["x"] >= -1 and box["x"] + box["width"] <= width + 1
        else:
            assert abs(box["x"] + box["width"] / 2 - width / 2) <= 1
    assert seen.wrong == []


# A click


def test_a_click_says_which_section_it_is(visit: Open) -> None:
    seen = visit(garden(5))
    assert seen.slip() == START
    title = "Steps > Reproduce it: came with diagnosing-bugs, changed by you"
    leaflet = seen.leaflet("diagnose", title)
    seen.click(leaflet)
    assert seen.slip() == [
        "Reproduce it",
        "Came with diagnosing-bugs, changed by you",
        "In diagnose, under Steps. 4 of 6 sections, about 120 words.",
    ]
    outline = seen.page.locator(f"{leaflet} > path").first
    assert outline.evaluate("e => getComputedStyle(e).stroke") == "rgb(29, 38, 29)"
    assert seen.chosen() == "diagnose"
    last = seen.page.locator(".fern").last
    assert last.get_attribute("data-name") == "diagnose"  # drawn last, so in front
    faded = seen.page.locator(".fern:not(.is)").first
    seen.page.wait_for_function(
        "e => getComputedStyle(e).opacity < 0.3", arg=faded.element_handle()
    )


def test_the_chosen_fern_goes_back_where_it_was(visit: Open) -> None:
    seen = visit(garden(12))
    order = "() => [...document.querySelectorAll('.fern')].map(f => f.dataset.name)"
    before = seen.page.evaluate(order)
    for name in ("skill-3", "diagnose", "skill-9"):
        seen.page.locator("#find button", has_text=re.compile(f"^{name}")).click()
    seen.page.keyboard.press("Escape")
    assert seen.page.evaluate(order) == before


def test_a_finger_near_a_leaflet_is_enough(visit: Open) -> None:
    lone = [planted(0, "lone", [part("One"), part("Two"), part("Three")])]
    seen = visit(lone, PHONE, has_touch=True, is_mobile=True)
    x, y, right = seen.page.locator(".leaflet").first.evaluate(
        """leaflet => {
            const face = leaflet.querySelector("path"), all = face.getTotalLength();
            const points = Array.from({length: 400}, (_, i) => face.getPointAtLength(all * i / 400)
                .matrixTransform(face.getScreenCTM()));
            const low = points.reduce((a, b) => b.y > a.y ? b : a);
            return [low.x, low.y, 0];
        }"""
    )
    seen.page.touchscreen.tap(x, y + 22)
    assert seen.slip()[0] == "One"
    seen.page.touchscreen.tap(x, y + 27)
    assert seen.slip()[0] != "One"


def test_where_two_overlap_the_one_in_front_is_chosen(visit: Open) -> None:
    seen = visit(garden(29))
    spots = seen.page.evaluate(
        """() => {
            const view = document.getElementById("view").getBoundingClientRect(), found = [];
            for (let x = view.left + 4; x < view.right; x += 9)
                for (let y = view.top + 4; y < view.bottom; y += 9) {
                    const under = document.elementsFromPoint(x, y)
                        .map(e => e.closest(".leaflet")).filter(Boolean);
                    if (under.length > 1 && under[0].closest(".fern") != under[1].closest(".fern"))
                        found.push([x, y, under[0].closest(".fern").dataset.name,
                            under[0].dataset.what]);
                }
            return found.filter((_, i) => i % 4 == 0).slice(0, 8);
        }"""
    )
    assert len(spots) > 3
    for x, y, fern, what in spots:
        seen.page.mouse.click(x, y)
        assert (seen.chosen(), seen.slip()[0]) == (fern, what)
        seen.page.keyboard.press("Escape")


@pytest.mark.parametrize("how", ["ground", "escape"])
def test_letting_go(visit: Open, how: str) -> None:
    seen = visit(garden(3))
    seen.click(seen.leaflet("diagnose", "Mine: yours"))
    assert seen.slip()[:2] == ["Mine", "Yours"]
    if how == "ground":
        box = seen.page.locator("#view").bounding_box()
        assert box
        seen.page.mouse.click(box["x"] + 8, box["y"] + 8)
    else:
        seen.page.keyboard.press("Escape")
    assert seen.slip() == START
    assert seen.chosen() is None
    assert seen.page.locator(".chosen, .lit, .leaflet.is, [aria-pressed=true]").count() == 0


def test_finding_a_skill_brings_it_to_the_front(visit: Open) -> None:
    ferns = garden(29)
    seen = visit(ferns, PHONE)
    listed = seen.page.locator("#find button").all_inner_texts()
    plain = [text.partition(",")[0].strip() for text in listed]
    assert plain == sorted((f.name for f in ferns), key=str.casefold)
    seen.page.locator("#find button", has_text="skill-17").click()
    assert seen.slip() == ["skill-17", ferns[17].said]
    assert seen.chosen() == "skill-17"
    marked = seen.page.locator("#find button:has(i)").all_inner_texts()
    assert [m.replace("\n", "") for m in marked] == ["diagnose, has words of yours"]


def test_the_two_buttons_walk_a_fern(visit: Open) -> None:
    seen = visit(garden(3))
    up = seen.page.get_by_role("button", name="Next leaflet up")
    down = seen.page.get_by_role("button", name="Next leaflet down")
    assert up.is_disabled() and down.is_disabled()
    seen.page.locator("#find button", has_text="diagnose").click()
    walked = []
    for _ in DIAGNOSE:
        up.click()
        walked.append(seen.slip()[0])
    assert walked == [
        *("Name and description", "Opening words", "Steps", "Reproduce it", "Old", "Mine"),
        *("After", "a.md", "b.md"),
    ]
    up.click()
    assert seen.slip()[0] == "Name and description"
    down.click()
    assert seen.slip()[0] == "b.md"


def test_letting_go_from_a_button_keeps_the_keyboards_place(visit: Open) -> None:
    seen = visit(garden(3))
    seen.page.locator("#find button", has_text="diagnose").click()
    seen.page.get_by_role("button", name="Next leaflet up").press("Enter")
    seen.page.keyboard.press("Escape")
    assert seen.slip() == START and focused(seen) == "diagnose"


@pytest.mark.parametrize("count", [1, 3])
def test_a_few_ferns_are_in_the_middle_of_a_phone(visit: Open, count: int) -> None:
    seen = visit(garden(count), PHONE)
    boxes = seen.page.locator(".fern").evaluate_all(
        "all => all.map(f => f.getBoundingClientRect()).map(b => [b.left, b.right])"
    )
    middle = (min(b[0] for b in boxes) + max(b[1] for b in boxes)) / 2
    assert abs(middle - PHONE["width"] / 2) <= 2


@pytest.mark.parametrize("size", [(320, 568), (390, 664), (390, 844), (430, 932)])
def test_a_phone_shows_the_whole_gully_above_the_slip(visit: Open, size: tuple[int, int]) -> None:
    seen = visit(garden(29), {"width": size[0], "height": size[1]})
    slip = seen.page.locator("#slip").bounding_box()
    gully = seen.page.locator("#view svg").bounding_box()
    assert slip and gully
    assert gully["y"] + gully["height"] <= slip["y"] + 1
    assert slip["y"] + slip["height"] <= size[1] + 1


def test_a_very_long_name_leaves_the_gully_in_sight(visit: Open) -> None:
    seen = visit([planted(0, "long", [part("word " * 300)])], PHONE)
    seen.page.locator("#find button").click()
    seen.page.get_by_role("button", name="Next leaflet up").click()
    slip = seen.page.locator("#slip").bounding_box()
    assert slip and slip["height"] < PHONE["height"] * 0.6


def test_a_skill_with_nothing_in_it_can_be_chosen(visit: Open) -> None:
    seen = visit([planted(0, "bare", [])])
    seen.page.locator("#find button").click()
    assert seen.slip() == ["bare", "It has no text."]
    seen.page.get_by_role("button", name="Next leaflet up").click()
    assert seen.slip() == ["bare", "It has no text."]
    assert seen.wrong == []


# With no mouse, and with no sight


def focused(seen: Visit) -> str | None:
    return seen.page.evaluate("document.activeElement.dataset.name ?? null")


def test_the_arrow_keys_walk_the_gully(visit: Open) -> None:
    ferns = garden(12)
    seen = visit(ferns, reduced_motion="reduce")
    press = seen.page.keyboard.press
    press("Tab")
    first = focused(seen)
    assert first and seen.slip() == START
    ring = f"{seen.fern(first)} .room"
    assert seen.page.locator(ring).evaluate("e => getComputedStyle(e).stroke") == "rgb(91, 63, 135)"
    across = seen.page.evaluate(
        """() => [...document.querySelectorAll(".fern")]
            .map(f => [f.transform.baseVal[0].matrix.e, f.dataset.name])
            .sort((a, b) => a[0] - b[0]).map(f => f[1])"""
    )
    at = across.index(first)
    for name in across[at + 1 :]:
        press("ArrowRight")
        assert (focused(seen), seen.chosen(), seen.slip()[0]) == (name, name, name)
        box = seen.page.locator(f"{seen.fern(name)} .room").bounding_box()
        assert box and box["x"] >= -1 and box["x"] + box["width"] <= LAPTOP["width"] + 1
    press("ArrowRight")  # the last one: there is nowhere farther
    assert focused(seen) == across[-1]
    for name in reversed(across[:-1]):
        press("ArrowLeft")
        assert focused(seen) == name
    press("Tab")  # the gully is one stop
    assert focused(seen) is None
    press("Shift+Tab")
    assert focused(seen) == across[0]


def test_up_and_down_go_along_the_leaflets(visit: Open) -> None:
    seen = visit([planted(0, "diagnose", DIAGNOSE, "diagnosing-bugs")])
    press = seen.page.keyboard.press
    press("Tab")
    press("ArrowUp")
    assert seen.slip()[0] == "Name and description"
    press("ArrowUp")
    press("ArrowDown")
    press("ArrowDown")
    assert seen.slip()[0] == "b.md"
    assert focused(seen) == "diagnose"
    press("Enter")
    assert seen.slip()[0] == "diagnose"
    press("Control+ArrowUp")  # the browser's own
    press("a")
    assert seen.slip()[0] == "diagnose"
    press("Escape")
    assert seen.slip() == START and focused(seen) == "diagnose"


def test_each_step_is_announced_once(visit: Open) -> None:
    """The slip is read out when it changes, but for a fern the keyboard moves to: moving there
    already says its name."""
    seen = visit(garden(5))
    live = "document.getElementById('told').ariaLive"
    assert seen.page.evaluate(live) == "polite"
    seen.page.evaluate(
        """() => {
            const told = document.getElementById("told"), h2 = document.getElementById("what");
            window.heard = [];
            new MutationObserver(() => told.ariaLive == "polite" && heard.push(h2.textContent))
                .observe(h2, {childList: true});
        }"""
    )
    seen.page.keyboard.press("Tab")
    first = focused(seen)
    seen.page.keyboard.press("ArrowUp")
    seen.page.wait_for_function(f"{live} == 'polite'")
    seen.page.keyboard.press("ArrowUp")
    said = seen.page.locator(f"{seen.fern(first or '')} .leaflet").evaluate_all(
        "all => all.map(one => one.dataset.what)"
    )
    heard = seen.page.evaluate("heard")
    assert len(heard) == 2 and heard[0] != heard[1] and set(heard) <= set(said)


def test_a_screen_reader_pressing_a_fern_gets_the_fern(visit: Open) -> None:
    ferns = garden(5)
    seen = visit(ferns)
    seen.page.locator(seen.fern("skill-2")).evaluate(
        "e => e.dispatchEvent(new MouseEvent('click', {bubbles: true, detail: 0}))"
    )
    assert seen.slip() == ["skill-2", ferns[2].said]


def test_an_accessibility_checker_finds_nothing(visit: Open) -> None:
    ferns = garden(12)
    seen = visit(ferns)
    for name in (None, "skill-5"):
        if name:
            seen.page.locator("#find button", has_text=name).click()
            seen.page.get_by_role("button", name="Next leaflet up").click()
            seen.page.wait_for_timeout(300)
        found = Axe().run(seen.page)
        assert found.violations_count == 0, found.generate_report()
    for f in ferns:
        assert seen.page.get_by_role("button", name=f"{f.name}. {f.said}", exact=True).count() == 1


def test_less_motion_means_none(visit: Open) -> None:
    seen = visit(garden(29), PHONE, reduced_motion="reduce")
    seen.page.locator("#find button", has_text="skill-17").click()
    moving = "() => document.getAnimations().length"
    assert seen.page.evaluate(moving) == 0
    where = "() => document.getElementById('view').scrollLeft"
    there = seen.page.evaluate(where)
    seen.page.wait_for_timeout(200)
    assert seen.page.evaluate(where) == there
    opacity = seen.page.locator(".fern:not(.is)").first.evaluate("e => getComputedStyle(e).opacity")
    assert float(opacity) < 0.3


# Strangers' names, and no network


def test_a_strangers_names_are_shown_and_never_run(visit: Open) -> None:
    names = [
        "</script><script>alert(1)</script>",
        '<img src=x onerror="alert(2)">',
        "\"' onclick=alert(3) x='",
        "&lt;b&gt;",
        "Bell \x07 and \udcff",
    ]
    parts = [part(name) for name in names]
    seen = visit([planted(0, '"><script>alert(4)</script>', parts, "<svg onload=alert(5)>")])
    page = seen.page
    page.locator("#find button").click()
    for name in names:
        page.get_by_role("button", name="Next leaflet up").click()
        assert page.locator("#what").text_content() == re.sub("[\x07\udcff]", "\ufffd", name)
        assert page.locator("#whose span").text_content() == "Came with <svg onload=alert(5)>"
    assert page.locator("img, script").count() == 1
    assert seen.wrong == []


def test_the_page_forbids_any_script_but_its_own(visit: Open) -> None:
    seen = visit(garden(1))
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
    seen = visit(garden(12))
    seen.page.locator("#find button").first.click()
    seen.page.keyboard.press("ArrowUp")
    seen.page.wait_for_function("document.fonts.status == 'loaded'")
    asked = [url for url in seen.asked if not url.startswith("data:")]
    assert len(asked) == 1 and asked[0].endswith("/gully.html")
    assert seen.page.evaluate("document.fonts.check('16px \"Bricolage Grotesque\"')")
    assert seen.page.evaluate("[...document.fonts].map(f => f.status)") == ["loaded"]
    assert seen.wrong == []


def test_without_its_script_it_is_still_a_picture(visit: Open) -> None:
    ferns = garden(12)
    seen = visit(ferns, java_script_enabled=False)
    page = seen.page
    assert page.locator(".fern").count() == 12
    assert page.locator(".fern").first.is_visible()
    title = page.locator(f"{seen.fern('diagnose')} [data-frond='SKILL.md'] title").first
    assert title.text_content() == "frontmatter: came with diagnosing-bugs"
    assert page.get_by_role("button").count() == 0
    assert "Rest the pointer on one" in page.locator("#told").inner_text()
