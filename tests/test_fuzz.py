"""The fuzzer itself: its kept cases, a short run on every change, and that it can catch a loss.

`scripts/fuzz` plays far more cases, for minutes; see tests/fuzz/run.py.
"""

import time
from dataclasses import replace

import pytest

from compostskills import rulings
from tests.fuzz.play import Case
from tests.fuzz.run import Kept, Tally, broken, kept, one_round

KNOWN = {k.signature for k in kept() if k.open}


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
    assert tally.played
    return tally.found


@pytest.mark.parametrize("git", [False, True], ids=["fast", "git"])
def test_a_short_run_finds_nothing_new(git: bool) -> None:
    assert _play(15 if git else 60, git=git) == {}


def test_it_catches_adopt_replacing_the_persons_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """OLI-643 put back in: adopt goes ahead over an edit, and says nothing of it."""
    adoption = rulings._adoption
    monkeypatch.setattr(rulings, "_adoption", lambda *a: replace(adoption(*a), replaces=None))

    assert list(_play(200)) == ["no text of the person's is lost: rule"]
