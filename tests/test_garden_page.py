"""The garden's page in a real browser: what a tap, the arrow keys and a screen reader get.

Run with `uv run pytest -m browser --no-cov`. It uses the Chrome on this computer, or the one that
`COMPOSTSKILLS_TEST_CHROME` names.
"""

import os
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import get_args

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Browser, Page, ViewportSize, sync_playwright

from compostskills import garden
from compostskills.garden import Bed, Planted
from compostskills.garden.vegetables import VEGETABLES
from compostskills.whose import Part, Whose
from tests.garden import contrast

pytestmark = pytest.mark.browser

PHONE = {"width": 390, "height": 844}
LAPTOP = {"width": 1280, "height": 800}
BOTH = pytest.mark.parametrize("size", [PHONE, LAPTOP], ids=["phone", "laptop"])
SCREENS = [(320, 568), (390, 844), (768, 1024), (1280, 720), (1920, 1080)]
KEY = ["Leaf came with it", "Flower you edited", "Fruit you wrote", "Cut stem left out"]


def part(key: str, whose: Whose = "upstream", words: int | None = 120) -> Part:
    """A part that says its own name and little else, however many words it is said to have."""
    was = f"{key} said this.\n" if whose == "changed" else None
    return Part(key, whose, None if whose == "yours" else key, words, f"{key} says this.\n", was)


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
        """What stands at the bottom: the key's four marks, or what was chosen, but its words."""
        if self.page.locator("#key").is_visible():
            return self.page.locator("#key .kind > span").all_text_contents()
        said = self.page.locator("#about").inner_text()
        return [line.strip() for line in said.splitlines() if line.strip()]

    def says(self, where: str = "#says") -> list[str]:
        """The words shown of what was chosen, each block and what is said beside it."""
        return self.page.locator(f"{where} :is(.words, .note, h3):visible").all_inner_texts()

    def marked(self, where: str = "#says") -> list[str]:
        """The words marked as the person's own."""
        return self.page.locator(f"{where} mark:visible").all_inner_texts()

    def taken_out(self, where: str = "#says") -> list[str]:
        """The words marked as ones the person took out."""
        return self.page.locator(f"{where} del:visible").all_inner_texts()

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
        node.evaluate("() => Promise.allSettled(document.getAnimations().map(a => a.finished))")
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


def _bed(source: str, *sizes: int) -> Bed:
    plants = [
        planted(f"{source}-{n}", [part(f"Part {k}") for k in range(size)])
        for n, size in enumerate(sizes)
    ]
    return Bed(source, "MIT license", "tomato", plants)


def test_the_first_screen_shows_names(visit: Open) -> None:
    seen = visit([_bed("a", 21, 9, 12, 7, 14)], LAPTOP)
    key = seen.page.locator("#slip").bounding_box()
    assert key
    for tag in seen.page.locator(".plant .tag").all():
        box = tag.bounding_box()
        assert box and box["y"] >= 0 and box["y"] + box["height"] <= key["y"]
    scale = "getComputedStyle(document.documentElement).getPropertyValue('--k')"
    assert seen.page.evaluate(scale) == ".95"


@pytest.mark.parametrize("width", [1280, 1920])
@pytest.mark.parametrize(
    "beds",
    [
        [_bed("a", 6)],
        [_bed("a", 21, 9, 12, 7, 14)],
        [_bed("a", 6, 6, 6, 6, 6, 6, 6)],
        [_bed("a", 9, 9, 9), _bed("b", 5, 5, 5), _bed("c", *[8] * 8), _bed("d", 7, 7)],
    ],
    ids=["one", "five", "seven", "sixteen-from-four"],
)
def test_beds_use_the_width(visit: Open, beds: list[Bed], width: int) -> None:
    seen = visit(beds, {"width": width, "height": 800})
    left, right, found = seen.page.evaluate(
        """() => {
            const style = getComputedStyle(document.getElementById("beds"));
            const rows = bed => new Set([...bed.querySelectorAll(".plant")]
                .map(p => Math.round(p.getBoundingClientRect().bottom))).size;
            return [parseFloat(style.paddingLeft), innerWidth - parseFloat(style.paddingRight),
                [...document.querySelectorAll(".bed")].map(bed => {
                    const r = bed.getBoundingClientRect();
                    const sign = bed.querySelector(".sign").getBoundingClientRect().left;
                    return [Math.round(r.top), r.left, r.right, rows(bed), sign]; })];
        }"""
    )
    lines: dict[int, list] = {}
    for top, *bed in found:
        lines.setdefault(top, []).append(bed)
    assert list(lines) == sorted(lines)
    for line in lines.values():
        assert (line[0][0], line[-1][1]) == pytest.approx((left, right), abs=1)
        assert line[0][3] == pytest.approx(left, abs=1)
        assert len(line) == 1 or [rows for _, _, rows, _ in line] == [1] * len(line)
    if len(beds) == 1 and len(beds[0].plants) == 5:
        assert found[0][3] == 1


@BOTH
def test_the_bar_stays_at_hand(visit: Open, size: dict) -> None:
    seen = visit(grown(4, 9, 3), size, reduced_motion="reduce")
    page = seen.page
    for n, bed in enumerate(page.locator(".bed").all()):
        bed.evaluate("e => e.scrollIntoView({block: 'start'})")
        for control in (page.locator("#find summary"), page.locator("#views")):
            box = control.bounding_box()
            assert box and 0 <= box["y"] <= 60
            middle = [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2]
            assert control.evaluate(
                "(e, [x, y]) => e.contains(document.elementFromPoint(x, y))", middle
            )
        for x in (4, size["width"] - 4) if n else ():  # beside them nothing shows through
            over = page.evaluate("x => document.elementFromPoint(x, 20).id", x)
            assert over == "bar"
    bar = page.locator("#views").bounding_box()
    assert bar
    seen.find("skill-6")
    for _ in range(12):
        page.keyboard.press("ArrowUp")
        box = page.locator(".part.is").bounding_box()
        assert box and box["y"] >= bar["y"] + bar["height"]


@BOTH
def test_the_top_says_how_old_the_garden_is(
    visit: Open, browser: Browser, tmp_path: Path, size: ViewportSize
) -> None:
    visit(grown(1))
    file = tmp_path / "garden.html"
    day = datetime(2026, 12, 28, 23, 30).timestamp()
    os.utime(file, (day, day))
    page = browser.new_page(viewport=size)
    page.goto(file.as_uri())
    assert page.locator("#saved").inner_text() == "Saved Dec 28, 2026"
    page.route("http://garden.test/", lambda route: route.fulfill(path=file))
    page.goto("http://garden.test/")
    assert page.locator("h1").inner_text() == "Your garden"
    assert not page.locator("#saved").is_visible()
    page.close()


