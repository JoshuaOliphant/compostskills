"""`compostskills lineage`: where each section of a remix came from, and what you changed."""

import argparse

from compostskills import lineage, manifest, remixes
from compostskills.context import Context
from compostskills.errors import OK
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


def run(args: argparse.Namespace, ctx: Context) -> int:
    remix = remixes.get(manifest.open(ctx), ctx.home, args.name)
    print(f"{remix.name}, a remix of {remix.skill} from {remix.source}:", file=ctx.out)
    for entry in lineage.classify(remix, Store(ctx.home)):
        if entry.origin is None:
            print(f"  {entry.key}: yours", file=ctx.out)
        else:
            print(f"  {entry.key}: from {entry.origin.skill}, {_SHOWN[entry.status]}", file=ctx.out)
    return OK
