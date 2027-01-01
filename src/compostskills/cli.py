"""The thin front end: parse arguments, find the command, map refusals to exit codes.

Every module in `compostskills.commands` registers itself; adding a command never edits this.
"""

import argparse
import contextlib
import importlib
import io
import os
import pkgutil
import select
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

from compostskills import commands
from compostskills.context import Context
from compostskills.errors import (
    OK,
    READER_GONE,
    REFUSED,
    Refusal,
    describe,
    stopped_by_the_computer,
)

if TYPE_CHECKING:
    from _typeshed import SupportsWrite


class _Parser(argparse.ArgumentParser):
    """argparse hides every error in writing its help and usage errors. This one lets `main` see
    that the reader left."""

    def _print_message(self, message: str, file: "SupportsWrite[str] | None" = None) -> None:
        try:
            (file or sys.stderr).write(message)
        except BrokenPipeError:
            raise
        except (AttributeError, OSError):  # no stream at all, or a full disk: as argparse does
            pass


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="compostskills",
        description="Bring in agent skills, remix them, install your versions, see what changed.",
        epilog="New here? Start with the scan command. It lists your Claude Code skills, "
        "plugin skills included, and changes none of them.",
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
    streams = [s for s in (out, err) if s is not None]  # Python has none after `>&-`
    try:
        code = _run(argv, env, out, err, stdin if stdin is not None else sys.stdin)
    except BrokenPipeError:
        if not any(_reader_left(stream) for stream in streams):
            raise  # some other pipe: a bug, so it keeps its traceback
        code = READER_GONE
    unread = [_drop_unread(stream) for stream in streams]
    return READER_GONE if any(unread) else code


def _reader_left(stream: TextIO) -> bool:
    """Whether `stream` is a pipe whose reader closed it, as `head` does once it has its lines."""
    try:
        pipe = stream.fileno()
    except io.UnsupportedOperation:
        return False
    ask = select.poll()
    ask.register(pipe, select.POLLOUT)
    return any(said & (select.POLLERR | select.POLLHUP) for _, said in ask.poll(0))


def _drop_unread(stream: TextIO) -> bool:
    """Write what `stream` still holds, or send it nowhere when its reader has left: Python would
    try again as it exits, and complain. True when some of it went unread."""
    try:
        stream.flush()
    except BrokenPipeError:
        nowhere = os.open(os.devnull, os.O_WRONLY)
        os.dup2(nowhere, stream.fileno())
        os.close(nowhere)
        return True
    except OSError:  # a full disk, say: Python deals with it as it exits, as it did before
        pass
    return False


def _run(
    argv: list[str] | None, env: Mapping[str, str] | None, out: TextIO, err: TextIO, inp: TextIO
) -> int:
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
        inp=inp,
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
