"""`compostskills remix`: start your own editable version of a skill."""

import argparse
import shutil

from compostskills import manifest, remixes
from compostskills.context import Context
from compostskills.errors import OK
from compostskills.store import Store


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("remix", help="make your own editable version of a skill")
    parser.add_argument("skill", help="the skill to start from (its newest snapshot)")
    parser.add_argument("--as", dest="name", required=True, metavar="NAME", help="the remix's name")
    parser.set_defaults(func=run)


def run(args: argparse.Namespace, ctx: Context) -> int:
    m = manifest.open(ctx)
    remix = remixes.create(m, Store(ctx.home), ctx.home, args.skill, args.name)
    try:
        m.save()
    except BaseException:
        shutil.rmtree(remix.folder, ignore_errors=True)
        raise
    print(f"Made remix '{remix.name}' from {remix.skill} at {remix.folder}", file=ctx.out)
    print(
        f"Edit it with any editor. 'compostskills lineage {remix.name}' shows what you changed.",
        file=ctx.out,
    )
    return OK
