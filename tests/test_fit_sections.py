"""Which of a skill's files the agent opened, and section mode: one top-level section taken out
per arm, each weighed against the whole skill (OLI-533 AC-18 to AC-20, built in OLI-538)."""

import json
from pathlib import Path

import pytest

from compostskills.fit import arms
from compostskills.sections import split
from tests.conftest import RunCli, make_skill
from tests.fixtures.acme import ok
from tests.test_fit import make_project, task
from tests.test_fit_run import SOLVED, Fake, fake, report  # noqa: F401  (fake is a fixture)

__all__ = ["fake"]

BODY = (
    "Use the week rules.\nfake-has: intro\n\n"
    "# Steps\nDo it.\nfake-has: steps\n\n## Detail\nMore.\n\n"
    "# Next moves\nThen.\nfake-has: next\n"
)
TWO = task("t1", SOLVED) + task("t2", SOLVED)
MARKERS = {"FAKE_FIT_MARKERS": "intro,steps,next"}


@pytest.fixture
def fitme(run: RunCli, tmp_path: Path) -> Path:
    """A local skill `fitme` with an intro, Steps (holding Detail), Next moves and a reference."""
    skill = make_skill(tmp_path / "pack", "fitme", BODY)
    (skill / "reference.md").write_text("Reference.\n")
    ok(run, "add", "--path", str(tmp_path / "pack"))
    return skill


def sections_fit(run: RunCli, project: Path, fake: Fake, *more: str, **steps: list[str]):
    env = fake.env(**steps) | MARKERS
    return run("fit", "fitme", "--project", str(project), "--sections", "--yes", *more, env=env)


# AC-19: section mode takes one section out per arm


