"""The garden's page in a real browser: what a tap, the arrow keys and a screen reader get.

Run with `uv run pytest -m browser --no-cov`. It uses the Chrome on this computer, or the one that
`COMPOSTSKILLS_TEST_CHROME` names.
"""

import os
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import get_args

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Browser, Page, sync_playwright

from compostskills import garden
from compostskills.garden import Bed, Planted
from compostskills.garden.vegetables import VEGETABLES
from compostskills.whose import Part, Whose

pytestmark = pytest.mark.browser

PHONE = {"width": 390, "height": 844}
LAPTOP = {"width": 1280, "height": 720}
SCREENS = [(320, 568), (390, 844), (768, 1024), (1280, 720), (1920, 1080)]
KEY = ["Leaf came with it", "Flower you edited", "Fruit you wrote", "Cut stem left out"]


def part(key: str, whose: Whose = "upstream", words: int = 120) -> Part:
    return Part(key, whose, None if whose == "yours" else key, words)


def planted(name: str, parts: list[Part], skill: str = "x") -> Planted:
    return Planted(name, skill, garden.sentence(parts, skill), parts)


DIAGNOSE = [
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
]
SIZES = [3, 9, 5, 14, 7, 26, 4, 6, 11, 2]


def grown(*counts: int, first: bool = True) -> list[Bed]:
    """Beds of so many plants, of the sizes real skills have, with `diagnose` first of all."""
    beds, n = [], 0
    for i, count in enumerate(counts):
        plants = []
        for _ in range(count):
            if n == 0 and first:
                plants.append(planted("diagnose", DIAGNOSE, "diagnosing-bugs"))
            else:
                parts = [part(f"Part {k}", words=40 * (k % 5)) for k in range(SIZES[n % 10])]
                parts += [part(f"file:{'ab'[k % 2]}/{k}.md") for k in range(n % 4 * 3)]
                plants.append(planted(f"skill-{n}", parts))
            n += 1
        license_ = "MIT license, © 2026 Someone"
        beds.append(Bed(f"owner-{i}/skills", license_, VEGETABLES[i % 4], plants))
    return beds


@dataclass
class Visit:
    page: Page
    asked: list[str] = field(default_factory=list)  # every address the page asked for
    wrong: list[str] = field(default_factory=list)  # everything the browser complained of

    def slip(self) -> list[str]:
        """What stands at the bottom: the key's four marks, or what was chosen."""
        if self.page.locator("#key").is_visible():
            return self.page.locator("#key .kind > span").all_text_contents()
        said = self.page.locator("#told").inner_text()
        return [line.strip() for line in said.splitlines() if line.strip()]

    def plant(self, name: str) -> str:
        return f'.plant[data-name="{name}"]'

    def part(self, name: str, title: str) -> str:
        return f'{self.plant(name)} .part:has(> title:text-is("{title}"))'

    def chosen(self) -> str | None:
        found = self.page.locator(".plant.is")
        return found.get_attribute("data-name") if found.count() else None

    def on(self, part: str, shape: str = "") -> tuple[float, float]:
        """A spot on something drawn for a part that nothing else covers."""
        spot = self.page.locator(part).evaluate(
            """(part, shape) => {
                for (const path of part.querySelectorAll(`${shape} path, ${shape} circle`)) {
                    const all = path.getTotalLength();
                    for (let i = 0; i <= 20; i++) {
                        const p = path.getPointAtLength(all * i / 20)
                            .matrixTransform(path.getScreenCTM());
                        if (part.contains(document.elementFromPoint(p.x, p.y))) return [p.x, p.y];
                    }
                }
                return null;
            }""",
            shape,
        )
        assert spot, "all of it is covered"
        return spot[0], spot[1]

    def click(self, part: str, shape: str = "") -> None:
        self.page.locator(part).scroll_into_view_if_needed()
        self.page.mouse.click(*self.on(part, shape))

    def find(self, name: str) -> None:
        if not self.page.locator("#find").evaluate("e => e.open"):
            self.page.locator("#find summary").click()
        self.page.locator("#find a", has_text=re.compile(f"^{re.escape(name)}(,|$)")).click()

    def faded(self, what: str) -> bool:
        """Whether something ends up faded, once it stops changing."""
        node = self.page.locator(what).first
        node.evaluate("e => Promise.all(e.getAnimations({subtree: true}).map(a => a.finished))")
        shown = node.evaluate(
            """e => { let all = 1; for (; e.id != "beds"; e = e.parentElement)
                all *= +getComputedStyle(e).opacity; return all; }"""
        )
        return shown < 0.5


Open = Callable[..., Visit]


