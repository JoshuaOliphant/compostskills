"""`compostskills update`: replace this copy of compostskills with the newest version."""

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

from compostskills.context import Context
from compostskills.errors import OK, Refusal

TIMEOUT_SECONDS = 300
CHANGES = "https://github.com/JoshuaOliphant/compostskills/blob/main/CHANGELOG.md"
# How uv's receipt says that a tool came from somewhere other than a package index.
FROM = {"directory", "editable", "git", "path", "url"}
_BY_NAME = re.compile(r"compostskills\s*([=<>!~].*)?")
_VERSION = "import importlib.metadata; print(importlib.metadata.version('compostskills'))"


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser(
        "update", help="update compostskills itself to its newest version (your skills stay as is)"
    )
    parser.set_defaults(func=run)


def _version() -> str:
    """The version installed now, asked afresh: this process keeps the one it started with."""
    asked = subprocess.run(
        [sys.executable, "-I", "-c", _VERSION], capture_output=True, text=True, check=True
    )
    return asked.stdout.strip()


def _elsewhere() -> Refusal:
    return Refusal(
        "This copy of compostskills wasn't installed from a package index with 'uv tool install' "
        "or pipx, so update it the way you installed it. 'uvx compostskills@latest <command>' runs "
        "the newest version without installing it."
    )


def _uv(receipt: Path) -> tuple[list[str], dict[str, str]]:
    """What to ask uv, and the folders that make it update this copy and no other.

    `uv tool upgrade` stays inside the version a tool was installed at; `@latest` doesn't. Without
    the refresh, uv can call an old list of versions the newest when there is no network.
    """
    kept = tomllib.loads(receipt.read_text(encoding="utf-8"))["tool"]
    if not any(r["name"] == "compostskills" and not FROM & r.keys() for r in kept["requirements"]):
        raise _elsewhere()
    folders = {"UV_TOOL_DIR": str(receipt.parent.parent)}
    for link in kept.get("entrypoints", []):
        folders["UV_TOOL_BIN_DIR"] = str(Path(link["install-path"]).parent)
    ask = ["tool", "install", "--quiet", "--refresh-package", "compostskills"]
    return [*ask, "compostskills@latest"], folders


def _pipx(record: Path) -> tuple[list[str], dict[str, str]]:
    """The same for pipx. Its pip calls the version it has the newest when there is no network,
    unless it is made to fetch it again."""
    name = record.parent.name  # pipx adds a person's own suffix to it
    package = json.loads(record.read_text(encoding="utf-8"))["main_package"]
    if not _BY_NAME.fullmatch(package["package_or_url"]):
        raise _elsewhere()
    if package.get("pinned"):
        raise Refusal(
            "pipx was told to keep compostskills at the version it is at. "
            f"Run 'pipx unpin {name}', then try again."
        )
    folders = {
        "PIPX_HOME": str(record.parent.parent.parent),
        "PIP_FORCE_REINSTALL": "1",
        "PIP_NO_CACHE_DIR": "1",
    }
    started = Path(sys.argv[0]).absolute()
    if started.is_symlink() and started.resolve().is_relative_to(record.parent.resolve()):
        folders["PIPX_BIN_DIR"] = str(started.parent)
    return ["upgrade", "--quiet", name], folders


def _ask(tool: str, command: list[str], env: dict[str, str]) -> None:
    """Run `tool`, which is never stopped part way: that can leave no compostskills at all. After
    Ctrl-C, or too long, it goes on by itself, so what it says goes to a file, not to us."""
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as said:
        running = subprocess.Popen(
            command,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=said,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            code = running.wait(TIMEOUT_SECONDS)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            raise Refusal(
                f"Stopped waiting for {tool}, which may still finish the update by itself. Give it "
                "a minute, then run 'compostskills update' again to see."
            ) from None
        if code != 0:
            said.seek(0)
            lines = said.read().strip().splitlines()
            if tool == "pipx":  # it puts its own traceback around the reasons
                reasons = ("error", "caused by")
                lines = [n for n in lines if n.strip().casefold().startswith(reasons)] or lines
            raise Refusal(f"{tool} could not update compostskills. It said:\n" + "\n".join(lines))


def run(args: argparse.Namespace, ctx: Context) -> int:
    installed = Path(sys.prefix)
    if (receipt := installed / "uv-receipt.toml").is_file():
        tool, (ask, folders) = "uv", _uv(receipt)
    elif (record := installed / "pipx_metadata.json").is_file():
        tool, (ask, folders) = "pipx", _pipx(record)
    else:
        raise _elsewhere()
    program = shutil.which(tool, path=ctx.env.get("PATH", ""))
    if program is None:
        raise Refusal(
            f"compostskills was installed with {tool}, which is needed to update it and wasn't "
            "found on this computer's PATH."
        )
    before = _version()
    _ask(tool, [program, *ask], dict(ctx.env) | folders)
    after = _version()
    if after == before:
        print(f"compostskills {after} is the newest version {tool} found.", file=ctx.out)
    else:
        print(f"Updated compostskills from {before} to {after}.", file=ctx.out)
        print(f"What changed: {CHANGES}", file=ctx.out)
    return OK
