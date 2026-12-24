"""The fuzzer itself: its kept cases, a short run on every change, and that it sees what it should.

`scripts/fuzz` plays far more cases, for minutes; see tests/fuzz/run.py.
"""

import itertools
import json
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from compostskills import rulings
from tests.fuzz import run
from tests.fuzz.play import Case
from tests.fuzz.run import MUST_DO, Kept, Tally, broken, kept, main, one_round

OPEN = [k for k in kept() if k.open]
KNOWN = {k.signature for k in OPEN}


@pytest.mark.parametrize("k", [pytest.param(k, id=k.file) for k in kept()])
def test_a_kept_case_breaks_until_its_issue_is_fixed(k: Kept) -> None:
    """When a fix makes this fail, set the case's `open` to false: from then on it must pass."""
    found, _ = broken(k.case)

    assert (found.signature if found else None) == (k.signature if k.open else None)


def _play(cases: int, *, git: bool = False) -> dict[str, Case]:
    """The new ways to break in the same `cases` every time, so no run fails by chance."""
    tally = Tally()
    one_round(1, tally, KNOWN, cases=cases, git=git, until=time.monotonic() + 600)
    assert tally.errors == []
    assert tally.found or tally.did["to the end"]
    return tally.found


@pytest.mark.parametrize("git", [False, True], ids=["fast", "git"])
def test_a_short_run_finds_nothing_new(git: bool) -> None:
    assert _play(15 if git else 60, git=git) == {}


def test_it_catches_adopt_replacing_the_persons_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """OLI-643 put back in: adopt goes ahead over an edit, and says nothing of it.

    `scripts/fuzz --prove` does this for every bug in tests/fuzz/planted.py."""
    adoption = rulings._adoption
    monkeypatch.setattr(rulings, "_adoption", lambda *a: replace(adoption(*a), replaces=None))

    assert list(_play(60)) == ["no text of the person's is lost: rule"]


SKILL = {"SKILL.md": [["---\n", "name: x\n", "---\n", "# S\n", "@\n"], False]}
_mine = [["set", "SKILL.md", 0, "@\n"]]
RULE = [["edit", 0, _mine], ["upstream", _mine], ["status"], ["rule", 0, "adopt", True]]
INSTALL = [["install", 0, False], ["edit_installed", 0, _mine], ["install", 0, True]]


@pytest.mark.parametrize("fault", ["full", "stop", "kill"])
@pytest.mark.parametrize("steps", [RULE, INSTALL], ids=["rule", "install"])
def test_nothing_is_lost_wherever_a_command_that_replaces_text_is_cut(
    steps: list[Any], fault: str
) -> None:
    """At each file it touches in turn, then run again."""
    *before, last = steps
    for at in itertools.count(1):
        did: Counter[str] = Counter()
        found, _ = broken({"skill": SKILL, "steps": [*before, ["cut", fault, at, last]]}, did=did)
        assert found is None or found.signature in KNOWN, at
        if found is None and not did[f"cut ({fault})"]:  # past the last one
            assert at > 10
            return


# --- what a run says ------------------------------------------------------------------------

ENOUGH: dict[str, Any] = {"played": 9, "did": dict.fromkeys(MUST_DO, 1)}
NEW: dict[str, Any] = {"found": {"no crash: here": {"skill": SKILL, "steps": []}}}

Ends = Callable[..., tuple[int, str]]


@pytest.fixture
def ends(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Ends:
    """The exit code and report.md of a run whose one worker says `said`, with `cases` kept."""

    def end(said: dict[str, Any], *cases: Kept, known: Path | None = None) -> tuple[int, str]:
        monkeypatch.setattr(run, "_workers", lambda args: [said])
        monkeypatch.setattr(run, "kept", lambda: list(cases))
        code = main(["--out", str(tmp_path), *(["--known", str(known)] if known else [])])
        report = tmp_path / "report.md"
        return code, report.read_text() if report.exists() else ""

    return end


def test_a_known_failure_is_counted_and_is_not_news(ends: Ends) -> None:
    k = OPEN[0]

    code, report = ends(ENOUGH | {"known": {k.signature: 3}}, k)

    assert code == 0
    assert f"## Known, still open\n\n- {k.issue}: {k.signature} (3 times)" in report


def test_a_failure_filed_but_not_kept_yet_is_not_news(ends: Ends, tmp_path: Path) -> None:
    filed = tmp_path / "filed.txt"
    filed.write_text("Fuzz: no crash: here\n")

    code, report = ends(ENOUGH | {"known": {"no crash: here": 2}}, known=filed)

    assert code == 0
    assert "- filed: no crash: here (2 times)" in report


def test_a_new_failure_is_news_with_its_case(ends: Ends) -> None:
    code, report = ends(ENOUGH | NEW)

    assert code == 1
    assert "## Fuzz: no crash: here" in report
    assert json.dumps(NEW["found"]["no crash: here"]) in report


@pytest.mark.parametrize(
    ("change", "title"),
    [
        ({"case": {"skill": SKILL, "steps": []}}, "Now fixed"),
        ({"open": False}, "Fixed before, broken again"),
        ({"signature": "no crash: elsewhere"}, "Breaks another way than its issue says"),
    ],
)
def test_a_kept_case_that_changed_is_news(ends: Ends, change: dict[str, Any], title: str) -> None:
    code, report = ends(ENOUGH, replace(OPEN[0], **change))

    assert code == 1
    assert f"## {title}" in report


@pytest.mark.parametrize(
    "said",
    [
        ENOUGH | {"errors": ["it broke"]},
        ENOUGH | NEW | {"errors": ["it broke"]},
        {"played": 9, "did": dict.fromkeys(MUST_DO[1:], 1)},
        {},
    ],
    ids=["a worker failed", "with a finding", "one thing never tried", "nothing played"],
)
def test_a_run_that_proves_nothing_is_neither_quiet_nor_news(
    ends: Ends, said: dict[str, Any]
) -> None:
    assert ends(said)[0] == 2


def test_a_fuzzer_that_breaks_is_not_news(ends: Ends, tmp_path: Path) -> None:
    unplayable = replace(OPEN[0], case={"steps": []})

    assert ends(ENOUGH, unplayable)[0] == 2
    assert main(["--replay", str(tmp_path / "missing.json")]) == 2
