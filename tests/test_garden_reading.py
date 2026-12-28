"""A part's words as the page shows them: in blocks, with the person's told from the others."""

import time
from collections import Counter

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from compostskills.garden.reading import MOST, Block, original, reading


def blocks(text: str, before: str | None = None, key: str = "Steps") -> list[tuple[str, list]]:
    return [(b.kind, b.runs) for b in reading(key, text, before).blocks]


def test_a_paragraph_loses_the_breaks_that_wrap_it() -> None:
    text = "One line\nand the next.\n\n- an item\n  that goes on\n- another\n1. first\n\nEnd.\n"
    shown = "One line and the next.\n\n- an item that goes on\n- another\n1. first\n\nEnd."
    assert blocks(text) == [("prose", [shown])]


@pytest.mark.parametrize(
    "text",
    [
        "| a | b |\nafter",
        "a | b\n---\nafter",
        "> quoted\n> more",
        "# A title\nafter",
        "a break here  \nnext",
        "a break here\\\nnext",
        "one\n---\ntwo",
        "<details>\nthere",
    ],
)
def test_other_line_breaks_stay(text: str) -> None:
    assert blocks(text, key="file:notes.md") == [("prose", [text])]


def test_code_is_a_block_of_its_own_as_it_was_typed() -> None:
    text = "Run it:\n````sh\nls \\\n  -l\n```\n````\nThen\nstop."
    assert blocks(text) == [
        ("prose", ["Run it:"]),
        ("code", ["````sh\nls \\\n  -l\n```\n````"]),
        ("prose", ["Then stop."]),
    ]
    assert blocks("a\nb\n", key="file:x/run.sh") == [("code", ["a\nb"])]
    assert blocks("---\nname: x\nuse: y\n---\n", key="frontmatter") == [
        ("plain", ["name: x\nuse: y"])
    ]


@pytest.mark.parametrize(
    ("key", "shown"),
    [
        ("file:requirements.txt", [("plain", ["requests==2.0\nflask>=1\nnumpy"])]),
        (
            "file:agents/a.md",
            [("plain", ["---\nname: x\nuse: y\n---"]), ("prose", ["\nWords."])],
        ),
        ("Steps", [("prose", ["Then run\n\n    npm install\n    npm test\n\nand stop."])]),
        ("Steps", [("prose", ["---\nnot settings: it never ends"])]),
    ],
)
def test_lines_that_are_no_paragraph_stay_apart(key: str, shown: list) -> None:
    assert blocks("\n".join(run for _, [run] in shown), key=key) == shown


@pytest.mark.parametrize(
    "table",
    [
        pytest.param("| a | b |\n| - | - |\n| c | d |", id="bars-at-the-ends"),
        pytest.param("a | b\n:-- | --:\nc | d", id="no-bars-at-the-ends"),
        pytest.param("| a \\| b |\n|---|\n| c |", id="a-bar-that-is-no-edge"),
    ],
)
def test_a_table_keeps_its_rows(table: str) -> None:
    assert blocks(f"Both of\nthem:\n{table}\n\nThe\nend.") == [
        ("prose", ["Both of them:"]),
        ("table", [table]),
        ("prose", ["\nThe end."]),
    ]


def test_a_fence_can_stand_on_an_item() -> None:
    text = "1. ```sh\n   ls\n   pwd\n   ```\n2. Then\n   stop."
    assert blocks(text) == [
        ("code", ["1. ```sh\n   ls\n   pwd\n   ```"]),
        ("prose", ["2. Then stop."]),
    ]


def test_what_the_person_put_in_is_told_from_the_rest() -> None:
    was = "Walk to the end\nof the garden.\n\nLook under the third pot.\n\nCome back.\n"
    now = "Walk to the end of\nthe garden.\n\nLook under the big blue pot.\n\nSit.\n\nCome back.\n"
    assert blocks(now, was) == [
        (
            "prose",
            ["Walk to the end of the garden.\n\nLook under the ", "big blue", " pot.\n\n"]
            + ["Sit.", "\n\nCome back."],
        )
    ]


