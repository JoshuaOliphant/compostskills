"""The thin front end: parse arguments, find the command, map refusals to exit codes.

Every module in `compostskills.commands` registers itself; adding a command never edits this.
"""

import argparse
import contextlib
import importlib
import os
import pkgutil
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import TextIO

from compostskills import commands
from compostskills.context import Context
from compostskills.errors import OK, REFUSED, Refusal, describe, stopped_by_the_computer


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="compostskills",
        description="Bring in agent skills, remix them, install your versions, see what changed.",
        epilog="New here? Start with the scan command. It lists the agent skills Claude Code "
        "can see on this computer, and changes nothing.",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        metavar="PATH",
        help="use this pile.toml, such as compost's own, instead of the one in compostskills' home",
    )
    subparsers = parser.add_subparsers(dest="command", metavar="command")
    for module_info in sorted(pkgutil.iter_modules(commands.__path__), key=lambda m: m.name):
        module = importlib.import_module(f"{commands.__name__}.{module_info.name}")
        module.register(subparsers)
    return parser


def main(
    argv: list[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    stdin: TextIO | None = None,
) -> int:
    out = stdout if stdout is not None else sys.stdout
    err = stderr if stderr is not None else sys.stderr
    parser = build_parser()
    try:  # argparse prints help and usage errors to sys.stdout/sys.stderr: send them to ours
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            args = parser.parse_args(argv)
    except SystemExit as exit_:  # --help exits 0; a usage error is a user error, exit 1
        return OK if exit_.code in (0, None) else REFUSED
    if args.command is None:
        parser.print_help(out)
        return OK
    ctx = Context.from_env(
        env if env is not None else os.environ,
        out,
        err,
        manifest_path=args.manifest,
        inp=stdin if stdin is not None else sys.stdin,
    )
    try:
        return args.func(args, ctx)
    except Refusal as refusal:
        print(refusal.message, file=err)
        return REFUSED
    except OSError as error:
        if not stopped_by_the_computer(error):
            raise
        print(describe(error), file=err)
        return REFUSED
