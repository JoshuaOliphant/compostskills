"""The fit report: each arm's passes per task, its cost and time, and its verdict against no skill,
as text a person reads or as one JSON document."""

import json
from dataclasses import dataclass

from compostskills.fit.preview import Plan
from compostskills.fit.runner import RunResult
from compostskills.fit.schedule import BASE

MARGIN_NOTE = (
    "A verdict needs a difference of at least 2 passes; with {n} runs per task it catches only "
    "large differences."
)


def _money(dollars: float) -> str:
    return f"${dollars:.2f}"


def _time(seconds: float) -> str:
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes}m {rest:02d}s" if minutes else f"{rest}s"


@dataclass(frozen=True)
class FitReport:
    plan: Plan
    runs: list[RunResult]
    verdicts: dict[str, str]
    stopped: str | None
    spent_usd: float

    @property
    def model(self) -> str | None:
        return next((r.model for r in self.runs if r.model), None)

    @property
    def unknown_cost(self) -> list[RunResult]:
        return [r for r in self.runs if r.outcome != "not run" and r.cost_usd is None]

    def _run_name(self, run: RunResult) -> str:
        label = next(a.label for a in self.plan.arms if a.name == run.arm)
        return f"{label}, {run.task}, run {run.repeat}"

    def to_text(self) -> str:
        p = self.plan
        lines = [f"Fit report: {p.target} on {p.project}"]
        lines.append(f"Model: {self.model or 'not reported by the runs'}")
        if self.stopped:
            lines.append(f"Stopped early: {self.stopped}.")
        for arm in p.arms:
            mine = [r for r in self.runs if r.arm == arm.name]
            ran = [r for r in mine if r.outcome != "not run"]
            passed = sum(r.outcome == "pass" for r in ran)
            cost = sum(r.cost_usd for r in ran if r.cost_usd is not None)
            took = sum(r.seconds for r in ran)
            head = f"{arm.label}: {passed} of {len(ran)} runs passed, {_money(cost)}, {_time(took)}"
            if arm.name != BASE:
                head += f". Against no skill: {self.verdicts[arm.name]}"
            lines += ["", head]
            for task in p.tasks:
                runs = [r for r in ran if r.task == task.name]
                errors = sum(r.outcome == "error" for r in runs)
                line = f"  {task.name}: {sum(r.outcome == 'pass' for r in runs)} of {len(runs)}"
                lines.append(line + (f" ({errors} stopped on an error)" if errors else ""))
        lines += ["", MARGIN_NOTE.format(n=p.repeats)]
        skipped = [r for r in self.runs if r.outcome == "not run"]
        if skipped:
            lines += ["", "Not run:"]
            lines += [f"  {self._run_name(r)}: {r.why}" for r in skipped]
        errored = [r for r in self.runs if r.outcome == "error"]
        if errored:
            lines += ["", "Stopped on an error, counted as neither a pass nor a fail:"]
            lines += [f"  {self._run_name(r)}: {r.why}" for r in errored]
        if self.unknown_cost:
            lines += ["", "Cost unknown (the run reported none, so it isn't in the totals):"]
            lines += [f"  {self._run_name(r)}" for r in self.unknown_cost]
        lines += ["", f"Spent {_money(self.spent_usd)} of the {_money(p.ceiling_usd)} ceiling."]
        return "\n".join(lines)

    def to_json(self) -> str:
        p = self.plan
        document = {
            "target": p.target,
            "project": str(p.project),
            "model": self.model,
            "ceiling_usd": p.ceiling_usd,
            "spent_usd": round(self.spent_usd, 6),
            "stopped": self.stopped,
            "arms": [{"name": a.name, "label": a.label} for a in p.arms],
            "verdicts": self.verdicts,
            "runs": [
                {
                    "arm": r.arm,
                    "task": r.task,
                    "repeat": r.repeat,
                    "result": r.outcome,
                    "cost_usd": r.cost_usd,
                    "seconds": r.seconds,
                    "why": r.why or None,
                }
                for r in self.runs
            ],
        }
        return json.dumps(document, indent=2)
