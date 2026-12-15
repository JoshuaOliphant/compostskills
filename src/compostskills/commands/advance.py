"""`compostskills advance`: move a source on once every update card for it is ruled.

With `--to`, it moves one of compost's own sources in its `pile.toml` on to a chosen version.
"""

import argparse

from compostskills import manifest, paths, rulings, sources
from compostskills.context import Context
from compostskills.errors import OK, Refusal
from compostskills.store import Store


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser(
        "advance", help="move a source on to the version status last compared against"
    )
    parser.add_argument("source", help="the source to move on")
    parser.add_argument(
        "--to",
        metavar="VERSION",
        help="for compost's own sources in the manifest: the version to move on to, as "
        "'status --paths' shows it or in full",
    )
    parser.set_defaults(func=run)


def run_to(m: manifest.Manifest, ctx: Context, name: str, to: str) -> int:
    if name not in {s.name for s in paths.sources(m)} and any(
        s.name == name for s in sources.all(m)
    ):
        raise Refusal(
            f"--to is for compost's own sources. {name} moves on to the version 'status' last "
            "compared against: run advance without --to."
        )
    old, new = paths.advance(ctx, m, name, to)
    print(f"{name} is now at version {new[:12]} (was {old[:12]}).", file=ctx.out)
    return OK


def run(args: argparse.Namespace, ctx: Context) -> int:
    m = manifest.open(ctx)
    if args.to is not None:
        return run_to(m, ctx, args.source, args.to)
    rulings.advance(ctx, m, Store(ctx.home), args.source)
    m.save()
    version = sources.get(m, args.source).version or ""
    print(f"{args.source} is now at version {version[:12]}.", file=ctx.out)
    return OK
