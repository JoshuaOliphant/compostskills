"""The runs of a fit test, in an order that lets it stop early.

Runs go repeat by repeat, every task in each, with no skill first so each arm is weighed against
the most it can be. Before each run the fit test asks whether that run could still change a
verdict, and skips it when it couldn't; it stops starting runs once they have cost the ceiling,
and stops altogether when the agent can't sign in. A run that ends on a model service error is
run once more in a new copy.
"""

from collections.abc import Callable
from dataclasses import dataclass

from compostskills.context import Context
from compostskills.fit import copies, runner, verdicts
from compostskills.fit.preview import Arm, Plan
from compostskills.fit.runner import Limits, RunResult
from compostskills.fit.tasks import Task, TasksFile
from compostskills.fit.verdicts import Tally, Verdict

BASE = "none"
SETTLED = "the verdict was already settled"
CEILING = "the cost ceiling was reached"
SIGNED_OUT = "the agent couldn't sign in, so no run could work"


@dataclass(frozen=True)
class Outcome:
    runs: list[RunResult]
    stopped: str | None  # CEILING or SIGNED_OUT when the fit test stopped before its end

    @property
    def spent_usd(self) -> float:
        return sum(r.cost_usd for r in self.runs if r.cost_usd is not None)


def tally(plan: Plan, runs: list[RunResult], arm: str, pending: list[tuple[str, str]]) -> Tally:
    """`arm`'s passes per task, with its runs not yet done (`pending`, or runs that didn't
    happen) as the runs still to come."""
    done = [(r.task, r.outcome == "pass") for r in runs if r.arm == arm and r.outcome != "not run"]
    left: dict[str, int] = {}
    for a, task in pending + [(r.arm, r.task) for r in runs if r.outcome == "not run"]:
        if a == arm:
            left[task] = left.get(task, 0) + 1
    return Tally.of((t.name for t in plan.tasks), done, left)


def verdicts_for(
    plan: Plan, runs: list[RunResult], pending: list[tuple[str, str]] | None = None
) -> dict[str, Verdict]:
    """Each arm's verdict against no skill."""
    base = tally(plan, runs, BASE, pending or [])
    return {
        arm.name: verdicts.verdict(tally(plan, runs, arm.name, pending or []), base)
        for arm in plan.arms
        if arm.name != BASE
    }


def _settled(plan: Plan, runs: list[RunResult], pending: list[tuple[str, str]], arm: str) -> bool:
    base = tally(plan, runs, BASE, pending)
    others = [a.name for a in plan.arms if a.name != BASE]
    weighed = others if arm == BASE else [arm]
    return all(verdicts.settled(tally(plan, runs, a, pending), base) for a in weighed)


def _attempt(
    ctx: Context, plan: Plan, tasks_file: TasksFile, arm: Arm, task: Task, repeat: int, spent: float
) -> RunResult:
    limits = Limits(plan.ceiling_usd - spent, runner.AGENT_SECONDS)
    with copies.fresh_copy(ctx.env, plan.project, plan.versions[task.name]) as copy:
        return runner.run_one(
            ctx, copy, arm, task, limits,
            tasks_file=tasks_file, repeat=repeat, skill_name=plan.skill, hidden={plan.target},
        )  # fmt: skip


def run_all(
    ctx: Context,
    plan: Plan,
    tasks_file: TasksFile,
    on_run: Callable[[int, int, RunResult], None] = lambda done, total, run: None,
) -> Outcome:
    runner.claude_path(ctx.env)
    order: list[tuple[int, str, Arm]] = [
        (repeat, task.name, arm)
        for repeat in range(1, plan.repeats + 1)
        for task in plan.tasks
        for arm in plan.arms
    ]
    by_name = {t.name: t for t in plan.tasks}
    runs: list[RunResult] = []
    stopped: str | None = None
    for i, (repeat, task_name, arm) in enumerate(order):
        pending = [(a.name, t) for _, t, a in order[i:]]
        spent = sum(r.cost_usd for r in runs if r.cost_usd is not None)
        why = stopped
        if why is None and spent >= plan.ceiling_usd:
            why = stopped = CEILING
        if why is None and _settled(plan, runs, pending, arm.name):
            why = SETTLED
        if why is not None:
            runs.append(RunResult(arm.name, task_name, repeat, "not run", None, 0.0, why=why))
            on_run(i + 1, len(order), runs[-1])
            continue
        task = by_name[task_name]
        try:
            result = _attempt(ctx, plan, tasks_file, arm, task, repeat, spent)
            if result.outcome == "error":  # once more, in a new copy
                runs.append(result)
                spent += result.cost_usd or 0.0
                result = _attempt(ctx, plan, tasks_file, arm, task, repeat, spent)
        except runner.SignedOut:
            result = RunResult(arm.name, task.name, repeat, "error", 0.0, 0.0, why=SIGNED_OUT)
            stopped = SIGNED_OUT
        runs.append(result)
        on_run(i + 1, len(order), result)
    return Outcome(_one_per_slot(runs), stopped)


def _one_per_slot(runs: list[RunResult]) -> list[RunResult]:
    """Every attempt's cost counts, but a retried run shows once, as its last attempt went, with
    the cost of both."""
    kept: dict[tuple[str, str, int], RunResult] = {}
    for run in runs:
        key = (run.arm, run.task, run.repeat)
        earlier = kept.get(key)
        if earlier is not None and earlier.cost_usd is not None and run.cost_usd is not None:
            run = RunResult(**{**run.__dict__, "cost_usd": earlier.cost_usd + run.cost_usd})
        elif earlier is not None:
            run = RunResult(**{**run.__dict__, "cost_usd": None})
        kept[key] = run
    return list(kept.values())