def test_ac19_the_preview_adds_one_arm_per_top_level_section(
    fitme: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    result = sections_fit(run, make_project(tmp_path, TWO), fake)
    preview = result.out[: result.out.index("Fit report:")]
    assert "  without intro\n  without Steps\n  without Next moves\n" in preview
    assert "without frontmatter" not in preview and "without Steps > Detail" not in preview
    assert "20 runs in all. Spending stops at $5.00." in preview


def test_ac19_each_section_arm_runs_the_skill_with_only_that_section_removed(
    fitme: Path, tmp_path: Path
) -> None:
    out = arms.without_section(fitme, "Steps", tmp_path / "cut")
    text = (out / "SKILL.md").read_text()
    assert "# Steps" not in text and "## Detail" not in text  # Detail goes with Steps
    assert text.startswith("---\nname: fitme") and "# Next moves" in text
    assert (out / "reference.md").read_text() == "Reference.\n"
    assert [s.key for s in split(out)] == [
        "frontmatter",
        "intro",
        "Next moves",
        "file:reference.md",
    ]
    assert (fitme / "SKILL.md").read_text().count("# Steps") == 1  # the skill itself is unchanged


def test_ac19_a_skill_with_no_headings_has_its_intro_as_its_one_section(tmp_path: Path) -> None:
    plain = make_skill(tmp_path, "plain", "Only an intro.\n")
    assert arms.top_level(plain) == ["intro"]
    assert arms.top_level(make_skill(tmp_path, "empty", "\n\n")) == []


def test_ac19_a_deeper_heading_before_the_first_top_level_one_starts_its_own_section(
    tmp_path: Path,
) -> None:
    body = "### Early\nx\n\n## Main\ny\n\n### Under\nz\n\n## Last\nw\n"
    assert arms.top_level(make_skill(tmp_path, "odd", body)) == ["Early", "Main", "Last"]
    # The usual layout, a blank line after the frontmatter: the intro doesn't take Early.
    spaced = make_skill(tmp_path, "spaced", "\n### Early\nx\n\n## Main\ny\n")
    assert arms.top_level(spaced) == ["Early", "Main"]
    cut = (arms.without_section(spaced, "Early", tmp_path / "cut") / "SKILL.md").read_text()
    assert "### Early" not in cut and "## Main" in cut


def test_ac19_a_skill_md_that_isnt_utf8_is_cut_byte_for_byte(tmp_path: Path) -> None:
    skill = make_skill(tmp_path, "latin", "")
    (skill / "SKILL.md").write_bytes(b"---\nname: latin\n---\nCaf\xe9.\n\n# Steps\nx\n")
    cut = arms.without_section(skill, "Steps", tmp_path / "cut")
    assert (cut / "SKILL.md").read_bytes() == b"---\nname: latin\n---\nCaf\xe9.\n\n"


def test_ac19_a_lone_title_steps_down_to_the_sections_under_it(tmp_path: Path) -> None:
    # The shape most skills have (OLI-587): one `# Title` holding every `##` section.
    skill = make_skill(
        tmp_path, "greet", "# Greet\nSay hi.\n\n## Style\nLower.\n\n## Tone\nWarm.\n"
    )
    assert arms.top_level(skill) == ["Greet", "Greet > Style", "Greet > Tone"]
    cut = (arms.without_section(skill, "Greet", tmp_path / "cut") / "SKILL.md").read_text()
    assert "Say hi." not in cut and "## Style\nLower." in cut and "## Tone" in cut
    # A title with nothing of its own under it is no section: taking out one line tells nothing.
    bare = make_skill(tmp_path, "bare", "Intro.\n\n# Bare\n\n## Style\nLower.\n\n## Tone\nWarm.\n")
    assert arms.top_level(bare) == ["intro", "Bare > Style", "Bare > Tone"]
    # It keeps stepping while each level holds one heading, and stops at the deepest.
    nested = make_skill(tmp_path, "nested", "# A\n\n## B\n\n### C\nc\n\n### D\nd\n")
    assert arms.top_level(nested) == ["A > B > C", "A > B > D"]
    single = make_skill(tmp_path, "single", "# Only\nAll of it.\n\n## Part\np\n")
    assert arms.top_level(single) == ["Only", "Only > Part"]


# AC-20: section results use the same rule, against the whole skill


def test_ac20_each_section_reads_by_the_rule_against_the_whole_skill(
    fitme: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    result = sections_fit(
        run, make_project(tmp_path, TWO), fake,
        none=["fail"], upstream=["pass"], **{
            "without intro": ["pass"], "without steps": ["fail"], "without next": ["pass"],
        },
    )  # fmt: skip
    text = report(result)
    assert "Each section taken out, against the whole skill:" in text
    assert "  Steps: taking it out hurt, so it is worth keeping in a remix" in text
    assert "  intro: too close to call" in text
    assert "  Next moves: too close to call" in text
    section_lines = [line for line in text.splitlines() if line.startswith("without ")]
    assert len(section_lines) == 3
    assert not any("Against no skill" in line for line in section_lines)


def test_ac20_a_section_whose_removal_helped_or_errs_reads_so(
    fitme: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    result = sections_fit(
        run, make_project(tmp_path, TWO), fake,
        none=["fail"], upstream=["fail"], **{
            "without intro": ["pass"], "without steps": ["error"], "without next": ["fail"],
        },
    )  # fmt: skip
    text = report(result)
    assert "  intro: taking it out helped" in text
    assert "  Steps: not enough runs" in text  # errors are neither passes nor fails
    assert "  Next moves: too close to call" in text


def test_ac20_section_arms_come_from_the_remix_and_are_weighed_against_it(
    fitme: Path, run: RunCli, tmp_path: Path, fake: Fake, home: Path
) -> None:
    ok(run, "remix", "fitme", "--as", "mine")
    skill_md = home / "remixes" / "mine" / "SKILL.md"
    skill_md.write_text(skill_md.read_text() + "\n# Mine\nMy own part.\nfake-arm: remix\n")
    env = (
        fake.env(
            none=["fail"],
            upstream=["fail"],
            remix=["pass"],
            **{"without intro": ["pass"], "without steps": ["fail"], "without next": ["pass"]},
        )
        | MARKERS
    )
    project = make_project(tmp_path, TWO)
    result = run("fit", "mine", "--project", str(project), "--sections", "--yes", "--json", env=env)
    verdicts = json.loads(result.out)["verdicts"]
    assert "without Mine" in verdicts  # a section only the remix has: the sections are the remix's
    # Against the remix (all passes) taking Steps out hurt; against upstream (all fails) it
    # would have been too close to call.
    assert verdicts["without Steps"] == "hurts"


# AC-18: which of the skill's files the agent opened


def test_ac18_the_report_counts_the_runs_that_opened_each_skill_file(
    fitme: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    project = make_project(tmp_path, TWO)
    result = run(
        "fit", "fitme", "--project", str(project), "--yes",
        env=fake.env(upstream=["pass+read:SKILL.md,reference.md", "pass+skill"]),
    )  # fmt: skip
    text = report(result)
    assert "Skill files the agent opened:" in text
    block = text[text.index("Skill files the agent opened:") : text.index("A verdict needs")]
    runs = int(block.split("SKILL.md: opened in ")[1].split(" of ")[1].split(" ")[0])
    assert f"    SKILL.md: opened in {runs} of {runs} runs" in block
    assert f"    reference.md: opened in 1 of {runs} runs" in block
    assert "no skill" not in block  # only arms with the skill