def test_words_that_were_only_taken_out_leave_no_mark() -> None:
    assert blocks("One two four.", "One two three four.") == [("prose", ["One two four."])]
    assert blocks("", "All of it.") == []
    fuller = "Keep them damp and out the of and the of wind until May."
    kept = "Keep them damp and out of the wind until May."
    assert blocks(kept, fuller) == [("prose", [kept])]


_FOUR = [
    "Open the file and read it.",
    "Write a test for the bug.",
    "Fix the bug, then run it.",
    "Tell the team what changed.",
]


def test_a_rule_taken_out_marks_none_of_the_words_around_it() -> None:
    before = "\n\n---\n\n".join(_FOUR)
    now = before.replace("\n\n---", "", 1)
    assert all(len(runs) == 1 for _, runs in blocks(now, before))
    assert "".join(taken_out(before, now)).strip() == "---"


def test_a_longer_paragraph_among_rewritten_ones_keeps_its_words() -> None:
    before = "\n\n".join(["Run the full test suite before you push.", *_FOUR[:2]])
    now = (
        "Run the full test suite before you push. Fix failures now.\n\n"
        "Commit whatever passed today, however small.\n\nNever deploy after five o'clock."
    )
    [(_, runs)] = blocks(now, before)
    assert runs[0] == "Run the full test suite before you push. "
    assert runs[1].rstrip(".") == "Fix failures now"


@pytest.mark.parametrize("beside", ["{joined}\n\n{added}", "{added}\n\n{joined}"])
def test_short_paragraphs_that_joined_stay_unmarked_beside_an_added_one(beside: str) -> None:
    before = "Run the tests.\n\nFix what fails.\n\n" + _FOUR[3]
    added = "Ask before you push anything."
    now = beside.format(joined="Run the tests. Fix what fails.", added=added) + "\n\n" + _FOUR[3]
    [(_, runs)] = blocks(now, before)
    assert runs[1::2] == [added]
    assert taken_out(before, now) == []


def test_blank_lines_dont_make_a_text_too_long_to_compare() -> None:
    steps = [f"Step {n} says to do thing {n}. Then rest a bit." for n in range(900)]
    before = "\n\n".join(steps)
    now = before.replace("thing 2. Then rest a bit.", "thing 2.", 1)
    [(_, runs)] = blocks(now, before)
    assert len(runs) == 1
    assert taken_out(before, now) == ["Then rest a bit."]


def taken_out(before: str, now: str, key: str = "Steps") -> list[str]:
    return [run for b in original(key, before, key, now).blocks for run in b.runs[1::2]]


