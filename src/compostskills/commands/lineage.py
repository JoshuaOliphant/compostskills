"""`compostskills lineage`: where each section of a remix came from, and what you changed."""

import argparse

from compostskills import lineage, manifest, remixes
from compostskills.context import Context
from compostskills.errors import OK
from compostskills.fit import record
from compostskills.fit.schedule import REMIX_VS_UPSTREAM
from compostskills.store import Store

_SHOWN = {
    "unchanged": "unchanged",
    "edited": "edited",
    "removed": "removed from your remix",
    "no_longer": "no longer in your remix",
}


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("lineage", help="show where each section of a remix came from")
    parser.add_argument("name", help="the remix")
    parser.set_defaults(func=run)


_VERDICT_NAMES = {
    "upstream": "upstream against no skill",
    "remix": "your remix against no skill",
    REMIX_VS_UPSTREAM: "your remix against upstream",
}


def _fit_line(fit: record.FitRecord) -> str:
    tested = ", ".join(sid.removeprefix("sha256:")[:12] for sid in fit.snapshot_ids)
    said = "; ".join(f"{_VERDICT_NAMES.get(k, k)}: {v}" for k, v in fit.verdicts.items())
    return f"Last fit test, {fit.date}, of upstream snapshot {tested}: {said}"


def run(args: argparse.Namespace, ctx: Context) -> int:
    m = manifest.open(ctx)
    remix = remixes.get(m, ctx.home, args.name)
    print(f"{remix.name}, a remix of {remix.skill} from {remix.source}:", file=ctx.out)
    for entry in lineage.classify(remix, Store(ctx.home)):
        if entry.origin is None:
            print(f"  {entry.key}: yours", file=ctx.out)
        else:
            print(f"  {entry.key}: from {entry.origin.skill}, {_SHOWN[entry.status]}", file=ctx.out)
    fit = record.last_for(m, remix.name)
    if fit is not None:
        print(_fit_line(fit), file=ctx.out)
    return OK
