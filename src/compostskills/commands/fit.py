"""`compostskills fit`: try a skill or remix on your own tasks, with it, without it, and against
upstream, after a preview of what will run and what it may cost."""

import argparse
import math
from pathlib import Path

from compostskills import manifest
from compostskills.context import Context
from compostskills.errors import OK, PARTIAL, READER_GONE, REFUSED
from compostskills.fit import preview, record, schedule, tasks
from compostskills.fit.report import FitReport
from compostskills.fit.runner import RunResult


def _ceiling(value: str) -> float:
    try:
        dollars = float(value)
    except ValueError:
        dollars = 0.0
    if not (math.isfinite(dollars) and dollars >= 0.01):
        raise argparse.ArgumentTypeError(f"'{value}' isn't an amount of dollars, a cent or more")
    return dollars


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser(
        "fit", help="try a skill or remix on your own tasks, with it and without it"
    )
    parser.add_argument("target", help="the remix or skill to try")
    parser.add_argument(
        "--project",
        type=Path,
        required=True,
        metavar="FOLDER",
        help="the project whose .compostskills/tasks.toml holds the tasks",
    )
    parser.add_argument(
        "--ceiling",
        type=_ceiling,
        default=preview.CEILING_USD,
        metavar="DOLLARS",
        help=f"stop starting runs once they have cost this much (default {preview.CEILING_USD:g})",
    )
    parser.add_argument(
        "--sections", action="store_true", help="also take out one section at a time"
    )
    parser.add_argument("--yes", action="store_true", help="start the runs without asking")
    parser.add_argument("--json", action="store_true", help="print the report as one JSON document")
    parser.set_defaults(func=run)


def _confirmed(ctx: Context, runs: int, shown) -> bool:
    print(f"Start these {runs} runs? [y/N] ", end="", file=shown, flush=True)
    answer = ctx.inp.readline()
    if not answer.endswith("\n"):
        print(file=shown)
    return answer.strip().lower() in ("y", "yes")


def run(args: argparse.Namespace, ctx: Context) -> int:
    project = args.project.resolve()
    tasks_file = tasks.load(project)
    plan = preview.plan(
        ctx, args.target, tasks_file, project, sections=args.sections, ceiling_usd=args.ceiling
    )
    # With --json, stdout holds the report alone; everything else goes to stderr.
    shown = ctx.err if args.json else ctx.out
    print(preview.text(plan), file=shown)
    if not args.yes and not _confirmed(ctx, plan.runs, shown):
        print("No runs started.", file=shown)
        return REFUSED

    def progress(done: int, total: int, run: RunResult) -> None:
        how = run.outcome if run.outcome != "not run" else f"not run, {run.why}"
        print(f"  {done} of {total}: {run.arm}, {run.task}, run {run.repeat}: {how}", file=ctx.err)

    outcome = schedule.run_all(ctx, plan, tasks_file, on_run=progress)
    report = FitReport(
        plan=plan,
        runs=outcome.runs,
        verdicts=dict(schedule.verdicts_for(plan, outcome.runs)),
        stopped=outcome.stopped,
        spent_usd=outcome.spent_usd,
        unknown_cost=outcome.unknown_cost,
    )
    try:
        print(report.to_json() if args.json else report.to_text(), file=ctx.out)
    finally:  # the runs cost money: keep what they found even when nobody reads it here
        signed_out = outcome.stopped == schedule.SIGNED_OUT
        kept = None if signed_out else record.save(ctx, manifest.open(ctx), report)
    if kept is not None:
        print(f"The full report is kept at {kept}.", file=shown)
    if outcome.unread:
        return READER_GONE
    if signed_out:
        return REFUSED
    return PARTIAL if outcome.stopped in (schedule.CEILING, schedule.CEILING_UNKNOWN) else OK