@pytest.mark.parametrize(
    ("before", "now", "gone"),
    [
        pytest.param("One. Two. Three.", "One. Three.", ["Two."], id="a-sentence-between-two"),
        pytest.param("One. Two.", "One.", ["Two."], id="the-last-sentence"),
        pytest.param("One. Two.", "Two.", ["One."], id="the-first-sentence"),
        pytest.param("A.\n\nB b.\n\nC.", "A.\n\nC.", ["B b."], id="a-paragraph"),
        pytest.param(
            "Dry, and out of the wind.", "Dry.", [", and out of the wind"], id="most-of-it"
        ),
        pytest.param("a b a b c", "a b c", ["a b"], id="words-said-twice"),
        pytest.param("Dry.", "Keep it dry. Dry.", [], id="words-only-added"),
        pytest.param(
            "Keep them damp and out of the wind until May.",
            "Keep them damp and out the of and the of wind until May.",
            [],
            id="common-words-only-added",
        ),
        pytest.param("One. Two.", "One. Six.", ["Two"], id="a-word-for-a-word"),
        pytest.param(
            "Old. Two. Three. Four. Five. Old",
            "New. Two. Four. Five. New",
            ["Old", "Three.", "Old"],
            id="a-sentence-between-two-other-changes",
        ),
        pytest.param(
            "Keep them damp. Never dry.\n\nThe wind is what kills them in May.",
            "Keep them damp.\nThe wind is what kills them in May.\n\nAsk me before you water.",
            ["Never dry."],
            id="a-sentence-and-the-break-after-it",
        ),
        pytest.param(
            "Read it all first, " + "".join(f"a{n}, " for n in range(60)) + "read it all first, z",
            "".join(f"a{n}, " for n in range(60)) + "read it all first, z",
            ["Read it all first,"],
            id="an-item-of-a-long-row",
        ),
        pytest.param(
            "Keep them damp and out of the wind.",
            "Water twice a week, never at noon of a day.",
            ["Keep them damp and out of the wind."],
            id="a-line-written-anew",
        ),
        pytest.param(
            "cafe\N{COMBINING ACUTE ACCENT} x",
            "x",
            ["cafe\N{COMBINING ACUTE ACCENT}"],
            id="an-accent-stays-on-its-letter",
        ),
        pytest.param("All of it.", "", ["All of it."], id="everything"),
        pytest.param(
            "Keep it dry, out of the wind, away from the cat and in the dark.",
            "Keep it dry. Always.",
            [", out of the wind, away from the cat and in the dark"],
            id="most-of-it-and-a-word-added",
        ),
        pytest.param(
            "One. Take the pots in before it gets cold at night.",
            "One. Two.",
            ["Take the pots in before it gets cold at night"],
            id="a-long-sentence-for-a-short-one",
        ),
        pytest.param(
            "Dry. " + " ".join(f"word{n}" for n in range(900)),
            " ".join(f"word{n}" for n in range(900)),
            ["Dry."],
            id="a-sentence-of-a-very-long-paragraph",
        ),
    ],
)
def test_what_the_person_took_out_is_told_from_the_rest(
    before: str, now: str, gone: list[str]
) -> None:
    assert taken_out(before, now) == gone


def test_words_taken_out_past_the_page_are_spoken_of() -> None:
    long = "".join(f"line {i}\n\n" for i in range(9000))
    past = original("Steps", long + "The end.\n", "Steps", long)
    assert (past.cut, past.more, taken_out(long + "The end.\n", long)) == (True, True, [])
    here = original("Steps", "Start.\n\n" + long, "Steps", long)
    assert (here.cut, here.more) == (True, False)
    assert taken_out("Start.\n\n" + long, long) == ["Start."]
    added = original("Steps", long, "Steps", long + "The end.\n")
    assert (added.cut, added.more) == (True, False)


def test_a_line_emptied_or_renumbered_is_told_line_by_line() -> None:
    assert blocks("- a\n\n- c", "- a\n- b\n- c") == [("prose", ["- a\n\n- c"])]
    was = "- one old thing\n- two old things\n- three old things"
    assert blocks(was.replace("old", "new"), was) == [
        ("prose", ["- one ", "new", " thing\n- two ", "new", " things\n- three ", "new", " things"])
    ]


def test_a_line_written_anew_is_marked_whole() -> None:
    was, now = "Keep them damp and out of the wind.", "Water twice a week, never at noon of a day."
    assert blocks(now, was) == [("prose", ["", now])]


def test_a_changed_line_of_code_is_marked_inside_its_block() -> None:
    was, now = "```\nls -l\necho hi there\n```", "```\nls -l\necho hi you\n```"
    assert blocks(now, was) == [("code", ["```\nls -l\necho hi ", "you", "\n```"])]


def test_a_very_long_part_is_cut() -> None:
    lines = "\n".join(f"line {i}" for i in range(9000))
    told = reading("file:a.txt", lines.replace("\n", "\n\n"))
    [block] = told.blocks
    assert (
        told.cut and len(block.runs[0]) <= MOST and block.runs[0].startswith("line 0\n\nline 1\n")
    )
    [block] = reading("Steps", "First.\n" + "x" * MOST).blocks
    assert len(block.runs[0]) > MOST - 9
    one = reading("Steps", "x" * (MOST + 9))
    assert one.cut and one.blocks == [Block("prose", ["x" * MOST])]
    assert not reading("Steps", "x" * MOST).cut


