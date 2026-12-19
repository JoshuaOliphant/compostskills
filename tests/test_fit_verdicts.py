"""The verdict rule (OLI-533 AC-11) and the early stop it allows (OLI-536 AC-14a)."""

import itertools
import random

import pytest

from compostskills.fit.verdicts import Tally, settled, verdict

TASKS = ("t1", "t2", "t3")


def done(per_task: tuple[int, ...], left: tuple[int, ...] = (0, 0, 0)) -> Tally:
    return Tally(dict(zip(TASKS, per_task, strict=True)), dict(zip(TASKS, left, strict=True)))


@pytest.mark.parametrize(
    ("arm", "none", "expected"),
    [
        ((2, 2, 1), (1, 1, 0), "helps"),  # 5 of 6 against 2 of 6, no task worse
        ((1, 1, 0), (2, 2, 1), "hurts"),  # 2 of 6 against 5 of 6
        ((2, 1, 1), (1, 1, 1), "too close to call"),  # 4 of 6 against 3 of 6
        ((2, 2, 1), (0, 0, 2), "too close to call"),  # 5 of 6 against 2 of 6, t3 worse
        ((1, 1, 1), (1, 0, 0), "helps"),  # exactly 2 ahead
        ((1, 0, 0), (1, 1, 1), "hurts"),  # exactly 2 behind
        ((1, 1, 0), (1, 0, 0), "too close to call"),  # 1 ahead
        ((1, 0, 0), (1, 1, 0), "too close to call"),  # 1 behind
    ],
)
def test_ac11_the_verdict_follows_the_fixed_rule(
    arm: tuple[int, ...], none: tuple[int, ...], expected: str
) -> None:
    assert verdict(done(arm), done(none)) == expected


def test_ac14_runs_the_ceiling_stopped_leave_an_unsettled_verdict_without_one() -> None:
    assert verdict(done((1, 0, 0), (1, 2, 2)), done((1, 0, 0), (1, 2, 2))) == "not enough runs"


def test_ac14a_a_verdict_no_remaining_run_could_change_is_given_early() -> None:
    # No skill passed 5 of its runs so far; the arm failed its 3 and has 3 left, at most 3.
    assert verdict(done((0, 0, 0), (1, 1, 1)), done((2, 2, 1), (0, 0, 1))) == "hurts"


def _completions(t: Tally) -> list[dict[str, int]]:
    ranges = [range(t.passes[k], t.passes[k] + t.left[k] + 1) for k in TASKS]
    return [dict(zip(TASKS, c, strict=True)) for c in itertools.product(*ranges)]


def test_ac14a_a_settled_verdict_is_the_verdict_however_the_remaining_runs_go() -> None:
    """Against every way the runs still to come could go, on random partial fit tests."""
    rng = random.Random(536)
    settled_seen = 0
    for _ in range(3000):
        total = [rng.randint(0, 3) for _ in TASKS]
        sides = []
        for _ in range(2):
            left = [rng.randint(0, n) for n in total]
            passes = [rng.randint(0, n - k) for n, k in zip(total, left, strict=True)]
            sides.append(done(tuple(passes), tuple(left)))
        arm, base = sides
        found = settled(arm, base)
        finals = {
            verdict(done(tuple(a.values())), done(tuple(b.values())))
            for a in _completions(arm)
            for b in _completions(base)
        }
        if found is not None:
            settled_seen += 1
            assert finals == {found}, (arm, base, found, finals)
    assert settled_seen > 300  # the check was not empty
