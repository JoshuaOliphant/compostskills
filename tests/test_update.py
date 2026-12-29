"""`compostskills update`: the copy that runs is replaced by the newest, by the tool that installed
it. Here uv and pipx are scripts that note what they were asked; one test uses the real uv."""

import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from compostskills.commands import update
from compostskills.errors import OK, REFUSED
from tests.conftest import RunCli

REPO = Path(__file__).resolve().parent.parent


def script(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(0o755)


@pytest.fixture
def tool(tmp_path: Path) -> Callable[..., dict[str, str]]:
    """Puts a stand-in for uv or pipx on the PATH; gives the environment that finds it."""

    def make(name: str, body: str) -> dict[str, str]:
        folders = "$UV_TOOL_DIR|$UV_TOOL_BIN_DIR|$PIPX_HOME|$PIPX_BIN_DIR"
        pip = "$PIP_FORCE_REINSTALL|$PIP_NO_CACHE_DIR"
        noted = f'{{ echo "$@"; echo "{folders}"; echo "{pip}"; }}'
        script(tmp_path / "path" / name, f"{noted} > '{tmp_path}/asked'\n{body}")
        return {"PATH": f"{tmp_path / 'path'}{os.pathsep}/usr/bin{os.pathsep}/bin"}

    return make


@pytest.fixture
def copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The folder this copy of compostskills is installed in, at version 1.0."""
    folder = tmp_path / "tools" / "venvs" / "compostskills"
    script(folder / "bin" / "python", f"cat '{folder}/version'")
    (folder / "version").write_text("1.0\n")
    monkeypatch.setattr(sys, "prefix", str(folder))
    monkeypatch.setattr(sys, "executable", str(folder / "bin" / "python"))
    return folder


def by_uv(copy: Path, entrypoints: str = "", came: str = 'specifier = "==1.0"') -> None:
    pinned = f'requirements = [{{ name = "compostskills", {came} }}]'
    (copy / "uv-receipt.toml").write_text(f"[tool]\n{pinned}\n{entrypoints}\n")


def by_pipx(copy: Path, *, pinned: bool = False, came: str = "compostskills==1.0") -> None:
    record = {"main_package": {"package_or_url": came, "pinned": pinned}}
    (copy / "pipx_metadata.json").write_text(json.dumps(record))


def test_a_copy_uv_installed_is_updated_where_it_is(
    run_cli: RunCli, copy: Path, tool: Callable[..., dict[str, str]], tmp_path: Path
) -> None:
    by_uv(
        copy, 'entrypoints = [{ name = "compostskills", install-path = "/my/bin/compostskills" }]'
    )

    result = run_cli("update", env=tool("uv", f"echo 1.1 > '{copy}/version'"))

    assert (result.code, result.err) == (OK, "")
    assert result.out == f"Updated compostskills from 1.0 to 1.1.\nWhat changed: {update.CHANGES}\n"
    assert (tmp_path / "asked").read_text().splitlines() == [
        "tool install --quiet --refresh-package compostskills compostskills@latest",
        f"{copy.parent}|/my/bin||",
        "|",
    ]


def test_a_copy_pipx_installed_is_updated_where_it_is(
    run_cli: RunCli,
    copy: Path,
    tool: Callable[..., dict[str, str]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    by_pipx(copy)
    (link := tmp_path / "links" / "compostskills").parent.mkdir()
    link.symlink_to(copy / "bin" / "python")
    monkeypatch.setattr(sys, "argv", [str(link), "update"])

    result = run_cli("update", env=tool("pipx", f"echo 1.1 > '{copy}/version'"))

    assert result.code == OK and "from 1.0 to 1.1" in result.out
    assert (tmp_path / "asked").read_text().splitlines() == [
        "upgrade --quiet compostskills",
        f"||{copy.parent.parent}|{link.parent}",
        "1|1",
    ]


def test_the_newest_version_says_so(
    run_cli: RunCli, copy: Path, tool: Callable[..., dict[str, str]]
) -> None:
    by_uv(copy)
    result = run_cli("update", env=tool("uv", ""))
    assert (result.code, result.out) == (OK, "compostskills 1.0 is the newest version uv found.\n")


@pytest.mark.parametrize(
    ("name", "installed", "said", "shown"),
    [
        (
            "pipx",
            by_pipx,
            "Trying\nERROR: no\n  Caused by: it\n  line 1",
            "ERROR: no\n  Caused by: it",
        ),
        ("pipx", by_pipx, "Not\nnow", "Not\nnow"),
        ("uv", by_uv, "error: no\nhint: try this", "error: no\nhint: try this"),
    ],
    ids=["pipx-its-errors", "pipx-all-when-none-is-marked", "uv-all"],
)
def test_what_the_tool_says_when_it_fails_is_passed_on(
    run_cli: RunCli,
    copy: Path,
    tool: Callable[..., dict[str, str]],
    name: str,
    installed: Callable[[Path], None],
    said: str,
    shown: str,
) -> None:
    installed(copy)
    result = run_cli("update", env=tool(name, f"echo '{said}' >&2; exit 2"))
    assert (result.code, result.out) == (REFUSED, "")
    assert result.err == f"{name} could not update compostskills. It said:\n{shown}\n"


@pytest.mark.parametrize("stop", ["kill -INT $PPID", ""], ids=["ctrl-c", "too-long"])
def test_an_update_no_longer_waited_for_still_finishes(
    run_cli: RunCli,
    copy: Path,
    tool: Callable[..., dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
    stop: str,
) -> None:
    by_uv(copy)
    monkeypatch.setattr(update, "TIMEOUT_SECONDS", 20 if stop else 0.2)
    group = copy / "group"  # a terminal sends Ctrl-C to every program in ours
    body = f"ps -o pgid= -p $$ > '{group}'\n{stop}\nsleep 0.6\necho 1.1 > '{copy}/version'"

    result = run_cli("update", env=tool("uv", body))

    assert result.code == REFUSED and result.err.startswith("Stopped waiting for uv")
    assert (copy / "version").read_text() == "1.0\n"
    assert int(group.read_text()) != os.getpgrp()
    ends = time.monotonic() + 10
    while (copy / "version").read_text() != "1.1\n":
        assert time.monotonic() < ends
        time.sleep(0.05)


def test_a_copy_pinned_in_pipx_is_left_alone(
    run_cli: RunCli, copy: Path, tool: Callable[..., dict[str, str]], tmp_path: Path
) -> None:
    by_pipx(copy, pinned=True)
    result = run_cli("update", env=tool("pipx", ""))
    assert result.code == REFUSED and "'pipx unpin compostskills'" in result.err
    assert not (tmp_path / "asked").exists()


def test_a_missing_tool_is_named(run_cli: RunCli, copy: Path) -> None:
    by_uv(copy)
    result = run_cli("update")
    assert result.code == REFUSED and "was installed with uv, which is needed" in result.err


@pytest.mark.parametrize(
    "record",
    [
        lambda copy: None,
        lambda copy: by_uv(copy, came='directory = "/my/compostskills"'),
        lambda copy: by_uv(copy, came='git = "https://example.com/compostskills"'),
        lambda copy: by_pipx(copy, came="/my/compostskills"),
        lambda copy: by_pipx(copy, came="git+https://example.com/compostskills"),
    ],
    ids=["neither", "uv-folder", "uv-git", "pipx-folder", "pipx-git"],
)
def test_a_copy_from_anywhere_but_an_index_is_left_alone(
    run_cli: RunCli,
    copy: Path,
    tool: Callable[..., dict[str, str]],
    tmp_path: Path,
    record: Callable[[Path], None],
) -> None:
    record(copy)
    result = run_cli("update", env=tool("uv", "") | tool("pipx", ""))
    assert result.code == REFUSED and "wasn't installed from a package index" in result.err
    assert not (tmp_path / "asked").exists()


@pytest.mark.integration
def test_the_real_uv_replaces_an_older_copy_with_the_one_on_pypi(tmp_path: Path) -> None:
    older = tmp_path / "older"
    shutil.copytree(REPO / "src", older / "src")
    for name in ("README.md", "LICENSE"):
        shutil.copy(REPO / name, older / name)
    described = (REPO / "pyproject.toml").read_text().splitlines()
    described[2] = 'version = "0.0.1"'
    (older / "pyproject.toml").write_text("\n".join(described))
    places = {"UV_TOOL_DIR": str(tmp_path / "tools"), "UV_TOOL_BIN_DIR": str(tmp_path / "bin")}
    wheels = str(tmp_path / "wheels")
    subprocess.run(["uv", "build", "--quiet", "--wheel", "-o", wheels, str(older)], check=True)
    ask = ["uv", "tool", "install", "--quiet", "--find-links", wheels, "compostskills==0.0.1"]
    subprocess.run(ask, check=True, env=os.environ | places)

    # Without those places in the environment: it finds its own.
    done = subprocess.run(
        [tmp_path / "bin" / "compostskills", "update"], capture_output=True, text=True, check=False
    )

    assert done.returncode == OK, done.stderr
    assert done.stdout.startswith("Updated compostskills from 0.0.1 to ")
    now = subprocess.run(
        [tmp_path / "tools" / "compostskills" / "bin" / "python", "-I", "-c", update._VERSION],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    assert f"to {now.stdout.strip()}." in done.stdout and now.stdout.strip() != "0.0.1"