@pytest.mark.parametrize("line", ["same\n\n", "a b " * 3 + "\n"])
def test_long_and_repetitive_texts_are_quick(line: str) -> None:
    was, now = line * 4000 + "old\n", line * 4000 + "new\n"
    began = time.monotonic()
    reading("file:a.sh", now, was)
    reading("file:a.sh", now.replace("\n", " "), was.replace("\n", " "))
    original("file:a.sh", was, "file:a.sh", now)
    reading("Steps", "a | b\n" + " " * MOST)
    assert time.monotonic() - began < 3


def test_a_long_list_with_every_item_edited_is_quick() -> None:
    was = "".join(f"- the item {i} is old and goes on for a while\n" for i in range(900))
    began = time.monotonic()
    [block] = reading("Steps", was.replace("old", "new") + "- one more\n", was).blocks
    reading("file:a.txt", "x\n" * 200_000)
    assert len(block.runs) > 3 and time.monotonic() - began < 3


def test_a_long_row_with_every_value_changed_is_quick() -> None:
    def rows(value: str) -> str:
        return "".join(", ".join(f"{value}{n}" for n in range(430)) + "\n" for _ in range(12))

    began = time.monotonic()
    reading("file:a.csv", rows("new"), rows("old"))
    original("file:a.csv", rows("old"), "file:a.csv", rows("new"))
    assert time.monotonic() - began < 3


_TEXT = st.text(st.sampled_from("ab \n`#-|>\\\t"), max_size=60)
_LINES = st.lists(st.sampled_from(["", "- a", "- b b", "words of it", "    x", "```"]), max_size=8)


@settings(max_examples=300, deadline=None)
@given(now=_TEXT, was=st.none() | _TEXT, key=st.sampled_from(["Steps", "file:a.py", "file:b.txt"]))
def test_no_word_is_lost_or_moved(now: str, was: str | None, key: str) -> None:
    told = reading(key, now, was)
    shown = "\n".join("".join(b.runs) for b in told.blocks)
    assert shown.split() == now.split()
    assert all(all(b.runs[1:]) for b in told.blocks)
    assert not told.cut
    for b, after in zip(told.blocks, told.blocks[1:], strict=False):
        assert b.kind != after.kind
    if was == now or was is None:
        assert all(len(b.runs) == 1 for b in told.blocks)


@pytest.mark.parametrize(("before", "now"), [("a\n    \nb", "a\n\nb"), ("a\n\nb", "a\n    \nb")])
def test_a_line_of_only_spaces_can_be_emptied(before: str, now: str) -> None:
    key = "file:a.py"
    assert (blocks(now, before, key), taken_out(before, now, key)) == ([("code", [now])], [])


@pytest.mark.parametrize(
    ("now", "more"),
    [("the pot, daily", False), ("the pot", True)],
    ids=["a-comma-added", "a-word-out"],
)
def test_words_are_only_said_to_be_gone_farther_down_when_they_are(now: str, more: bool) -> None:
    long = "".join(f"- Step {n}, out in the garden.\n" for n in range(1500))
    assert original("Steps", long + "the pot daily", "Steps", long + now).more == more


@settings(max_examples=300, deadline=None)
@given(now=_TEXT, was=_TEXT)
def test_what_is_left_of_the_original_is_in_the_edit(now: str, was: str) -> None:
    blocks = original("file:a.txt", was, "file:a.txt", now).blocks
    assert "\n".join("".join(b.runs) for b in blocks).split() == was.split()
    kept = Counter("".join(run for b in blocks for run in b.runs[::2]))
    assert not {c: n for c, n in (kept - Counter(now)).items() if not c.isspace()}


@given(now=_LINES, was=_LINES)
def test_any_change_of_lines_can_be_read(now: list[str], was: list[str]) -> None:
    told = reading("Steps", "\n".join(now), "\n".join(was))
    assert "".join("".join(b.runs) for b in told.blocks).split() == " ".join(now).split() or now