@pytest.fixture(scope="module")
def chrome() -> Iterator[Callable[..., Browser]]:
    """Starts Chrome, with settings of its own if any are given."""
    path = os.environ.get("COMPOSTSKILLS_TEST_CHROME")
    with sync_playwright() as p:

        def start(*settings: str) -> Browser:
            if path:
                args = ["--no-sandbox", *settings]
                return p.chromium.launch(executable_path=path, args=args)
            return p.chromium.launch(channel="chrome", args=list(settings))

        yield start


@pytest.fixture(scope="module")
def browser(chrome: Callable[..., Browser]) -> Iterator[Browser]:
    running = chrome()
    yield running
    running.close()


@pytest.fixture
def visit(browser: Browser, tmp_path: Path) -> Iterator[Open]:
    """Opens the garden of some beds, with no network, in a window of its own."""
    windows = []

    def opened(beds: list[Bed], size: dict = LAPTOP, **how: object) -> Visit:
        file = tmp_path / "garden.html"
        file.write_text(garden.page(beds, []), encoding="utf-8")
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
        page.wait_for_function("() => document.fonts.status == 'loaded'")
        return seen

    yield opened
    for window in windows:
        window.close()


# Any collection, on any screen

HUGE = [part(f"Section {i}", words=i * 7) for i in range(100)] + [
    part(f"file:folder-{i}/{n}.md") for i in range(12) for n in range(1 + i % 3)
]
COLLECTIONS = {
    "one": grown(1),
    "twenty-nine": grown(3, 2, 1, 23),
    "a-hundred-and-twenty": grown(40, 1, 9, 20, 6, 7, 2, 25, 10),
    "a-huge-skill": [Bed("a/b", "None", v, [planted("huge", HUGE)]) for v in VEGETABLES],
    "a-long-name": [
        Bed(
            "o" * 39 + "/" + "r" * 100,
            "MIT license, © " + "Somebody " * 20,
            "pepper",
            [
                planted("n" * 64, DIAGNOSE),
                planted("short", DIAGNOSE),
                planted("a-b-" * 16, DIAGNOSE),
            ],
        )
    ],
}

MEASURE = """() => {
    const wrong = [], scales = new Set(), say = (...what) => wrong.push(what);
    const wide = document.documentElement.clientWidth;
    const shows = r => r.left >= -0.5 && r.right <= wide + 0.5;
    const high = (plant, side) => parseFloat(getComputedStyle(plant, side).height);
    for (const plant of document.querySelectorAll(".plant")) {
        const name = plant.dataset.name, svg = plant.querySelector("svg");
        const tag = plant.querySelector(".tag"), at = tag.getBoundingClientRect();
        const box = svg.getBoundingClientRect(), foot = plant.getBoundingClientRect().bottom;
        const board = foot - high(plant, "::after"), ground = board - high(plant, "::before");
        scales.add((box.width / svg.viewBox.baseVal.width).toFixed(3));
        if (at.top < board || at.bottom > foot - 2) say(name, "tag off its board");
        if (!shows(at) || tag.scrollWidth > at.width + 1) say(name, "tag cut off");
        for (const one of svg.querySelectorAll("path, circle, ellipse")) {
            const r = one.getBoundingClientRect();
            if (!shows(r)) say(name, "cut off");
            if (r.bottom > at.top + 0.5) say(name, "covers its name");
        }
        for (const stem of svg.querySelectorAll(".bare")) {
            const y = stem.getBoundingClientRect().bottom;
            if (y < ground || y > board) say(name, "not in the soil", y - ground);
        }
        const sign = plant.closest(".bed").querySelector(".sign").getBoundingClientRect();
        if (box.top < sign.bottom) say(name, "covers the sign");
    }
    for (const text of document.querySelectorAll("h1, h2, p, #find a")) {
        if (!text.offsetParent) continue;
        const cut = text.scrollWidth > text.clientWidth + 1;
        if (cut || !shows(text.getBoundingClientRect())) say(text.textContent, "cut off");
    }
    return [wrong, [...scales], document.documentElement.scrollWidth <= innerWidth];
}"""


SCREEN = pytest.mark.parametrize("screen", SCREENS, ids=lambda s: f"{s[0]}x{s[1]}")