@BOTH
def test_signs_line_up_with_the_page_and_the_keys_buttons_have_an_edge(
    visit: Open, size: dict
) -> None:
    page = visit(grown(3, 2), size).page
    title = page.locator("h1").bounding_box()
    signs = [sign.bounding_box() for sign in page.locator(".sign").all()]
    assert title and signs[0] and signs[0]["x"] == title["x"]
    edge, ground = page.locator("#key button").first.evaluate(
        """e => [getComputedStyle(e).borderTopColor,
            getComputedStyle(document.getElementById("slip")).backgroundColor]
            .map(c => c.match(/\\d+/g).map(n => (+n).toString(16).padStart(2, "0")))
            .map(parts => "#" + parts.join(""))"""
    )
    assert contrast(edge, ground) >= 3


@BOTH
def test_the_top_leads_to_how_to_read_a_plant(visit: Open, size: dict) -> None:
    pick = "Pick any part to read it."
    seen = visit(grown(3), size)
    assert pick in seen.page.locator("header").inner_text()
    plain = visit(grown(3), size, java_script_enabled=False)
    assert pick not in plain.page.locator("header").inner_text()
    for page in (seen.page, plain.page):
        page.get_by_role("link", name="How to read a plant").click()
        box = page.locator("#read h2").bounding_box()
        assert box and 0 <= box["y"] <= size["height"] / 2


def test_a_bed_of_one_line_names_has_a_one_line_board(visit: Open) -> None:
    names = ["writing-plans-xy", "brainstorming-a", "mmmmmmmm", "iiiiiiiiiiiiiiiiiiiiiiiiiii"]
    beds = [Bed(name, "u", "tomato", [planted(name, DIAGNOSE[:2])]) for name in names]
    seen = visit([*beds, Bed("two", "u", "tomato", [planted("mmmmmmmmmmmmmmm", DIAGNOSE[:2])])])
    lines = seen.page.evaluate(
        """() => [...document.querySelectorAll(".bed")].map(bed => {
            const tag = bed.querySelector(".tag"), style = getComputedStyle(tag);
            const text = tag.clientHeight - 3;
            return [Math.round(text / parseFloat(style.lineHeight)),
                +getComputedStyle(bed).getPropertyValue("--rows")];
        })"""
    )
    assert lines == [[1, 1]] * len(names) + [[2, 2]]


def test_the_bare_heap_ends_on_more_than_a_word(visit: Open) -> None:
    bare = [Bed("a", "b", "tomato", [planted("a", [part("Came")])])]
    for size in (PHONE, LAPTOP):
        words = (
            visit(bare, size)
            .page.locator("#heap p")
            .evaluate(
                """e => { const text = e.firstChild, range = document.createRange(), lines = {};
                for (const word of text.data.matchAll(/\\S+/g)) {
                    range.setStart(text, word.index);
                    range.setEnd(text, word.index + word[0].length);
                    const y = Math.round(range.getBoundingClientRect().top);
                    lines[y] = (lines[y] ?? 0) + 1;
                }
                return Object.values(lines).at(-1); }"""
            )
        )
        assert words > 1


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
    edited = seen.part("diagnose", "Steps > Reproduce it: came with diagnosing-bugs, you edited it")
    for shape in (".flower", ".leaf"):
        seen.click(edited, shape)
        assert seen.slip() == [
            "Reproduce it",
            "Came with diagnosing-bugs, you edited it",
            "In diagnose, under Steps. 3 of 5 sections, about 120 words.",
        ]
        beside = seen.page.locator("#whose svg")
        assert beside.count() == 1 and beside.is_visible()
        assert beside.get_attribute("class") == "mark tomato"
        assert beside.get_attribute("data-mark") == "changed"
        assert not seen.faded(edited)
        assert seen.faded(seen.part("diagnose", "Mine: you wrote it"))
        assert seen.faded(f"{seen.plant('skill-1')} .part")
        seen.page.keyboard.press("Escape")


