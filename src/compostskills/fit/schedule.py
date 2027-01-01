"""The runs of a fit test, in an order that lets it stop early.

Runs go repeat by repeat, every task in each, with no skill first so each arm is weighed against
the most it can be. Before each run the fit test asks whether that run could still change a
verdict, and skips it when it couldn't; it stops starting runs once they have cost the ceiling,
counting a run that reported no cost at all it was allowed to spend, and stops altogether when
the agent can't sign in or whoever read its progress has left. A run that ends on a model service
error is run once more in a new copy; a run that errs any other way (a setup that fails, an agent
out of time) is not.
"""

from collections.abc import Callable
from dataclasses import dataclass, replace

from compostskills.context import Context
from compostskills.fit import copies, runner, verdicts
from compostskills.fit.preview import Arm, Plan
from compostskills.fit.runner import Limits, RunResult
from compostskills.fit.tasks import Task, TasksFile
from compostskills.fit.verdicts import Tally, Verdict

BASE = "none"
SETTLED = "the verdict was already settled"
CEILING = "the cost ceiling was reached"
CEILING_UNKNOWN = (
    "the cost ceiling was reached, counting a run that reported no cost as all it was allowed"
)
SIGNED_OUT = "the agent couldn't sign in, so no run could work"
UNREAD = "nobody was reading its progress any more"
OUTCOMES = ("pass", "fail")  # what a run counts as; an error or a run not run counts as neither


@dataclass(frozen=True)
class Outcome:
    runs: list[RunResult]  # one per arm, task and repeat; a retried run as its last try went
    stopped: str | None  # why the fit test stopped before its end, if it did
    unknown_cost: list[RunResult]  # runs with a try that reported no cost
    spent_usd: float  # what every try reported
    unread: bool  # whether whoever read the progress left before its end


def tally(plan: Plan, runs: list[RunResult], arm: str, pending: list[tuple[str, str]]) -> Tally:
    """`arm`'s passes per task. Its runs not yet done (`pending`), and runs that didn't happen or
    ended on an error, count as runs still to come: none of them is a pass or a fail."""
    done = [(r.task, r.outcome == "pass") for r in runs if r.arm == arm and r.outcome in OUTCOMES]
    left: dict[str, int] = {}
    unknown = [(r.arm, r.task) for r in runs if r.outcome not in OUTCOMES]
    for a, task in pending + unknown:
        if a == arm:
            left[task] = left.get(task, 0) + 1
    return Tally.of((t.name for t in plan.tasks), done, left)


REMIX_VS_UPSTREAM = "remix against upstream"


def whole(plan: Plan) -> str:
    """The arm section arms are weighed against: the remix when there is one, else upstream."""
    names = [a.name for a in plan.arms]
    return "remix" if "remix" in names else "upstream"


def comparisons(plan: Plan) -> dict[str, tuple[str, str]]:
    """Each verdict the report gives, by name: upstream and the remix against no skill, the
    remix against upstream when there is a remix, and each section arm against the whole
    skill."""
    names = [a.name for a in plan.arms if a.without is None]
    pairs = {a: (a, BASE) for a in names if a != BASE}
    if "remix" in names and "upstream" in names:
        pairs[REMIX_VS_UPSTREAM] = ("remix", "upstream")
    for arm in plan.arms:
        if arm.without is not None:
            pairs[arm.name] = (arm.name, whole(plan))
    return pairs


def verdicts_for(
    plan: Plan, runs: list[RunResult], pending: list[tuple[str, str]] | None = None
) -> dict[str, Verdict]:
    """Each verdict the report gives, by the name `comparisons` gives it."""
    return {
        name: verdicts.verdict(
            tally(plan, runs, arm, pending or []), tally(plan, runs, base, pending or [])
        )
        for name, (arm, base) in comparisons(plan).items()
    }


def _settled(plan: Plan, runs: list[RunResult], pending: list[tuple[str, str]], arm: str) -> bool:
    """Whether every verdict `arm`'s runs count toward is settled already."""
    return all(
        verdicts.settled(tally(plan, runs, a, pending), tally(plan, runs, b, pending))
        for a, b in comparisons(plan).values()
        if arm in (a, b)
    )


def _attempt(
    ctx: Context,
    plan: Plan,
    tasks_file: TasksFile,
    arm: Arm,
    task: Task,
    repeat: int,
    budget: float,
) -> RunResult:
    with copies.fresh_copy(ctx.env, plan.project, plan.versions[task.name]) as copy:
        return runner.run_one(
            ctx, copy, arm, task, Limits(budget, runner.AGENT_SECONDS),
            tasks_file=tasks_file, repeat=repeat, skill_name=plan.skill, hidden={plan.target},
            project=plan.project,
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
    tries: list[RunResult] = []
    charged = 0.0  # toward the ceiling: what each try reported, or its whole budget if nothing
    guessed = False  # whether `charged` holds a budget in place of a reported cost
    stopped: str | None = None
    unread = False

    def attempt(arm: Arm, task: Task, repeat: int) -> RunResult:
        nonlocal charged, guessed
        budget = plan.ceiling_usd - charged
        result = _attempt(ctx, plan, tasks_file, arm, task, repeat, budget)
        tries.append(result)
        charged += result.cost_usd if result.cost_usd is not None else budget
        guessed = guessed or result.cost_usd is None
        return result

    def tell(result: RunResult) -> None:
        nonlocal unread
        runs.append(result)
        try:
            on_run(len(runs), len(order), result)
        except BrokenPipeError:
            unread = True

    for i, (repeat, task_name, arm) in enumerate(order):
        pending = [(a.name, t) for _, t, a in order[i:]]
        why = stopped
        if why is None and _settled(plan, runs, pending, arm.name):
            why = SETTLED
        if why is None and charged >= plan.ceiling_usd:
            why = stopped = CEILING_UNKNOWN if guessed else CEILING
        if why is None and unread:
            why = stopped = UNREAD
        if why is not None:
            tell(RunResult(arm.name, task_name, repeat, "not run", None, 0.0, why=why))
            continue
        task = by_name[task_name]
        first = None
        try:
            result = first = attempt(arm, task, repeat)
            if result.retry and charged < plan.ceiling_usd:  # once more, in a new copy
                result = _merged(first, attempt(arm, task, repeat))
        except runner.SignedOut:
            stopped = SIGNED_OUT
            result = RunResult(arm.name, task.name, repeat, "error", 0.0, 0.0, why=SIGNED_OUT)
            if first is not None:
                result = _merged(first, result)
        tell(result)
    slots = {(t.arm, t.task, t.repeat) for t in tries if t.cost_usd is None}
    return Outcome(
        runs,
        stopped,
        unknown_cost=[r for r in runs if (r.arm, r.task, r.repeat) in slots],
        spent_usd=sum(t.cost_usd for t in tries if t.cost_usd is not None),
        unread=unread,
    )


def _merged(first: RunResult, second: RunResult) -> RunResult:
    """A retried run, shown once as its second try went, with the time of both tries and the cost
    each reported."""
    known = [t.cost_usd for t in (first, second) if t.cost_usd is not None]
    return replace(
        second,
        cost_usd=sum(known) if known else None,
        seconds=round(first.seconds + second.seconds, 1),
    )