@SCREEN
@pytest.mark.parametrize("collection", COLLECTIONS)
def test_every_collection_makes_a_garden(
    visit: Open, collection: str, screen: tuple[int, int]
) -> None:
    width, height = screen
    beds = COLLECTIONS[collection]
    seen = visit(beds, {"width": width, "height": height}, reduced_motion="reduce")
    page = seen.page
    wrong, scales, still = page.evaluate(MEASURE)
    assert (wrong, len(scales), still) == ([], 1, True)
    names = [p.name for bed in beds for p in bed.plants]
    for i in sorted({*range(0, len(names), max(1, len(names) // 5)), len(names) - 1}):
        page.locator("#find").evaluate("e => e.open = true")
        page.locator(f"#find a[href='#plant-{i}']").click()
        assert page.locator(".plant.is").get_attribute("id") == f"plant-{i}"
        box = page.locator(f"#plant-{i}").bounding_box()
        slip = page.locator("#slip").bounding_box()
        assert box and slip
        assert slip["y"] + slip["height"] <= height + 1
        assert box["y"] + box["height"] <= slip["y"] + 1  # its name is above the slip
        fits = box["height"] <= slip["y"] - 10
        assert box["y"] >= 0 if fits else box["y"] + box["height"] >= slip["y"] - 20
    assert seen.wrong == []


@pytest.mark.parametrize("size", [24, 32])
def test_larger_text_still_fits_its_boards(chrome, tmp_path: Path, size: int) -> None:
    """For somebody who set their browser's own text larger."""
    file = tmp_path / "garden.html"
    names = ["subagent-driven-development", "short", "n" * 64]
    bed = Bed("a/b", "None", "tomato", [planted(name, DIAGNOSE) for name in names])
    file.write_text(garden.page([bed], []), encoding="utf-8")
    running = chrome(f"--blink-settings=defaultFontSize={size}")
    page = running.new_page(viewport=PHONE)
    page.goto(file.as_uri())
    page.wait_for_function("() => document.fonts.status == 'loaded'")
    assert page.evaluate("getComputedStyle(document.documentElement).fontSize") == f"{size}px"
    wrong, _, _ = page.evaluate(MEASURE)
    assert [w for w in wrong if "tag" in w[1] or "name" in w[1]] == []
    running.close()


@SCREEN
def test_the_key_is_in_view_and_wears_what_grows_there(
    visit: Open, screen: tuple[int, int]
) -> None:
    size = {"width": screen[0], "height": screen[1]}
    seen = visit(grown(4, 5, 3, 2, 1), size, reduced_motion="reduce")
    page = seen.page
    end = (
        page.evaluate("document.getElementById('beds').getBoundingClientRect().bottom") - screen[1]
    )
    for y in range(0, int(end), 300):
        page.evaluate("y => scrollTo(0, y)", y)
        page.evaluate("() => new Promise(r => requestAnimationFrame(() => setTimeout(r)))")
        box = page.locator("#key").bounding_box()
        assert box and box["y"] >= 0 and box["y"] + box["height"] <= screen[1]
        assert seen.slip() == KEY
        worn = page.locator("#key .mark:visible").evaluate_all(
            "all => all.map(m => m.classList[1])"
        )
        assert len(worn) == 4 and len(set(worn)) == 1
        middle = page.evaluate(
            """() => {
                const y = (innerHeight - document.getElementById("slip").offsetHeight) / 2;
                return [...document.querySelectorAll(".bed")].filter(b => {
                    const r = b.getBoundingClientRect(); return r.top <= y && r.bottom >= y;
                }).map(b => b.dataset.vegetable);
            }"""
        )
        assert not middle or worn[0] in middle


@pytest.mark.parametrize("vegetable", VEGETABLES)
def test_a_pictures_words_stay_on_it_and_off_each_other(browser: Browser, vegetable) -> None:
    page = browser.new_page(viewport={"width": 1200, "height": 900})
    every = [*HUGE, *DIAGNOSE]
    odd = [("n" * 64, every), ("a", DIAGNOSE[:3]), ("W" * 64, HUGE), ("a-b-" * 16, [])]
    for name, parts in odd:
        p = planted(name, parts, "a-skill-with-a-long-name-" * 2 + "x")
        page.set_content(garden.picture(p, vegetable))
        page.evaluate("document.fonts.load('17px Bricolage Grotesque')")
        page.wait_for_function("() => document.fonts.status == 'loaded'")
        found = page.evaluate(
            """() => {
                const svg = document.querySelector("svg"), all = svg.viewBox.baseVal;
                const of = e => { const b = e.getBBox(), m = svg.getScreenCTM().inverse()
                        .multiply(e.getScreenCTM());
                    const at = [[b.x, b.y], [b.x + b.width, b.y], [b.x, b.y + b.height],
                        [b.x + b.width, b.y + b.height]]
                        .map(([x, y]) => new DOMPoint(x, y).matrixTransform(m));
                    const xs = at.map(p => p.x), ys = at.map(p => p.y);
                    return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
                };
                const inside = b => b[0] >= 0 && b[1] >= 0 && b[2] <= all.width
                    && b[3] <= all.height;
                const texts = [...svg.querySelectorAll("text")].map(of), wrong = [];
                for (const e of svg.querySelectorAll("text, path, circle, ellipse"))
                    if (!inside(of(e))) wrong.push(e.outerHTML.slice(0, 90));
                texts.forEach((a, i) => texts.slice(i + 1).forEach(b => {
                    if (a[0] < b[2] && b[0] < a[2] && a[1] < b[3] - 3 && b[1] < a[3] - 3)
                        wrong.push(["over", a, b]);
                }));
                return wrong;
            }"""
        )
        assert found == [], name
    page.close()


# Choosing a part


def test_choosing_a_part_says_what_it_is(visit: Open) -> None:
    seen = visit(grown(3, 2))
    assert seen.slip() == KEY
    edited = seen.part(
        "diagnose", "Steps > Reproduce it: came with diagnosing-bugs, changed by you"
    )
    for shape in (".flower", ".leaf"):
        seen.click(edited, shape)
        assert seen.slip() == [
            "Reproduce it",
            "Came with diagnosing-bugs, changed by you",
            "In diagnose, under Steps. 3 of 5 sections, about 120 words.",
        ]
        beside = seen.page.locator("#whose svg")
        assert beside.count() == 1 and beside.is_visible()
        assert beside.get_attribute("class") == "mark tomato"
        assert beside.get_attribute("data-mark") == "changed"
        assert not seen.faded(edited)
        assert seen.faded(seen.part("diagnose", "Mine: yours"))
        assert seen.faded(f"{seen.plant('skill-1')} .part")
        seen.page.keyboard.press("Escape")


@pytest.mark.parametrize(
    ("title", "said"),
    [
        (
            "Steps > Old: in diagnosing-bugs, not in yours",
            ["Old", "In diagnosing-bugs, not in yours", "It's on the compost heap."],
        ),
        (
            "Minimise, Post-mortem: in diagnosing-bugs, not in yours",
            [
                "2 parts left out",
                "In diagnosing-bugs, not in yours",
                "Minimise and Post-mortem. They're on the compost heap.",
            ],
        ),
    ],
)
def test_choosing_a_cut_stem_names_what_was_there(visit: Open, title: str, said: list[str]) -> None:
    seen = visit(grown(2))
    seen.click(seen.part("diagnose", title))
    assert seen.slip() == said


def test_a_finger_near_a_part_is_enough(visit: Open) -> None:
    lone = [Bed("a", "b", "eggplant", [planted("lone", [part("One"), part("Two"), part("Three")])])]
    seen = visit(lone, PHONE, has_touch=True, is_mobile=True)
    x, y = seen.page.locator(".part").first.evaluate(
        """part => {
            const face = part.querySelectorAll("path")[1], all = face.getTotalLength();
            const at = i => face.getPointAtLength(all * i / 400);
            const points = Array.from({length: 400}, (_, i) =>
                at(i).matrixTransform(face.getScreenCTM()));
            const off = p => Math.abs(p.x - 195);
            const outer = points.reduce((a, b) => off(b) > off(a) ? b : a);
            return [outer.x, outer.y];
        }"""
    )
    out = 1 if x > 195 else -1
    seen.page.touchscreen.tap(x + out * 22, y)
    assert seen.slip()[0] == "One"
    seen.page.touchscreen.tap(x + out * 28, y)
    assert seen.slip() == KEY


def test_between_two_parts_the_nearer_one_is_chosen(visit: Open) -> None:
    parts = [part(f"P{i}", words=600) for i in range(8)]
    bed = Bed("a", "b", "eggplant", [planted("a", parts)])
    seen = visit([bed], {"width": 1280, "height": 1200}, reduced_motion="reduce")
    spots = seen.page.evaluate(
        """() => {
            const parts = [...document.querySelectorAll(".part")], found = [];
            const outline = path => {
                const all = path.getTotalLength(), m = path.getScreenCTM();
                return Array.from({length: 200}, (_, i) =>
                    path.getPointAtLength(all * i / 199).matrixTransform(m));
            };
            const edges = parts.map(p => [...p.querySelectorAll("path")].flatMap(outline));
            const far = (edge, x, y) => Math.min(...edge.map(p => Math.hypot(p.x - x, p.y - y)));
            const box = document.querySelector(".plant svg").getBoundingClientRect();
            for (let i = 0; i < 1500; i++) {
                const x = box.left + (i * 11) % box.width, y = 20 + (i * 7) % (box.bottom - 20);
                if (document.elementFromPoint(x, y)?.closest(".part")) continue;
                const near = parts.map((p, n) => [far(edges[n], x, y), p.dataset.what])
                    .sort((a, b) => a[0] - b[0]);
                if (near[1][0] < 22 && near[1][0] - near[0][0] > 4) found.push([x, y, near[0][1]]);
            }
            return found.filter((_, i) => i % 3 == 0).slice(0, 12);
        }"""
    )
    assert len(spots) > 5
    for x, y, what in spots:
        seen.page.mouse.click(x, y)
        assert seen.slip()[0] == what
        seen.page.keyboard.press("Escape")


def test_a_tap_on_a_part_chooses_the_one_in_front(visit: Open) -> None:
    beds = [Bed("a", "b", "pepper", [planted("huge", HUGE), planted("diagnose", DIAGNOSE)])]
    seen = visit(beds, {"width": 1280, "height": 1700}, reduced_motion="reduce")
    spots = seen.page.evaluate(
        """() => {
            const found = [], met = new Set();
            for (let x = 4; x < innerWidth; x += 7) for (let y = 4; y < innerHeight - 90; y += 7) {
                const under = document.elementsFromPoint(x, y)
                    .map(e => e.closest(".part")).filter(Boolean);
                if (new Set(under).size < 2 || met.has(under[0])) continue;
                met.add(under[0]);
                found.push([x, y, under[0].closest(".plant").dataset.name, under[0].dataset.what]);
            }
            return found.slice(0, 8);
        }"""
    )
    assert len(spots) > 3
    for x, y, plant, what in spots:
        seen.page.mouse.click(x, y)
        assert (seen.chosen(), seen.slip()[0]) == (plant, what)
        seen.page.keyboard.press("Escape")
        seen.page.evaluate("scrollTo(0, 0)")


def test_a_name_tag_chooses_its_plant(visit: Open) -> None:
    beds = grown(3)
    seen = visit(beds, PHONE, has_touch=True, is_mobile=True)
    seen.page.locator(f"{seen.plant('skill-1')} .tag").tap()
    assert seen.slip() == ["skill-1", beds[0].plants[1].said]
    assert not seen.faded(f"{seen.plant('skill-1')} svg")
    assert seen.faded(f"{seen.plant('diagnose')} svg")


@pytest.mark.parametrize("how", ["button", "escape", "ground", "title"])
def test_letting_go(visit: Open, how: str) -> None:
    seen = visit(grown(3))
    seen.click(seen.part("diagnose", "Mine: yours"))
    assert seen.slip()[:2] == ["Mine", "Yours"]
    if how == "button":
        seen.page.get_by_role("button", name="Show the key").click()
    elif how == "escape":
        seen.page.keyboard.press("Escape")
    elif how == "title":
        seen.page.locator("h1").click()
    else:
        box = seen.page.locator("#beds").bounding_box()
        assert box
        seen.page.mouse.click(box["x"] + 4, box["y"] + 4)
    assert seen.slip() == KEY
    assert seen.chosen() is None
    assert seen.page.locator(".is, .lit, .chosen, [data-only]").count() == 0
    assert not seen.faded(f"{seen.plant('skill-1')} .part")


# The key


def test_pressing_a_mark_lights_only_its_kind(visit: Open) -> None:
    seen = visit(grown(3, 2))
    flower = seen.page.get_by_role("button", name="Flower, you edited")
    fruit = seen.page.get_by_role("button", name="Fruit, you wrote")

    def lit() -> set[str]:
        return {
            whose
            for whose in get_args(Whose)
            if not seen.faded(f"{seen.plant('diagnose')} [data-owner={whose}]")
        }

    everything = set(get_args(Whose))
    assert lit() == everything
    flower.click()
    assert flower.get_attribute("aria-pressed") == "true"
    assert lit() == {"changed"}
    assert seen.faded(f"{seen.plant('skill-1')} .part")
    fruit.click()
    assert [b.get_attribute("aria-pressed") for b in (flower, fruit)] == ["false", "true"]
    assert lit() == {"yours"}
    fruit.click()
    assert lit() == everything
    flower.click()
    seen.page.keyboard.press("Escape")
    assert lit() == everything and flower.get_attribute("aria-pressed") == "false"
    flower.click()
    seen.click(seen.part("diagnose", "Mine: yours"))
    assert seen.slip()[0] == "Mine" and seen.page.locator("[data-only]").count() == 0


def test_a_mark_that_is_out_of_view_is_brought_into_it(visit: Open) -> None:
    seen = visit(grown(3, 2, 12), PHONE, reduced_motion="reduce")
    page = seen.page
    page.locator("#plant-16").scroll_into_view_if_needed()
    there = page.evaluate("scrollY")
    page.get_by_role("button", name="Leaf, came with it").click()
    assert page.evaluate("scrollY") == there  # there are leaves here
    page.get_by_role("button", name="Fruit, you wrote").click()
    slip = page.locator("#slip").bounding_box()
    boxes = [one.bounding_box() for one in page.locator("[data-owner=yours]").all()]
    assert slip and any(b and b["y"] >= 0 and b["y"] + b["height"] <= slip["y"] for b in boxes)


def test_a_kind_the_garden_doesnt_have_cant_be_pressed(visit: Open) -> None:
    seen = visit(grown(2, first=False))
    assert seen.slip() == KEY
    pressed = seen.page.locator("#key button").evaluate_all("all => all.map(b => b.dataset.show)")
    assert pressed == ["upstream"]


# Finding a plant, and the heap


def test_finding_a_plant(visit: Open) -> None:
    beds = grown(3, 2, 12)
    seen = visit(beds, PHONE)
    listed = seen.page.locator("#find a").all_text_contents()
    names = [p.name for bed in beds for p in bed.plants]
    assert [text.partition(",")[0] for text in listed] == sorted(names, key=str.casefold)
    assert [text for text in listed if "words of yours" in text] == ["diagnose, has words of yours"]
    assert seen.page.locator("#find .mark").count() == 1
    seen.find("skill-16")
    assert seen.slip() == ["skill-16", beds[2].plants[-1].said]
    assert focused(seen) == "skill-16"


@pytest.mark.parametrize("size", [PHONE, LAPTOP], ids=["phone", "laptop"])
def test_from_the_heap_to_the_cut_stem(visit: Open, size: dict) -> None:
    seen = visit(grown(3, 2, 12), size, reduced_motion="reduce")
    page = seen.page
    page.get_by_role("link", name="3 parts left out").click()
    first = page.get_by_role("link", name="Old, from diagnose")
    box = first.bounding_box()
    assert box and 0 <= box["y"] < size["height"]
    page.get_by_role("link", name="Post-mortem, from diagnose").click()
    assert seen.slip() == [
        "Post-mortem",
        "In diagnosing-bugs, not in yours",
        "Left out with 1 other beside it. They're on the compost heap.",
    ]
    assert seen.chosen() == "diagnose"
    stem = page.locator(".part.is").bounding_box()
    slip = page.locator("#slip").bounding_box()
    assert stem and slip and stem["y"] >= 0 and stem["y"] + stem["height"] <= slip["y"]


def test_from_the_cut_stem_back_to_the_heap(visit: Open) -> None:
    seen = visit(grown(3, 2, 12), PHONE, reduced_motion="reduce")
    page = seen.page
    page.get_by_role("link", name="3 parts left out").click()
    assert page.evaluate("document.activeElement.tagName") == "SUMMARY"
    picked = page.get_by_role("link", name="Old, from diagnose")
    picked.click()
    assert seen.slip() == ["Old", "In diagnosing-bugs, not in yours", "It's on the compost heap."]
    page.get_by_role("button", name="Back to the heap").click()
    assert picked.evaluate("e => e == document.activeElement") and seen.chosen() is None
    box = picked.bounding_box()
    assert box and 0 <= box["y"] < PHONE["height"]
    seen.find("skill-1")
    assert page.get_by_role("button", name="Back to the heap").count() == 0


def test_a_bare_heap_isnt_a_button(visit: Open) -> None:
    seen = visit(grown(2, first=False))
    top = seen.page.locator("#to-heap")
    assert top.inner_text() == "Nothing left out yet"
    assert seen.page.get_by_role("link", name="Nothing left out yet").count() == 0
    top.click()
    assert seen.slip() == KEY and seen.wrong == []


# With no mouse, and with no sight


def focused(seen: Visit) -> str | None:
    return seen.page.evaluate("document.activeElement.closest('.plant')?.dataset.name ?? null")


def test_the_arrow_keys_walk_the_garden(visit: Open) -> None:
    beds = grown(2, 1, 3)
    seen = visit(beds, reduced_motion="reduce")
    press = seen.page.keyboard.press
    press("Tab")  # the heap
    press("Tab")  # Find a plant
    press("Tab")
    names = [p.name for bed in beds for p in bed.plants]
    assert focused(seen) == names[0] and seen.slip() == KEY
    ring = seen.page.locator(f"{seen.plant(names[0])} svg")
    assert ring.evaluate("e => getComputedStyle(e).outlineStyle") == "solid"
    assert ring.evaluate("e => getComputedStyle(e).outlineColor") == "rgb(91, 63, 135)"
    for name in names[1:]:
        press("ArrowRight")
        assert (focused(seen), seen.chosen(), seen.slip()[0]) == (name, name, name)
        foot = seen.page.locator(f"{seen.plant(name)} .tag").bounding_box()
        slip = seen.page.locator("#slip").bounding_box()
        assert foot and slip and foot["y"] >= 0 and foot["y"] + foot["height"] <= slip["y"]
    press("ArrowRight")  # the last one: there is nowhere farther
    assert focused(seen) == names[-1]
    for name in reversed(names[:-1]):
        press("ArrowLeft")
        assert focused(seen) == name
    press("ArrowRight")
    press("Tab")  # the garden is one stop, where the person left it
    assert focused(seen) is None
    press("Shift+Tab")
    assert focused(seen) == names[1]


def test_up_and_down_go_along_the_parts(visit: Open) -> None:
    seen = visit(grown(1))
    press = seen.page.keyboard.press
    for _ in range(3):
        press("Tab")
    walked = []
    for _ in range(9):
        press("ArrowUp")
        walked.append(seen.slip()[0])
    assert walked == [
        *("Name and description", "Steps", "Reproduce it", "Old", "Mine", "After"),
        *("2 parts left out", "a.md", "b.md"),
    ]
    press("ArrowUp")
    assert seen.slip()[0] == "Name and description"
    press("ArrowDown")
    assert seen.slip()[0] == "b.md" and focused(seen) == "diagnose"
    press("Enter")
    assert seen.slip()[0] == "diagnose"
    press("Control+ArrowUp")  # the browser's own
    press("a")
    assert seen.slip()[0] == "diagnose"
    press("Escape")
    assert seen.slip() == KEY and focused(seen) == "diagnose"


def test_the_page_stays_put_while_what_is_chosen_is_in_view(visit: Open) -> None:
    seen = visit(grown(3, 3, 3), {"width": 1280, "height": 900}, reduced_motion="reduce")
    seen.page.evaluate("scrollTo(0, 60)")
    seen.page.locator(f"{seen.plant('diagnose')} .tag").click()
    assert focused(seen) == "diagnose"  # a click brings the arrow keys along
    for _ in range(9):
        seen.page.keyboard.press("ArrowUp")
    seen.page.wait_for_timeout(200)
    assert seen.slip()[0] == "b.md" and seen.page.evaluate("scrollY") == 60


def test_the_two_buttons_walk_a_plant(visit: Open) -> None:
    seen = visit(grown(2), PHONE)
    up = seen.page.get_by_role("button", name="Next part up")
    down = seen.page.get_by_role("button", name="Next part down")
    assert up.count() == down.count() == 0
    seen.find("diagnose")
    up.click()
    up.click()
    assert seen.slip()[0] == "Steps"
    down.click()
    down.click()
    assert seen.slip()[0] == "b.md"
    up.press("Escape")  # and the keyboard keeps its place
    assert seen.slip() == KEY and focused(seen) == "diagnose"


def test_walking_a_tall_plant_keeps_the_part_in_view(visit: Open) -> None:
    seen = visit([Bed("a", "b", "tomato", [planted("huge", HUGE)])], PHONE, reduced_motion="reduce")
    seen.find("huge")
    for _ in range(100):
        seen.page.get_by_role("button", name="Next part up").click()
    assert seen.slip()[0] == "Section 99"
    box, slip = (seen.page.locator(s).bounding_box() for s in (".part.is", "#slip"))
    assert box and slip and box["y"] >= 0 and box["y"] + box["height"] <= slip["y"]


def test_a_skill_with_nothing_in_it_can_be_chosen(visit: Open) -> None:
    seen = visit([Bed("a", "b", "pea", [planted("bare", [])])])
    seen.find("bare")
    assert seen.slip() == ["bare", "It has no text."]
    seen.page.get_by_role("button", name="Next part up").click()
    assert seen.slip() == ["bare", "It has no text."]
    assert seen.wrong == []


def test_each_step_is_announced_once(visit: Open) -> None:
    """The slip is read out when it changes, but for a plant the keyboard moves to: moving there
    already says its name."""
    seen = visit(grown(5))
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
    seen.page.locator(f"{seen.plant('diagnose')} svg").focus()
    seen.page.keyboard.press("ArrowRight")
    seen.page.wait_for_function(f"() => {live} == 'polite'")
    seen.page.keyboard.press("ArrowUp")
    seen.page.keyboard.press("ArrowUp")
    assert seen.page.evaluate("heard") == ["Part 0", "Part 1"]


def test_a_screen_reader_pressing_a_plant_gets_the_plant(visit: Open) -> None:
    beds = grown(3)
    seen = visit(beds)
    seen.page.locator(f"{seen.plant('skill-2')} svg").evaluate(
        "e => e.dispatchEvent(new MouseEvent('click', {bubbles: true, detail: 0}))"
    )
    assert seen.slip() == ["skill-2", beds[0].plants[2].said]


@pytest.mark.parametrize("size", [PHONE, LAPTOP], ids=["phone", "laptop"])
def test_an_accessibility_checker_finds_nothing(visit: Open, size: dict) -> None:
    beds = grown(3, 2, 8)
    seen = visit(beds, size, reduced_motion="reduce")

    def check() -> None:
        found = Axe().run(seen.page)
        assert found.violations_count == 0, found.generate_report()

    check()
    seen.page.get_by_role("button", name="Leaf, came with it").click()
    check()
    seen.page.get_by_role("link", name="3 parts left out").click()
    check()
    seen.find("diagnose")
    seen.page.get_by_role("button", name="Next part up").click()
    check()
    for bed in beds:
        assert seen.page.get_by_role("region", name=bed.title, exact=True).count() == 1
        for p in bed.plants:
            button = seen.page.get_by_role("button", name=f"{p.name}. {p.said}", exact=True)
            assert button.count() == 1


def test_a_long_slip_can_be_scrolled_from_the_keyboard(visit: Open) -> None:
    left_out = [part(f"A heading with several words, number {i}", "gone") for i in range(22)]
    bed = Bed("a", "b", "tomato", [planted("a", [part("One"), *left_out])])
    seen = visit([bed], {"width": 320, "height": 568}, reduced_motion="reduce")
    told = seen.page.locator("#told")
    seen.find("a")
    assert told.get_attribute("tabindex") is None
    seen.page.get_by_role("button", name="Next part down").click()
    assert seen.slip()[0] == "22 parts left out" and told.get_attribute("tabindex") == "0"
    found = Axe().run(seen.page)
    assert found.violations_count == 0, found.generate_report()
    told.evaluate("e => e.scrollTop = 99")
    seen.page.get_by_role("button", name="Next part down").click()
    assert seen.slip()[0] == "One" and told.evaluate("e => e.scrollTop") == 0


def test_less_motion_means_none(visit: Open) -> None:
    seen = visit(grown(3, 2, 20), PHONE, reduced_motion="reduce")
    seen.find("skill-17")
    assert seen.page.evaluate("document.getAnimations().length") == 0
    there = seen.page.evaluate("scrollY")
    seen.page.wait_for_timeout(200)
    assert seen.page.evaluate("scrollY") == there
    other = seen.page.locator(".plant:not(.is) svg").first
    opacity = other.evaluate("e => getComputedStyle(e).opacity")
    assert float(opacity) < 0.5


# Strangers' names, and no network


def test_a_strangers_names_are_shown_and_never_run(visit: Open) -> None:
    names = [
        "</script><script>alert(1)</script>",
        '<img src=x onerror="alert(2)">',
        "\"' onclick=alert(3) x='",
        "&lt;b&gt;",
        "Bell \x07 and \udcff",
    ]
    parts = [part(name) for name in names] + [part(f"{names[0]} cut", "gone")]
    skill, bad = planted('"><script>alert(4)</script>', parts, "<svg onload=alert(5)>"), names[1]
    seen = visit([Bed(bad, bad, "tomato", [skill])])
    page = seen.page
    page.locator("#find summary").click()
    page.locator("#find a").click()
    for name in names:
        page.get_by_role("button", name="Next part up").click()
        assert page.locator("#what").text_content() == re.sub("[\x07\udcff]", "\ufffd", name)
        assert page.locator("#whose span").text_content() == "Came with <svg onload=alert(5)>"
    page.locator("#to-heap").click()
    assert page.locator("#heap a").text_content() == f"{names[0]} cut from {skill.name}"
    page.locator("#heap a").click()
    assert page.locator(".sign h2").text_content() == bad
    assert page.locator("img, script").count() == 1
    assert seen.wrong == []


def test_the_page_forbids_any_script_but_its_own(visit: Open) -> None:
    seen = visit(grown(1))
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
    seen = visit(grown(3, 2))
    seen.find("diagnose")
    seen.page.keyboard.press("ArrowUp")
    seen.page.locator("#to-heap").click()
    asked = [url for url in seen.asked if not url.startswith("data:")]
    assert len(asked) == 1 and asked[0].endswith("/garden.html")
    assert seen.page.evaluate("document.fonts.check('16px \"Bricolage Grotesque\"')")
    assert seen.page.evaluate("[...document.fonts].map(f => f.status)") == ["loaded"]
    assert seen.wrong == []


def test_without_its_script_it_is_still_a_picture(visit: Open) -> None:
    seen = visit(grown(3, 2), java_script_enabled=False)
    page = seen.page
    assert page.locator(".plant svg").count() == 5
    assert page.locator(".plant svg").first.is_visible()
    title = page.locator(f"{seen.plant('diagnose')} [data-stem='SKILL.md'] title").first
    assert title.text_content() == "frontmatter: came with diagnosing-bugs"
    assert page.locator("button:visible, [role=button]").count() == 0
    assert page.locator("#key .mark:visible").count() == 4
    assert page.locator("#key b").first.is_visible()
    assert page.locator("#read .mark:visible").count() == 16
    page.locator("#heap summary").click()
    assert page.locator("#heap a").first.is_visible()
