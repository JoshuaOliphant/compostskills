"""`compostskills diff`: one file of one of compost's own sources, as it changed upstream."""

import argparse

from compostskills import manifest, paths
from compostskills.context import Context
from compostskills.errors import OK


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser(
        "diff",
        help="for compost's own sources in the manifest: how one file changed upstream since "
        "the source's version",
    )
    parser.add_argument("source", help="the compost source")
    parser.add_argument("path", help="the file, as 'status --paths' lists it")
    parser.add_argument(
        "--to",
        metavar="VERSION",
        help="compare up to this version, as 'status --paths' shows it or in full, "
        "instead of the newest",
    )
    parser.set_defaults(func=run)


def run(args: argparse.Namespace, ctx: Context) -> int:
    m = manifest.open(ctx)
    source = paths.named(m, args.source)
    ctx.out.write(paths.diff(ctx, source, args.path, args.to))
    return OK
