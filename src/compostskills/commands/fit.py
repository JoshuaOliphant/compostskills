"""`compostskills fit`: try a skill or remix on your own tasks, with it, without it, and against
upstream, after a preview of what will run and what it may cost."""

import argparse
import math
from pathlib import Path

from compostskills.context import Context
from compostskills.errors import REFUSED
from compostskills.fit import preview, tasks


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
    parser.set_defaults(func=run)


def _confirmed(ctx: Context, runs: int) -> bool:
    print(f"Start these {runs} runs? [y/N] ", end="", file=ctx.out, flush=True)
    answer = ctx.inp.readline()
    if not answer.endswith("\n"):
        print(file=ctx.out)
    return answer.strip().lower() in ("y", "yes")


def run(args: argparse.Namespace, ctx: Context) -> int:
    project = args.project.resolve()
    tasks_file = tasks.load(project)
    plan = preview.plan(
        ctx, args.target, tasks_file, project, sections=args.sections, ceiling_usd=args.ceiling
    )
    print(preview.text(plan), file=ctx.out)
    if not args.yes and not _confirmed(ctx, plan.runs):
        print("No runs started.", file=ctx.out)
        return REFUSED
    print(
        "Running isn't built yet: this version of compostskills stops after the preview. "
        "No runs started.",
        file=ctx.err,
    )
    return REFUSED
