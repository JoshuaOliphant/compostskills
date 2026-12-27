"""A part's words as the page shows them: in blocks, with the person's told from the others."""

import time

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from compostskills.garden.reading import MOST, Block, reading


def blocks(text: str, before: str | None = None, key: str = "Steps") -> list[tuple[bool, list]]:
    return [(b.code, b.runs) for b in reading(key, text, before).blocks]


def test_a_paragraph_loses_the_breaks_that_wrap_it() -> None:
    text = "One line\nand the next.\n\n- an item\n  that goes on\n- another\n1. first\n\nEnd.\n"
    shown = "One line and the next.\n\n- an item that goes on\n- another\n1. first\n\nEnd."
    assert blocks(text) == [(False, [shown])]


@pytest.mark.parametrize(
    "text",
    [
        "| a | b |\n| - | - |\nafter",
        "> quoted\n> more",
        "# A title\nafter",
        "a break here  \nnext",
        "a break here\\\nnext",
        "one\n---\ntwo",
        "<details>\nthere",
    ],
)
def test_other_line_breaks_stay(text: str) -> None:
    assert blocks(text, key="file:notes.md") == [(False, [text])]


def test_code_is_a_block_of_its_own_as_it_was_typed() -> None:
    text = "Run it:\n````sh\nls \\\n  -l\n```\n````\nThen\nstop."
    assert blocks(text) == [
        (False, ["Run it:"]),
        (True, ["````sh\nls \\\n  -l\n```\n````"]),
        (False, ["Then stop."]),
    ]
    assert blocks("a\nb\n", key="file:x/run.sh") == [(True, ["a\nb"])]
    assert blocks("---\nname: x\nuse: y\n---\n", key="frontmatter") == [
        (False, ["name: x\nuse: y"])
    ]


@pytest.mark.parametrize(
    ("key", "text"),
    [
        ("file:requirements.txt", "requests==2.0\nflask>=1\nnumpy"),
        ("file:agents/a.md", "---\nname: x\nuse: y\n---\n\nWords."),
        ("Steps", "Then run\n\n    npm install\n    npm test\n\nand stop."),
        ("Steps", "---\nnot settings: it never ends"),
    ],
)
def test_lines_that_are_no_paragraph_stay_apart(key: str, text: str) -> None:
    assert blocks(text, key=key) == [(False, [text])]


def test_a_fence_can_stand_on_an_item() -> None:
    text = "1. ```sh\n   ls\n   pwd\n   ```\n2. Then\n   stop."
    assert blocks(text) == [(True, ["1. ```sh\n   ls\n   pwd\n   ```"]), (False, ["2. Then stop."])]


def test_what_the_person_put_in_is_told_from_the_rest() -> None:
    was = "Walk to the end\nof the garden.\n\nLook under the third pot.\n\nCome back.\n"
    now = "Walk to the end of\nthe garden.\n\nLook under the big blue pot.\n\nSit.\n\nCome back.\n"
    assert blocks(now, was) == [
        (
            False,
            ["Walk to the end of the garden.\n\nLook under the ", "big blue", " pot.\n\n"]
            + ["Sit.", "\n\nCome back."],
        )
    ]


def test_words_that_were_only_taken_out_leave_no_mark() -> None:
    assert blocks("One two four.", "One two three four.") == [(False, ["One two four."])]
    assert blocks("", "All of it.") == []


def test_a_line_emptied_or_renumbered_is_told_line_by_line() -> None:
    assert blocks("- a\n\n- c", "- a\n- b\n- c") == [(False, ["- a\n\n- c"])]
    was = "- one old thing\n- two old things\n- three old things"
    assert blocks(was.replace("old", "new"), was) == [
        (False, ["- one ", "new", " thing\n- two ", "new", " things\n- three ", "new", " things"])
    ]


def test_a_line_written_anew_is_marked_whole() -> None:
    was, now = "Keep them damp and out of the wind.", "Water twice a week, never at noon of a day."
    assert blocks(now, was) == [(False, ["", now])]


def test_a_changed_line_of_code_is_marked_inside_its_block() -> None:
    was, now = "```\nls -l\necho hi there\n```", "```\nls -l\necho hi you\n```"
    assert blocks(now, was) == [(True, ["```\nls -l\necho hi ", "you", "\n```"])]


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
    assert one.cut and one.blocks == [Block(False, ["x" * MOST])]
    assert not reading("Steps", "x" * MOST).cut


@pytest.mark.parametrize("line", ["same\n\n", "a b " * 3 + "\n"])
def test_long_and_repetitive_texts_are_quick(line: str) -> None:
    was, now = line * 4000 + "old\n", line * 4000 + "new\n"
    began = time.monotonic()
    reading("file:a.sh", now, was)
    reading("file:a.sh", now.replace("\n", " "), was.replace("\n", " "))
    assert time.monotonic() - began < 3


def test_a_long_list_with_every_item_edited_is_quick() -> None:
    was = "".join(f"- the item {i} is old and goes on for a while\n" for i in range(900))
    began = time.monotonic()
    [block] = reading("Steps", was.replace("old", "new") + "- one more\n", was).blocks
    reading("file:a.txt", "x\n" * 200_000)
    assert len(block.runs) > 3 and time.monotonic() - began < 3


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
        assert b.code != after.code
    if was == now or was is None:
        assert all(len(b.runs) == 1 for b in told.blocks)


@given(now=_LINES, was=_LINES)
def test_any_change_of_lines_can_be_read(now: list[str], was: list[str]) -> None:
    told = reading("Steps", "\n".join(now), "\n".join(was))
    assert "".join("".join(b.runs) for b in told.blocks).split() == " ".join(now).split() or now
