"""Splitting a skill into sections, and joining SKILL.md back together."""

from pathlib import Path

import pytest

from compostskills import sections
from compostskills.sections import Section

FRONT = "---\nname: x\ndescription: x skill\n---\n"


def keys(text: str) -> list[str]:
    return [s.key for s in sections.split_text(text)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(
            FRONT + "Intro.\n# Steps\nDo it.\n# Next moves\nThen.\n",
            ["frontmatter", "intro", "Steps", "Next moves"],
            id="frontmatter-intro-headings",
        ),
        pytest.param(
            "# Steps\n## Details\ntext\n### Deeper\n## More\n# Other\n",
            ["Steps", "Steps > Details", "Steps > Details > Deeper", "Steps > More", "Other"],
            id="heading-paths",
        ),
        pytest.param(
            "# A\n## Note\n# B\n## Note\n# A\n## Note\n",
            ["A", "A > Note", "B", "B > Note", "A #2", "A > Note #2"],
            id="repeated-paths-are-numbered",
        ),
        pytest.param(
            "# Steps\n```\n# not a heading\n```\n"
            "~~~~\n# nor this\n~~~\n# still code\n~~~~\n# Next\n",
            ["Steps", "Next"],
            id="headings-in-fenced-code-are-text",
        ),
        pytest.param("# Steps\n```\n# unclosed fence\n", ["Steps"], id="unclosed-fence"),
        pytest.param(
            "# Steps\n````\n```\n# in code\n````\n# Next\n", ["Steps", "Next"], id="short-closer"
        ),
        pytest.param("Title\n=====\nSub\n---\ntext\n", ["intro"], id="setext-is-text"),
        pytest.param(
            "#nospace\n    # indented code\n####### seven\n", ["intro"], id="not-headings"
        ),
        pytest.param("   ### Three spaces ###\n", ["Three spaces"], id="closing-hashes"),
        pytest.param(
            "# C#\n## Uses # inside ##\n", ["C#", "C# > Uses # inside"], id="hash-in-title"
        ),
        pytest.param("---\nname: x\nno close\n", ["intro"], id="unclosed-frontmatter"),
        pytest.param("--- \nname: x\n---\t\n# A\n", ["frontmatter", "A"], id="frontmatter-spaces"),
        pytest.param(
            "# intro\n# frontmatter\n# file:a.md\n## intro\n",
            ["# intro", "# frontmatter", "# file:a.md", "# file:a.md > intro"],
            id="headings-titled-like-reserved-keys",
        ),
        pytest.param("# A\n# A #2\n# A\n", ["A", "A #2", "A #3"], id="title-like-a-repeat"),
        pytest.param(
            "``` not a fence ```\n# A\n````js\n# code\n````\n# B\n",
            ["intro", "A", "B"],
            id="backtick-in-info-string-is-no-fence",
        ),
        pytest.param("~~~ ~`~\n# code\n~~~\n# B\n", ["intro", "B"], id="tilde-fence-info"),
        pytest.param("text\n---\nmore\n---\n", ["intro"], id="frontmatter-only-at-the-top"),
        pytest.param(FRONT + "# Steps\n", ["frontmatter", "Steps"], id="no-intro"),
        pytest.param("---\r\nname: x\r\n---\r\n# Steps\r\n", ["frontmatter", "Steps"], id="crlf"),
        pytest.param("", [], id="empty"),
    ],
)
def test_split_finds_sections(text: str, expected: list[str]) -> None:
    assert keys(text) == expected


def test_section_text_runs_to_the_next_heading_of_any_level() -> None:
    found = sections.split_text(FRONT + "Intro.\n# Steps\nDo it.\n## Details\nMore.\n")
    assert found == [
        Section("frontmatter", FRONT),
        Section("intro", "Intro.\n"),
        Section("Steps", "# Steps\nDo it.\n"),
        Section("Steps > Details", "## Details\nMore.\n"),
    ]


@pytest.mark.parametrize(
    "text",
    [
        FRONT + "Intro.\n# Steps\nDo it.\n# Next moves\nThen.\n",
        "no final newline\n# Steps\nlast line",
        "---\r\nname: x\r\n---\r\n\r\n# Steps\r\n```\r\n# code\r\n```\r\n",
        "# A\n# A\n\n\n## B\n",
        "caf\xe9 \udcff bytes that are not UTF-8\n# H\n",
    ],
)
def test_split_then_join_gives_the_text_back(text: str) -> None:
    assert sections.join(sections.split_text(text)) == text


def test_split_reads_a_folder_skill_md_first_then_files_by_path(tmp_path: Path) -> None:
    (tmp_path / "SKILL.md").write_text(FRONT + "# Steps\n")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "run.sh").write_text("echo hi\n")
    (tmp_path / "REFERENCE.md").write_bytes(b"\xff\xfe binary\n")
    (tmp_path / ".DS_Store").write_text("never a section")

    found = sections.split(tmp_path)

    assert [s.key for s in found] == [
        "frontmatter",
        "Steps",
        "file:REFERENCE.md",
        "file:scripts/run.sh",
    ]
    assert sections.join(found) == FRONT + "# Steps\n"
    assert found[2].text.encode("utf-8", "surrogateescape") == b"\xff\xfe binary\n"


def test_text_hash_tells_texts_apart_and_is_stable() -> None:
    assert sections.text_hash("a") == sections.text_hash("a")
    assert sections.text_hash("a") != sections.text_hash("a\n")
    assert sections.text_hash("") == (
        "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    )


@pytest.mark.parametrize(
    ("key", "heading"),
    [("frontmatter", False), ("intro", False), ("file:a.md", False), ("Steps > X", True)],
)
def test_which_keys_are_headings(key: str, heading: bool) -> None:
    assert sections.is_heading(key) is heading


@pytest.mark.parametrize(
    ("text", "end"),
    [
        ("Keep.\n", "\n"),
        ("Keep.\n\n", "\n\n"),
        ("Keep.\r\n\r\n", "\r\n\r\n"),
        ("Keep.\n \t\n", "\n \t\n"),
        ("Keep.", ""),
    ],
    ids=["one-line-break", "a-blank-line", "crlf", "a-line-of-spaces", "no-line-break"],
)
def test_a_sections_ending_is_its_last_line_break_and_the_blank_lines_after_it(
    text: str, end: str
) -> None:  # OLI-608 AC-3: adopt keeps this ending when it holds blank lines
    assert sections.ending(text) == end


@pytest.mark.parametrize(
    ("text", "said"),
    [
        pytest.param("# S\r\nDo.\r\n", "# S\nDo.", id="other-line-endings"),
        pytest.param("a\rb\n", "a\nb", id="old-mac-line-endings"),
        pytest.param("Do.\n\n \t\n", "Do.", id="blank-lines-at-the-end"),
        pytest.param("Do.  \n\n", "Do.  ", id="spaces-that-end-the-last-line-stay"),
        pytest.param("a\n\nb", "a\n\nb", id="a-blank-line-inside-stays"),
        pytest.param("\n\n", "", id="only-blank-lines"),
        pytest.param("a" + "\n" * 100_000 + "b", "a" + "\n" * 100_000 + "b", id="a-long-gap"),
    ],
)
def test_wording_leaves_out_what_an_editor_settles(text: str, said: str) -> None:  # OLI-643 AC-2
    assert sections.wording(text) == said