@pytest.mark.parametrize(
    ("title", "said"),
    [
        (
            "Steps > Old: from diagnosing-bugs, left out of yours",
            ["Old", "From diagnosing-bugs, left out of yours", "It's on the compost heap."],
        ),
        (
            "Minimise, Post-mortem: from diagnosing-bugs, left out of yours",
            [
                "2 parts left out",
                "From diagnosing-bugs, left out of yours",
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
    seen.page.keyboard.press("Escape")
    seen.page.evaluate("scrollTo(0, 0)")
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
    seen.click(seen.part("diagnose", "Mine: you wrote it"))
    assert seen.slip()[:2] == ["Mine", "You wrote it"]
    if how == "button":
        seen.page.get_by_role("button", name="Close").click()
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
    seen.click(seen.part("diagnose", "Mine: you wrote it"))
    assert seen.slip()[0] == "Mine" and seen.page.locator("[data-only]").count() == 0


def _lit(seen: Visit) -> str | None:
    return seen.page.locator("#beds").get_attribute("data-only")


@BOTH
def test_a_lit_kind_stays_lit_while_its_parts_are_read(visit: Open, size: dict) -> None:
    seen = visit(grown(3, 2), size, reduced_motion="reduce")
    page = seen.page
    edited = seen.part("diagnose", "Steps > Reproduce it: came with diagnosing-bugs, you edited it")
    flower = page.get_by_role("button", name="Flower, you edited")
    flower.click()
    seen.click(edited)
    assert (seen.slip()[0], _lit(seen)) == ("Reproduce it", "changed")
    page.get_by_role("button", name="Close").click()
    assert flower.get_attribute("aria-pressed") == "true" and not seen.faded(edited)
    seen.click(edited)
    page.locator("h1").click()
    assert (seen.slip(), _lit(seen)) == (KEY, "changed")
    page.locator(f"{seen.plant('diagnose')} svg").focus()
    page.keyboard.press("ArrowRight")
    page.locator(f"{seen.plant('skill-2')} .tag").click()
    seen.find("diagnose")
    assert (seen.slip()[0], _lit(seen)) == ("diagnose", "changed")
    seen.click(edited)
    page.keyboard.press("Escape")
    assert (seen.slip(), _lit(seen)) == (KEY, None)
    flower.click()
    seen.click(seen.part("diagnose", "Mine: you wrote it"))
    assert (seen.slip()[0], _lit(seen)) == ("Mine", None)


@BOTH
def test_up_and_down_go_through_one_kind(visit: Open, size: dict) -> None:
    def edits(name: str, *flowers: str) -> Planted:
        kinds = [
            part(f"{name}{k}", "changed" if str(k) in flowers else "upstream") for k in range(9)
        ]
        return planted(name, kinds)

    beds = [
        Bed("a", "b", "tomato", [edits("a", "1", "6"), edits("b")]),
        Bed("c", "d", "pea", [edits("c", "0")]),
    ]
    seen = visit(beds, size, reduced_motion="reduce")
    page, press = seen.page, seen.page.keyboard.press
    page.get_by_role("button", name="Flower, you edited").click()

    def met(step: Callable[[], None]) -> str:
        step()
        slip, box = (page.locator(s).bounding_box() for s in ("#slip", ".part.is"))
        assert slip and box and box["y"] >= 52 and box["y"] + box["height"] <= slip["y"]
        assert _lit(seen) == "changed"
        return seen.slip()[0]

    def key(name: str) -> Callable[[], None]:
        return lambda: press(name)

    seen.click('.part[data-what="a1"]')
    up = page.get_by_role("button", name="Next flower")
    down = page.get_by_role("button", name="Previous flower")
    count = page.locator("#count")
    assert count.inner_text() == "1 of 3"
    assert [(met(up.click), count.inner_text()) for _ in range(3)] == [
        ("a6", "2 of 3"),
        ("c0", "3 of 3"),
        ("a1", "1 of 3"),
    ]
    assert [met(down.click) for _ in range(3)] == ["c0", "a6", "a1"]
    page.locator(f"{seen.plant('a')} svg").focus()
    assert [met(key("ArrowUp")) for _ in range(2)] == ["a6", "c0"] and focused(seen) == "c"
    press("ArrowLeft")
    assert (seen.slip()[0], met(key("ArrowUp"))) == ("b", "c0")
    press("ArrowLeft")
    assert met(key("ArrowDown")) == "a6"
    press("Escape")
    assert focused(seen) == "a"
    page.locator(f"{seen.plant('a')} .tag").click()
    assert count.inner_text() == "9 in all"
    press("ArrowUp")
    assert (seen.slip()[0], count.inner_text()) == ("a0", "1 of 9")
    assert page.get_by_role("button", name="Next part").count() == 1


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


@BOTH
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
        "From diagnosing-bugs, left out of yours",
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
    assert seen.slip() == [
        "Old",
        "From diagnosing-bugs, left out of yours",
        "It's on the compost heap.",
    ]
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
    for _ in range(6):  # past how to read it, the heap, Find a plant and the two views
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
    for _ in range(6):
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


@BOTH
def test_walking_a_plant_moves_nothing(visit: Open, size: dict) -> None:
    beds = [_bed("a", 8, 3), _bed("b", 9), _bed("c", 21)]
    beds[0].plants[0].parts[2] = replace(part("Long"), text="A line.\n\n" * 90)
    seen = visit(beds, size, reduced_motion="reduce")

    def walk(plant: str, steps: int) -> list[tuple[float, float]]:
        seen.page.locator(f"{seen.plant(plant)} .tag").click()
        assert focused(seen) == plant  # a click brings the arrow keys along
        met = []
        for _ in range(steps):
            seen.page.keyboard.press("ArrowUp")
            slip = seen.page.locator("#slip").bounding_box()
            box = seen.page.locator(".part.is").bounding_box()
            assert slip and box and box["y"] >= 52 and box["y"] + box["height"] <= slip["y"]
            met.append((slip["height"], seen.page.evaluate("scrollY")))
        return met

    assert len(set(walk("a-0", 8))) == 1
    tall = walk("c-0", 21)
    assert len({high for high, _ in tall}) == 1
    assert 1 < len({y for _, y in tall}) < 8


@BOTH
def test_text_that_goes_on_fades(visit: Open, size: dict) -> None:
    long = replace(part("Long"), text="A line.\n\n" * 90)
    seen = visit([Bed("a", "b", "tomato", [planted("a", [part("Short"), long])])], size)
    fades = "() => getComputedStyle(document.getElementById('slip'), '::after').content != 'none'"
    seen.find("a")
    seen.page.keyboard.press("ArrowUp")
    assert not seen.page.evaluate(fades)
    seen.page.keyboard.press("ArrowUp")
    assert seen.page.evaluate(fades)
    seen.page.locator("#told").evaluate("e => e.scrollTop = e.scrollHeight")
    seen.page.wait_for_function(f"() => !({fades})()")


@BOTH
def test_a_mouse_is_shown_what_a_click_would_choose(visit: Open, size: dict) -> None:
    seen = visit(grown(2), size, reduced_motion="reduce")
    page, wanted = seen.page, seen.part("diagnose", "Mine: you wrote it")
    rims = page.locator(".rim")
    x, y = seen.on(wanted)
    page.mouse.move(x, y)
    assert rims.count() == 1
    assert rims.evaluate("e => e.nextSibling.dataset.what") == "Mine"
    stroke = "e => getComputedStyle(e.querySelector('path')).stroke"
    assert rims.evaluate(stroke) == "rgb(29, 38, 29)"
    box = page.locator(wanted).bounding_box()
    assert box
    page.mouse.move(box["x"] + box["width"] + 8, box["y"] + box["height"] / 2)
    named = rims.evaluate("e => e.nextSibling.dataset.what")
    page.mouse.down()
    page.mouse.up()
    assert seen.slip()[0] == named
    page.mouse.move(5, 5)
    assert rims.count() == 0
    page.locator(f"{seen.plant('diagnose')} .tag").hover()
    assert rims.count() == 0
    seen.click(wanted)
    page.mouse.wheel(0, 300)
    page.wait_for_function("() => !document.querySelector('.rim + [data-what=Mine]')")

    finger = visit(grown(2), PHONE, has_touch=True, is_mobile=True)
    finger.page.touchscreen.tap(*finger.on(wanted))
    assert finger.slip()[0] == "Mine" and finger.page.locator(".rim").count() == 0


HIDDEN = """() => {
    const e = document.activeElement;
    if (e === document.body) return null;
    const box = e.getBoundingClientRect(), name = e.id || e.textContent.slice(0, 30) || e.className;
    for (let i = 1; i < 10; i++) for (let j = 1; j < 10; j++) {
        const x = box.left + box.width * i / 10, y = box.top + box.height * j / 10;
        const top = document.elementFromPoint(x, y);
        const drawn = e.tagName == "svg" && top?.closest("#beds");
        if (top && (e.contains(top) || drawn)) return [name, true];
    }
    return [name, false];
}"""


@BOTH
@pytest.mark.parametrize("state", ["finding", "picked", "list"])
def test_what_has_focus_is_never_hidden(visit: Open, state: str, size: dict) -> None:
    table = "a | b\n- | -\nc | d\n\n"
    edited = replace(part("Table", "changed"), text=table * 9, before="Old.\n\n" + table * 9)
    left = [part(f"Old {i}", "gone") for i in range(12)]
    beds = [Bed("a", "b", "tomato", [planted("a", [part("One"), edited, *left])]), *grown(4)]
    seen = visit(beds, size, reduced_motion="reduce")
    page = seen.page
    page.locator("#heap details").evaluate("e => e.open = true")
    if state == "finding":
        page.locator("#find summary").click()
    elif state == "picked":
        seen.click('.part[data-what="Table"]')
    else:
        page.get_by_role("button", name="List", exact=True).click()
        page.locator(".skill summary").first.click()
        page.get_by_role("button", name="Open every part").click()
    page.evaluate("() => { document.activeElement.blur(); scrollTo(0, 0); }")
    for key in ("Tab", "Shift+Tab"):
        met = 0
        for _ in range(150):
            page.keyboard.press(key)
            found = page.evaluate(HIDDEN)
            if found is None:
                break
            assert found[1], (key, found)
            met += 1
        assert met > 15


@pytest.mark.parametrize("vegetable", VEGETABLES)
def test_the_focus_ring_is_whole(visit: Open, vegetable) -> None:
    sizes = [21, 3, 3, 3, 3]
    plants = [planted(f"p{n}", [part(f"P {k}") for k in range(s)]) for n, s in enumerate(sizes)]
    seen = visit([Bed("a", "b", vegetable, plants)], {"width": 640, "height": 1000})
    ring = seen.page.locator(".plant svg").first
    seen.page.locator("#views button").last.focus()
    seen.page.keyboard.press("Tab")
    style = ring.evaluate(
        """e => { const s = getComputedStyle(e);
            return [s.outlineWidth, s.outlineOffset, s.boxShadow] }"""
    )
    assert style == ["3px", "-3px", "rgb(251, 251, 247) 0px 0px 0px 5px inset"]
    inside = """e => {
        const r = e.getBoundingClientRect(), u = e.closest("ul").getBoundingClientRect();
        return r.left >= u.left && r.right <= u.right && r.top >= u.top && r.bottom <= u.bottom }"""
    assert ring.evaluate(inside)


def test_at_twice_the_size_there_is_room_to_read(visit: Open) -> None:
    text = "".join(f"Line {i} of what it says.\n\n" for i in range(30))
    edited = replace(part("Edited", "changed"), text=text, before="Old.\n\n" + text)
    seen = visit([Bed("a", "b", "tomato", [planted("a", [edited])])], {"width": 640, "height": 400})
    seen.click(".part")
    page = seen.page
    told = page.locator("#told")
    assert told.evaluate("e => e.contains(document.getElementById('what'))")
    told.evaluate("e => e.scrollTop = 400")
    room = told.evaluate("e => e.clientHeight / parseFloat(getComputedStyle(e).lineHeight)")
    assert room >= 4
    for name in ("Close", "Next part", "Previous part"):
        box = page.get_by_role("button", name=name).bounding_box()
        assert box and box["y"] >= 0 and box["y"] + box["height"] <= 400


@BOTH
@pytest.mark.parametrize("first", ["picked", "lit"])
def test_escape_closes_find_a_plant_first(visit: Open, size: dict, first: str) -> None:
    seen = visit(grown(2), size)
    page = seen.page
    if first == "picked":
        seen.click(seen.part("diagnose", "Mine: you wrote it"))
    else:
        page.get_by_role("button", name="Fruit, you wrote").click()

    def held() -> bool:
        if first == "picked":
            return seen.slip()[0] == "Mine"
        return page.locator("#beds").get_attribute("data-only") == "yours"

    page.locator("#find summary").click()
    page.locator("#find a").first.focus()
    page.keyboard.press("Escape")
    assert page.locator("#find").get_attribute("open") is None and held()
    assert page.evaluate("document.activeElement.textContent") == "Find a plant"
    page.keyboard.press("Escape")
    assert not held()


def test_the_two_buttons_walk_a_plant(visit: Open) -> None:
    seen = visit(grown(2), PHONE)
    up = seen.page.get_by_role("button", name="Next part")
    down = seen.page.get_by_role("button", name="Previous part")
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
        seen.page.get_by_role("button", name="Next part").click()
    assert seen.slip()[0] == "Section 99"
    box, slip = (seen.page.locator(s).bounding_box() for s in (".part.is", "#slip"))
    assert box and slip and box["y"] >= 0 and box["y"] + box["height"] <= slip["y"]


def test_a_skill_with_nothing_in_it_can_be_chosen(visit: Open) -> None:
    seen = visit([Bed("a", "b", "pea", [planted("bare", [])])])
    seen.find("bare")
    assert seen.slip() == ["bare", "It has no text."]
    seen.page.get_by_role("button", name="Next part").click()
    assert seen.slip() == ["bare", "It has no text."]
    assert seen.wrong == []


def test_each_step_is_announced_once(visit: Open) -> None:
    """The slip is read out when it changes, but for a plant the keyboard moves to: moving there
    already says its name."""
    seen = visit(grown(5))
    live = "document.getElementById('about').ariaLive"
    assert seen.page.evaluate(live) == "polite"
    seen.page.evaluate(
        """() => {
            const told = document.getElementById("about"), h2 = document.getElementById("what");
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


@BOTH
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
    seen.page.get_by_role("button", name="Next leaf").click()
    check()
    seen.page.get_by_role("button", name="See in list").click()
    for words in ("says", "lichen"):
        seen.page.get_by_label("Search every part").fill(words)
        check()
    switch(seen, "Garden")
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
    assert told.get_attribute("tabindex") == "-1"
    seen.page.get_by_role("button", name="Previous part").click()
    assert seen.slip()[0] == "22 parts left out" and told.get_attribute("tabindex") == "0"
    found = Axe().run(seen.page)
    assert found.violations_count == 0, found.generate_report()
    told.evaluate("e => e.scrollTop = 99")
    seen.page.get_by_role("button", name="Previous part").click()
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
        page.get_by_role("button", name="Next part").click()
        assert page.locator("#what").text_content() == re.sub("[\x07\udcff]", "\ufffd", name)
        assert page.locator("#whose span").text_content() == "Came with <svg onload=alert(5)>"
    page.locator("#to-heap").click()
    assert page.locator("#heap a").text_content() == f"{names[0]} cut from {skill.name}"
    page.locator("#heap a").click()
    assert page.locator(".sign h2").text_content() == bad
    page.keyboard.press("Escape")
    page.get_by_role("button", name="List").click()
    page.locator(".skill summary").first.click()
    assert page.locator(".one > summary > span").all_text_contents()[1:3] == [names[1], names[2]]
    page.locator(".one > summary").nth(1).click()
    assert seen.says(".one") == [f"{names[1]} says this."]
    assert page.locator("img, script").count() == 2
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


# What a part says


def test_choosing_a_part_shows_its_words(visit: Open) -> None:
    code = replace(part("Code"), text="Run it:\n```\nls -l\n  # two\n```\n")
    odd = replace(part("file:logo.png", words=None), text=None)
    seen = visit([Bed("a", "b", "tomato", [planted("a", [part("Came"), code, odd])])])
    seen.find("a")
    assert seen.says() == []
    up = seen.page.get_by_role("button", name="Next part")
    up.click()
    assert seen.says() == ["Came says this."] and seen.marked() == []
    up.click()
    assert seen.says() == ["Run it:", "```\nls -l\n  # two\n```"]
    assert seen.page.locator("#says pre").count() == 1
    up.click()
    assert seen.slip()[-1] == "In a. 1 of 1 loose file. It isn't text." and seen.says() == []


def test_an_edited_part_shows_whose_words_are_whose(visit: Open) -> None:
    seen = visit(grown(1))
    seen.find("diagnose")
    for _ in range(3):
        seen.page.get_by_role("button", name="Next part").click()
    ours, theirs = (
        seen.page.get_by_role("button", name=n, exact=True) for n in ("Your version", "As it came")
    )
    assert seen.says() == [ALSO_OUT, "Steps > Reproduce it says this."]
    assert seen.marked() == ["says"]
    assert ours.get_attribute("aria-pressed") == "true"
    theirs.click()
    assert seen.says() == ["Steps > Reproduce it said this."] and seen.marked() == []
    assert seen.taken_out() == ["said"]
    assert [b.get_attribute("aria-pressed") for b in (ours, theirs)] == ["false", "true"]
    ours.click()
    assert seen.marked() == ["says"]


ONLY_OUT = "You only took words out. They're marked under “As it came”."
ALSO_OUT = "You also took words out. They're marked under “As it came”."
LONG = "A line.\n\n" * 9000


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
            "You took words out, farther down than this page shows.",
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
    size: dict,
    before: str,
    text: str,
    note: str | None,
    added: list[str],
    gone: list[str],
) -> None:
    edited = replace(part("Less", "changed"), text=text, before=before)
    seen = visit([Bed("a", "b", "tomato", [planted("a", [edited])])], size)
    seen.click(".part")
    notes = [said for said in seen.says() if "took words out" in said]
    assert notes == ([note] if note else [])
    assert (seen.marked(), seen.taken_out()) == (added, [])
    seen.page.get_by_role("button", name="As it came").click()
    assert (seen.marked(), seen.taken_out()) == ([], gone)
    assert ("You took no words out." in seen.says()) == (note is None)
    if gone:
        line = seen.page.locator("#says del").evaluate(
            "e => getComputedStyle(e).textDecorationLine"
        )
        assert line == "line-through"
    if before.startswith(LONG):
        assert seen.says()[-1] == "This is only the start of the original."


def _in_box(page: Page, words: str) -> bool:
    """Whether some words can be read in the slip, without a scroll."""
    return page.locator("#says :is(mark, del):visible", has_text=words).evaluate(
        """e => { const [mark, box] = [e, document.getElementById("told")]
            .map(n => n.getBoundingClientRect());
            return mark.top >= box.top && mark.bottom <= box.bottom; }"""
    )


@BOTH
def test_a_change_out_of_view_is_one_press_away(visit: Open, size: dict) -> None:
    filler = "".join(f"Line {n} of the steps.\n\n" for n in range(40))
    before = filler + "The old end. " + filler + "Last."
    text = filler + "Mine in the middle. " + filler + "Last. Mine at the end."
    beds = [
        replace(part("Long", "changed"), text=text, before=before),
        replace(part("Short", "changed"), text="One. Two.", before="One."),
    ]
    seen = visit([Bed("a", "b", "tomato", [planted("a", beds)])], size, reduced_motion="reduce")
    page = seen.page
    seen.click('.part[data-what="Long"]')
    on = page.locator("#to-change")
    assert on.inner_text() == "Change below"
    for words in ("Mine in the middle", "Mine at the end", "Mine in the middle"):
        assert not _in_box(page, words)
        there = page.evaluate("scrollY")
        on.evaluate("e => e.click()")
        assert _in_box(page, words) and page.evaluate("scrollY") == there
    page.get_by_role("button", name="As it came").click()
    assert not _in_box(page, "The old end")
    on.focus()
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.activeElement.id == 'told'")
    assert _in_box(page, "The old end")
    page.keyboard.press("Escape")
    seen.click('.part[data-what="Short"]')
    assert seen.marked() == ["Two."] and not page.locator("#to-change").is_visible()


@BOTH
def test_the_list_leads_to_what_is_far_down_in_a_part(visit: Open, size: dict) -> None:
    filler = "".join(f"Line {n} of the steps.\n\n" for n in range(60))
    long = replace(
        part("Long", "changed"),
        text=filler + "Mine. " + filler + "Lichen.",
        before=filler * 2 + "Old. Lichen.",
    )
    seen = visit([Bed("a", "b", "tomato", [planted("a", [long])])], size, reduced_motion="reduce")
    page = seen.page
    switch(seen, "List")
    page.locator(".skill > summary").click()
    page.locator(".one > summary").click()

    def led(kind: str) -> bool:
        page.get_by_role("button", name="Go to the change").click()
        mark = page.locator(f"#list {kind}").bounding_box()
        return bool(mark and 0 < mark["y"] < size["height"])

    assert led("mark")
    page.get_by_role("button", name="As it came").click()
    assert led("del")
    page.get_by_role("button", name="Your version").click()
    page.get_by_label("Search every part").fill("lichen")
    top = "[...CSS.highlights.get('found')][0].getBoundingClientRect().top"
    page.get_by_role("button", name="Go to the first match").wait_for()
    page.evaluate("scrollTo(0, 0)")
    assert page.evaluate(top) > size["height"]
    page.get_by_role("button", name="Go to the first match").click()
    assert 0 < page.evaluate(top) < size["height"]


@BOTH
def test_a_part_opened_near_the_bottom_leads_to_its_change(visit: Open, size: dict) -> None:
    first = [part(f"Part {n}") for n in range(9)]
    text = "".join(f"Line {n} of the steps.\n\n" for n in range(4))
    last = [
        replace(part("Low", "changed"), text=text + "Mine.", before=text),
        part("After"),
    ]
    seen = visit([Bed("a", "b", "tomato", [planted("a", first + last)])], size)
    page = seen.page
    switch(seen, "List")
    page.locator(".skill > summary").click()
    row = page.locator(".one > summary", has_text="Low")
    row.evaluate("e => scrollBy(0, e.getBoundingClientRect().top - innerHeight + 130)")
    box = row.bounding_box()
    assert box
    page.mouse.click(box["x"] + 20, box["y"] + 20)
    to = page.get_by_role("button", name="Go to the change")
    to.wait_for()
    page.get_by_role("button", name="As it came").click()
    to.wait_for(state="hidden")
    assert seen.says("#list .says")[0] == "You took no words out." and seen.wrong == []


@BOTH
def test_changes_along_a_wide_table_are_led_to(visit: Open, size: dict) -> None:
    row = "| " + " | ".join(f"a long cell {n}" for n in range(30)) + " |"
    table = f"{row}\n|{'---|' * 30}\n{row}"
    text = table.replace("cell 0", "first", 1).replace("cell 15", "middle", 1)
    text = text.replace("cell 29", "last", 1) + "\n\nUnder it."
    edited = replace(part("Table", "changed"), text=text, before=table)
    seen = visit([Bed("a", "b", "tomato", [planted("a", [edited])])], size, reduced_motion="reduce")
    seen.click(".part")
    page, box = seen.page, seen.page.locator("#says .table:visible").bounding_box()
    assert box
    for way, word in [("right", "middle"), ("right", "last"), ("left", "first")] * 2:
        page.get_by_role("button", name=f"Change to the {way}").press("Enter")
        mark = page.locator("#says mark", has_text=word).bounding_box()
        assert mark and box["x"] <= mark["x"] < box["x"] + box["width"]
    assert seen.wrong == []


@BOTH
def test_no_change_is_offered_where_none_is_marked(visit: Open, size: dict) -> None:
    row = "| " + " | ".join(f"a long cell {n}" for n in range(30)) + " |"
    table = f"{row}\n|{'---|' * 30}\n{row}"
    text = table.replace("cell 0", "cell 0 mine", 1).replace("cell 29", "cell 29 mine", 1)
    edited = replace(part("Table", "changed"), text=text, before=table)
    seen = visit([Bed("a", "b", "tomato", [planted("a", [edited])])], size, reduced_motion="reduce")
    seen.click(".part")
    to = seen.page.locator("#to-change")
    to.wait_for()
    seen.page.get_by_role("button", name="As it came").click()
    to.wait_for(state="hidden")
    seen.page.get_by_role("button", name="Your version").click()
    to.wait_for()
    assert seen.wrong == []


STYLED = """# A **title**

Some **bold**, *italic*, ***both*** and __more__ words, a snake_case_name, 2 * 3 * 4.

- in `a **b** c` an [address](https://example.com/a_b_c) and \\*no style\\*
1. ``a ` b`` and *open
> said by **another**"""


@BOTH
@pytest.mark.parametrize("where", ["#says", "#list .says"])
def test_markup_is_styled_and_every_character_stays(visit: Open, size: dict, where: str) -> None:
    styled = replace(part("Styled"), text=STYLED)
    seen = visit([Bed("a", "b", "tomato", [planted("a", [styled])])], size)
    seen.click(".part")
    if where != "#says":
        seen.page.get_by_role("button", name="List", exact=True).click()

    def looking(look: str) -> list[str]:
        return seen.page.locator(f"{where} .{look}:not(.faint)").all_text_contents()

    assert seen.page.locator(f"{where} .words").text_content() == STYLED
    assert looking("bold") == [" A ", "title", "bold", "both", "more", "another"]
    assert looking("italic") == ["italic", "both"]
    assert looking("code") == ["a **b** c", "a ` b"]
    faint = seen.page.locator(f"{where} .faint").all_text_contents()
    assert "".join(faint) == "#****************____-``[](https://example.com/a_b_c)1.````>****"
    assert seen.page.locator(f"{where} .words a").count() == 0
    assert seen.wrong == []


@BOTH
@pytest.mark.parametrize("ends", ["| ", ""])
def test_a_wide_table_scrolls_in_a_box_of_its_own(visit: Open, size: dict, ends: str) -> None:
    rows = [" | ".join(f"{word} {i}" * 6 for i in range(9)) for word in ("name", "value")]
    table = "\n".join(ends + row for row in [rows[0], " | ".join(["---"] * 9), rows[1]])
    wide = replace(part("Wide"), text=f"Look:\n\n{table}\n")
    seen = visit([Bed("a", "b", "tomato", [planted("a", [wide])])], size)
    seen.click(".part")
    box = seen.page.get_by_role("region", name="Table")
    assert box.inner_text() == table
    assert box.evaluate("e => e.scrollWidth > e.clientWidth && e.tabIndex == 0")
    line = "e => e.clientHeight < 5 * parseFloat(getComputedStyle(e).lineHeight)"
    assert box.evaluate(line), "a row takes more than one line"
    box.focus()
    seen.page.keyboard.press("ArrowRight")
    seen.page.wait_for_function("() => document.activeElement.scrollLeft > 0")
    assert seen.page.evaluate("document.documentElement.scrollWidth <= innerWidth")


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
    seen = visit([Bed("a", "b", "tomato", [planted("a", [replace(part("Odd"), text=text)])])])
    began = seen.page.evaluate("performance.now()")
    seen.click(".part")
    took = seen.page.evaluate(
        "began => { document.body.offsetHeight; return performance.now() - began }", began
    )
    assert took < 3000
    assert seen.page.locator("#says .words").text_content() == text.rstrip()
    assert seen.page.locator("#says :is(img, script, a)").count() == 0
    assert (seen.wrong, seen.asked[1:]) == ([], [])


def test_a_part_written_nearly_anew_is_not_marked_all_over(visit: Open) -> None:
    text = "Water twice a week, never at noon, and not in the rain.\n\nThe end.\n"
    anew = replace(part("Anew", "changed"), text=text, before="Keep it dry.\n\nThe end.\n")
    seen = visit([Bed("a", "b", "tomato", [planted("a", [anew])])])
    seen.click(".part")
    assert seen.says() == ["You wrote nearly all of this anew.", text.strip()]
    assert seen.marked() == []


def _changed(key: str, original: str, text: str | None, before: str) -> Part:
    return Part(key, "changed", original, 3, text, before)


@pytest.mark.parametrize(
    ("changed", "said"),
    [
        (
            _changed("A > New", "A > Old", "Same.", "Same."),
            ["You changed only its heading. It was “Old”.", "Same."],
        ),
        (_changed("New", "New", "Same.", "Same."), ["You changed only its heading.", "Same."]),
        (
            _changed("New", "New", "One.\n\nTwo.", "One.\nTwo."),
            ["You changed only its spacing.", "One.\n\nTwo."],
        ),
        (
            _changed("file:b.md", "file:a.md", "Same it is.", "Same it was."),
            [ALSO_OUT, "Its name was “a.md”.", "Same it is."],
        ),
        (_changed("file:a.md", "file:a.md", None, "It was text."), []),
    ],
)
def test_what_else_an_edit_was(visit: Open, changed: Part, said: list[str]) -> None:
    seen = visit([Bed("a", "b", "tomato", [planted("a", [changed])])])
    seen.click(".part")
    assert seen.says() == said and seen.wrong == []


def test_what_was_left_out_can_be_read(visit: Open) -> None:
    bare = replace(part("Bare", "gone"), text="")
    parts = [part("Came"), part("Old", "gone"), bare]
    seen = visit([Bed("a", "b", "tomato", [planted("a", parts)])], reduced_motion="reduce")
    seen.click(".part[data-owner=gone]")
    both = ["Old", "Old says this.", "Bare", "It has no words of its own."]
    assert seen.slip()[0] == "2 parts left out" and seen.says() == both
    seen.page.locator("#heap summary").click()
    seen.page.get_by_role("link", name="Old, from a").click()
    assert seen.slip()[0] == "Old" and seen.says() == ["Old says this."]


def test_a_part_too_long_for_the_page_says_where_the_rest_is(visit: Open) -> None:
    long = replace(part("file:docs/long.md"), text="A line.\n\n" * 9000)
    seen = visit([Bed("a", "b", "tomato", [planted("a", [long])])])
    seen.click(".part")
    assert seen.says()[-1] == (
        "This is only the start of it. The rest is in docs/long.md, in the skill's folder."
    )


# The same skills as a list


def views(seen: Visit) -> str:
    [pressed] = seen.page.locator("#views [aria-pressed=true]").all_text_contents()
    return pressed


@SCREEN
def test_the_list_has_every_skill_and_every_part(visit: Open, screen: tuple[int, int]) -> None:
    beds = grown(2, 3)
    seen = visit(beds, {"width": screen[0], "height": screen[1]}, reduced_motion="reduce")
    page = seen.page
    assert views(seen) == "Garden" and not page.locator("#list").is_visible()
    page.get_by_role("button", name="List").click()
    assert views(seen) == "List" and page.title() == "Your skills"
    for gone in ("#beds", "#slip", "#heap", "#read", "#find", "#to-heap"):
        assert not page.locator(gone).is_visible()
    assert page.locator("h1").inner_text() == "Your skills"
    assert page.locator(".source h2").all_text_contents() == [bed.title for bed in beds]
    for source, bed in zip(page.locator(".source").all(), beds, strict=True):
        assert source.locator(".skill > summary b").all_text_contents() == [
            p.name for p in bed.plants
        ]
    page.locator(".skill > summary").first.click()
    rows = page.locator(".skill").first.locator(".one > summary")
    assert [" ".join(row.split()) for row in rows.all_text_contents()] == [
        "Name and description 120 words Came with it",
        "Steps 120 words Came with it",
        "Reproduce it 120 words You edited",
        "Old Left out",
        "Mine 120 words You wrote",
        "After 120 words Came with it",
        "Minimise Left out",
        "Post-mortem Left out",
        "references/a.md 120 words Came with it",
        "references/b.md 120 words You wrote",
    ]
    for button in page.locator("#list > .choice button, #views button").all():
        spot = button.bounding_box()
        assert spot and button.evaluate(
            "(b, [x, y]) => b.contains(document.elementFromPoint(x, y))",
            [spot["x"] + spot["width"] / 2, spot["y"] + spot["height"] / 2],
        )
    rows.nth(2).click()
    assert seen.says(".one") == [ALSO_OUT, "Steps > Reproduce it says this."]
    assert seen.marked(".one") == ["says"]
    rows.nth(3).click()
    assert seen.says(".one")[2:] == ["Steps > Old says this."]
    assert page.evaluate("document.documentElement.scrollWidth") <= screen[0]
    found = Axe().run(page)
    assert found.violations_count == 0, found.generate_report()
    assert seen.wrong == []


def test_the_list_can_show_only_one_kind(visit: Open) -> None:
    seen = visit(grown(2, 1))
    page = seen.page
    page.get_by_role("button", name="List").click()
    kinds = page.locator("#list > .choice button")
    assert kinds.all_text_contents()[2:] == ["You edited (1)", "You wrote (2)", "Left out (3)"]
    page.get_by_role("button", name="Left out (3)").click()
    page.wait_for_function("() => document.querySelector('.one')")
    assert page.locator(".skill:visible").count() == 1
    shown = page.locator(".one:visible > summary > span").all_text_contents()
    assert shown == ["Old", "Minimise", "Post-mortem"]
    page.get_by_role("button", name="All parts").click()
    assert page.locator(".skill:visible").count() == 3
    assert page.locator(".one:visible").count() == 0


def _sought() -> list[Bed]:
    first = "Write the test\nfirst, always. Then write the TEST first again.\n"
    odd = "Use `.*` or <b>.\n"
    return [
        Bed(
            "a",
            "b",
            "tomato",
            [
                planted("tdd", [replace(part("Red"), text=first), replace(part("Odd"), text=odd)]),
                planted(
                    "own",
                    [
                        replace(part("Rule", "yours"), text="I write the test first."),
                        replace(part("Edited", "changed"), text="Now.", before="Only then."),
                        replace(part("Gone", "gone"), text="It said lichen."),
                    ],
                ),
            ],
        ),
        Bed("c", "d", "pea", [planted("other", [part("Write the test first")])]),
    ]


def _listed(seen: Visit) -> list[str]:
    return seen.page.locator(".one:visible > summary > span").all_text_contents()


@BOTH
def test_the_list_can_be_searched(visit: Open, size: dict) -> None:
    seen = visit(_sought(), size)
    page = seen.page
    switch(seen, "List")
    page.locator(".skill > summary").nth(1).click()
    page.locator(".one > summary", has_text="Edited").click()
    before = (_listed(seen), reading(seen))
    field, said = page.get_by_label("Search every part"), page.locator("#list [role=status]")
    field.fill("write the test first")
    assert _listed(seen) == ["Red", "Rule", "Write the test first"]
    kinds = page.locator("#list [data-whose]").all_inner_texts()
    assert kinds == [
        "All parts",
        "Came with it (2)",
        "You edited (0)",
        "You wrote (1)",
        "Left out (0)",
    ]
    assert page.locator(".source:visible").count() == 2
    assert said.inner_text() == "3 parts in 3 skills hold “write the test first”."
    page.locator(".one > summary", has_text="Red").click()
    page.wait_for_function("() => CSS.highlights.get('found')?.size == 2")
    found = page.evaluate("[...CSS.highlights.get('found')].map(String)")
    assert found == ["Write the test first", "write the TEST first"]
    page.get_by_role("button", name="You wrote (1)").click()
    assert _listed(seen) == ["Rule"]
    assert said.inner_text() == "1 part in 1 skill holds “write the test first”."
    page.get_by_role("button", name="All parts").click()
    field.fill("")
    assert (_listed(seen), reading(seen)) == before
    page.wait_for_function("() => CSS.highlights.get('found').size == 0")
    assert seen.wrong == []


@BOTH
@pytest.mark.parametrize(
    ("text", "listed"),
    [
        pytest.param(".*", ["Odd"], id="a-pattern"),
        pytest.param("<b>", ["Odd"], id="a-tag"),
        pytest.param("lichen", ["Gone"], id="left-out"),
        pytest.param("Only then", [], id="only-in-the-original"),
        pytest.param("n[o", [], id="an-open-bracket"),
    ],
)
def test_a_search_reads_what_was_typed(
    visit: Open, size: dict, text: str, listed: list[str]
) -> None:
    seen = visit(_sought(), size)
    page = seen.page
    switch(seen, "List")
    field = page.get_by_label("Search every part")
    field.fill(text)
    assert _listed(seen) == listed
    if not listed:
        nothing = page.locator("#list [role=status]")
        assert nothing.inner_text() == f"Nothing holds “{text}”."
        page.get_by_role("button", name="You wrote (0)").click()
        assert nothing.inner_text() == f"Nothing under “You wrote” holds “{text}”."
        page.get_by_role("button", name="All parts").click()
        page.get_by_role("button", name="Clear the search").click()
        assert field.input_value() == "" and field.evaluate("e => e === document.activeElement")
    field.fill("   ")
    assert page.locator(".skill:visible").count() == 3 and _listed(seen) == []
    assert not page.locator("#list [role=status]").is_visible()


def test_a_kind_pressed_during_a_search_outlives_it(visit: Open) -> None:
    seen = visit(_sought())
    page = seen.page
    switch(seen, "List")
    field = page.get_by_label("Search every part")
    field.fill("test")
    page.get_by_role("button", name="You wrote (1)").click()
    field.fill("")
    assert _listed(seen) == ["Rule"]
    page.get_by_role("button", name="All parts").click()
    assert _listed(seen) == [] and page.locator(".skill:visible").count() == 3


def test_going_to_a_part_the_search_hides_ends_the_search(visit: Open) -> None:
    seen = visit(_sought(), reduced_motion="reduce")
    switch(seen, "List")
    field = seen.page.get_by_label("Search every part")
    field.fill("lichen")
    switch(seen, "Garden")
    seen.click('.part[data-what="Red"]')
    seen.page.get_by_role("button", name="See in list").click()
    assert reading(seen) == ["Red"] and field.input_value() == ""


def test_a_kind_pressed_again_during_a_search_keeps_what_was_open(visit: Open) -> None:
    seen = visit(_sought())
    page = seen.page
    switch(seen, "List")
    page.locator(".skill > summary").nth(2).click()
    edited = page.get_by_role("button", name="You edited (1)")
    everything = page.get_by_role("button", name="All parts")
    edited.click()
    page.get_by_label("Search every part").fill("now")
    everything.click()
    edited.click()
    page.get_by_label("Search every part").fill("")
    assert _listed(seen) == ["Edited"]
    everything.click()
    assert _listed(seen) == ["Write the test first"]


def test_the_button_that_opens_every_part_says_what_it_does(visit: Open) -> None:
    seen = visit(_sought())
    page = seen.page
    switch(seen, "List")
    page.locator(".skill > summary").first.click()
    page.get_by_role("button", name="Open every part").click()
    page.get_by_role("button", name="Close every part").wait_for()
    page.locator(".one > summary").first.click()
    page.get_by_role("button", name="Open every part").click()
    page.get_by_role("button", name="Close every part").click()
    page.get_by_role("button", name="Open every part").wait_for()
    assert page.locator(".one[open]").count() == 0


@pytest.mark.parametrize("width", [1160, 1280, 1920])
def test_the_switch_covers_nothing_of_the_list(visit: Open, width: int) -> None:
    seen = visit(grown(3, 2), {"width": width, "height": 800})
    switch(seen, "List")
    views = seen.page.locator("#views").bounding_box()
    row = seen.page.locator(".source").first.bounding_box()
    assert views and row and row["x"] + row["width"] < views["x"]


@pytest.mark.parametrize("width", [390, 1280, 1920])
def test_the_switch_stays_put_when_it_is_pressed(visit: Open, width: int) -> None:
    seen = visit(grown(3, 2), {"width": width, "height": 800})
    views = seen.page.locator("#views")
    before = views.bounding_box()
    switch(seen, "List")
    after = views.bounding_box()
    assert before and after and abs(before["x"] - after["x"]) < 2


def test_a_part_picked_on_the_heap_is_the_one_opened_in_the_list(visit: Open) -> None:
    gone = [part("First", "gone"), part("Second", "gone")]
    seen = visit([Bed("a", "b", "tomato", [planted("a", [part("Kept"), *gone])])])
    seen.page.locator("#heap summary").click()
    seen.page.locator("#heap a", has_text="Second").click()
    seen.page.get_by_role("button", name="See in list").click()
    assert reading(seen) == ["Second"]


def test_a_renamed_heading_with_no_words_gives_its_old_name(visit: Open) -> None:
    renamed = replace(part("Now", "changed"), text="", before="", original="Then")
    seen = visit([Bed("a", "b", "tomato", [planted("a", [renamed])])])
    seen.click(".part")
    assert seen.page.get_by_text("You changed only its heading. It was “Then”.").is_visible()


def switch(seen: Visit, name: str) -> None:
    seen.page.get_by_role("button", name=name, exact=True).click()


def reading(seen: Visit) -> list[str]:
    return seen.page.locator(".one[open] > summary > span").all_text_contents()


def test_the_other_view_opens_on_what_was_being_read(visit: Open) -> None:
    seen = visit(grown(3, 2, 12), PHONE, reduced_motion="reduce")
    page = seen.page
    seen.click(seen.part("diagnose", "Mine: you wrote it"))
    page.get_by_role("button", name="See in list").click()
    assert reading(seen) == ["Mine"]
    row = page.locator(".one[open]")
    assert row.evaluate("e => e.contains(document.activeElement)")
    box, head = row.bounding_box(), page.locator(".skill[open] > summary").bounding_box()
    assert box and head and head["y"] + head["height"] <= box["y"] < PHONE["height"] / 2
    page.locator(".skill[open] .one > summary").nth(7).click()  # Post-mortem, left out
    switch(seen, "Garden")
    assert seen.chosen() == "diagnose" and seen.slip()[0] == "2 parts left out"
    for _ in range(2):  # there and back changes nothing
        switch_in_garden(seen)
        assert reading(seen) == ["Mine", "Post-mortem"]
        switch(seen, "Garden")
        assert seen.slip()[0] == "2 parts left out"
    page.keyboard.press("Escape")
    switch_in_garden(seen)
    switch(seen, "Garden")
    assert seen.chosen() is None and seen.wrong == []


def switch_in_garden(seen: Visit) -> None:
    seen.page.evaluate("scrollTo(0, 0)")
    switch(seen, "List")


def test_a_part_opened_among_one_kind_is_the_one_the_garden_shows(visit: Open) -> None:
    seen = visit(grown(2, 1), reduced_motion="reduce")
    page = seen.page
    switch(seen, "List")
    page.get_by_role("button", name="You wrote (2)").click()
    page.locator(".one:visible > summary").first.click()
    switch(seen, "Garden")
    assert seen.slip()[0] == "Mine"
    switch_in_garden(seen)
    assert page.locator(".one:visible").count() == 2  # still only those
    switch(seen, "Garden")
    seen.click(seen.part("skill-1", "Part 1: came with x"))
    switch_in_garden(seen)  # it isn't one of that kind, so all are listed again
    assert reading(seen) == ["Mine", "Part 1"]


def test_a_whole_skill_can_be_opened_and_closed(visit: Open) -> None:
    seen = visit([Bed("a", "b", "tomato", [planted("huge", HUGE), planted("next", DIAGNOSE)])])
    page = seen.page
    switch(seen, "List")
    page.locator(".skill > summary").first.click()
    page.get_by_role("button", name="Open every part").click()
    assert len(reading(seen)) == len(HUGE)
    assert "Section 50 says this." in seen.says(".one")
    page.locator(".one").nth(60).scroll_into_view_if_needed()
    head = page.locator(".skill > summary").first
    box = head.bounding_box()
    assert box and 0 <= box["y"] < 80  # it stays at the top while its parts go by
    head.click()
    box = head.bounding_box()
    assert box and 0 <= box["y"] < LAPTOP["height"] and not reading_visible(page)
    head.click()
    page.get_by_role("button", name="Close every part").click()
    assert reading(seen) == []


def reading_visible(page: Page) -> int:
    return page.locator(".one:visible").count()


def test_the_view_is_remembered(visit: Open) -> None:
    seen = visit(grown(2))
    seen.page.get_by_role("button", name="List").click()
    seen.page.reload()
    assert views(seen) == "List" and seen.page.locator("#list").is_visible()
    seen.page.get_by_role("button", name="Garden", exact=True).click()
    seen.page.reload()
    assert views(seen) == "Garden" and seen.page.locator("#beds").is_visible()


def test_a_browser_that_keeps_nothing_still_has_both_views(visit: Open, tmp_path: Path) -> None:
    seen = visit(grown(1))
    seen.page.add_init_script(
        "Object.defineProperty(window, 'localStorage', {get() { throw new Error('no') }})"
    )
    seen.page.reload()
    assert views(seen) == "Garden"
    seen.page.get_by_role("button", name="List").click()
    assert views(seen) == "List" and seen.wrong == []


def test_a_skill_with_nothing_in_it_is_on_the_list(visit: Open) -> None:
    seen = visit([Bed("a", "b", "pea", [planted("bare", [])])])
    seen.page.get_by_role("button", name="List").click()
    seen.page.locator(".skill summary").click()
    assert seen.says(".parts") == ["It has no text."]
