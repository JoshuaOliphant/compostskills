"""The verdict on one arm against its base, by a fixed rule, and whether it is already settled.

The rule: "helps" needs at least 2 more passes than the base in total and no task with fewer
passes than the base; "hurts" needs at least 2 fewer; anything else is too close to call. Errors
and runs that didn't happen count as neither a pass nor a fail: they are runs whose outcome is
unknown, and when the runs that did count can't settle the verdict, it is "not enough runs".

A verdict is settled when no outcome of the runs still to come could change it. The fit test
stops running an arm once every verdict its runs count toward is settled, which is what keeps a
fit test cheap.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

Verdict = Literal["helps", "hurts", "too close to call", "not enough runs"]
MARGIN = 2


@dataclass(frozen=True)
class Tally:
    """One arm's passes per task so far, and how many of its runs are still to come."""

    passes: dict[str, int]
    left: dict[str, int]

    @classmethod
    def of(cls, tasks: Iterable[str], done: Iterable[tuple[str, bool]], left: dict[str, int]):
        passes = dict.fromkeys(tasks, 0)
        for task, passed in done:
            passes[task] += passed
        return cls(passes, {t: left.get(t, 0) for t in passes})


def settled(arm: Tally, base: Tally) -> Verdict | None:
    """The verdict if every way the remaining runs could go gives the same one, else None."""
    most = {t: arm.passes[t] + arm.left[t] for t in arm.passes}
    least_base = base.passes
    most_base = {t: base.passes[t] + base.left[t] for t in base.passes}
    diff_low = sum(arm.passes.values()) - sum(most_base.values())
    diff_high = sum(most.values()) - sum(least_base.values())
    if diff_high <= -MARGIN:
        return "hurts"
    if diff_low >= MARGIN and all(arm.passes[t] >= most_base[t] for t in arm.passes):
        return "helps"
    a_task_is_worse = any(most[t] < least_base[t] for t in arm.passes)
    if diff_low > -MARGIN and (diff_high < MARGIN or a_task_is_worse):
        return "too close to call"
    return None


def verdict(arm: Tally, base: Tally) -> Verdict:
    """The verdict now. With every run counted it always is one. When runs are left uncounted
    (the ceiling or a sign-in stopped them, or they ended on an error) it is the settled verdict
    when there is one, and "not enough runs" when the runs that counted can't settle it."""
    return settled(arm, base) or "not enough runs"
