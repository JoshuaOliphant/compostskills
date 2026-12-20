"""`compostskills install`: write a remix into an agent tool's skills folder, or any folder."""

import argparse
from pathlib import Path

from compostskills import installs, manifest, tools
from compostskills.context import Context
from compostskills.errors import OK, Refusal
from compostskills.store import Store


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("install", help="install a remix into an agent tool")
    parser.add_argument("remix", help="the remix to install")
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument("--tool", help=f"the tool to install into ({', '.join(tools.names())})")
    where.add_argument(
        "--to",
        type=Path,
        metavar="FOLDER",
        help="install into FOLDER/<remix>, for a tool with no --tool of its own",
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


def _folder(to: Path, ctx: Context) -> Path:
    """The `--to` folder, refused when it's missing or holds compostskills' own copies."""
    folder = to.resolve()
    if not folder.is_dir():
        raise Refusal(f"No folder at {folder}. Nothing was installed.")
    own = ctx.home.resolve()
    if folder == own or own in folder.parents:
        raise Refusal(
            f"{folder} is inside compostskills' own folder {own}, where an install could write "
            "over its own copies. Nothing was installed. Name a folder outside it."
        )
    return folder


def run(args: argparse.Namespace, ctx: Context) -> int:
    project = None
    if args.to is not None and args.project is not None:
        raise Refusal("--project goes with --tool. With --to, name the folder itself.")
    to = None if args.to is None else _folder(args.to, ctx)
    if args.project is not None:
        project = args.project.resolve()
        if not project.is_dir():
            raise Refusal(f"No project folder at {project}.")
    m = manifest.open(ctx)
    done = installs.install(
        ctx, m, Store(ctx.home), args.remix, args.tool, project, args.replace, to
    )
    if done.kept is not None:
        print(
            f"The folder that was at {done.path} is kept as snapshot {done.kept.snapshot} "
            f"(source '{done.kept.source}'). Its files are at {done.kept.folder}.",
            file=ctx.out,
        )
    if to is not None:
        print(f"Installed remix '{args.remix}' at {done.path}", file=ctx.out)
    else:
        print(
            f"Installed remix '{args.remix}' into {done.tool}, {done.place.label()}, at "
            f"{done.path}",
            file=ctx.out,
        )
    return OK
