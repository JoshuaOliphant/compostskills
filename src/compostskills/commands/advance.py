"""`compostskills advance`: move a source on once every update card for it is ruled."""

import argparse

from compostskills import manifest, rulings, sources
from compostskills.context import Context
from compostskills.errors import OK
from compostskills.store import Store


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser(
        "advance", help="move a source on to the version status last compared against"
    )
    parser.add_argument("source", help="the source to move on")
    parser.set_defaults(func=run)


def run(args: argparse.Namespace, ctx: Context) -> int:
    m = manifest.open(ctx)
    rulings.advance(ctx, m, Store(ctx.home), args.source)
    m.save()
    version = sources.get(m, args.source).version or ""
    print(f"{args.source} is now at version {version[:12]}.", file=ctx.out)
    return OK
