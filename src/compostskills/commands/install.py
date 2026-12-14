"""`compostskills install`: write a remix into an agent tool's skills folder."""

import argparse
from pathlib import Path

from compostskills import installs, manifest, tools
from compostskills.context import Context
from compostskills.errors import OK, Refusal
from compostskills.store import Store


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("install", help="install a remix into an agent tool")
    parser.add_argument("remix", help="the remix to install")
    parser.add_argument(
        "--tool", required=True, help=f"the tool to install into ({', '.join(tools.names())})"
    )
    parser.add_argument(
        "--project",
        type=Path,
        metavar="FOLDER",
        help="install into this project's skills instead of your personal ones",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help=(
            "replace a same-named folder compostskills didn't install, or one it installed "
            "that was changed since, keeping a snapshot of it first"
        ),
    )
    parser.set_defaults(func=run)


def run(args: argparse.Namespace, ctx: Context) -> int:
    project = None
    if args.project is not None:
        project = args.project.resolve()
        if not project.is_dir():
            raise Refusal(f"No project folder at {project}.")
    m = manifest.open(ctx)
    done = installs.install(ctx, m, Store(ctx.home), args.remix, args.tool, project, args.replace)
    if done.kept is not None:
        print(
            f"The folder that was at {done.path} is kept as snapshot {done.kept.snapshot} "
            f"(source '{done.kept.source}'). Its files are at {done.kept.folder}.",
            file=ctx.out,
        )
    print(
        f"Installed remix '{args.remix}' into {done.tool}, {done.place.label()}, at {done.path}",
        file=ctx.out,
    )
    return OK
